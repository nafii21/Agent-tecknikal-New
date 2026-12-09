import base64
import hashlib
import json
import os
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

def _b64url_nopad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")

def _perbaiki_format_pem(pem_string: str) -> bytes:
    """Fungsi sakti untuk benerin format PEM yang rusak dari GitHub Secrets"""
    if not pem_string:
        return b""
    
    # 1. Hapus spasi di ujung, buang tanda kutip nyasar
    s = pem_string.strip().strip('"').strip("'")
    
    # 2. Ubah teks literal '\n' menjadi enter beneran
    if "\\n" in s:
        s = s.replace("\\n", "\n")
        
    # 3. Pastikan pakai format Linux (LF) bukan Windows (CRLF)
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    
    # 4. Kalau header/footer hilang, tambal otomatis
    if "-----BEGIN PRIVATE KEY-----" not in s:
        s = "-----BEGIN PRIVATE KEY-----\n" + s
    if "-----END PRIVATE KEY-----" not in s:
        s = s + "\n-----END PRIVATE KEY-----"
        
    # 5. Pastikan ada enter di akhir file
    if not s.endswith("\n"):
        s += "\n"
        
    return s.encode('utf-8')

def load_private_key() -> Ed25519PrivateKey:
    pem_string = os.environ.get("EXN_PRIVATE_KEY_PEM")
    if pem_string:
        # Panggil fungsi perbaikan di sini
        pem_bytes = _perbaiki_format_pem(pem_string)
        try:
            return serialization.load_pem_private_key(pem_bytes, password=None)
        except Exception as e:
            raise ValueError(f"Gagal membaca Private Key. Pastikan isinya benar. Error asli: {e}")
        
    pem_path = os.environ.get("EXN_PRIVATE_KEY_PATH")
    if pem_path:
        with open(pem_path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), password=None)
            
    raise ValueError("Set EXN_PRIVATE_KEY_PEM atau EXN_PRIVATE_KEY_PATH di environment")

def build_signed_headers(
    method: str,
    path: str,
    body: bytes = b"",
    idempotency_key: str = "",
) -> dict:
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
