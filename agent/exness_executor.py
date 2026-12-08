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
        return self.client.request(
            method, url, headers=headers,
            content=body if body else None,
        )

    def resolve_symbol(self, raw_symbol: str) -> str:
        """
        Ambil daftar instrumen dari endpoint yang benar, lalu cocokkan.
        Path di bawah ini perlu lo konfirmasi juga dari portal (kemungkinan
        /v1/trading/accounts/{account_id}/instruments atau /v1/instruments).
        """
        path = f"/v1/trading/accounts/{self.account_id}/instruments"
        resp = self._request("GET", path)
        resp.raise_for_status()
        data = resp.json()
        items = data if isinstance(data, list) else data.get("data", [])
        raw_upper = raw_symbol.upper()
        for inst in items:
            sym = (inst.get("symbol") or inst.get("instrument") or inst.get("name") or "").upper()
            if sym == raw_upper or sym.startswith(raw_upper):
                return inst.get("symbol") or inst.get("instrument") or inst.get("name")
        raise ValueError(f"Simbol {raw_symbol} tidak ditemukan")

    def place_order(
        self,
        symbol: str,
        side: str,          # "BUY" atau "SELL"
        volume: float,
        sl: float,
        tp: float,
        order_type: str = "market",
        comment: str = "ai-agent",
    ) -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        resolved = self.resolve_symbol(symbol)
        idem_key = str(uuid.uuid4())

        # ==== SESUAIKAN FIELD DI BAWAH SETELAH LO CEK SCHEMA "Create order" ====
        payload = {
            "instrument": resolved,
            "side": side.lower(),                 # dokumentasi pakai lowercase "buy"/"sell"
            "type": order_type.lower(),           # "market"
            "volume": str(volume),                # volume = decimal string
            "stop_loss": str(sl),                 # ganti ke "stop_loss_price" kalau schema-nya beda
            "take_profit": str(tp),               # ganti ke "take_profit_price" kalau schema-nya beda
            "comment": comment,
        }
        # =====================================================================

        body = json.dumps(payload, separators=(",", ":")).encode()
        path = f"/v1/trading/accounts/{self.account_id}/orders"

        resp = self._request("POST", path, body, idem_key)

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "2"))
            time.sleep(retry_after)
            resp = self._request("POST", path, body, idem_key)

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
