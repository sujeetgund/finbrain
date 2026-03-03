# finbrain Database Documentation

This document describes how database persistence works in `finbrain`, including configuration, schema, migrations, and runtime access patterns.

## Overview

The project uses:

- **PostgreSQL** as the primary datastore.
- **SQLAlchemy 2.x ORM** for data modeling and query execution.
- **Alembic** for schema migrations.

Current persisted entity:

- `transactions` table (Google Pay statement transactions).

## Technology Stack

- ORM: `sqlalchemy>=2.0.48`
- Driver: `psycopg[binary]>=3.2.10`
- Migration tool: `alembic>=1.16.5`
- Config management: `pydantic-settings>=2.11.0`

Dependency definitions are in `pyproject.toml`.

## Configuration

### Environment Variable

Database connectivity is configured via:

- `DATABASE_URL`

`config.py` maps this to `settings.database_url` using `pydantic-settings`.

Example value:

```text
postgresql+psycopg://postgres:postgres@localhost:5432/finbrain
```

### .env Support

The application loads environment values from `.env` automatically:

- encoding: `utf-8`
- unknown keys are ignored (`extra="ignore"`)

## SQLAlchemy Setup

### Declarative Base

`db/base.py` defines a shared declarative base:

- `class Base(DeclarativeBase)`

All ORM models inherit from this base.

### Engine and Session Factory

`db/session.py` creates:

- `engine = create_engine(settings.database_url)`
- `SessionLocal = sessionmaker(...)`

Session settings:

- `autocommit=False`
- `autoflush=False`
- `expire_on_commit=False`

### FastAPI Dependency

`get_db()` in `db/session.py` yields a session and always closes it in `finally`, which is used by API endpoints through `Depends(get_db)`.

## Schema

## `transactions` Table

The single persisted table is `transactions`.

### Columns

1. `id`
   - Type: `UUID`
   - Constraints: `PRIMARY KEY`, `NOT NULL`
   - ORM default: generated with `uuid.uuid4`

2. `transaction_date`
   - Type: `TIMESTAMP` (`DateTime`)
   - Constraints: `NOT NULL`
   - Index: yes (`ix_transactions_transaction_date`)

3. `payee`
   - Type: `TEXT/VARCHAR` (`String`)
   - Constraints: `NOT NULL`
   - Index: yes (`ix_transactions_payee`)

4. `type`
   - Type: `VARCHAR(6)`
   - Constraints: `NOT NULL`
   - Allowed values enforced in DB: `credit` or `debit`
   - Check constraint: `ck_transactions_type_valid`
   - Index: yes (`ix_transactions_type`)

5. `amount`
   - Type: `NUMERIC(18,2)`
   - Constraints: `NOT NULL`
   - Stored as `Decimal` in ORM / response model

6. `upi_id`
   - Type: `TEXT/VARCHAR` (`String`)
   - Constraints: `NOT NULL`, `UNIQUE`
   - Unique constraint: `uq_transactions_upi_id`

### Notes on Constraints

- The database now enforces unique `upi_id` values.
- The database now enforces `type IN ('credit', 'debit')`.
- Re-uploading data that contains existing `upi_id` values skips duplicate rows and inserts only new rows.

## ORM Model Mapping

`models/transaction.py` defines `Transaction` with SQLAlchemy typed mappings:

- Python ID type: `uuid.UUID`
- Amount type: `Decimal`
- Type annotation for transaction type: `Literal["credit", "debit"]`

The model is exported from `models/__init__.py` and imported in Alembic env setup to ensure metadata discovery.

## Migrations (Alembic)

## Current Revisions

Migration file:

- `alembic/versions/20260303_000001_create_transactions.py`
- `alembic/versions/20260303_000002_add_transaction_constraints.py`

Revision metadata:

- `revision = "20260303_000001"`
- `down_revision = None` (initial migration)
- `revision = "20260303_000002"`
- `down_revision = "20260303_000001"`

### Upgrade Actions

`20260303_000001` `upgrade()` performs:

1. `create_table("transactions", ...)`
2. Creates indexes:
   - `ix_transactions_transaction_date`
   - `ix_transactions_payee`
   - `ix_transactions_type`
   - `ix_transactions_upi_id`

`20260303_000002` `upgrade()` performs:

1. Drops index `ix_transactions_upi_id`
2. Creates unique constraint `uq_transactions_upi_id` on `upi_id`
3. Creates check constraint `ck_transactions_type_valid` enforcing `type IN ('credit', 'debit')`

### Downgrade Actions

`20260303_000002` `downgrade()` drops the check and unique constraints and recreates `ix_transactions_upi_id`.

`20260303_000001` `downgrade()` drops indexes, then drops `transactions` table.

### Alembic Environment Wiring

`alembic/env.py`:

- Reads runtime DB URL from `settings.database_url`
- Injects it into Alembic config via `config.set_main_option("sqlalchemy.url", ...)`
- Uses `Base.metadata` as `target_metadata`
- Imports `models.transaction` to register mapped tables

## Runtime Data Flow

### Write Path (`POST /extract`)

In `main.py`:

1. Uploaded PDF is parsed into transaction records.
2. Statement date strings are converted to `datetime`.
3. Insert payload rows are prepared from parsed transactions.
4. A PostgreSQL insert with `ON CONFLICT DO NOTHING` is executed on `upi_id`.
5. New rows are committed; duplicate `upi_id` rows are skipped.

Persistence mode details:

- Insert uses PostgreSQL `ON CONFLICT DO NOTHING` on `upi_id`.
- Duplicate `upi_id` rows are skipped automatically.
- New rows in the same request are inserted normally.

Important behavior:

- Verification checks run before insert, but verification failure does **not** block persistence.
- Valid parsed transactions are still written even when verification reports mismatches.
- If any row violates non-duplicate DB constraints, the transaction is rolled back and the API returns sanitized errors:
  - duplicate `upi_id` values are skipped instead of failing the request
  - `422` for invalid `type` values
  - `500` for non-integrity persistence failures

### Read Path (`GET /transactions`)

In `main.py`, the endpoint builds a `select(TransactionEntity)` query with optional filters:

- `start_date` → `transaction_date >= start_date`
- `end_date` → `transaction_date <= end_date`
- `payees` list → `payee IN (...)`
- `type` query param (`credit`/`debit`) → equality filter on `type`

Ordering:

- Primary: `transaction_date DESC`
- Secondary: `id DESC`

Results are serialized to `StoredTransactionModel`.

## Operational Commands

From project root (PowerShell examples):

```powershell
uv sync
set DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/finbrain
uv run alembic upgrade head
uv run uvicorn main:app --reload
```

Create a new migration after model changes:

```powershell
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
```

Rollback one revision:

```powershell
uv run alembic downgrade -1
```

## Data Types and Precision Notes

- Monetary amounts are persisted as `NUMERIC(18,2)` to avoid binary floating-point storage errors.
- API extraction models use `float` for incoming parsed amounts, then convert to `Decimal` before database insert.
- Responses from `/transactions` expose `amount` from a `Decimal`-typed schema field.

## Current Limitations and Design Considerations

1. **Idempotency semantics**
   - Re-uploading the same statement is effectively idempotent for duplicate `upi_id` values because duplicates are skipped.
   - Consider tracking ingestion runs if you need richer replay/audit behavior.

2. **Domain constraints in DB**
   - `type` valid-value enforcement exists in both application typing and database CHECK constraint.

3. **Single-table persistence model**
   - No statement/batch-level table yet (e.g., upload metadata, source file hash, processing run ID).

4. **Timezone handling**
   - Stored `DateTime` values are parsed from statement text and saved as naive datetimes unless app-level timezone normalization is introduced.

## Recommended Next Improvements

If stricter database guarantees are required, consider:

- Improve duplicate-handling UX (e.g., skip duplicates, upsert, or return conflict-aware response).
- Add ingestion tables (statement uploads, extraction runs, verification outcomes).
- Add migration tests and seed scripts for local/dev environments.

## Reference Files

- `config.py`
- `db/base.py`
- `db/session.py`
- `models/transaction.py`
- `alembic/env.py`
- `alembic/versions/20260303_000001_create_transactions.py`
- `alembic/versions/20260303_000002_add_transaction_constraints.py`
- `main.py`
