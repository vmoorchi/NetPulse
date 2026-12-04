import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db.database import get_session
from app.db.models import UserRow
from app.security import decode_access_token


_bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized() -> HTTPException:
	return HTTPException(
		status_code=status.HTTP_401_UNAUTHORIZED,
		detail="Invalid authentication credentials",
		headers={"WWW-Authenticate": "Bearer"},
	)


def get_current_user(
	credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
	session: Session = Depends(get_session, scope="function"),
) -> UserRow:
	if credentials is None or credentials.scheme.lower() != "bearer":
		raise _unauthorized()
	try:
		claims = decode_access_token(credentials.credentials)
		user_id = int(claims["sub"])
	except (jwt.InvalidTokenError, KeyError, TypeError, ValueError, OverflowError):
		raise _unauthorized() from None
	if user_id < 1:
		raise _unauthorized()
	user = session.get(UserRow, user_id)
	if user is None or not user.is_active:
		raise _unauthorized()
	return user


def require_admin(user: UserRow = Depends(get_current_user)) -> UserRow:
	if user.role != "admin":
		raise HTTPException(
			status_code=status.HTTP_403_FORBIDDEN,
			detail="Insufficient permissions",
		)
	return user