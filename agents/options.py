"""Análisis de opciones: cadenas y sugerencias de estrategias."""
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf
import plotly.graph_objects as go


def get_options_chain(ticker: str, expiration: Optional[str] = None) -> Dict[str, Any]:
    """Obtiene expiraciones y cadena de opciones (calls/puts)."""
    result: Dict[str, Any] = {
        "available": False,
        "expirations": [],
        "calls": pd.DataFrame(),
        "puts": pd.DataFrame(),
        "expiration": None,
        "note": "",
    }
    try:
        t = yf.Ticker(ticker)
        expirations = getattr(t, "options", None) or []
        if not expirations:
            result["note"] = "No hay cadena de opciones disponible para este ticker"
            return result
        result["expirations"] = list(expirations)
        exp = expiration if expiration in expirations else expirations[0]
        chain = t.option_chain(exp)
        calls = chain.calls.copy() if chain.calls is not None else pd.DataFrame()
        puts = chain.puts.copy() if chain.puts is not None else pd.DataFrame()
        # Columnas útiles
        keep = ["strike", "lastPrice", "bid", "ask", "volume", "openInterest", "impliedVolatility", "inTheMoney"]
        for df in (calls, puts):
            for col in keep:
                if col not in df.columns:
                    df[col] = np.nan
        result["calls"] = calls
        result["puts"] = puts
        result["expiration"] = exp
        result["available"] = True
        result["note"] = f"Cadena para {exp} · datos con retraso (yfinance)"
    except Exception as exc:
        result["note"] = f"Error al obtener opciones: {exc}"
    return result


def suggest_strategies(
    ticker: str,
    signal: str,
    current_price: Optional[float],
    chain: Dict[str, Any],
    gex_regime: str = "",
) -> List[Dict[str, Any]]:
    """Sugerencias simples según la señal del análisis."""
    suggestions: List[Dict[str, Any]] = []
    if not chain.get("available") or current_price is None or current_price <= 0:
        return suggestions

    calls = chain.get("calls")
    puts = chain.get("puts")
    if calls is None or puts is None or calls.empty or puts.empty:
        return suggestions

    signal = (signal or "NEUTRAL").upper()
    # Buscar strikes cercanos
    def nearest(df: pd.DataFrame, target: float) -> Optional[pd.Series]:
        if df.empty or "strike" not in df.columns:
            return None
        idx = (df["strike"] - target).abs().idxmin()
        return df.loc[idx]

    atm_call = nearest(calls, current_price)
    atm_put = nearest(puts, current_price)

    if signal in ("BUY", "COMPRA", "ALCISTA") or "compra" in signal.lower():
        if atm_call is not None:
            suggestions.append({
                "name": "Call ATM / ligeramente OTM",
                "type": "directional",
                "bias": "alcista",
                "description": f"Compra de call strike {atm_call['strike']:.2f} · precio aprox. {atm_call.get('lastPrice', '—')}",
                "risk": "limitado a la prima",
                "reward": "ilimitado al alza",
            })
        # Simple call spread idea
        if len(calls) > 5:
            higher = calls[calls["strike"] > current_price].sort_values("strike").head(1)
            if not higher.empty and atm_call is not None:
                suggestions.append({
                    "name": "Bull Call Spread",
                    "type": "spread",
                    "bias": "alcista moderado",
                    "description": f"Compra call {atm_call['strike']:.2f} / vende call {higher.iloc[0]['strike']:.2f}",
                    "risk": "limitado",
                    "reward": "limitado",
                })

    if signal in ("SELL", "VENTA", "BAJISTA") or "venta" in signal.lower():
        if atm_put is not None:
            suggestions.append({
                "name": "Put ATM / ligeramente OTM",
                "type": "directional",
                "bias": "bajista",
                "description": f"Compra de put strike {atm_put['strike']:.2f} · precio aprox. {atm_put.get('lastPrice', '—')}",
                "risk": "limitado a la prima",
                "reward": "hasta el strike",
            })

    if signal in ("NEUTRAL", "HOLD", "LATERAL") or not suggestions:
        suggestions.append({
            "name": "Iron Condor / Credit Spread (idea)",
            "type": "neutral",
            "bias": "lateral",
            "description": "Vender spreads fuera del dinero en ambos lados si la volatilidad es alta y el régimen GEX lo permite",
            "risk": "limitado",
            "reward": "limitado (prima)",
        })

    if "negativa" in (gex_regime or "").lower():
        suggestions.append({
            "name": "Nota GEX",
            "type": "info",
            "bias": "volatilidad",
            "description": "Régimen de GEX negativo: posible mayor movimiento. Considera estrategias direccionales o con mayor gamma.",
            "risk": "—",
            "reward": "—",
        })

    return suggestions[:4]


def simple_payoff_chart(
    strategy: str,
    current_price: float,
    strike: float,
    premium: float,
    is_call: bool = True,
) -> go.Figure:
    """Gráfico de payoff simple para una call o put comprada."""
    prices = np.linspace(current_price * 0.7, current_price * 1.3, 100)
    if is_call:
        payoff = np.maximum(prices - strike, 0) - premium
    else:
        payoff = np.maximum(strike - prices, 0) - premium
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=prices, y=payoff, mode="lines", name="Payoff", line=dict(color="#0f766e", width=2)))
    fig.add_hline(y=0, line_dash="dot", line_color="gray")
    fig.add_vline(x=current_price, line_dash="dash", line_color="orange", annotation_text="Precio actual")
    fig.update_layout(
        title=f"Payoff aproximado · {strategy}",
        xaxis_title="Precio al vencimiento",
        yaxis_title="Ganancia / Pérdida",
        height=360,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#ffffff",
        margin=dict(l=0, r=0, t=40, b=0),
    )
    fig.update_xaxes(gridcolor="#e2e8f0")
    fig.update_yaxes(gridcolor="#e2e8f0")
    return fig
