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
        # Gunakan host resmi sebagai titik awal
        self.base_url = os.environ.get("EXN_BASE_URL", "https://api.exness.com")
        self.client = httpx.Client(timeout=30.0)
        self._trading_base_url = None  # Akan diisi oleh access point

    def _request(self, method: str, path: str, body: bytes = b"", idem_key: str = "", use_trading_url: bool = False) -> httpx.Response:
        headers = build_signed_headers(method, path, body, idem_key)
        headers["Content-Type"] = "application/json"
        
        # Pilih base URL: untuk trading pakai access point, untuk config pakai host utama
        base = self._trading_base_url if use_trading_url and self._trading_base_url else self.base_url
        url = f"{base}{path}"
        
        return self.client.request(
            method, url, headers=headers,
            content=body if body else None,
        )

    def get_trading_access_point(self) -> str:
        """Mengambil alamat server trading yang valid untuk akun."""
        path = f"/api/v1/accounts/{self.account_id}/trading-access-point"
        # Panggil menggunakan host utama (api.exness.com)
        resp = self._request("GET", path, use_trading_url=False)
        
        if resp.status_code != 200:
            # Fallback jika endpoint salah, gunakan host utama (mungkin berhasil untuk beberapa kasus)
            print(f"[WARN] Gagal ambil access point: {resp.status_code}. Fallback ke base URL.")
            return self.base_url
            
        data = resp.json()
        access_point = data.get("access_point")
        if not access_point:
            print("[WARN] Access point kosong. Fallback ke base URL.")
            return self.base_url
            
        print(f"[INFO] Trading Access Point didapat: {access_point}")
        return access_point

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        # 1. Ambil access point jika belum ada
        if not self._trading_base_url:
            self._trading_base_url = self.get_trading_access_point()

        # 2. Siapkan payload
        idem_key = str(uuid.uuid4())
        payload = {
            "instrument": symbol,
            "side": side.lower(),
            "type": order_type.lower(),
            "volume": float(volume),
            "stop_loss_price": float(sl),
            "take_profit_price": float(tp),
        }
        body = json.dumps(payload, separators=(",", ":")).encode()
        path = f"/api/v1/accounts/{self.account_id}/orders"

        # 3. Kirim order ke access point
        resp = self._request("POST", path, body, idem_key, use_trading_url=True)

        # ... (sisa penanganan error 429, dll. bisa tetap sama) ...
        if resp.status_code not in (200, 201, 202):
            return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        
        return {"success": True, "data": resp.json()}

# Fungsi pembungkus tetap sama
def place_market_order(*args, **kwargs):
    # ... (logika parsing argumen yang sudah ada) ...
    # Pastikan memanggil ExnessNativeExecutor().place_order(...)
    pass
