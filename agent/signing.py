# agent/signing.py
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
    """
    Muat private key Ed25519 dari env EXN_PRIVATE_KEY (hex 128 char)
    atau dari file .pem di path EXN_PRIVATE_KEY_PATH.
    """
    hex_key = os.environ.get("EXN_PRIVATE_KEY")
    if hex_key:
        return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(hex_key))

    pem_path = os.environ.get("EXN_PRIVATE_KEY_PATH")
    if not pem_path:
        raise ValueError("Set EXN_PRIVATE_KEY (hex) atau EXN_PRIVATE_KEY_PATH (.pem)")

    with open(pem_path, "rb") as f:
        key = serialization.load_pem_private_key(f.read(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Private key harus Ed25519")
    return key

def build_signed_headers(
    method: str,
    path: str,
    body: bytes = b"",
    idempotency_key: str = "",
) -> dict:
    """
    Bangun header EXN-* untuk satu request.
    - GET: idempotency_key = "" (string kosong).
    - POST/PUT/DELETE: idempotency_key wajib unik (misal UUID).
    """
    api_key = os.environ["EXN_API_KEY"]
    timestamp = int(time.time() * 1000)  # milidetik

    # Body hash: SHA-256 dari body bytes, lalu base64url tanpa padding.
    # Untuk GET tanpa body, hash dari empty string: 47DEQpj8HBSa-_TImW-5JCeuQeRkm5NMpJWZG3hSuFU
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
