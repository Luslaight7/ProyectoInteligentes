"""Configuración validada sin imprimir credenciales en errores."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    postgres_host: str = "db"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = Field(default="inventario", pattern=r"^[a-z][a-z0-9_]{0,62}$")
    postgres_user: str = Field(default="inventario", pattern=r"^[a-z][a-z0-9_]{0,62}$")
    postgres_password: SecretStr
    jwt_secret: SecretStr
    access_token_minutes: int = Field(default=30, ge=1, le=1440)

    @field_validator("postgres_password", "jwt_secret")
    @classmethod
    def require_local_secret(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32 or value.get_secret_value().startswith("CHANGE_ME"):
            raise ValueError("Configurar un secreto aleatorio local de al menos 32 caracteres")
        return value

    @property
    def database_url(self) -> URL:
        # URL.create escapa caracteres especiales de la contraseña correctamente.
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )
