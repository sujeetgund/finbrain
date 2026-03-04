# finbrain Database Documentation

This document describes how database persistence works in `finbrain`, including configuration, schema, migrations, and runtime access patterns.

## Overview

The project uses:

- **PostgreSQL** as the primary datastore.
- **SQLAlchemy 2.x ORM** for data modeling and query execution.
- **Alembic** for schema migrations.

Current persisted entity:

- `extraction_runs` table (one row per `/extract` request).
- `transactions` table (Google Pay statement transactions).
- `embedding_jobs` table (durable async embedding generation queue).

## Technology Stack

- ORM: `sqlalchemy>=2.0.48`
- Driver: `psycopg[binary]>=3.2.10`
- Migration tool: `alembic>=1.16.5`
- Vector type support via `langchain-postgres` (brings `pgvector` integration)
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

## ER Diagram

```mermaid
erDiagram
   EXTRACTION_RUNS ||--o{ TRANSACTIONS : contains
   TRANSACTIONS ||--o| EMBEDDING_JOBS : queues

   EXTRACTION_RUNS {
      uuid id PK
      timestamptz created_at
   }

   TRANSACTIONS {
      uuid id PK
      uuid extraction_id FK
      timestamp transaction_date
      string payee
      string type
      string category
      numeric amount
      string upi_id
      vector embedding
   }

   EMBEDDING_JOBS {
      uuid id PK
      uuid transaction_id FK
      string status
      int attempts
      text last_error
      timestamptz created_at
      timestamptz updated_at
      timestamptz started_at
      timestamptz completed_at
   }
```

## `transactions` Table

`transactions` stores extracted transactions and links each row to an extraction run.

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

6. `extraction_id`
   - Type: `UUID`
   - Constraints: `NOT NULL`
   - Foreign key: `extraction_runs.id` (`ON DELETE CASCADE`)
   - Index: yes (`ix_transactions_extraction_id`)

7. `upi_id`
   - Type: `TEXT/VARCHAR` (`String`)
   - Constraints: `NOT NULL`

8. Composite uniqueness
   - Unique constraint: `uq_transactions_extraction_upi_id`
   - Enforced on: (`extraction_id`, `upi_id`)

9. `category`
   - Type: `VARCHAR(40)`
   - Constraints: `NOT NULL`
   - Allowed values enforced in DB (canonical categories)
   - Check constraint: `ck_transactions_category_valid`
   - Index: yes (`ix_transactions_category`)

10. `embedding`

- Type: `vector(768)` (`pgvector`)
- Constraints: nullable (populated after user category verification/update flow)

## `extraction_runs` Table

Used to scope each extract operation and downstream category/embedding steps.

### Columns

1. `id` (`UUID`, primary key)
2. `created_at` (`TIMESTAMPTZ`)

## `embedding_jobs` Table

Used for durable, non-blocking embedding generation.

### Columns

1. `id` (`UUID`, primary key)
2. `transaction_id` (`UUID`, FK -> `transactions.id`, unique)
3. `status` (`pending|processing|completed|failed`)
4. `attempts` (`INTEGER`)
5. `last_error` (`TEXT`, nullable)
6. `created_at` (`TIMESTAMPTZ`)
7. `updated_at` (`TIMESTAMPTZ`)
8. `started_at` (`TIMESTAMPTZ`, nullable)
9. `completed_at` (`TIMESTAMPTZ`, nullable)

### Notes on Constraints

- The database enforces unique (`extraction_id`, `upi_id`) pairs.
- The database now enforces `type IN ('credit', 'debit')`.
- Duplicate `upi_id` values are skipped only within the same extraction run.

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
- `alembic/versions/20260304_000003_add_categories_embeddings_and_jobs.py`
- `alembic/versions/20260304_000004_add_extraction_runs.py`

Revision metadata:

- `revision = "20260303_000001"`
- `down_revision = None` (initial migration)
- `revision = "20260303_000002"`
- `down_revision = "20260303_000001"`
- `revision = "20260304_000003"`
- `down_revision = "20260303_000002"`
- `revision = "20260304_000004"`
- `down_revision = "20260304_000003"`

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

`20260304_000003` `upgrade()` performs:

1. Enables `pgvector` extension (`CREATE EXTENSION IF NOT EXISTS vector`)
2. Adds `transactions.category` with canonical-category check constraint and index
3. Adds `transactions.embedding` as `vector(768)`
4. Creates durable `embedding_jobs` queue table with status/check/unique constraints

`20260304_000004` `upgrade()` performs:

1. Creates `extraction_runs`
2. Adds `transactions.extraction_id` with FK to `extraction_runs.id`
3. Backfills existing transactions with a bootstrap extraction run id
4. Replaces unique `upi_id` constraint with unique (`extraction_id`, `upi_id`)

### Downgrade Actions

`20260303_000002` `downgrade()` drops the check and unique constraints and recreates `ix_transactions_upi_id`.

`20260304_000003` `downgrade()` drops `embedding_jobs` and removes `category` / `embedding` columns from `transactions`.

`20260304_000004` `downgrade()` removes extraction-run linkage and restores unique `upi_id`.

`20260303_000001` `downgrade()` drops indexes, then drops `transactions` table.

### Alembic Environment Wiring

`alembic/env.py`:

- Reads runtime DB URL from `settings.database_url`
- Injects it into Alembic config via `config.set_main_option("sqlalchemy.url", ...)`
- Uses `Base.metadata` as `target_metadata`
- Imports `models.transaction`, `models.extraction_run`, and `models.embedding_job` to register mapped tables

## Persistence Sequence

```mermaid
sequenceDiagram
   participant API as FastAPI /extract
   participant DB as PostgreSQL

   API->>DB: INSERT extraction_runs(id)
   API->>DB: FLUSH session
   API->>DB: INSERT transactions (extraction_id, ...)
   API->>DB: COMMIT
```

## Runtime Data Flow

### Write Path (`POST /extract`)

In `main.py`:

1. Uploaded PDF is parsed into transaction records.
2. Statement date strings are converted to `datetime`.
3. Insert payload rows are prepared from parsed transactions.
4. A new extraction run row is created and returned as `extraction_id`.
5. A PostgreSQL insert with `ON CONFLICT DO NOTHING` is executed on (`extraction_id`, `upi_id`).
6. New rows are committed; duplicate `upi_id` rows in the same run are skipped.
7. Category labels are generated with LLM and persisted along with transaction rows.

Persistence mode details:

- Insert uses PostgreSQL `ON CONFLICT DO NOTHING` on (`extraction_id`, `upi_id`).
- Duplicate `upi_id` rows are skipped automatically within a run.
- New rows in the same request are inserted normally.

Important behavior:

- Verification checks run before insert, but verification failure does **not** block persistence.
- Valid parsed transactions are still written even when verification reports mismatches.
- If any row violates non-duplicate DB constraints, the transaction is rolled back and the API returns sanitized errors:
  - duplicate `upi_id` values in the same run are skipped instead of failing the request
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

### Category Verification + Embedding Path (`POST /transactions/categories`)

1. User submits an `extraction_id` with optional category corrections keyed by `upi_id`.
2. Matching transactions are updated and prior embeddings are cleared.
3. If `updates` is empty, category values remain as LLM-labeled and all run transactions are enqueued.
4. Rows are enqueued in `embedding_jobs` with status `pending`.
5. Background worker generates 768-dim embeddings and stores them in `transactions.embedding`.

### Semantic QA Path (`POST /qa`)

1. Question is embedded with the configured embedding model.
2. LLM extracts optional constraints (`category`, `start_date`, `end_date`).
3. API runs constrained pgvector similarity search against `transactions.embedding`.
4. LLM selects only useful transactions from retrieved candidates for answer generation.
5. Response includes answer text and the useful supporting transactions.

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
   - Duplicate handling is scoped per extraction run via (`extraction_id`, `upi_id`).
   - Re-uploading the same file creates a new extraction run.

2. **Domain constraints in DB**
   - `type` valid-value enforcement exists in both application typing and database CHECK constraint.
   - `category` valid-value enforcement exists in both application typing and database CHECK constraint.

3. **Extraction-run metadata scope**
   - `extraction_runs` currently stores only run identity and creation time.
   - Additional metadata (source file hash, verification snapshot) is not persisted yet.

4. **Timezone handling**
   - Stored `DateTime` values are parsed from statement text and saved as naive datetimes unless app-level timezone normalization is introduced.

## Recommended Next Improvements

If stricter database guarantees are required, consider:

- Improve duplicate-handling UX (e.g., skip duplicates, upsert, or return conflict-aware response).
- Extend `extraction_runs` with richer ingestion metadata and verification outcomes.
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
