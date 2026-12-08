# agent/exness_executor.py (versi baru)
import os, time, uuid, json, httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

class ExnessNativeExecutor:
    def __init__(self):
        self.api_key = os.environ["EXNESS_API_KEY"]
        self.account_id = os.environ["EXNESS_ACCOUNT_ID"]
        self.base_url = os.environ.get("EXNESS_BASE_URL", "https://ap-4decef67.exness.com")
        self._private_key = self._load_private_key()

    def _load_private_key(self) -> Ed25519PrivateKey:
        # Load dari file .pem atau hex string, sesuai format yang lo dapat dari Exness
        key_path = os.environ.get("EXNESS_PRIVATE_KEY_PATH")
        with open(key_path, "rb") as f:
            key = serialization.load_pem_private_key(f.read(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError("Private key harus Ed25519")
        return key

    def _sign_headers(self, method: str, path: str, body: bytes = b"", idem_key: str = "") -> dict:
        # Implementasi signing sesuai dokumentasi Exness Developer Portal
        # Return headers: EXN-API-KEY, EXN-IDEMPOTENCY-KEY, EXN-TIMESTAMP,
        # EXN-SIGN-VERSION, EXN-DATA, EXN-SIGN
        raise NotImplementedError("Isi dengan algoritma signing resmi Exness")

    def get_rate_limits(self) -> dict:
        path = f"/v1/configuration/accounts/{self.account_id}/limits"
        headers = self._sign_headers("GET", path)
        resp = httpx.get(f"{self.base_url}{path}", headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def place_order(self, symbol: str, side: str, volume: float,
                    sl: float, tp: float, order_type: str = "MARKET") -> dict:
        # Validasi: volume, sl, tp wajib ada
        if not all([symbol, side, volume, sl, tp]):
            return {"error": "Parameter order tidak lengkap"}

        idem_key = str(uuid.uuid4())
        payload = {
            "symbol": symbol, "side": side.upper(), "type": order_type,
            "volume": volume, "stopLoss": sl, "takeProfit": tp,
            "accountId": self.account_id,
        }
        body = json.dumps(payload, separators=(",", ":")).encode()
        path = "/v1/orders"  # KONFIRMASI ke developer portal
        headers = self._sign_headers("POST", path, body, idem_key)
        headers["Content-Type"] = "application/json"

        resp = httpx.post(f"{self.base_url}{path}", headers=headers, content=body, timeout=30)
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "2"))
            time.sleep(retry_after)
            resp = httpx.post(f"{self.base_url}{path}", headers=headers, content=body, timeout=30)

        if resp.status_code not in (200, 201):
            return {"error": f"HTTP {resp.status_code}: {resp.text[:300]}"}
        return {"success": True, "data": resp.json()}
