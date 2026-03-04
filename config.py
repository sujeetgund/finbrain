from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = Field(validation_alias="DATABASE_URL")
    google_api_key: str | None = Field(default=None, validation_alias="GOOGLE_API_KEY")
    categorization_model: str = Field(
        default="gemini-2.5-flash",
        validation_alias="CATEGORIZATION_MODEL",
    )
    qa_model: str = Field(
        default="gemini-2.5-flash",
        validation_alias="QA_MODEL",
    )
    embedding_model: str = Field(
        default="gemini-embedding-001",
        validation_alias="EMBEDDING_MODEL",
    )
    embedding_dimension: int = Field(
        default=768, validation_alias="EMBEDDING_DIMENSION"
    )
    embedding_job_batch_size: int = Field(
        default=50,
        validation_alias="EMBEDDING_JOB_BATCH_SIZE",
    )
    semantic_qa_retrieval_limit: int = Field(
        default=8,
        validation_alias="SEMANTIC_QA_RETRIEVAL_LIMIT",
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
