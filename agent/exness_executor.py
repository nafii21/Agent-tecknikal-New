import os
import time
import uuid
import json
import httpx
from urllib.parse import urlparse
from agent.signing import build_signed_headers

class ExnessNativeExecutor:
    def __init__(self):
        self.api_key = os.environ["EXN_API_KEY"]
        self.account_id = str(os.environ["EXN_ACCOUNT_ID"]).strip().lstrip('#')
        
        # Pastikan base URL bersih dari trailing slash
        raw_base = os.environ.get("EXN_BASE_URL", "https://ap-4decef67.exness.com")
        self.base_url = raw_base.rstrip('/')
        
        # follow_redirects=False agar kita tahu kalau server melakukan redirect
        self.client = httpx.Client(timeout=30.0, follow_redirects=False)
        self.clock_offset_ms = 0

    def _sync_clock(self):
        try:
            path = f"/v1/accounts/{self.account_id}/balance"
            headers = build_signed_headers("GET", path, b"", "", self.clock_offset_ms)
            url = f"{self.base_url}{path}"
            resp = self.client.get(url, headers=headers)
            
            date_header = resp.headers.get("Date")
            if date_header:
                from email.utils import parsedate_to_datetime
                server_time = parsedate_to_datetime(date_header).timestamp() * 1000
                local_time = time.time() * 1000
                self.clock_offset_ms = (server_time - local_time) - 50
                print(f"[INFO] Clock offset disinkronkan: {self.clock_offset_ms:.0f} ms")
        except Exception as e:
            print(f"[WARN] Gagal sinkronisasi waktu: {e}.")

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        if self.clock_offset_ms == 0:
            self._sync_clock()

        idem_key = str(uuid.uuid4())
        
        # 1. Bangun URL lengkap terlebih dahulu
        url = f"{self.base_url}/v1/trading/accounts/{self.account_id}/orders"
        
        # 2. Ambil path persis dari URL yang akan dikirim
        parsed_url = urlparse(url)
        path_for_signing = parsed_url.path
        
        # 3. Siapkan Body
        payload = {
            "instrument": symbol,
            "side": side.lower(),
            "type": order_type.lower(),
            "volume": float(volume),
            "stop_loss_price": float(sl),
            "take_profit_price": float(tp),
        }
        body_bytes = json.dumps(payload, separators=(",", ":")).encode('utf-8')
        
        # 4. Tanda tangani path yang sudah diambil dari URL
        headers = build_signed_headers("POST", path_for_signing, body_bytes, idem_key, self.clock_offset_ms)
        headers["Content-Type"] = "application/json"
        
        print(f"[DEBUG SIGNED PATH] {path_for_signing}")
        print(f"[DEBUG TRANSMITTED URL] {url}")
        print(f"[DEBUG PAYLOAD] {body_bytes.decode('utf-8')}")
        
        # 5. Kirim request
        resp = self.client.post(url, headers=headers, content=body_bytes)
        
        print(f"[DEBUG RESPONSE] Status: {resp.status_code}")
        print(f"[DEBUG RESPONSE] Headers: {dict(resp.headers)}")
        print(f"[DEBUG RESPONSE] Body: {resp.text[:500]}")

        # Jika ada redirect (3xx), berarti server mengarahkan kita ke host/path lain
        if 300 <= resp.status_code < 400:
            return {"success": False, "error": f"Redirect terdeteksi: {resp.status_code} ke {resp.headers.get('Location')}"}

        if resp.status_code not in (200, 201, 202):
            return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        
        return {"success": True, "data": resp.json() if resp.text else {}}

def place_market_order(*args, **kwargs):
    # Logika pembungkus argumen tetap sama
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
