# agent/core.py
import os
from agent.data import fetch_twelvedata
from agent.llm_layer import decide
from price_action_lib import PriceActionAnalyzer

analyzer = PriceActionAnalyzer()


def calculate_position_size(
    equity: float,
    risk_per_trade: float,
    entry: float,
    sl: float,
    contract_size: float = 100.0,  # default untuk XAUUSD; sesuaikan per simbol
) -> float:
    """
    Hitung volume berdasarkan risiko, bukan volume mentah dari LLM.
    volume = (equity * risk_per_trade) / (jarak_SL * contract_size)
    """
    sl_distance = abs(entry - sl)
    if sl_distance == 0:
        raise ValueError("SL distance nol; tidak bisa hitung volume")

    risk_amount = equity * risk_per_trade
    raw_volume = risk_amount / (sl_distance * contract_size)

    # Bulatkan ke step volume yang valid (contoh: 0.01)
    volume_step = float(os.environ.get("VOLUME_STEP", "0.01"))
    min_volume = float(os.environ.get("MIN_VOLUME", "0.01"))
    volume = max(min_volume, round(raw_volume / volume_step) * volume_step)
    return round(volume, 2)


def validate_decision(decision: dict, equity: float) -> dict:
    """
    Layer validasi sebelum eksekusi.
    - Jika status bukan ENTRY, tandai sebagai tidak dieksekusi.
    - Jika ENTRY tapi entry/sl kosong, blokir.
    - Jika valid, hitung volume yang aman dan simpan di decision["calculated_volume"].
    """
    decision["execution_allowed"] = False

    if decision.get("status") != "ENTRY":
        decision["execution_blocked_reason"] = f"Status bukan ENTRY ({decision.get('status')})"
        return decision

    entry = decision.get("entry")
    sl = decision.get("sl")
    if entry is None or sl is None:
        decision["execution_blocked_reason"] = "Entry atau SL kosong"
        return decision

    try:
        risk_per_trade = float(os.environ.get("RISK_PER_TRADE", "0.01"))
        volume = calculate_position_size(equity, risk_per_trade, entry, sl)
        decision["calculated_volume"] = volume
        decision["execution_allowed"] = True
    except Exception as e:
        decision["execution_blocked_reason"] = f"Gagal hitung volume: {e}"

    return decision


def analyze_market(symbol: str, bias_tf: str, setup_tf: str) -> dict:
    try:
        df_bias = fetch_twelvedata(symbol, bias_tf)
        df_setup = fetch_twelvedata(symbol, setup_tf)

        df_bias_pa = df_bias.set_index("timestamps").copy()
        df_setup_pa = df_setup.set_index("timestamps").copy()

        bias_analysis = analyzer.fetch_all(df_bias_pa)
        bias_trend = (
            bias_analysis["structure_trend"].iloc[-1]
            if "structure_trend" in bias_analysis
            else "NEUTRAL"
        )

        setup_analysis = analyzer.fetch_all(df_setup_pa)
        nearest_support = (
            float(setup_analysis.get("nearest_support", df_setup["low"].min()).iloc[-1])
            if hasattr(setup_analysis.get("nearest_support"), "iloc")
            else float(df_setup["low"].min())
        )
        nearest_resistance = (
            float(setup_analysis.get("nearest_resistance", df_setup["high"].max()).iloc[-1])
            if hasattr(setup_analysis.get("nearest_resistance"), "iloc")
            else float(df_setup["high"].max())
        )

        pa_data = {
            "bias_trend": bias_trend,
            "current_price": float(df_setup["close"].iloc[-1]),
            "nearest_support": nearest_support,
            "nearest_resistance": nearest_resistance,
        }

        decision = decide(symbol, bias_tf, setup_tf, pa_data)

        # --- VALIDASI RISIKO SEBELUM EKSEKUSI ---
        equity = float(os.environ.get("ACCOUNT_EQUITY", "1000"))
        decision = validate_decision(decision, equity)

        decision["df_ohlcv"] = df_setup.tail(60).to_dict(orient="records")
        decision["bias_tf"] = bias_tf
        decision["setup_tf"] = setup_tf
        decision["current_price"] = pa_data["current_price"]
        return decision

    except Exception as e:
        return {"error": str(e)}
