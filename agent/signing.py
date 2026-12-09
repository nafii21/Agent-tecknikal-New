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
    key_str = os.environ.get("EXN_PRIVATE_KEY_PEM", "").strip()
    
    # --- CEK JIKA FORMATNYA HEX (128 KARAKTER) ---
    if len(key_str) == 128 and all(c in '0123456789abcdefABCDEF' for c in key_str):
        return Ed25519PrivateKey.from_private_bytes(bytes.fromhex(key_str))

    # --- CEK JIKA FORMATNYA PEM (File teks) ---
    if "-----BEGIN" in key_str:
        if "\\n" in key_str:
            key_str = key_str.replace("\\n", "\n")
        return serialization.load_pem_private_key(key_str.encode('utf-8'), password=None)
        
    raise ValueError("Format Private Key tidak dikenali (Bukan Hex 128-char, bukan PEM).")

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
