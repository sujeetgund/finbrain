#!/usr/bin/env pwsh
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$PdfPath,

    [Alias('o')]
    [string]$Output,

    [Alias('q')]
    [switch]$Quiet,

    [Alias('h')]
    [switch]$Help
)

$ErrorActionPreference = 'Stop'

if ($Help -or -not $PdfPath) {
    Write-Host @"
Usage: .\extract-gpay.ps1 <pdf_path> [OPTIONS]

Extract transaction data from Google Pay PDF statements and output structured JSON.

Arguments:
  pdf_path              Path to the Google Pay PDF statement

Options:
  -Output, -o PATH      Output JSON file path (default: output/<filename>.json)
  -Quiet, -q            Suppress verification output
  -Help, -h             Show this help message

Examples:
  .\extract-gpay.ps1 data\gpay_statement.pdf
  .\extract-gpay.ps1 data\gpay_statement.pdf -Output my-transactions.json
  .\extract-gpay.ps1 data\gpay_statement.pdf -Quiet
"@

    if (-not $PdfPath -and -not $Help) {
        exit 1
    }
    exit 0
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PythonScript = Join-Path $ScriptDir '../extract_gpay.py'

Write-Host "Checking for Python..."
$PythonCmd = $null
$PythonArgs = @()

if (Get-Command py -ErrorAction SilentlyContinue) {
    $PythonCmd = 'py'
    $PythonArgs = @('-3')
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonCmd = 'python'
} elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    $PythonCmd = 'python3'
}

if (-not $PythonCmd) {
    Write-Error "Python is not installed or not in PATH"
    exit 1
}
Write-Host "  ✓ $PythonCmd found"

Write-Host "Checking for extract_gpay.py..."
if (-not (Test-Path -LiteralPath $PythonScript)) {
    Write-Error "Python script not found: $PythonScript"
    exit 1
}
Write-Host "  ✓ extract_gpay.py found"

Write-Host "Checking Python dependencies..."
$depCheck = & $PythonCmd @PythonArgs -c "import pdfplumber" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Error: Required Python package not found: pdfplumber" -ForegroundColor Red
    Write-Host ""
    Write-Host "Install dependencies with one of these commands:"
    if ($PythonCmd -eq 'py') {
        Write-Host "  py -3 -m pip install pdfplumber"
        Write-Host "  py -3 -m pip install -e ."
    } else {
        Write-Host "  $PythonCmd -m pip install pdfplumber"
        Write-Host "  $PythonCmd -m pip install -e ."
    }
    Write-Host ""
    Write-Host "Then run this command again."
    exit 1
}
Write-Host "  ✓ dependencies found"

Write-Host ""
Write-Host "Input file: $PdfPath"

if (-not $Output) {
    $baseName = [System.IO.Path]::GetFileNameWithoutExtension($PdfPath)
    $Output = Join-Path 'output' ($baseName + '.json')
}

Write-Host "Output file: $Output"
Write-Host ""

$ScriptArgs = @($PythonScript, $PdfPath)
if ($Output) {
    $ScriptArgs += @('--output', $Output)
}
if ($Quiet) {
    $ScriptArgs += '--quiet'
}

& $PythonCmd @PythonArgs @ScriptArgs
$exitCode = $LASTEXITCODE

if ($exitCode -eq 0) {
    Write-Host ""
    Write-Host "Ok"
    exit 0
}

Write-Host ""
Write-Error "Extraction failed with exit code $exitCode"
exit $exitCode
