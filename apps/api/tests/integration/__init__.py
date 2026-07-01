"""Integration tests (require a running TimescaleDB via testcontainers/docker).

Everything here is marked ``@pytest.mark.integration`` and is skipped when docker
is unavailable. Heavy deps (testcontainers, asyncpg) are imported lazily inside
fixtures so collecting this package never fails in the pure-unit environment.
"""
