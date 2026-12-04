from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, unauthorized
from app.db.database import get_session
from app.db.models import UserRow
from app.schemas import LoginRequest, TokenResponse, UserResponse
from app.security import DUMMY_PASSWORD_HASH, create_access_token, verify_password


router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
	credentials: LoginRequest,
	session: Session = Depends(get_session, scope="function"),
) -> TokenResponse:
	user = session.scalar(select(UserRow).where(UserRow.username == credentials.username))
	hashed_password = user.hashed_password if user is not None else DUMMY_PASSWORD_HASH
	valid_password = verify_password(credentials.password.get_secret_value(), hashed_password)
	if user is None or not user.is_active or not valid_password:
		raise unauthorized()
	return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserResponse)
def read_current_user(user: UserRow = Depends(get_current_user)) -> UserRow:
	return user