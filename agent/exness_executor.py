import os
import time
import uuid
import json
import requests
from urllib.parse import urlparse
from agent.signing import build_signed_headers

class ExnessNativeExecutor:
    def __init__(self):
        self.api_key = os.environ["EXN_API_KEY"]
        self.account_id = str(os.environ["EXN_ACCOUNT_ID"]).strip().lstrip('#')
        
        self.gateway_url = os.environ.get("EXN_BASE_URL", "https://ap-4decef67.exness.com").rstrip('/')
        self.client = requests.Session()
        self.clock_offset_ms = 0
        self._trading_base_url = None

    def _sync_clock(self):
        try:
            path = f"/v1/accounts/{self.account_id}/balance"
            headers = build_signed_headers("GET", path, b"", "", self.clock_offset_ms)
            url = f"{self.gateway_url}{path}"
            resp = self.client.get(url, headers=headers, timeout=30)
            
            date_header = resp.headers.get("Date")
            if date_header:
                from email.utils import parsedate_to_datetime
                server_time = parsedate_to_datetime(date_header).timestamp() * 1000
                local_time = time.time() * 1000
                self.clock_offset_ms = int((server_time - local_time) - 50)
                print(f"[INFO] Clock offset disinkronkan: {self.clock_offset_ms} ms")
        except Exception as e:
            print(f"[WARN] Gagal sinkronisasi waktu: {e}.")

    def _discover_access_point(self) -> str:
        # Path discovery WAJIB menyertakan query string
        path_with_query = f"/v1/trading/access-point?account_id={self.account_id}"
        
        # Signing harus menggunakan path lengkap dengan query
        headers = build_signed_headers("GET", path_with_query, b"", "", self.clock_offset_ms)
        url = f"{self.gateway_url}{path_with_query}"
        
        print(f"[DEBUG DISCOVERY] Signing Path: {path_with_query}")
        print(f"[DEBUG DISCOVERY] Requesting URL: {url}")
        
        resp = self.client.get(url, headers=headers, timeout=30)
        print(f"[DEBUG DISCOVERY] Status: {resp.status_code}")
        print(f"[DEBUG DISCOVERY] Body: {resp.text[:300]}")
        
        if resp.status_code == 200:
            data = resp.json()
            access_point = data.get("access_point")
            if access_point:
                print(f"[INFO] Access Point ditemukan: {access_point}")
                return access_point.rstrip('/')
        
        print("[WARN] Gagal mendapatkan Access Point. Fallback ke Gateway URL.")
        return self.gateway_url

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        if self.clock_offset_ms == 0:
            self._sync_clock()

        if not self._trading_base_url:
            self._trading_base_url = self._discover_access_point()

        idem_key = str(uuid.uuid4())
        
        # Path untuk order (tanpa query string)
        path_for_signing = f"/v1/trading/accounts/{self.account_id}/orders"
        
        payload = {
            "instrument": symbol,
            "side": side.lower(),
            "type": order_type.lower(),
            "volume": float(volume),
            "stop_loss_price": float(sl),
            "take_profit_price": float(tp),
        }
        body_bytes = json.dumps(payload, separators=(",", ":")).encode('utf-8')
        
        # Signing dengan path yang persis
        headers = build_signed_headers("POST", path_for_signing, body_bytes, idem_key, self.clock_offset_ms)
        headers["Content-Type"] = "application/json"
        
        # Bangun URL final menggunakan path yang sama
        url = f"{self._trading_base_url}{path_for_signing}"
        
        print(f"[DEBUG ORDER] Signed Path: {path_for_signing}")
        print(f"[DEBUG ORDER] Transmitted URL: {url}")
        print(f"[DEBUG ORDER] Payload: {body_bytes.decode('utf-8')}")
        
        # Kirim request
        resp = self.client.post(url, headers=headers, data=body_bytes, timeout=30)
        
        print(f"[DEBUG RESPONSE] Status: {resp.status_code}")
        print(f"[DEBUG RESPONSE] Body: {resp.text[:500]}")

        if resp.status_code not in (200, 201, 202):
            return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        
        return {"success": True, "data": resp.json() if resp.text else {}}

def place_market_order(*args, **kwargs):
    # ... (logika pembungkus argumen tetap sama seperti sebelumnya)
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
