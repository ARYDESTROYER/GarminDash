"""Coverage matrix: the single source of coding truth.

Every metric GarminDash can ingest is enumerated in :class:`MetricKey` and MUST
have exactly one row in :data:`MATRIX` with a valid standard-or-local code and a
valid UCUM unit (for quantitative metrics). ``tests/unit/test_coverage_matrix.py``
asserts this, which is the acceptance gate for "all health data is supported per
the standard".
"""

from garmindash.coverage.matrix import MATRIX, MetricDefinition, get
from garmindash.coverage.metric_key import MetricKey

__all__ = ["MetricKey", "MATRIX", "MetricDefinition", "get"]
