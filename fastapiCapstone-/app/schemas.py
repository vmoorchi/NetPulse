from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints


class LoginRequest(BaseModel):
	username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
	password: Annotated[str, StringConstraints(min_length=1, max_length=1024)]


class UserResponse(BaseModel):
	model_config = ConfigDict(from_attributes=True)

	id: int
	username: str
	role: Literal["admin", "viewer"]
	is_active: bool
	created_at: datetime


class TokenResponse(BaseModel):
	access_token: str
	token_type: Literal["bearer"] = "bearer"