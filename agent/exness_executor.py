import os
import time
import uuid
import json
import urllib.request
from urllib.error import HTTPError
from urllib.parse import urlparse
from agent.signing import build_signed_headers

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class ExnessNativeExecutor:
    def __init__(self):
        self.api_key = os.environ["EXN_API_KEY"]
        self.account_id = str(os.environ["EXN_ACCOUNT_ID"]).strip().lstrip('#')
        
        # 1. Selalu mulai dari api.exness.com sesuai SDK
        self.base_url = "https://api.exness.com" 
        
        self.opener = urllib.request.build_opener(NoRedirect)
        self.clock_offset_ms = 0
        self._trading_base_url = None

    def _sync_clock(self):
        """Sinkronisasi waktu menggunakan endpoint yang ringan."""
        try:
            # Endpoint balance biasanya ringan dan tersedia
            path = f"/v1/accounts/{self.account_id}/balance"
            headers = build_signed_headers("GET", path, b"", "", self.clock_offset_ms)
            url = f"{self.base_url}{path}"
            
            req = urllib.request.Request(url, headers=headers, method="GET")
            with self.opener.open(req, timeout=15) as response:
                date_header = response.headers.get("Date")
                if date_header:
                    from email.utils import parsedate_to_datetime
                    server_time = parsedate_to_datetime(date_header).timestamp() * 1000
                    local_time = time.time() * 1000
                    # Hitung offset, beri margin aman 100ms ke belakang
                    self.clock_offset_ms = int((server_time - local_time) - 100)
                    print(f"[INFO] Clock offset disinkronkan: {self.clock_offset_ms} ms")
        except Exception as e:
            print(f"[WARN] Gagal sinkronisasi waktu: {e}")

    def _discover_access_point(self) -> str:
        """Discovery access point dari api.exness.com."""
        path_with_query = f"/v1/trading/access-point?account_id={self.account_id}"
        headers = build_signed_headers("GET", path_with_query, b"", "", self.clock_offset_ms)
        url = f"{self.base_url}{path_with_query}"
        
        print(f"[DEBUG DISCOVERY] Signing Path: {path_with_query}")
        print(f"[DEBUG DISCOVERY] Requesting URL: {url}")
        
        try:
            req = urllib.request.Request(url, headers=headers, method="GET")
            with self.opener.open(req, timeout=15) as response:
                data = json.load(response)
                access_point = data.get("access_point")
                if access_point:
                    print(f"[INFO] Access Point ditemukan: {access_point}")
                    return access_point.rstrip('/')
        except HTTPError as e:
            print(f"[WARN] Discovery HTTP Error {e.code}: {e.read().decode()[:200]}")
        except Exception as e:
            print(f"[WARN] Discovery Gagal: {e}")
        
        print("[WARN] Fallback ke base URL.")
        return self.base_url

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        # 1. Sinkronisasi waktu dulu
        if self.clock_offset_ms == 0:
            self._sync_clock()

        # 2. Discovery access point jika belum ada
        if not self._trading_base_url:
            self._trading_base_url = self._discover_access_point()

        idem_key = str(uuid.uuid4())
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
        
        headers = build_signed_headers("POST", path_for_signing, body_bytes, idem_key, self.clock_offset_ms)
        headers["Content-Type"] = "application/json"
        
        url = f"{self._trading_base_url}{path_for_signing}"
        
        print(f"[DEBUG ORDER] Signed Path: {path_for_signing}")
        print(f"[DEBUG ORDER] Transmitted URL: {url}")
        
        try:
            req = urllib.request.Request(url, headers=headers, data=body_bytes, method="POST")
            with self.opener.open(req, timeout=15) as response:
                resp_text = response.read().decode('utf-8')
                print(f"[DEBUG RESPONSE] Status: {response.status}")
                return {"success": True, "data": json.loads(resp_text) if resp_text else {}}
        except HTTPError as e:
            err_text = e.read().decode('utf-8')
            print(f"[DEBUG RESPONSE] HTTP Error: {e.code}")
            print(f"[DEBUG RESPONSE] Body: {err_text[:500]}")
            return {"success": False, "error": f"HTTP {e.code}: {err_text[:500]}"}
        except Exception as e:
            return {"success": False, "error": f"Exception: {str(e)}"}

def place_market_order(*args, **kwargs):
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
