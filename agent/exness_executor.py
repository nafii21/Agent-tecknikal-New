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
        # KUNCI UTAMA: Langsung gunakan host trading (ap-...), bukan api.exness.com
        self.base_url = os.environ.get("EXN_BASE_URL", "https://ap-4decef67.exness.com")
        self.client = httpx.Client(timeout=30.0)

    def _request(self, method: str, path: str, body: bytes = b"", idem_key: str = "") -> httpx.Response:
        headers = build_signed_headers(method, path, body, idem_key)
        headers["Content-Type"] = "application/json"
        
        url = f"{self.base_url}{path}"
        print(f"[DEBUG REQUEST] {method} {url}")
        
        return self.client.request(method, url, headers=headers, content=body if body else None)

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        idem_key = str(uuid.uuid4())
        
        # Sesuaikan format payload dengan dokumentasi Exness Trader API
        payload = {
            "instrument": symbol,
            "side": side.lower(),
            "type": order_type.lower(),
            "volume": float(volume),
            "stop_loss_price": float(sl),
            "take_profit_price": float(tp),
        }
        body = json.dumps(payload, separators=(",", ":")).encode()
        
        # Path order standar Exness Trader API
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

# =====================================================================
# 🔥 FUNGSI PEMBUNGKUS (Agar handler.py tidak error import) 🔥
# =====================================================================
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
