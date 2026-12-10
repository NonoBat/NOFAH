# src/velov/api/security.py
import os
import secrets

from fastapi import Header, HTTPException


def require_key(x_api_key: str | None = Header(default=None)):
    expected = os.environ["API_KEY"]  # KeyError si absente : voulu
    if x_api_key is None or not secrets.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail="clé absente ou invalide")
