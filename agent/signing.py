import base64
import hashlib
import json
import os
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

def _b64url_nopad(raw: bytes) -> str:
    """Encode ke Base64url tanpa padding (standar Exness)."""
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")

def load_private_key() -> Ed25519PrivateKey:
    """Muat Private Key Ed25519 dari Hex 128-char atau file PEM."""
    key_str = os.environ.get("EXN_PRIVATE_KEY_PEM", "").strip()
    
    if not key_str:
        # Fallback jika lo jalanin di lokal pakai file .pem
        pem_path = os.environ.get("EXN_PRIVATE_KEY_PATH")
        if pem_path and os.path.exists(pem_path):
            with open(pem_path, "rb") as f:
                return serialization.load_pem_private_key(f.read(), password=None)
        raise ValueError("EXN_PRIVATE_KEY_PEM kosong dan file .pem tidak ditemukan!")

    # 1. Cek jika formatnya Hex 128 karakter (Format dari Exness PA)
    if len(key_str) == 128 and all(c in '0123456789abcdefABCDEF' for c in key_str):
        raw_bytes = bytes.fromhex(key_str)
        seed = raw_bytes[:32] # Ambil 32 byte pertama
        return Ed25519PrivateKey.from_private_bytes(seed)

    # 2. Cek jika formatnya PEM
    if "-----BEGIN" in key_str:
        if "\\n" in key_str:
            key_str = key_str.replace("\\n", "\n")
        return serialization.load_pem_private_key(key_str.encode('utf-8'), password=None)
        
    raise ValueError("Format Private Key tidak dikenali (Bukan Hex 128-char, bukan PEM).")

def build_signed_headers(method: str, path: str, body: bytes = b"", idempotency_key: str = "") -> dict:
    api_key = os.environ["EXN_API_KEY"]
    
    # --- TRIK ANTI CLOCK SKEW ---
    # Kurangi waktu 2000ms (2 detik) buat jaga-jaga kalau jam GitHub lebih cepat dari Exness
    clock_offset = int(os.environ.get("EXNESS_CLOCK_OFFSET_MS", "-2000"))
    timestamp = int(time.time() * 1000) + clock_offset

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
