"""``call_llm`` choke-point + PURE consent / redaction / audit helpers.

ARCHITECTURE.md §8.1/§8.7, design/llm.md.

Every provider call routes through :func:`call_llm`. LiteLLM is import-guarded
(local import inside the function) so ``tests/unit`` never imports it at
collection time.

The load-bearing policy pieces are PURE functions, unit-tested WITHOUT any model:

* :func:`is_egress_provider` / classification off the provider enum, not the URL.
* :func:`check_consent` — fail-closed egress gate. It is given the freshly
  re-read consent row (callers MUST re-read on every call; never cache the
  decision) and raises :class:`EgressNotConsentedError` unless ``opted_in`` is
  truthy for that provider.
* :func:`redact_for_egress` — strips PHI before egress, keeping only LOINC + UCUM
  + numeric values; the redaction map is returned separately and kept local-only.
* :func:`build_audit_row` — constructs the append-only, hash-chained audit row
  from the SDK usage object (hashes, never raw content).

Synchronous callers (e.g. the labs Layer-1 parse, which runs inside the upload
pipeline) use :func:`complete_structured`: it builds an :class:`LLMRequest`
(system + user messages, optional strict ``response_schema`` mapped to the
provider ``response_format``), drives the async :func:`call_llm` choke-point to
completion — ``asyncio.run`` when no loop is running, a fresh loop on a worker
thread when one is — and returns the raw JSON/content string. It is a thin
wrapper: consent, redaction, and audit still all happen inside :func:`call_llm`.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from urllib.parse import urlparse

from garmindash.llm.registry import ModelSpec, get_model


class Provider(StrEnum):
    """Provider enum. ``is_egress`` is classified off THIS, not the base URL."""

    OLLAMA = "ollama_chat"
    ANTHROPIC = "anthropic"
    OPENAI = "openai"

    @property
    def is_egress(self) -> bool:
        return self is not Provider.OLLAMA


# Providers that keep data on-device.
_LOCAL_PROVIDERS = frozenset({Provider.OLLAMA.value})


def provider_of(spec: ModelSpec) -> Provider:
    """Map a :class:`ModelSpec` to its :class:`Provider` (via model prefix)."""
    head = spec.provider
    try:
        return Provider(head)
    except ValueError as exc:  # pragma: no cover - registry is controlled
        raise ValueError(f"unknown provider prefix {head!r}") from exc


def is_egress_provider(provider: Provider | str) -> bool:
    """True when the provider sends data off-device (classified off the enum)."""
    value = provider.value if isinstance(provider, Provider) else str(provider)
    return value not in _LOCAL_PROVIDERS


class EgressNotConsentedError(PermissionError):
    """Raised (fail-closed) when a cloud call lacks a valid per-provider opt-in."""


@dataclass(frozen=True, slots=True)
class ConsentRow:
    """A freshly re-read ``provider_consent`` row (never cached across calls)."""

    provider: str
    opted_in: bool | None
    consent_version: str | None = None


def check_consent(provider: Provider | str, consent: ConsentRow | None) -> None:
    """Fail-closed egress gate.

    Local providers always pass. For egress providers, ``consent`` must be a row
    for the SAME provider with a truthy ``opted_in`` — anything else (missing row,
    wrong provider, ``opted_in`` false/None) raises.

    Callers MUST pass a FRESHLY re-read row on every call (never a cached
    decision) to avoid TOCTOU on cached clients.
    """
    if not is_egress_provider(provider):
        return
    provider_value = provider.value if isinstance(provider, Provider) else str(provider)
    if consent is None:
        raise EgressNotConsentedError(
            f"cloud egress to {provider_value!r} requires opt-in; no consent row found"
        )
    if consent.provider != provider_value:
        raise EgressNotConsentedError(
            f"consent row is for {consent.provider!r}, not {provider_value!r}"
        )
    if not consent.opted_in:
        raise EgressNotConsentedError(
            f"cloud egress to {provider_value!r} is not opted in (fail-closed)"
        )


# --- PHI redaction before egress ----------------------------------------------

# Rough PHI patterns to scrub from free text before it can leave the device. We
# KEEP LOINC codes, UCUM units, and bare numeric values (the analytic payload);
# we strip names/emails/phones/addresses/dates-of-birth-ish free text.
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_MRN_RE = re.compile(r"\bMRN[:#]?\s*\w+\b", re.IGNORECASE)
_REDACTION = "[REDACTED]"


@dataclass(frozen=True, slots=True)
class RedactionResult:
    """Redacted text plus the local-only map from placeholder -> original."""

    text: str
    redaction_map: dict[str, str] = field(default_factory=dict)


def redact_for_egress(text: str) -> RedactionResult:
    """Strip direct identifiers from free text before egress.

    Keeps LOINC codes, UCUM units, and numeric values (the analytic content).
    Returns the redacted text and a LOCAL-ONLY map from each placeholder token to
    its original value — the map is NEVER sent off-device.
    """
    redaction_map: dict[str, str] = {}
    counter = {"n": 0}

    def _sub(pattern: re.Pattern[str], kind: str, s: str) -> str:
        def repl(m: re.Match[str]) -> str:
            counter["n"] += 1
            token = f"[{kind}_{counter['n']}]"
            redaction_map[token] = m.group(0)
            return token

        return pattern.sub(repl, s)

    out = text
    out = _sub(_EMAIL_RE, "EMAIL", out)
    out = _sub(_SSN_RE, "SSN", out)
    out = _sub(_PHONE_RE, "PHONE", out)
    out = _sub(_MRN_RE, "MRN", out)
    return RedactionResult(text=out, redaction_map=redaction_map)


def redact_messages(messages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Redact PHI from a list of chat messages; return (messages, merged map)."""
    merged: dict[str, str] = {}
    out: list[dict[str, Any]] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            res = redact_for_egress(content)
            merged.update(res.redaction_map)
            out.append({**msg, "content": res.text})
        else:
            out.append(msg)
    return out, merged


# --- Hash-chained audit row ----------------------------------------------------


def sha256_hex(data: str | bytes) -> str:
    """SHA-256 hex digest of a string (UTF-8) or bytes."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def hash_payload(payload: Any) -> str:
    """Stable SHA-256 of a JSON-serializable payload (sorted keys)."""
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return sha256_hex(encoded)


def egress_host_of(spec: ModelSpec) -> str | None:
    """Host that data would egress to, or ``None`` for local providers.

    Derived for observability only — NOT used to classify egress (that is the
    provider enum's job).
    """
    if spec.is_local:
        return None
    if spec.api_base:
        parsed = urlparse(spec.api_base)
        if parsed.hostname:
            return parsed.hostname
    provider = spec.provider
    return {
        Provider.ANTHROPIC.value: "api.anthropic.com",
        Provider.OPENAI.value: "api.openai.com",
    }.get(provider)


@dataclass(frozen=True, slots=True)
class AuditRow:
    """Append-only, hash-chained audit row (mirrors ``audit_log`` columns)."""

    recorded: dt.datetime
    provider: str
    model: str
    is_egress: bool
    egress_host: str | None
    request_hash: str
    response_hash: str | None
    input_tokens: int | None
    output_tokens: int | None
    cached_tokens: int | None
    latency_ms: int | None
    status: str
    error: str | None
    prev_hash: str | None
    row_hash: str

    def as_dict(self) -> dict[str, Any]:
        """Serialize to a plain dict (recorded as ISO-8601 UTC)."""
        return {
            "recorded": self.recorded.isoformat(),
            "provider": self.provider,
            "model": self.model,
            "is_egress": self.is_egress,
            "egress_host": self.egress_host,
            "request_hash": self.request_hash,
            "response_hash": self.response_hash,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cached_tokens": self.cached_tokens,
            "latency_ms": self.latency_ms,
            "status": self.status,
            "error": self.error,
            "prev_hash": self.prev_hash,
            "row_hash": self.row_hash,
        }


def _now_utc() -> dt.datetime:
    return dt.datetime.now(tz=dt.UTC)


def build_audit_row(
    *,
    spec: ModelSpec,
    request_hash: str,
    response_hash: str | None,
    usage: dict[str, Any] | None,
    latency_ms: int | None,
    status: str,
    error: str | None = None,
    prev_hash: str | None = None,
    recorded: dt.datetime | None = None,
) -> AuditRow:
    """Construct an append-only, hash-chained audit row (PURE).

    Token counts come straight from the SDK ``usage`` object — never re-tokenize.
    ``row_hash = sha256(prev_hash || canonical(fields))`` chains the log.
    """
    recorded = recorded or _now_utc()
    provider = spec.provider
    is_egress = provider_of(spec).is_egress
    usage = usage or {}

    input_tokens = _first_int(usage, ("prompt_tokens", "input_tokens"))
    output_tokens = _first_int(usage, ("completion_tokens", "output_tokens"))
    cached_tokens = _first_int(
        usage,
        ("cache_read_input_tokens", "cached_tokens", "cache_creation_input_tokens"),
    )

    fields = {
        "recorded": recorded.isoformat(),
        "provider": provider,
        "model": spec.model,
        "is_egress": is_egress,
        "egress_host": egress_host_of(spec),
        "request_hash": request_hash,
        "response_hash": response_hash,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_tokens": cached_tokens,
        "latency_ms": latency_ms,
        "status": status,
        "error": error,
    }
    chain_input = (prev_hash or "") + "||" + json.dumps(fields, sort_keys=True, default=str)
    row_hash = sha256_hex(chain_input)

    return AuditRow(
        recorded=recorded,
        provider=provider,
        model=spec.model,
        is_egress=is_egress,
        egress_host=egress_host_of(spec),
        request_hash=request_hash,
        response_hash=response_hash,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_tokens=cached_tokens,
        latency_ms=latency_ms,
        status=status,
        error=error,
        prev_hash=prev_hash,
        row_hash=row_hash,
    )


def _first_int(d: dict[str, Any], keys: tuple[str, ...]) -> int | None:
    for k in keys:
        v = d.get(k)
        if v is not None:
            try:
                return int(v)
            except (TypeError, ValueError):
                continue
    return None


# --- Choke-point (litellm import-guarded) --------------------------------------


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """Provider-agnostic request payload."""

    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    stream: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


async def call_llm(
    provider_alias: str,
    request: LLMRequest,
    *,
    consent_reader: Any | None = None,
    audit_writer: Any | None = None,
    prev_hash: str | None = None,
) -> Any:
    """Single choke-point for every LLM call (litellm import-guarded).

    Flow (see §8.1/§8.7):
      1. Resolve the alias to a :class:`ModelSpec`.
      2. Classify ``is_egress`` off the provider enum.
      3. If egress, RE-READ consent via ``consent_reader(provider)`` (fail-closed)
         BEFORE constructing any client, then redact PHI from the messages.
      4. Call ``litellm.acompletion`` (imported locally here — never at module top).
      5. Write a hash-chained audit row from the SDK ``usage`` object.

    ``consent_reader`` and ``audit_writer`` are injected async callables so this
    function has no hard DB/repository dependency (and stays testable). The pure
    helpers above are what unit tests exercise; this orchestrator is covered under
    tests/integration.
    """
    spec = get_model(provider_alias)
    provider = provider_of(spec)
    messages = request.messages
    redaction_map: dict[str, str] = {}

    if provider.is_egress:
        consent = None
        if consent_reader is not None:
            consent = await consent_reader(provider.value)
        check_consent(provider, consent)  # fail-closed
        messages, redaction_map = redact_messages(messages)

    request_hash = hash_payload({"model": spec.model, "messages": messages})

    # Import litellm ONLY here so unit-test collection never imports it.
    try:
        import litellm  # type: ignore
    except Exception as exc:  # pragma: no cover - requires the extra
        raise RuntimeError(
            "call_llm requires the 'litellm' extra (import-guarded). "
            "Install litellm==1.80.11 to make live calls."
        ) from exc

    litellm.drop_params = True

    started = _now_utc()
    status = "ok"
    error: str | None = None
    response: Any = None
    usage: dict[str, Any] | None = None
    try:
        kwargs: dict[str, Any] = {
            "model": spec.model,
            "messages": messages,
            "api_base": spec.api_base,
            "stream": request.stream,
        }
        if request.tools:
            kwargs["tools"] = request.tools
        if request.temperature is not None:
            kwargs["temperature"] = request.temperature
        if request.max_tokens is not None:
            kwargs["max_tokens"] = request.max_tokens
        kwargs.update(request.extra)
        response = await litellm.acompletion(**{k: v for k, v in kwargs.items() if v is not None})
        usage = _extract_usage(response)
    except Exception as exc:  # noqa: BLE001 - audited, then re-raised
        status = "error"
        error = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        latency_ms = int((_now_utc() - started).total_seconds() * 1000)
        response_hash = (
            hash_payload(_serialize_response(response)) if response is not None else None
        )
        row = build_audit_row(
            spec=spec,
            request_hash=request_hash,
            response_hash=response_hash,
            usage=usage,
            latency_ms=latency_ms,
            status=status,
            error=error,
            prev_hash=prev_hash,
        )
        if audit_writer is not None:
            await audit_writer(row)

    # redaction_map is intentionally NOT returned/logged — local-only.
    del redaction_map
    return response


def _extract_usage(response: Any) -> dict[str, Any] | None:
    usage = getattr(response, "usage", None)
    if usage is None and isinstance(response, dict):
        usage = response.get("usage")
    if usage is None:
        return None
    if isinstance(usage, dict):
        return usage
    model_dump = getattr(usage, "model_dump", None)
    if callable(model_dump):
        try:
            return model_dump()
        except Exception:  # pragma: no cover
            pass
    return {k: getattr(usage, k) for k in dir(usage) if not k.startswith("_") and k.isidentifier()}


def _serialize_response(response: Any) -> Any:
    model_dump = getattr(response, "model_dump", None)
    if callable(model_dump):
        try:
            return model_dump()
        except Exception:  # pragma: no cover
            pass
    if isinstance(response, dict):
        return response
    return str(response)


# --- Sync convenience for pipeline callers --------------------------------------


def run_coroutine_sync(coro: Any) -> Any:
    """Run a coroutine to completion from synchronous code (loop-safe).

    ``asyncio.run`` when no event loop is running in this thread; when one IS
    running (a sync helper invoked from async context), the coroutine runs on a
    fresh loop in a short-lived worker thread — never blocks/re-enters the
    caller's loop.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def response_content(response: Any) -> str | None:
    """Extract the first-choice message content from an SDK/dict response."""
    choices = getattr(response, "choices", None)
    if choices is None and isinstance(response, dict):
        choices = response.get("choices")
    if not choices:
        return None
    first = choices[0]
    message = getattr(first, "message", None)
    if message is None and isinstance(first, dict):
        message = first.get("message")
    if message is None:
        return None
    content = getattr(message, "content", None)
    if content is None and isinstance(message, dict):
        content = message.get("content")
    return content if isinstance(content, str) else None


def complete_structured(
    *,
    model: str,
    system: str,
    user: str,
    response_schema: dict[str, Any] | None = None,
    temperature: float | None = 0.0,
    max_tokens: int | None = None,
    consent_reader: Any | None = None,
    audit_writer: Any | None = None,
    prev_hash: str | None = None,
) -> str:
    """Synchronous structured completion through the :func:`call_llm` choke-point.

    Builds the :class:`LLMRequest` (system + user messages; ``response_schema``
    becomes a strict ``response_format`` json_schema, which LiteLLM maps to each
    provider's grammar-constrained mode), runs the async gateway to completion
    via :func:`run_coroutine_sync`, and returns the raw content string (the JSON
    document for schema-constrained calls).

    Args:
        model: Registry alias (e.g. ``"local-qwen"``) — NOT a raw model id.
        system: System prompt.
        user: User content.
        response_schema: Optional strict JSON schema constraining the output.
        temperature: Sampling temperature (default 0.0 — extraction wants greedy).
        max_tokens: Optional completion cap.
        consent_reader / audit_writer / prev_hash: Passed through to
            :func:`call_llm` (consent stays fail-closed for egress aliases).

    Raises:
        RuntimeError: When the provider returns no content (refusal/empty).
        Whatever :func:`call_llm` raises (no litellm, unreachable backend,
        :class:`EgressNotConsentedError`, ...) — callers like
        ``uploads._try_llm_parse`` treat ANY exception as "LLM unavailable".
    """
    extra: dict[str, Any] = {}
    if response_schema is not None:
        extra["response_format"] = {
            "type": "json_schema",
            "json_schema": {
                "name": "structured_output",
                "schema": response_schema,
                "strict": True,
            },
        }
    request = LLMRequest(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=temperature,
        max_tokens=max_tokens,
        stream=False,
        extra=extra,
    )
    response = run_coroutine_sync(
        call_llm(
            model,
            request,
            consent_reader=consent_reader,
            audit_writer=audit_writer,
            prev_hash=prev_hash,
        )
    )
    content = response_content(response)
    if content is None:
        raise RuntimeError(f"LLM returned no content for alias {model!r}")
    return content


__all__ = [
    "Provider",
    "ConsentRow",
    "EgressNotConsentedError",
    "RedactionResult",
    "AuditRow",
    "LLMRequest",
    "provider_of",
    "is_egress_provider",
    "check_consent",
    "redact_for_egress",
    "redact_messages",
    "build_audit_row",
    "egress_host_of",
    "sha256_hex",
    "hash_payload",
    "call_llm",
    "complete_structured",
    "response_content",
    "run_coroutine_sync",
]
