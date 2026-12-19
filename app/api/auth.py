from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr
from app.services.accounts import login, logout, register, replace_password
from app.api.security import bearer, limit_attempts, session

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=256)


class PasswordUpdate(BaseModel):
    proof: SecretStr = Field(min_length=1, max_length=256)
    new_password: SecretStr = Field(min_length=12, max_length=256)


class Recovery(PasswordUpdate):
    username: str = Field(min_length=1, max_length=64)


@router.post("/register", status_code=201)
def create_account(credentials: Credentials, request: Request):
    try:
        with limit_attempts(request, credentials.username):
            return {"recovery_code": register(credentials.username, credentials.password.get_secret_value())}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/login")
def sign_in(credentials: Credentials, request: Request):
    try:
        with limit_attempts(request, credentials.username):
            token = login(credentials.username, credentials.password.get_secret_value())
    except ValueError as exc:
        raise HTTPException(401, "Invalid username or password.") from exc
    return {"access_token": token, "token_type": "bearer", "expires_in": 28800}


@router.get("/me")
def me(user=Depends(session)):
    return user


@router.post("/logout", status_code=204)
def sign_out(user=Depends(session), credentials=Depends(bearer)):
    logout(credentials.credentials)


def update(request, username, data, recovery):
    try:
        with limit_attempts(request, username):
            code = replace_password(username, data.proof.get_secret_value(), data.new_password.get_secret_value(), recovery=recovery)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"recovery_code": code}


@router.post("/password")
def change(data: PasswordUpdate, request: Request, user=Depends(session)):
    return update(request, user["username"], data, False)


@router.post("/recover")
def recover(data: Recovery, request: Request):
    return update(request, data.username, data, True)
