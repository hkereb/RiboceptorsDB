from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://riboceptor_admin:riboceptor_secret_pass@localhost:5432/riboceptordb"
    ncbi_email: str = "researcher@riboceptordb.org"
    external_api_timeout: float = 8.0

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()