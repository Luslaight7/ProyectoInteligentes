"""Contratos HTTP: listas explícitas de campos evitan exponer hashes."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.models import Role

Username = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{2,31}$")]
Password = Annotated[SecretStr, Field(min_length=12, max_length=128)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Login(InputModel):
    username: Username
    # Un password incorrecto pero corto debe dar 401, no romper la verificación.
    password: SecretStr = Field(min_length=1, max_length=128)


class UserCreate(InputModel):
    username: Username
    password: Password
    role: Role


class UserUpdate(InputModel):
    role: Role | None = None
    is_active: bool | None = None
    reason: str = Field(min_length=3, max_length=300)


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    username: str
    role: Role
    is_active: bool
    created_at: datetime


class TokenView(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
