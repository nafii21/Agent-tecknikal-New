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
        self.clock_offset_ms = 0  # Offset dinamis

    def _sync_clock(self):
        """Ambil waktu server dari header Date untuk menghitung offset."""
        try:
            # Panggil endpoint ringan (misal GET /v1/accounts/{id}/balance)
            path = f"/v1/accounts/{self.account_id}/balance"
            headers = build_signed_headers("GET", path, b"", "", self.clock_offset_ms)
            resp = self.client.get(f"{self.base_url}{path}", headers=headers)
            
            date_header = resp.headers.get("Date")
            if date_header:
                from email.utils import parsedate_to_datetime
                server_time = parsedate_to_datetime(date_header).timestamp() * 1000
                local_time = time.time() * 1000
                self.clock_offset_ms = server_time - local_time
                # Beri sedikit margin aman (misal -50ms) agar tidak mepet
                self.clock_offset_ms -= 50
                print(f"[INFO] Clock offset disinkronkan: {self.clock_offset_ms:.0f} ms")
        except Exception as e:
            print(f"[WARN] Gagal sinkronisasi waktu: {e}. Lanjut dengan offset 0.")

    def _request(self, method: str, path: str, body: bytes = b"", idem_key: str = "") -> httpx.Response:
        headers = build_signed_headers(method, path, body, idem_key, self.clock_offset_ms)
        headers["Content-Type"] = "application/json"
        url = f"{self.base_url}{path}"
        print(f"[DEBUG REQUEST] {method} {url}")
        return self.client.request(method, url, headers=headers, content=body if body else None)

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        # Sinkronkan waktu sekali sebelum order
        self._sync_clock()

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
        path = f"/v1/trading/accounts/{self.account_id}/orders"

        resp = self._request("POST", path, body, idem_key)
        print(f"[DEBUG ORDER] Status: {resp.status_code}")
        print(f"[DEBUG ORDER] Body: {resp.text[:500]}")

        if resp.status_code not in (200, 201, 202):
            return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        
        try:
            json_data = resp.json()
            if json_data is None: json_data = {}
        except Exception:
            json_data = {"raw": resp.text}
            
        return {"success": True, "data": json_data}

def place_market_order(*args, **kwargs):
    # ... (logika parsing argumen dan fallback tetap sama)
    symbol = kwargs.get('symbol') or kwargs.get('pair') or kwargs.get('instrument') or (args[0] if len(args) > 0 else None)
    side = kwargs.get('side') or kwargs.get('direction') or kwargs.get('action') or (args[1] if len(args) > 1 else None)
    volume = kwargs.get('volume') or kwargs.get('lot') or kwargs.get('lots')
    if volume is None and len(args) > 2: volume = args[2]
    sl = kwargs.get('sl') or kwargs.get('stop_loss') or (args[3] if len(args) > 3 else None)
    tp = kwargs.get('tp') or kwargs.get('take_profit') or kwargs.get('tp1') or (args[4] if len(args) > 4 else None)
    if len(args) == 4 and not sl and not tp: tp = args[3]
    elif sl is not None and tp is None: tp = sl; sl = None
    if not sl and tp:
        sl = float(tp) - 0.0020 if str(side).upper() == 'BUY' else float(tp) + 0.0020
    if not volume: volume = 0.01
    if str(side).upper() in ['ENTRY', 'LONG']: side = 'BUY'
    elif str(side).upper() in ['SHORT']: side = 'SELL'
    if not symbol or not side or not sl or not tp:
         return {"success": False, "error": f"Masih gagal: (symbol={symbol}, side={side}, sl={sl}, tp={tp})"}
    executor = ExnessNativeExecutor()
    return executor.place_order(symbol=str(symbol), side=str(side), volume=float(volume), sl=float(sl), tp=float(tp))
