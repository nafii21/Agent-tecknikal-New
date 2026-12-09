import base64
import hashlib
import json
import os
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

def _b64url_nopad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")

def load_private_key() -> Ed25519PrivateKey:
    # Prioritaskan baca dari file jika path tersedia (berkat workflow baru)
    pem_path = os.environ.get("EXN_PRIVATE_KEY_PATH")
    if pem_path and os.path.exists(pem_path):
        with open(pem_path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), password=None)
            
    # Fallback ke Env Var (kalau jalan di lokal)
    pem_string = os.environ.get("EXN_PRIVATE_KEY_PEM")
    if pem_string:
        if "\\n" in pem_string:
            pem_string = pem_string.replace("\\n", "\n")
        return serialization.load_pem_private_key(pem_string.encode('utf-8'), password=None)
            
    raise ValueError("Private Key tidak ditemukan (Path/Env Var kosong).")

def build_signed_headers(method: str, path: str, body: bytes = b"", idempotency_key: str = "") -> dict:
    api_key = os.environ["EXN_API_KEY"]
    timestamp = int(time.time() * 1000)
    body_hash = _b64url_nopad(hashlib.sha256(body).digest())

    payload = {
        "api_key": api_key,
        "idempotency_key": idempotency_key,
        "timestamp": timestamp,
        "sign_version": 1,
        "method": method.upper(),
        "path": path,
        "body_hash": body_hash,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode()
    signature = load_private_key().sign(payload_bytes)

    return {
        "EXN-API-KEY": api_key,
        "EXN-IDEMPOTENCY-KEY": idempotency_key,
        "EXN-TIMESTAMP": str(timestamp),
        "EXN-SIGN-VERSION": "1",
        "EXN-DATA": _b64url_nopad(payload_bytes),
        "EXN-SIGN": _b64url_nopad(signature),
    }
