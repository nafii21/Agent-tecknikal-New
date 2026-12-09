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
        self.base_url = os.environ.get("EXN_BASE_URL", "https://api.exness.com")
        self.client = httpx.Client(timeout=30.0)
        self._trading_base_url = None

    def _request(self, method: str, path: str, body: bytes = b"", idem_key: str = "", use_trading_url: bool = False) -> httpx.Response:
        headers = build_signed_headers(method, path, body, idem_key)
        headers["Content-Type"] = "application/json"
        
        base = self._trading_base_url if use_trading_url and self._trading_base_url else self.base_url
        url = f"{base}{path}"
        
        print(f"[DEBUG REQUEST] {method} {url}")
        
        return self.client.request(
            method, url, headers=headers,
            content=body if body else None,
        )

    def get_trading_access_point(self) -> str:
        path = f"/api/v1/accounts/{self.account_id}/trading-access-point"
        resp = self._request("GET", path, use_trading_url=False)
        
        print(f"[DEBUG ACCESS POINT] Status: {resp.status_code}")
        print(f"[DEBUG ACCESS POINT] Body: {resp.text[:300]}")
        
        if resp.status_code != 200:
            print("[WARN] Gagal ambil access point. Fallback ke base URL.")
            return self.base_url
            
        try:
            data = resp.json()
        except Exception:
            print("[WARN] Response bukan JSON. Fallback ke base URL.")
            return self.base_url
            
        if not isinstance(data, dict):
            return self.base_url
            
        # Jaga-jaga kalau formatnya bersarang (nested) seperti {"data": {"access_point": "..."}}
        inner_data = data.get("data", data)
        if not isinstance(inner_data, dict):
            return self.base_url
            
        access_point = inner_data.get("access_point")
        if access_point:
            print(f"[INFO] Trading Access Point: {access_point}")
            return access_point
            
        print("[WARN] Key 'access_point' tidak ditemukan. Fallback ke base URL.")
        return self.base_url

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        if not self._trading_base_url:
            self._trading_base_url = self.get_trading_access_point()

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

        resp = self._request("POST", path, body, idem_key, use_trading_url=True)
        
        print(f"[DEBUG ORDER] Status: {resp.status_code}")
        print(f"[DEBUG ORDER] Body: {resp.text[:500]}")

        if resp.status_code not in (200, 201, 202):
            return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        
        try:
            json_data = resp.json()
            if json_data is None:
                json_data = {}
        except Exception:
            json_data = {"raw": resp.text}
            
        return {"success": True, "data": json_data}


# =====================================================================
# 🔥 FUNGSI INI YANG DICARI OLEH handler.py LO (Biar nggak error Import) 🔥
# =====================================================================
def place_market_order(*args, **kwargs):
    symbol = kwargs.get('symbol') or kwargs.get('pair') or kwargs.get('instrument') or (args[0] if len(args) > 0 else None)
    side = kwargs.get('side') or kwargs.get('direction') or kwargs.get('action') or (args[1] if len(args) > 1 else None)
    volume = kwargs.get('volume') or kwargs.get('lot') or kwargs.get('lots')
    if volume is None and len(args) > 2:
        volume = args[2]
        
    sl = kwargs.get('sl') or kwargs.get('stop_loss') or (args[3] if len(args) > 3 else None)
    tp = kwargs.get('tp') or kwargs.get('take_profit') or kwargs.get('tp1') or (args[4] if len(args) > 4 else None)

    if len(args) == 4 and not sl and not tp:
        tp = args[3]
    elif sl is not None and tp is None:
        tp = sl
        sl = None

    if not sl and tp:
        if str(side).upper() == 'BUY':
            sl = float(tp) - 0.0020
        else:
            sl = float(tp) + 0.0020

    if not volume:
        volume = 0.01
        
    if str(side).upper() in ['ENTRY', 'LONG']:
        side = 'BUY'
    elif str(side).upper() in ['SHORT']:
        side = 'SELL'

    if not symbol or not side or not sl or not tp:
         return {"success": False, "error": f"Masih gagal: (symbol={symbol}, side={side}, sl={sl}, tp={tp})"}
         
    executor = ExnessNativeExecutor()
    return executor.place_order(
        symbol=str(symbol), 
        side=str(side), 
        volume=float(volume), 
        sl=float(sl), 
        tp=float(tp)
    )
