"""Garmin ingestion (ARCHITECTURE §5).

Two sources, one normalization pipeline:

* Source A — daily sync via python-garminconnect (:mod:`.endpoints`, :mod:`.sync`).
* Source B — user-supplied GDPR export ZIP (:mod:`.gdpr_import`).

The pure mapping core (:mod:`.mappers`) turns each Garmin JSON payload shape into
``list[NormalizedPoint]`` and carries no heavy imports, so it is unit-testable
anywhere >=3.11. Heavy/py3.12-only deps (garminconnect, garmin-fit-sdk) are
import-guarded inside :mod:`.endpoints` / :mod:`.fit_parser` and only imported
when those network/FIT paths actually run.
"""

from __future__ import annotations
