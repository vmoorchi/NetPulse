from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.db.database import get_session
from app.db.models import UserRow
from app.schemas import LoginRequest, TokenResponse, UserResponse
from app.security import create_access_token, verify_password_or_dummy


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
	request: LoginRequest,
	session: Session = Depends(get_session, scope="function"),
) -> TokenResponse:
	user = session.scalar(select(UserRow).where(UserRow.username == request.username))
	valid_password = verify_password_or_dummy(
		request.password,
		user.hashed_password if user is not None else None,
	)
	if user is None or not user.is_active or not valid_password:
		raise HTTPException(
			status_code=status.HTTP_401_UNAUTHORIZED,
			detail="Invalid username or password",
			headers={"WWW-Authenticate": "Bearer"},
		)
	return TokenResponse(access_token=create_access_token(str(user.id)))


@router.get("/me", response_model=UserResponse)
def get_profile(user: UserRow = Depends(get_current_user)) -> UserResponse:
	return UserResponse.model_validate(user)