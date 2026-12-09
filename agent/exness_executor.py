import os
import time
import uuid
import json
import httpx
from agent.signing import build_signed_headers

class ExnessNativeExecutor:
    def __init__(self):
        self.api_key = os.environ["EXN_API_KEY"]
        self.account_id = str(os.environ["EXN_ACCOUNT_ID"]).strip().lstrip('#')
        self.gateway_url = "https://ap-4decef67.exness.com".rstrip('/')
        self.discovery_url = "https://api.exness.com".rstrip('/')
        self.client = httpx.Client(timeout=30.0)
        self.clock_offset_ms = 0
        self._trading_base_url = None
        self._point_digits = None  # Simpan presisi instrumen

    def _sync_clock(self):
        try:
            path = f"/v1/accounts/{self.account_id}/balance"
            headers = build_signed_headers("GET", path, b"", "", self.clock_offset_ms)
            resp = self.client.get(f"{self.discovery_url}{path}", headers=headers)
            date_header = resp.headers.get("Date")
            if date_header:
                from email.utils import parsedate_to_datetime
                server_time = parsedate_to_datetime(date_header).timestamp() * 1000
                local_time = time.time() * 1000
                self.clock_offset_ms = (server_time - local_time) - 50
                print(f"[INFO] Clock offset: {self.clock_offset_ms:.0f} ms")
        except Exception as e:
            print(f"[WARN] Gagal sync clock: {e}")

    def _discover_access_point(self) -> str:
        """Coba beberapa path discovery untuk mendapatkan access point."""
        paths = [
            f"/v1/configuration/accounts/{self.account_id}/trading-access-point",
            f"/v1/accounts/{self.account_id}/trading-access-point",
            f"/v1/trading/accounts/{self.account_id}/access-point",
        ]
        for path in paths:
            try:
                headers = build_signed_headers("GET", path, b"", "", self.clock_offset_ms)
                resp = self.client.get(f"{self.discovery_url}{path}", headers=headers)
                print(f"[DEBUG DISCOVERY] {path} -> {resp.status_code}")
                if resp.status_code == 200:
                    data = resp.json()
                    inner = data.get("data", data)
                    ap = inner.get("access_point") or inner.get("accessPoint")
                    if ap:
                        print(f"[INFO] Access Point ditemukan: {ap}")
                        return ap
            except Exception as e:
                print(f"[WARN] Discovery gagal di {path}: {e}")
        print("[WARN] Semua discovery gagal, fallback ke gateway.")
        return self.gateway_url

    def _get_point_digits(self, instrument: str) -> int:
        """Ambil presisi harga instrumen (point_digits) dari server."""
        if self._point_digits is not None:
            return self._point_digits
        # Coba beberapa path untuk instrument conditions
        paths = [
            f"/v1/configuration/accounts/{self.account_id}/instruments/{instrument}/conditions",
            f"/v1/accounts/{self.account_id}/instruments/{instrument}/conditions",
        ]
        base = self._trading_base_url or self.discovery_url
        for path in paths:
            try:
                headers = build_signed_headers("GET", path, b"", "", self.clock_offset_ms)
                resp = self.client.get(f"{base}{path}", headers=headers)
                if resp.status_code == 200:
                    data = resp.json()
                    inner = data.get("data", data)
                    digits = inner.get("point_digits") or inner.get("pointDigits")
                    if digits is not None:
                        self._point_digits = int(digits)
                        print(f"[INFO] point_digits {instrument}: {self._point_digits}")
                        return self._point_digits
            except Exception:
                pass
        print(f"[WARN] Gagal ambil point_digits, pakai default 2.")
        return 2  # Default aman untuk XAUUSD

    def place_order(self, symbol: str, side: str, volume: float, sl: float, tp: float, order_type: str = "market") -> dict:
        if not symbol or side.upper() not in ("BUY", "SELL") or volume <= 0 or sl <= 0 or tp <= 0:
            return {"success": False, "error": "Parameter order tidak valid"}

        if self.clock_offset_ms == 0:
            self._sync_clock()

        if not self._trading_base_url:
            self._trading_base_url = self._discover_access_point()

        # Normalisasi harga sesuai presisi instrumen
        digits = self._get_point_digits(symbol)
        sl_rounded = round(float(sl), digits)
        tp_rounded = round(float(tp), digits)

        idem_key = str(uuid.uuid4())
        payload = {
            "instrument": symbol,
            "side": side.lower(),
            "type": order_type.lower(),
            "volume": str(volume),  # string decimal
            "stop_loss_price": sl_rounded,
            "take_profit_price": tp_rounded,
        }
        body_bytes = json.dumps(payload, separators=(",", ":")).encode('utf-8')
        
        path = f"/v1/trading/accounts/{self.account_id}/orders"
        headers = build_signed_headers("POST", path, body_bytes, idem_key, self.clock_offset_ms)
        headers["Content-Type"] = "application/json"
        
        url = f"{self._trading_base_url}{path}"
        print(f"[DEBUG ORDER] POST {url}")
        print(f"[DEBUG PAYLOAD] {body_bytes.decode('utf-8')}")
        
        resp = self.client.post(url, headers=headers, content=body_bytes)
        print(f"[DEBUG RESPONSE] Status: {resp.status_code}")
        print(f"[DEBUG RESPONSE] Body: {resp.text[:500]}")

        if resp.status_code not in (200, 201, 202):
            return {"success": False, "error": f"HTTP {resp.status_code}: {resp.text[:500]}"}
        
        return {"success": True, "data": resp.json() if resp.text else {}}

# Fungsi pembungkus place_market_order tetap sama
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
