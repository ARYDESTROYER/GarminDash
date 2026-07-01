-- Bootstrap extensions on first DB init (docs/ARCHITECTURE.md §3.3).
-- Runs once, on an empty PGDATA, via /docker-entrypoint-initdb.d.
-- Schema/hypertables/vector indexes are owned by Alembic migrations, NOT here.
CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS vector;
