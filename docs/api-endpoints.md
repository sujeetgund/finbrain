# finbrain API Endpoints

This document describes the FastAPI service endpoints for Google Pay statement extraction.

## Base Information

- Project: `finbrain`
- Framework: FastAPI
- Default local URL: `http://127.0.0.1:8000`
- Interactive docs:
  - Swagger UI: `/docs`
  - ReDoc: `/redoc`

## End-to-End API Sequence

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI
    participant DB as PostgreSQL
    participant Worker as Embedding Worker

    Client->>API: POST /extract
    API->>DB: create extraction_runs row
    API->>DB: insert transactions (LLM-labeled categories)
    API-->>Client: extraction_id + extracted payload

    Client->>API: POST /transactions/categories
    API->>DB: apply updates (or no-op for updates=[])
    API->>DB: enqueue embedding_jobs
    API-->>Client: updated_count + queued_embedding_jobs

    Worker->>DB: process pending embedding_jobs
    Worker->>DB: persist embeddings on transactions

    Client->>API: POST /qa
    API->>DB: constrained semantic retrieval
    API-->>Client: answer + useful supporting transactions
```

## 1) Health Check

- **Method:** `GET`
- **Path:** `/health`
- **Purpose:** Quick availability check.

### Response `200`

```json
{
  "status": "ok",
  "project": "finbrain"
}
```

## 2) Extract Google Pay Statement

- **Method:** `POST`
- **Path:** `/extract`
- **Consumes:** `multipart/form-data`
- **Form field:** `statement` (required)
- **Accepted file type:** `.pdf`
- **Max upload size:** `10 MB`
- **Storage behavior:** Extracted transactions are persisted to PostgreSQL.
- **Categorization behavior:** Transactions are labeled into canonical categories using an LLM before persistence.
- **DB constraints:** `extraction_id + upi_id` must be unique and `type` must be one of `credit`/`debit`.
- **Duplicate handling:** rows with duplicate `upi_id` within the same extraction run are skipped.

### Request Example (cURL)

```bash
curl -X POST "http://127.0.0.1:8000/extract" \
  -H "accept: application/json" \
  -H "Content-Type: multipart/form-data" \
  -F "statement=@data/gpay_statement.pdf;type=application/pdf"
```

### Success Response `200`

> The API returns `200` even when verification checks fail, and includes those issues under `warnings` and `verification.failed`.
> If duplicate `upi_id` rows are detected, they are skipped and a warning is added.

```json
{
  "extraction_id": "6fd456d7-50b4-4f55-a4d0-8b9350c6a4ce",
  "project": "finbrain",
  "warnings": [
    "Sent total mismatch: extracted ₹1,000.00 vs PDF header ₹900.00 (diff: ₹100.00)",
    "Skipped 3 duplicate transaction(s) within the same extraction run"
  ],
  "data": {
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
  },
  "verification": {
    "ok": false,
    "passed": ["All 123 transactions have UPI Transaction IDs"],
    "failed": [
      "Sent total mismatch: extracted ₹1,000.00 vs PDF header ₹900.00 (diff: ₹100.00)"
    ],
    "warnings": []
  }
}
```

### Validation and Error Responses

#### `400 Bad Request`

Returned when uploaded file is not a PDF or when metadata/stream is unreadable.

```json
{
  "detail": "Only .pdf files are accepted"
}
```

#### `413 Request Entity Too Large`

Returned when uploaded file size exceeds `10 MB`.

```json
{
  "detail": "File too large. Maximum supported size is 10 MB"
}
```

#### `422 Unprocessable Entity`

Returned when PDF parsing fails.

```json
{
  "detail": "Failed to parse statement PDF: <parser error message>"
}
```

Can also be returned when persisted data violates semantic domain constraints (for example invalid transaction `type`).

#### `409 Conflict`

Returned when insertion conflicts with a database integrity constraint that cannot be handled by duplicate-skipping.

```json
{
  "detail": "Transaction persistence failed due to a database integrity constraint"
}
```

#### `500 Internal Server Error`

Unhandled server errors.

Persistence errors are sanitized and do not expose raw SQL statements or bound parameter dumps.

## Notes for Clients

- `data.transactionPeriod` can be `null` if period metadata is not found in the PDF.
- `warnings` is a flattened convenience list containing verification failures and warnings.
- For strict workflows, clients should check `verification.ok`.

## 3) List Transactions

- **Method:** `GET`
- **Path:** `/transactions`
- **Purpose:** Read persisted transactions with optional filters.

### Query Parameters

- `start_date` (optional): ISO datetime lower bound for `transaction_date`
- `end_date` (optional): ISO datetime upper bound for `transaction_date`
- `payees` (optional, repeatable): exact payee match; multiple values are OR-ed
- `type` (optional): `credit` or `debit`

### Request Example (cURL)

```bash
curl -G "http://127.0.0.1:8000/transactions" \
  --data-urlencode "start_date=2025-08-01T00:00:00" \
  --data-urlencode "end_date=2025-08-31T23:59:59" \
  --data-urlencode "payees=NAVEEN KUMAR S" \
  --data-urlencode "type=debit"
```

### Success Response `200`

```json
[
  {
    "id": "b5815c93-7c9a-4f73-b2b6-f13dff0f6d2c",
    "transaction_date": "2025-08-01T18:20:00",
    "payee": "NAVEEN KUMAR S",
    "type": "debit",
    "category": "rent",
    "amount": 630.0,
    "upi_id": "521314926792"
  }
]
```

## 4) Bulk Verify/Update Categories

- **Method:** `POST`
- **Path:** `/transactions/categories`
- **Purpose:** Apply user-verified category corrections and enqueue asynchronous embedding generation.

### Request Example

```json
{
  "extraction_id": "6fd456d7-50b4-4f55-a4d0-8b9350c6a4ce",
  "updates": [
    {
      "upi_id": "521314926792",
      "category": "rent"
    },
    {
      "upi_id": "521314926793",
      "category": "entertainment"
    }
  ]
}
```

`updates` can be an empty array. In that case, no category updates are applied and embedding generation is queued for all transactions in the provided extraction run.

### Success Response `200`

```json
{
  "updated_count": 2,
  "queued_embedding_jobs": 2
}
```

Notes:

- This endpoint returns immediately and does not block on embedding generation.
- Embeddings are generated from payee + verified category + transaction metadata and stored in DB.

### Error `404 Not Found`

Returned when the provided `extraction_id` does not exist.

```json
{
  "detail": "Extraction run '<extraction_id>' not found"
}
```

## 5) Semantic QA

- **Method:** `POST`
- **Path:** `/qa`
- **Purpose:** Apply LLM-derived constraints from the natural-language question, retrieve semantically relevant transactions, and return an answer with useful supporting transactions.

### Request Example

```json
{
  "question": "How much did I spend on entertainment in January?"
}
```

Notes:

- Retrieval count is handled internally by the service.
- Optional retrieval tuning is available via environment variable `SEMANTIC_QA_RETRIEVAL_LIMIT`.
- The response only includes transactions selected as useful for answer generation, not a fixed number.

### Success Response `200`

```json
{
  "answer": "Based on the retrieved transactions, entertainment spend was ₹4,500.00 in January.",
  "matches": [
    {
      "id": "b5815c93-7c9a-4f73-b2b6-f13dff0f6d2c",
      "transaction_date": "2025-01-15T20:10:00",
      "payee": "PVR CINEMAS",
      "category": "entertainment",
      "type": "debit",
      "amount": 1200.0,
      "upi_id": "521314926792",
      "score": 0.901234
    }
  ]
}
```
