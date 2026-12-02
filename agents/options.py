"""Análisis de opciones más preciso: liquidez, expected move, estrategias contextualizadas."""
from typing import Any, Dict, List, Optional
from datetime import datetime

import numpy as np
import pandas as pd
import yfinance as yf
import plotly.graph_objects as go


def _days_to_exp(expiration: str) -> int:
    try:
        exp_dt = datetime.strptime(expiration, "%Y-%m-%d")
        return max(0, (exp_dt - datetime.now()).days)
    except Exception:
        return 0


def get_options_chain(ticker: str, expiration: Optional[str] = None) -> Dict[str, Any]:
    """Cadena de opciones con metadatos útiles."""
    result: Dict[str, Any] = {
        "available": False,
        "expirations": [],
        "calls": pd.DataFrame(),
        "puts": pd.DataFrame(),
        "expiration": None,
        "dte": 0,
        "note": "",
    }
    try:
        t = yf.Ticker(ticker)
        expirations = list(getattr(t, "options", None) or [])
        if not expirations:
            result["note"] = "No hay cadena de opciones disponible para este ticker"
            return result
        result["expirations"] = expirations
        exp = expiration if expiration in expirations else expirations[0]
        chain = t.option_chain(exp)
        calls = chain.calls.copy() if chain.calls is not None else pd.DataFrame()
        puts = chain.puts.copy() if chain.puts is not None else pd.DataFrame()

        keep = ["strike", "lastPrice", "bid", "ask", "volume", "openInterest",
                "impliedVolatility", "inTheMoney"]
        for df in (calls, puts):
            for col in keep:
                if col not in df.columns:
                    df[col] = np.nan
            # Mid price útil
            if "bid" in df.columns and "ask" in df.columns:
                df["mid"] = (df["bid"].fillna(0) + df["ask"].fillna(0)) / 2
            else:
                df["mid"] = df.get("lastPrice", np.nan)

        result["calls"] = calls
        result["puts"] = puts
        result["expiration"] = exp
        result["dte"] = _days_to_exp(exp)
        result["available"] = True
        result["note"] = f"Expiración {exp} · {result['dte']} días · datos con retraso (yfinance)"
    except Exception as exc:
        result["note"] = f"Error al obtener opciones: {exc}"
    return result


def filter_liquid(df: pd.DataFrame, min_volume: int = 50, min_oi: int = 100) -> pd.DataFrame:
    """Filtra opciones con liquidez razonable."""
    if df.empty:
        return df
    vol = df["volume"].fillna(0)
    oi = df["openInterest"].fillna(0)
    return df[(vol >= min_volume) | (oi >= min_oi)].copy()


def expected_move(current_price: float, atm_iv: float, dte: int) -> float:
    """Expected move aproximado (1 desv. estándar) a partir de IV ATM."""
    if current_price <= 0 or atm_iv <= 0 or dte <= 0:
        return 0.0
    # IV anualizada → para el periodo
    return current_price * atm_iv * np.sqrt(dte / 365.0)

def prob_profit_approx(current_price: float, breakeven: float, atm_iv: float, dte: int, is_call: bool = True) -> Optional[float]:
    """Probabilidad aproximada de profit (modelo lognormal simple)."""
    if current_price <= 0 or atm_iv <= 0 or dte <= 0 or breakeven <= 0:
        return None
    try:
        from scipy.stats import norm
        sigma = atm_iv * np.sqrt(dte / 365.0)
        # P(S > breakeven) para call, P(S < breakeven) para put
        z = np.log(breakeven / current_price) / sigma
        if is_call:
            return float(1 - norm.cdf(z))
        else:
            return float(norm.cdf(z))
    except Exception:
        return None


def suggest_strategies(
    ticker: str,
    signal: str,
    current_price: Optional[float],
    chain: Dict[str, Any],
    tech: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Sugerencias más precisas usando señal + niveles técnicos + liquidez."""
    suggestions: List[Dict[str, Any]] = []
    if not chain.get("available") or current_price is None or current_price <= 0:
        return suggestions

    calls = filter_liquid(chain.get("calls", pd.DataFrame()))
    puts = filter_liquid(chain.get("puts", pd.DataFrame()))
    if calls.empty and puts.empty:
        return suggestions

    signal_l = (signal or "NEUTRAL").lower()
    tech = tech or {}
    indicators = tech.get("indicators") or {}
    vp = tech.get("volume_profile") or {}
    delta = tech.get("delta") or {}
    gex = tech.get("net_gex") or {}
    sr = tech.get("support_resistance") or {}

    poc = vp.get("poc")
    va_low = vp.get("value_area_low")
    va_high = vp.get("value_area_high")
    support = sr.get("support")
    resistance = sr.get("resistance")
    delta_bias = (delta.get("bias") or "").lower()
    gex_regime = (gex.get("regime") or "").lower()

    def nearest(df: pd.DataFrame, target: float) -> Optional[pd.Series]:
        if df.empty or "strike" not in df.columns:
            return None
        idx = (df["strike"] - target).abs().idxmin()
        return df.loc[idx]

    atm_call = nearest(calls, current_price)
    atm_put = nearest(puts, current_price)

    # Expected move si hay IV
    em = 0.0
    if atm_call is not None and pd.notna(atm_call.get("impliedVolatility")):
        em = expected_move(current_price, float(atm_call["impliedVolatility"]), chain.get("dte", 30))

    # Dirección
    is_bull = any(w in signal_l for w in ("compra", "buy", "alcista")) or "comprador" in delta_bias
    is_bear = any(w in signal_l for w in ("venta", "sell", "bajista")) or "vendedor" in delta_bias

    if is_bull and atm_call is not None:
        strike = float(atm_call["strike"])
        prem = float(atm_call.get("mid") or atm_call.get("lastPrice") or 0)
        suggestions.append({
            "name": "Long Call (ATM/OTM líquido)",
            "bias": "alcista",
            "description": f"Call strike {strike:.2f} · mid ≈ {prem:.2f}",
            "levels": f"POC: {poc or '—'} · Resistencia: {resistance or '—'}",
            "risk": "prima pagada",
            "reward": "ilimitado",
            "note": f"Expected move ≈ ±{em:.2f}" if em else "",
        })
        # Bull call spread si hay strike superior líquido
        higher = calls[calls["strike"] > current_price * 1.02].sort_values("strike")
        if not higher.empty:
            h_strike = float(higher.iloc[0]["strike"])
            suggestions.append({
                "name": "Bull Call Spread",
                "bias": "alcista moderado",
                "description": f"Compra {strike:.2f} / Vende {h_strike:.2f}",
                "levels": f"Objetivo cerca de VA High o resistencia",
                "risk": "limitado",
                "reward": "limitado",
                "note": "Mejor relación riesgo/recompensa que la call sola",
            })

    if is_bear and atm_put is not None:
        strike = float(atm_put["strike"])
        prem = float(atm_put.get("mid") or atm_put.get("lastPrice") or 0)
        suggestions.append({
            "name": "Long Put (ATM/OTM líquido)",
            "bias": "bajista",
            "description": f"Put strike {strike:.2f} · mid ≈ {prem:.2f}",
            "levels": f"POC: {poc or '—'} · Soporte: {support or '—'}",
            "risk": "prima pagada",
            "reward": "hasta el strike",
            "note": f"Expected move ≈ ±{em:.2f}" if em else "",
        })

    # Lateral / GEX positivo
    if not is_bull and not is_bear or "positiva" in gex_regime:
        suggestions.append({
            "name": "Credit Spread / Iron Condor (idea)",
            "bias": "lateral / rango",
            "description": "Vender premium fuera del expected move o fuera del Value Area",
            "levels": f"VA: {va_low or '—'} – {va_high or '—'} · EM ±{em:.2f}" if em else f"VA: {va_low or '—'} – {va_high or '—'}",
            "risk": "limitado",
            "reward": "prima cobrada",
            "note": "Más interesante si GEX es positivo (mercado más contenido)",
        })

    if "negativa" in gex_regime:
        suggestions.append({
            "name": "Advertencia de volatilidad (GEX negativo)",
            "bias": "volatilidad alta",
            "description": "Mayor probabilidad de movimientos amplios. Preferir direccionales o reducir tamaño en ventas de premium.",
            "levels": "",
            "risk": "—",
            "reward": "—",
            "note": "Usar stops o spreads definidos",
        })

    return suggestions[:5]


def payoff_chart(
    title: str,
    current_price: float,
    strikes: List[float],
    premiums: List[float],
    sides: List[str],  # "long_call", "short_call", "long_put", "short_put"
    extra_levels: Optional[Dict[str, float]] = None,
) -> go.Figure:
    """Payoff genérico para una o varias patas."""
    prices = np.linspace(current_price * 0.65, current_price * 1.35, 200)
    payoff = np.zeros_like(prices)
    for strike, prem, side in zip(strikes, premiums, sides):
        if side == "long_call":
            payoff += np.maximum(prices - strike, 0) - prem
        elif side == "short_call":
            payoff += prem - np.maximum(prices - strike, 0)
        elif side == "long_put":
            payoff += np.maximum(strike - prices, 0) - prem
        elif side == "short_put":
            payoff += prem - np.maximum(strike - prices, 0)

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=prices, y=payoff, mode="lines", name="Payoff",
                             line=dict(color="#0f766e", width=2.5)))
    fig.add_hline(y=0, line_dash="dot", line_color="gray")
    fig.add_vline(x=current_price, line_dash="dash", line_color="orange",
                  annotation_text="Precio actual")

    if extra_levels:
        for name, level in extra_levels.items():
            if level and level > 0:
                fig.add_vline(x=level, line_dash="dot", line_color="#7c3aed",
                              annotation_text=name, annotation_position="top")

    fig.update_layout(
        title=title,
        xaxis_title="Precio al vencimiento",
        yaxis_title="Ganancia / Pérdida",
        height=380,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#ffffff",
        margin=dict(l=0, r=0, t=40, b=0),
        legend=dict(orientation="h", y=1.08),
    )
    fig.update_xaxes(gridcolor="#e2e8f0")
    fig.update_yaxes(gridcolor="#e2e8f0")
    return fig


def explain_how_to(suggestion: Dict[str, Any]) -> str:
    """Explicación simple de cómo ejecutar la idea."""
    name = suggestion.get("name", "").lower()
    desc = suggestion.get("description", "")
    if "long call" in name:
        return (
            "**Cómo hacerlo (paso a paso):**\n"
            "1. En tu broker ve a la cadena de opciones del ticker.\n"
            "2. Elige la misma expiración que ves aquí.\n"
            "3. Busca el strike que indica la sugerencia y **compra** (Buy to Open) esa Call.\n"
            "4. Revisa que el precio (mid o ask) sea cercano al que muestra la app.\n"
            "5. Define cuánto estás dispuesto a perder (normalmente toda la prima).\n"
            "6. Coloca la orden (limit recomendado cerca del mid).\n\n"
            "**Qué puede pasar:** Si el precio sube por encima del breakeven ganas. "
            "Si se queda quieto o baja, puedes perder toda la prima."
        )
    if "bull call spread" in name:
        return (
            "**Cómo hacerlo (paso a paso):**\n"
            "1. Compra la Call del strike más bajo (la que indica como compra).\n"
            "2. Al mismo tiempo vende (Sell to Open) la Call del strike más alto.\n"
            "3. Ambas deben ser de la misma expiración.\n"
            "4. El debit neto debe ser cercano al que muestra la app.\n"
            "5. Tu pérdida máxima es el debit pagado; tu ganancia máxima es la diferencia de strikes menos el debit.\n\n"
            "Es más barato y con riesgo más controlado que comprar la call sola."
        )
    if "long put" in name:
        return (
            "**Cómo hacerlo:**\n"
            "1. Compra (Buy to Open) la Put del strike indicado, misma expiración.\n"
            "2. Úsala si crees que el precio va a bajar.\n"
            "3. Pierdes como máximo la prima; ganas si el precio cae por debajo del breakeven."
        )
    if "credit" in name or "iron" in name:
        return (
            "**Idea general (más avanzada):**\n"
            "Se trata de **vender** opciones fuera del dinero para cobrar prima, "
            "apostando a que el precio se quede en un rango.\n"
            "Requiere más experiencia porque el riesgo puede ser mayor si el precio se mueve fuerte. "
            "Empieza con tamaños pequeños o practica en paper trading."
        )
    if "advertencia" in name or "gex" in name:
        return (
            "**Qué significa:** Cuando el GEX es negativo el mercado puede moverse más de lo normal. "
            "Ten más cuidado con el tamaño de la posición y considera usar stops o spreads definidos."
        )
    return "Revisa la descripción y los niveles técnicos (POC, soporte/resistencia) antes de operar."
