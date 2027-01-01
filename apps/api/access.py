import argparse
import hashlib
import os
import secrets
import sqlite3
from getpass import getpass
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field, SecretStr, TypeAdapter

from db.db import database


class Principal(BaseModel):
    actor_id: str = Field(pattern=r"^[a-zA-Z0-9_.@-]{1,100}$")
    role: Literal["viewer", "operator", "reviewer"]


def credentials():
    try:
        records = TypeAdapter(dict[str, Principal]).validate_json(
            os.getenv("INVOICE_TOKENS", "{}")
        )
    except ValueError:
        raise HTTPException(503, "Cấu hình đăng nhập không hợp lệ") from None
    if any(len(token) < 32 or not token.isascii() for token in records):
        raise HTTPException(503, "Cấu hình đăng nhập không hợp lệ")
    return records


bearer = HTTPBearer(auto_error=False)


router = APIRouter(prefix="/auth")
COOKIE = "invoice_session"
LIFETIME = 8 * 3600


def init_accounts():
    with database() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS accounts(
            username TEXT PRIMARY KEY, role TEXT NOT NULL, salt BLOB NOT NULL, verifier BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS logins(
            digest TEXT PRIMARY KEY, username TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS login_attempts(
            ip TEXT NOT NULL, created INTEGER DEFAULT (unixepoch()));
        DELETE FROM logins WHERE expires <= unixepoch();
        """)


def derive(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64 * 1024**2
    )


def create_account(username, role, password):
    user = Principal(actor_id=username, role=role)
    if not 12 <= len(password) <= 256:
        raise ValueError("Mật khẩu phải có từ 12 đến 256 ký tự.")
    salt = secrets.token_bytes(16)
    verifier = derive(password, salt)
    with database() as db:
        db.execute(
            "INSERT INTO accounts VALUES (?,?,?,?)",
            (user.actor_id, user.role, salt, verifier),
        )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def principal(request: Request, auth=Depends(bearer)):
    if auth:
        for token, identity in credentials().items():
            if secrets.compare_digest(token.encode(), auth.credentials.encode()):
                return identity
    elif token := request.cookies.get(COOKIE):
        with database() as db:
            row = db.execute(
                "SELECT username,role FROM logins JOIN accounts USING(username) "
                "WHERE digest=? AND expires>unixepoch()",
                (digest(token),),
            ).fetchone()
        if row:
            return Principal(actor_id=row["username"], role=row["role"])
    raise HTTPException(
        401, "Vui lòng đăng nhập lại.", headers={"WWW-Authenticate": "Bearer"}
    )


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: SecretStr = Field(min_length=1, max_length=256)


@router.post("/login", response_model=Principal)
def login(data: Login, request: Request, response: Response):
    ip = request.client.host if request.client else "local"
    with database() as db:
        db.execute("DELETE FROM login_attempts WHERE created <= unixepoch()-60")
        if (
            db.execute(
                "SELECT count(*) FROM login_attempts WHERE ip=?", (ip,)
            ).fetchone()[0]
            >= 8
        ):
            raise HTTPException(429, "Thử lại sau một phút.")
        if not db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
            raise HTTPException(
                503, "Chưa có tài khoản. Hãy tạo tài khoản theo hướng dẫn trong README."
            )
        attempt = db.execute(
            "INSERT INTO login_attempts(ip) VALUES(?)", (ip,)
        ).lastrowid
        row = db.execute(
            "SELECT * FROM accounts WHERE username=?", (data.username,)
        ).fetchone()
    actual = derive(data.password.get_secret_value(), row["salt"] if row else bytes(16))
    if not row or not secrets.compare_digest(actual, row["verifier"]):
        raise HTTPException(401, "Tên đăng nhập hoặc mật khẩu không đúng.")
    token = secrets.token_urlsafe(32)
    with database() as db:
        db.execute("DELETE FROM login_attempts WHERE rowid=? AND ip=?", (attempt, ip))
        db.execute(
            "DELETE FROM logins WHERE expires<=unixepoch() OR digest=?",
            (digest(request.cookies.get(COOKIE, "")),),
        )
        db.execute(
            "INSERT INTO logins VALUES(?,?,unixepoch()+?)",
            (digest(token), data.username, LIFETIME),
        )
    response.set_cookie(
        COOKIE,
        token,
        max_age=LIFETIME,
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="strict",
    )
    return Principal(actor_id=row["username"], role=row["role"])


@router.post("/logout")
def logout(request: Request, response: Response):
    with database() as db:
        db.execute(
            "DELETE FROM logins WHERE digest=?",
            (digest(request.cookies.get(COOKIE, "")),),
        )
    response.delete_cookie(COOKIE, httponly=True, samesite="strict")
    return {"ok": True}


def uploader(user=Depends(principal)):
    if user.role == "viewer":
        raise HTTPException(403, "Không có quyền tải lên")
    return user


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Tạo tài khoản Invoice Desk")
    parser.add_argument("username")
    parser.add_argument(
        "--role", choices=("viewer", "operator", "reviewer"), default="viewer"
    )
    args = parser.parse_args()
    password = getpass("Mật khẩu (12–256 ký tự): ")
    if password != getpass("Nhập lại mật khẩu: "):
        parser.error("Mật khẩu không khớp.")
    init_accounts()
    try:
        create_account(args.username, args.role, password)
    except sqlite3.IntegrityError:
        parser.error("Tên đăng nhập đã tồn tại.")
    except ValueError as exc:
        parser.error(str(exc))
    print("Đã tạo tài khoản", args.username)
