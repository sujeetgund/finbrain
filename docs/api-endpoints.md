# finbrain API Endpoints

This document describes the FastAPI service endpoints for Google Pay statement extraction.

## Base Information

- Project: `finbrain`
- Framework: FastAPI
- Default local URL: `http://127.0.0.1:8000`
- Interactive docs:
  - Swagger UI: `/docs`
  - ReDoc: `/redoc`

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
- **DB constraints:** `upi_id` must be unique and `type` must be one of `credit`/`debit`.
- **Duplicate handling:** rows with duplicate `upi_id` are skipped; only new rows are inserted.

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
  "project": "finbrain",
  "warnings": [
    "Sent total mismatch: extracted ₹1,000.00 vs PDF header ₹900.00 (diff: ₹100.00)",
    "Skipped 3 duplicate transaction(s) based on existing upi_id"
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
    "amount": 630.0,
    "upi_id": "521314926792"
  }
]
```
