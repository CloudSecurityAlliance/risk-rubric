from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql://riskrubric_user:riskrubric_secret@localhost:5432/riskrubric"
    admin_api_key: str = "change-me-admin-key"
    port: int = 8006
    log_level: str = "INFO"
    methodology_schema_path: str = "/app/methodology.schema.json"

    class Config:
        env_file = ".env"
        env_prefix = "RR_"
        extra = "ignore"


settings = Settings()
