"""GarminDash derived-analytics engine.

Pure, dependency-light numerical routines that turn normalized daily
observations into baseline-relative derived metrics: HRV baselines and
smallest-worthwhile-change bands, TRIMP / EWMA training load and ACWR, a
sleep/HRV/stress readiness composite, sleep efficiency / stage / regularity
statistics, reference change values for labs, and n-of-1 correlation helpers.

Every module here is import-guarded against heavy dependencies: ``numpy`` may be
used opportunistically for speed, but a pure-python fallback always exists so the
unit suite can import these modules on Python 3.11 with no extra packages.
"""

from __future__ import annotations

__all__ = [
    "hrv",
    "training_load",
    "readiness",
    "sleep",
    "rcv",
    "correlations",
]
