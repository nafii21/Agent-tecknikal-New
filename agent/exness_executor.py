# agent/exness_executor.py
import os
import time
import uuid
import json
import httpx
from agent.signing import build_signed_headers


class ExnessNativeExecutor:
    def __init__(self):
        self.api_key = os.environ["EXN_API_KEY"]
        self.account_id = os.environ["EXN_ACCOUNT_ID"]
        self.base_url = os.environ.get("EXN_BASE_URL", "https://ap-4decef67.exness.com")
        self.client = httpx.Client(timeout=30.0)

    def _request(self, method: str, path: str, body: bytes = b"", idem_key: str = "") -> httpx.Response:
        headers = build_signed_headers(method, path, body, idem_key)
        headers["Content-Type"] = "application/json"
        url = f"{self.base_url}{path}"
        resp = self.client.request(method, url, headers=headers, content=body if body else None)
        return resp

    def resolve_symbol(self, raw_symbol: str) -> str:
        """
        Cari nama simbol persis yang diterima akun (handle suffix seperti XAUUSDm).
        """
        path = "/v1/instruments"
        resp = self._request("GET", path)
        resp.raise_for_status()
        instruments = resp.json()
        # Struktur response bisa list atau {"data": [...]}; sesuaikan
        items = instruments if isinstance(instruments, list) else instruments.get("data", [])
        raw_upper = raw_symbol.upper()
        for inst in items:
            sym = (inst.get("symbol") or inst.get("name") or "").upper()
            if sym == raw_upper or sym.startswith(raw_upper):
                return inst.get("symbol") or inst.get("name")
        raise ValueError(f"Simbol {raw_symbol} tidak ditemukan di akun")

    def get_rate_limits(self) -> dict:
        path = f"/v1/configuration/accounts/{self.account_id}/limits"
        resp = self._request("GET", path)
        resp.raise_for_status()
        return resp.json()

    def place_order(
        self,
        symbol: str,
        side: str,
        volume: float,
        sl: float,
        tp: float,
        order_type: str = "MARKET",
        comment: str = "ai-agent",
    ) -> dict:
        """
        side: 'BUY' atau 'SELL'
        volume: sudah dihitung oleh layer validasi (bukan mentah dari LLM)
        """
        if not symbol or not side or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak lengkap/valid"}

        resolved = self.resolve_symbol(symbol)
        idem_key = str(uuid.uuid4())

        payload = {
            "accountId": self.account_id,
            "symbol": resolved,
            "side": side.upper(),
            "type": order_type.upper(),
            "volume": float(volume),
            "stopLoss": float(sl),
            "takeProfit": float(tp),
            "comment": comment,
        }
        body = json.dumps(payload, separators=(",", ":")).encode()
        path = "/v1/orders"

        resp = self._request("POST", path, body, idem_key)

        # Rate limit handling
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "2"))
            time.sleep(retry_after)
            resp = self._request("POST", path, body, idem_key)  # idem_key sama!

        if resp.status_code not in (200, 201, 202):
            return {
                "success": False,
                "error": f"HTTP {resp.status_code}: {resp.text[:500]}",
                "idempotency_key": idem_key,
            }

        try:
            data = resp.json()
        except Exception:
            data = {"raw": resp.text}

        return {"success": True, "data": data, "idempotency_key": idem_key}
