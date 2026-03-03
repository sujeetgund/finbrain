# finbrain CLI Documentation

This document covers the command-line interface for extracting Google Pay statement data to JSON.

## Command

```text
extract_gpay.py <pdf_path> [--output <json_path>] [--quiet]
```

## What It Does

- Reads a Google Pay statement PDF.
- Extracts transaction records (`date`, `payee`, `type`, `amount`, `upiTransactionId`).
- Extracts statement period metadata when available (`start`, `end`, `totalSent`, `totalReceived`).
- Runs verification checks (unless `--quiet` is used).
- Writes output JSON to the chosen path.

## Arguments

### Required

- `pdf_path`: Path to the Google Pay statement PDF.

### Optional

- `--output`, `-o`: Output JSON file path.
  - Default: `output/<pdf_name>.json`
- `--quiet`, `-q`: Suppress verification report output.

## Basic Usage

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

## Output Behavior

### Default output path

If `--output` is omitted:

- Input: `data/gpay_statement.pdf`
- Output: `output/gpay_statement.json`

The CLI creates output directories automatically when needed.

### Output schema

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
      "amount": 630.0,
      "upiTransactionId": "521314926792"
    }
  ]
}
```

Notes:

- `transactionPeriod` is `{}` when period metadata is not found.
- Amount fields are numeric (`float`).

## Verification

When not running with `--quiet`, the CLI verifies:

- Every transaction has a UPI transaction ID.
- UPI transaction IDs are unique.
- Sent and received totals reconcile with statement header totals (if period exists).

## Exit Codes

- `0`: Extraction succeeded (and verification passed if enabled).
- `1`: Invalid input (missing file, wrong extension, etc.).
- `2`: Extraction succeeded but verification failed.

## Common Errors

### File not found

Example:

```text
Error: File not found: <path>
```

Fix:

- Verify the file path and current working directory.

### Wrong file type

Example:

```text
Error: Expected a .pdf file, got: .txt
```

Fix:

- Provide a `.pdf` statement file.

### No transactions extracted

Possible reasons:

- PDF format differs from supported Google Pay statement layout.
- PDF text extraction fails due to document structure.

## Recommended Workflow

1. Run extraction with default output path.
2. Review terminal verification report.
3. Inspect generated JSON under `output/`.
4. If verification fails (exit code `2`), compare totals and transaction lines against the source statement.
