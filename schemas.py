from pydantic import BaseModel, Field


class TransactionModel(BaseModel):
    date: str = Field(description="Transaction date and time from statement")
    payee: str = Field(description="Recipient/sender label extracted from statement")
    amount: float = Field(description="Transaction amount")
    upiTransactionId: str = Field(description="UPI transaction identifier")


class TransactionPeriodModel(BaseModel):
    start: str = Field(description="Statement period start date")
    end: str = Field(description="Statement period end date")
    totalSent: float = Field(description="Total sent amount from statement header")
    totalReceived: float = Field(
        description="Total received amount from statement header"
    )


class ExtractionPayloadModel(BaseModel):
    transactionPeriod: TransactionPeriodModel | None = Field(
        default=None,
        description="Period metadata if detected in PDF; otherwise null",
    )
    totalTransactions: int = Field(description="Total number of extracted transactions")
    transactions: list[TransactionModel] = Field(description="Extracted transactions")


class VerificationModel(BaseModel):
    ok: bool = Field(description="Whether verification checks passed")
    passed: list[str] = Field(
        default_factory=list, description="Passed verification checks"
    )
    failed: list[str] = Field(
        default_factory=list, description="Failed verification checks"
    )
    warnings: list[str] = Field(
        default_factory=list, description="Verification warnings"
    )


class ExtractResponseModel(BaseModel):
    project: str = Field(default="finbrain", description="Project identifier")
    warnings: list[str] = Field(
        default_factory=list,
        description="Top-level warnings including verification failures and warnings",
    )
    data: ExtractionPayloadModel
    verification: VerificationModel


class ErrorResponseModel(BaseModel):
    detail: str
