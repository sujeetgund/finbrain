# finbrain (Google Pay Statement Extractor)

Extract transactions from a Google Pay statement PDF into clean, structured JSON.

The extractor parses transaction lines, captures UPI transaction IDs, and verifies extracted totals against statement header totals.

## FastAPI Service

The project also exposes an API service for statement extraction.

- Endpoint: `POST /extract`
- Endpoint: `GET /transactions`
- Endpoint: `POST /transactions/categories`
- Endpoint: `POST /qa`
- Upload field: `statement` (`multipart/form-data`)
- Max file size: `10 MB`
- Behavior: parses uploaded PDF, labels transaction categories using LLM, persists in PostgreSQL

Start API server:

```powershell
uv run uvicorn main:app --reload
```

Open docs:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

Example request:

```bash
curl -X POST "http://127.0.0.1:8000/extract" \
  -H "accept: application/json" \
  -F "statement=@data/gpay_statement.pdf;type=application/pdf"
```

## Documentation

- API endpoints: [docs/api-endpoints.md](docs/api-endpoints.md)
- CLI guide: [docs/cli.md](docs/cli.md)
- Database guide: [docs/database.md](docs/database.md)

## Architecture

```mermaid
flowchart LR
  U[User / Client] --> A[FastAPI Service]
  A --> E[POST /extract]
  A --> C[POST /transactions/categories]
  A --> Q[POST /qa]

  E --> P[PDF Parser + Verification]
  E --> L[LLM Category Labeling]
  P --> T[(transactions)]
  L --> T
  E --> R[(extraction_runs)]

  C --> T
  C --> J[(embedding_jobs)]
  J --> W[Background Embedding Worker]
  W --> T

  Q --> S[Constraint Extraction + Semantic Retrieval]
  S --> T
```

## API Sequence

```mermaid
sequenceDiagram
  participant Client
  participant API as FastAPI
  participant DB as PostgreSQL
  participant Worker as Embedding Worker

  Client->>API: POST /extract (statement.pdf)
  API->>DB: Insert extraction_runs row
  API->>DB: Insert transactions (LLM category labels)
  API-->>Client: extraction_id + extracted data

  Client->>API: POST /transactions/categories (extraction_id, updates[])
  API->>DB: Update categories (if provided)
  API->>DB: Enqueue embedding_jobs
  API-->>Client: updated_count, queued_embedding_jobs

  Worker->>DB: Process pending embedding_jobs
  Worker->>DB: Store embeddings on transactions

  Client->>API: POST /qa (question)
  API->>DB: Retrieve constrained semantic matches
  API-->>Client: Answer + useful supporting matches
```

## Features

- Extracts transactions into JSON (`date`, `payee`, `amount`, `upiTransactionId`)
- Adds `type` as `credit`/`debit` (`credit` when source label contains `Received from`)
- Adds semantic `category` labels using a canonical category set via LLM
- Captures statement period (`start`, `end`, `totalSent`, `totalReceived`) when present
- Verifies UPI ID presence and uniqueness
- Reconciles extracted totals with statement header totals
- Supports bulk user category verification/update and asynchronous embedding generation
- Stores 768-dim embeddings in PostgreSQL (`pgvector`) for semantic QA retrieval
- Returns exit code `2` when extraction succeeds but verification fails

## Requirements

- Python 3.12+ (or `uv`, recommended)
- Project dependency: `pdfplumber` (installed via project setup)
- PostgreSQL connection string via `DATABASE_URL`
- Google API key via `GOOGLE_API_KEY` (Gemini categorization, embeddings, QA)

## Quick Start (uv recommended)

From the project root:

```powershell
uv sync
set DATABASE_URL=postgresql+psycopg://postgres:postgres@localhost:5432/finbrain
set GOOGLE_API_KEY=<your_google_api_key>
uv run alembic upgrade head
uv run extract_gpay.py data\gpay_statement.pdf
```

Expected output:

- JSON file at `output/gpay_statement.json` (default path pattern: `output/<pdf_name>.json`)
- Verification report printed to terminal (unless quiet mode is used)

## Installation

### Option 1: uv (recommended)

```powershell
uv sync
```

### Option 2: pip + virtual environment

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

## Docker (Cloud Run)

The included multi-stage `Dockerfile` is optimized for Google Cloud Run deployment.

### Build image

```bash
docker build -t finbrain:latest .
```

### Run locally

```bash
docker run --rm -p 8080:8080 --env-file .env finbrain:latest
```

### Deploy to Google Cloud Run

```bash
gcloud builds submit --tag gcr.io/<PROJECT_ID>/finbrain:latest
gcloud run deploy finbrain \
  --image gcr.io/<PROJECT_ID>/finbrain:latest \
  --platform managed \
  --region <REGION> \
  --allow-unauthenticated
```

Required runtime env vars on Cloud Run:

- `DATABASE_URL`
- `GOOGLE_API_KEY`

## Usage

### API flow for semantic QA

1. Upload statement to `POST /extract` (response includes categories per transaction and `extraction_id`).
2. Verify/correct categories with `POST /transactions/categories` using `extraction_id`.
3. Embeddings are generated asynchronously and stored in DB (`vector(768)`) without blocking response.
4. Ask semantic questions with `POST /qa`.

### Direct script

```powershell
uv run extract_gpay.py data\gpay_statement.pdf
uv run extract_gpay.py data\gpay_statement.pdf --output output\custom.json
uv run extract_gpay.py data\gpay_statement.pdf --quiet
```

### Windows PowerShell wrapper

```powershell
.\scripts\extract-gpay.ps1 data\gpay_statement.pdf
.\scripts\extract-gpay.ps1 data\gpay_statement.pdf -Output output\custom.json
.\scripts\extract-gpay.ps1 data\gpay_statement.pdf -Quiet
```

### Bash wrapper (Git Bash / WSL)

```bash
bash ./scripts/extract-gpay.sh data/gpay_statement.pdf
bash ./scripts/extract-gpay.sh data/gpay_statement.pdf --output output/custom.json
bash ./scripts/extract-gpay.sh data/gpay_statement.pdf --quiet
```

## CLI Reference

```text
extract_gpay.py <pdf_path> [--output <json_path>] [--quiet]
```

Arguments:

- `pdf_path` (required): path to the Google Pay PDF statement
- `--output`, `-o`: output JSON file path (default: `output/<pdf_name>.json`)
- `--quiet`, `-q`: suppress verification output

For complete CLI documentation (commands, exit codes, troubleshooting), see [docs/cli.md](docs/cli.md).

## Output Format

Generated JSON shape:

```json
{
  "transactionPeriod": {
    "start": "01 August 2025",
    "end": "31 January 2026",
    "totalSent": 782334.17,
    "totalReceived": 101.0
  },
  "totalTransactions": 123,
  "transactions": [
    {
      "date": "01 Aug, 2025 06:20 PM",
      "payee": "NAVEEN KUMAR S",
      "type": "debit",
      "category": "rent",
      "amount": 630.0,
      "upiTransactionId": "521314926792"
    }
  ]
}
```

Notes:

- `transactionPeriod` is an empty object if period metadata is not detected in the PDF
- `amount` values are numeric (`float`)

## Verification and Exit Codes

When not using `--quiet`, the script runs verification checks:

- All transactions include UPI transaction IDs
- UPI transaction IDs are unique
- Extracted sent/received totals reconcile with statement header totals (if period header exists)

Exit codes:

- `0`: extraction succeeded (and verification passed, if enabled)
- `1`: invalid input (missing file, wrong extension, etc.)
- `2`: extraction succeeded but verification failed

## Project Structure

```text
finbrain
├─ alembic/
│  ├─ versions/
│  ├─ env.py
│  └─ script.py.mako
├─ alembic.ini
├─ categories.py
├─ config.py
├─ db/
│  ├─ base.py
│  └─ session.py
├─ extract_gpay.py
├─ main.py
├─ models/
│  ├─ embedding_job.py
│  ├─ extraction_run.py
│  └─ transaction.py
├─ services/
│  ├─ categorization.py
│  ├─ embeddings.py
│  └─ semantic_qa.py
├─ pyproject.toml
├─ schemas.py
├─ docs/
├─ output/
└─ scripts/
   ├─ extract-gpay.ps1
   └─ extract-gpay.sh
```

## Troubleshooting

- **No transactions extracted**: confirm the PDF is a Google Pay statement format supported by this parser.
- **Verification mismatches**: review top-ups/received entries in output and compare with statement period totals.
- **Duplicate imports**: `/extract` skips duplicate rows for the same extraction run (`extraction_id` + `upi_id`).
- **LLM errors**: ensure `GOOGLE_API_KEY` is configured for category labeling, embeddings, and QA.
- **Dependency errors**: re-run `uv sync` (or reinstall via pip environment setup).
