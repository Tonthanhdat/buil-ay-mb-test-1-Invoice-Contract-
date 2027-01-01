import json
import os
import secrets
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field, TypeAdapter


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


def principal(auth=Depends(bearer)):
    records = credentials()
    if not records:
        raise HTTPException(503, "Chưa cấu hình INVOICE_TOKENS")
    if auth:
        for token, identity in records.items():
            if secrets.compare_digest(token.encode(), auth.credentials.encode()):
                return identity
    raise HTTPException(
        401, "Token không hợp lệ", headers={"WWW-Authenticate": "Bearer"}
    )


def uploader(user=Depends(principal)):
    if user.role == "viewer":
        raise HTTPException(403, "Không có quyền tải lên")
    return user


if __name__ == "__main__":
    print(
        json.dumps(
            {secrets.token_urlsafe(32): {"actor_id": "local", "role": "reviewer"}}
        )
    )
