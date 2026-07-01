"""Unit tests for tool adapters, tool-call normalization, and the SQL guard."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from garmindash.llm.tools import (
    DB_TOOLS,
    DEFAULT_ROW_LIMIT,
    GET_METRIC_TIMESERIES,
    RUN_READONLY_SQL,
    SqlGuardError,
    Tool,
    anthropic_tools,
    normalize_tool_call,
    openai_tools,
    to_anthropic,
    to_openai,
    validate_readonly_sql,
)

_TOOL = Tool(
    name="get_x",
    description="fetch x",
    parameters={"type": "object", "properties": {"a": {"type": "string"}}, "required": ["a"]},
)


# --- Adapters ------------------------------------------------------------------


def test_to_openai_nests_under_function() -> None:
    out = to_openai(_TOOL)
    assert out["type"] == "function"
    assert out["function"]["name"] == "get_x"
    assert out["function"]["description"] == "fetch x"
    assert out["function"]["parameters"] == _TOOL.parameters


def test_to_anthropic_renames_parameters_to_input_schema() -> None:
    out = to_anthropic(_TOOL)
    assert out["name"] == "get_x"
    assert out["input_schema"] == _TOOL.parameters
    assert "parameters" not in out


def test_parameters_stored_once_same_object_semantics() -> None:
    # Same JSON Schema flows unchanged into both adapters.
    assert to_openai(_TOOL)["function"]["parameters"] == to_anthropic(_TOOL)["input_schema"]


def test_openai_and_anthropic_tool_lists() -> None:
    assert len(openai_tools()) == len(DB_TOOLS)
    assert len(anthropic_tools()) == len(DB_TOOLS)
    assert all(t["type"] == "function" for t in openai_tools())
    assert all("input_schema" in t for t in anthropic_tools())


def test_db_tools_present() -> None:
    names = {t.name for t in DB_TOOLS}
    assert names == {
        "get_metric_timeseries",
        "get_latest_labs",
        "get_daily_metrics",
        "run_readonly_sql",
    }


def test_metric_timeseries_schema_has_agg_enum() -> None:
    props = GET_METRIC_TIMESERIES.parameters["properties"]
    assert set(props["agg"]["enum"]) == {"avg", "min", "max", "raw"}
    assert GET_METRIC_TIMESERIES.parameters["required"] == ["loinc", "start", "end", "agg"]


# --- normalize_tool_call -------------------------------------------------------


def test_normalize_openai_dict_parses_json_string_args() -> None:
    call = {
        "id": "call_1",
        "function": {"name": "get_x", "arguments": '{"a": "1", "b": 2}'},
    }
    nc = normalize_tool_call(call)
    assert nc.id == "call_1"
    assert nc.name == "get_x"
    assert nc.args == {"a": "1", "b": 2}


def test_normalize_anthropic_dict_uses_input_object() -> None:
    call = {"id": "toolu_1", "name": "get_x", "input": {"a": "1"}}
    nc = normalize_tool_call(call)
    assert nc.id == "toolu_1"
    assert nc.name == "get_x"
    assert nc.args == {"a": "1"}


def test_normalize_malformed_json_args_yields_empty_dict() -> None:
    call = {"id": "c", "function": {"name": "n", "arguments": "{not json"}}
    nc = normalize_tool_call(call)
    assert nc.args == {}


def test_normalize_empty_args_yields_empty_dict() -> None:
    call = {"id": "c", "function": {"name": "n", "arguments": ""}}
    assert normalize_tool_call(call).args == {}


def test_normalize_json_non_object_yields_empty_dict() -> None:
    call = {"id": "c", "function": {"name": "n", "arguments": "[1,2,3]"}}
    assert normalize_tool_call(call).args == {}


def test_normalize_attr_object() -> None:
    class Fn:
        name = "get_x"
        arguments = '{"a": 1}'

    class Call:
        id = "call_9"
        function = Fn()

    nc = normalize_tool_call(Call())
    assert nc.id == "call_9"
    assert nc.name == "get_x"
    assert nc.args == {"a": 1}


def test_normalize_anthropic_tool_use_id() -> None:
    call = {"tool_use_id": "toolu_x", "name": "n", "input": {}}
    assert normalize_tool_call(call).id == "toolu_x"


# --- SQL guard: accept ---------------------------------------------------------


def test_guard_accepts_plain_select_and_injects_limit() -> None:
    out = validate_readonly_sql("SELECT value_num FROM observation")
    assert out.upper().startswith("SELECT")
    assert f"LIMIT {DEFAULT_ROW_LIMIT}" in out


def test_guard_preserves_existing_limit() -> None:
    out = validate_readonly_sql("SELECT 1 FROM observation LIMIT 5")
    assert out.count("LIMIT") == 1
    assert out.upper().endswith("LIMIT 5")


def test_guard_accepts_with_cte() -> None:
    sql = "WITH x AS (SELECT 1 AS n) SELECT n FROM x"
    out = validate_readonly_sql(sql)
    assert "LIMIT" in out.upper()


def test_guard_accepts_lowercase_select() -> None:
    out = validate_readonly_sql("select 1")
    assert "LIMIT" in out.upper()


def test_guard_custom_row_limit() -> None:
    out = validate_readonly_sql("SELECT 1", row_limit=50)
    assert out.upper().endswith("LIMIT 50")


def test_guard_strips_comments_but_still_selects() -> None:
    out = validate_readonly_sql("SELECT 1 -- trailing comment\n")
    assert "LIMIT" in out.upper()


# --- SQL guard: reject ---------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO observation VALUES (1)",
        "UPDATE observation SET value_num = 1",
        "DELETE FROM observation",
        "DROP TABLE observation",
        "TRUNCATE observation",
        "ALTER TABLE observation ADD COLUMN x int",
        "CREATE TABLE t (a int)",
        "GRANT SELECT ON t TO u",
        "SELECT 1 INTO newtable FROM observation",
        "COPY observation TO '/tmp/x'",
        "SET default_transaction_read_only = off",
    ],
)
def test_guard_rejects_non_select(sql: str) -> None:
    with pytest.raises(SqlGuardError):
        validate_readonly_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1; DROP TABLE observation",
        "SELECT 1; SELECT 2",
        "SELECT 1; DELETE FROM observation",
    ],
)
def test_guard_rejects_stacked_statements(sql: str) -> None:
    with pytest.raises(SqlGuardError):
        validate_readonly_sql(sql)


def test_guard_rejects_delete_hidden_after_comment() -> None:
    # Comment-stripping must not let a second statement slip through.
    with pytest.raises(SqlGuardError):
        validate_readonly_sql("SELECT 1; /* x */ DELETE FROM observation")


def test_guard_rejects_empty() -> None:
    with pytest.raises(SqlGuardError):
        validate_readonly_sql("   ")


def test_guard_trailing_semicolon_is_single_statement() -> None:
    out = validate_readonly_sql("SELECT 1;")
    assert "LIMIT" in out.upper()


def test_run_readonly_sql_tool_schema() -> None:
    assert RUN_READONLY_SQL.name == "run_readonly_sql"
    assert RUN_READONLY_SQL.parameters["required"] == ["sql"]


# --- Hypothesis: guard never accepts a forbidden keyword ----------------------


@given(
    kw=st.sampled_from(["INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "CREATE", "TRUNCATE"])
)
def test_property_forbidden_keyword_always_rejected(kw: str) -> None:
    with pytest.raises(SqlGuardError):
        validate_readonly_sql(f"{kw} INTO t VALUES (1)")


@given(col=st.from_regex(r"[a-z_][a-z0-9_]{0,20}", fullmatch=True))
def test_property_simple_select_always_gets_limit(col: str) -> None:
    out = validate_readonly_sql(f"SELECT {col} FROM t")
    assert "LIMIT" in out.upper()
