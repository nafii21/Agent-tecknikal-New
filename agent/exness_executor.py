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
        """Cari nama simbol persis yang diterima akun (handle suffix seperti XAUUSDm)."""
        path = f"/v1/trading/accounts/{self.account_id}/instruments"
        resp = self._request("GET", path)
        
        if resp.status_code != 200:
            # Fallback kalau endpoint instruments error, paksa pakai raw_symbol
            return raw_symbol 
            
        data = resp.json()
        items = data if isinstance(data, list) else data.get("data", [])
        raw_upper = raw_symbol.upper()
        
        for inst in items:
            sym = (inst.get("symbol") or inst.get("instrument") or inst.get("name") or "").upper()
            if sym == raw_upper or sym.startswith(raw_upper):
                return inst.get("symbol") or inst.get("instrument") or inst.get("name")
        return raw_symbol

    def place_order(
        self,
        symbol: str,
        side: str,          # "BUY" atau "SELL"
        volume: float,
        sl: float,
        tp: float,
        order_type: str = "market",
    ) -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        resolved = self.resolve_symbol(symbol)
        idem_key = str(uuid.uuid4())

        # ==== PAYLOAD ORDER (Disesuaikan dengan API Exness) ====
        payload = {
            "instrument": resolved,
            "side": side.lower(),                 
            "type": order_type.lower(),           
            "volume": float(volume),                
            "stop_loss": float(sl),                 
            "take_profit": float(tp),
        }
        # =======================================================

        body = json.dumps(payload, separators=(",", ":")).encode()
        path = f"/v1/trading/accounts/{self.account_id}/orders"

        resp = self._request("POST", path, body, idem_key)

        # Rate limit handling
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

# =====================================================================
# 🔥 FUNGSI FLEKSIBEL (Handle Volume Kosong & Side "ENTRY") 🔥
# =====================================================================
def place_market_order(*args, **kwargs):
    # --- TAMBAHAN DEBUGGING (Biar lo bisa liat data aslinya di log GitHub) ---
    print(f"[DEBUG EXNESS] Args diterima: {args}")
    print(f"[DEBUG EXNESS] Kwargs diterima: {kwargs}")
    
    symbol = kwargs.get('symbol') or kwargs.get('pair') or kwargs.get('instrument') or (args[0] if len(args) > 0 else None)
    side = kwargs.get('side') or kwargs.get('direction') or kwargs.get('action') or (args[1] if len(args) > 1 else None)
    
    volume = kwargs.get('volume') or kwargs.get('lot') or kwargs.get('lots')
    if volume is None and len(args) > 2:
        volume = args[2]
        
    sl = kwargs.get('sl') or kwargs.get('stop_loss') or (args[3] if len(args) > 3 else None)
    tp = kwargs.get('tp') or kwargs.get('take_profit') or kwargs.get('tp1') or (args[4] if len(args) > 4 else None)
    
    # --- FALLBACK VOLUME ---
    # Kalau LLM tidak ngasih lot/volume, kita set default 0.01 (micro lot)
    if not volume:
        volume = 0.01
        print("[WARNING] Volume kosong atau 0, memakai default 0.01 lot")

    # --- FALLBACK SIDE ---
    # Kalau handler ngirim 'ENTRY', kita tebak arahnya (default BUY)
    if str(side).upper() == 'ENTRY':
        side = 'BUY'
        print("[WARNING] Side 'ENTRY' terdeteksi, memakai default 'BUY'")

    if not symbol or not side or not sl or not tp:
         return {"success": False, "error": f"Parameter tidak lengkap (symbol={symbol}, side={side}, sl={sl}, tp={tp})"}
         
    executor = ExnessNativeExecutor()
    return executor.place_order(
        symbol=str(symbol), 
        side=str(side), 
        volume=float(volume), 
        sl=float(sl), 
        tp=float(tp)
    )
