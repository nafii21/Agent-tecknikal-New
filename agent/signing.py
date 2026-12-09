import base64
import hashlib
import json
import os
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

def _b64url_nopad(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")

def _bersihkan_dan_bangun_pem(raw_key: str) -> bytes:
    """Fungsi sakti untuk nambal format PEM yang rusak dari GitHub Secrets"""
    raw_key = raw_key.strip().strip('"').strip("'")
    
    # 1. Kalau formatnya masih berupa teks literal "\n", ubah jadi enter beneran
    raw_key = raw_key.replace("\\n", "\n")
    
    # 2. Ambil isi Base64-nya aja (buang header, footer, dan spasi nyasar)
    lines = raw_key.splitlines()
    b64_content = "".join([line.strip() for line in lines if "-----" not in line])
    b64_content = "".join(b64_content.split()) # hapus semua spasi
    
    try:
        # 3. Decode dan Encode ulang biar formatnya dijamin valid
        key_bytes = base64.b64decode(b64_content)
        b64_formatted = base64.b64encode(key_bytes).decode()
        
        # 4. Susun ulang jadi format PEM yang rapi (64 karakter per baris)
        pem_lines = ["-----BEGIN PRIVATE KEY-----"]
        for i in range(0, len(b64_formatted), 64):
            pem_lines.append(b64_formatted[i:i+64])
        pem_lines.append("-----END PRIVATE KEY-----")
        
        return "\n".join(pem_lines).encode('utf-8')
    except Exception as e:
        raise ValueError(f"Format Key tidak valid atau bukan Base64: {e}")

def load_private_key() -> Ed25519PrivateKey:
    # Cek dari GitHub Secrets (Env Var)
    pem_string = os.environ.get("EXN_PRIVATE_KEY_PEM")
    
    if not pem_string:
        # Fallback kalau lo jalanin di lokal pakai file .pem
        pem_path = os.environ.get("EXN_PRIVATE_KEY_PATH")
        if pem_path and os.path.exists(pem_path):
            with open(pem_path, "rb") as f:
                return serialization.load_pem_private_key(f.read(), password=None)
        raise ValueError("Set EXN_PRIVATE_KEY_PEM atau EXN_PRIVATE_KEY_PATH di environment")

    # Bersihkan formatnya
    clean_pem_bytes = _bersihkan_dan_bangun_pem(pem_string)
    
    try:
        return serialization.load_pem_private_key(clean_pem_bytes, password=None)
    except Exception as e:
        raise ValueError(f"Gagal parse Private Key. Pastikan ini Ed25519. Error asli: {e}")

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
