"""Scanner de Nasdaq y S&P 500 usando el sistema multi-agente."""
from typing import Any, Dict, List, Optional
import pandas as pd

# Listas representativas (principales componentes). Se puede ampliar.
SP500_SAMPLE = [
    "AAPL", "MSFT", "AMZN", "NVDA", "GOOGL", "META", "TSLA", "BRK-B", "UNH", "JNJ",
    "V", "XOM", "JPM", "WMT", "PG", "MA", "HD", "CVX", "MRK", "ABBV",
    "KO", "PEP", "COST", "AVGO", "LLY", "BAC", "TMO", "MCD", "CSCO", "ACN",
    "ABT", "DHR", "NEE", "WFC", "ADBE", "TXN", "PM", "NKE", "CRM", "ORCL",
]

NASDAQ_SAMPLE = [
    "AAPL", "MSFT", "AMZN", "NVDA", "GOOGL", "META", "TSLA", "AVGO", "COST", "NFLX",
    "AMD", "PEP", "ADBE", "CSCO", "INTC", "CMCSA", "TMUS", "INTU", "AMAT", "QCOM",
    "TXN", "AMGN", "HON", "SBUX", "ISRG", "BKNG", "GILD", "ADP", "VRTX", "REGN",
    "MDLZ", "ADI", "PANW", "LRCX", "MU", "SNPS", "CDNS", "MELI", "KLAC", "ASML",
]

def get_universe(index: str) -> List[str]:
    if index == "S&P 500":
        return SP500_SAMPLE
    if index == "Nasdaq":
        return NASDAQ_SAMPLE
    return list(set(SP500_SAMPLE + NASDAQ_SAMPLE))


def scan_tickers(tickers: List[str], graph, max_results: int = 20) -> Dict[str, List[Dict[str, Any]]]:
    """Ejecuta el análisis en una lista y separa compras/ventas de alta factibilidad."""
    buys: List[Dict[str, Any]] = []
    sells: List[Dict[str, Any]] = []
    for ticker in tickers[:max_results]:
        try:
            state = {"ticker": ticker, "asset_type": "unknown", "raw_data": {},
                     "technical": {}, "fundamental": {}, "sentiment": {},
                     "final_recommendation": {}, "charts": [], "errors": []}
            result = graph.invoke(state)
            rec = result.get("final_recommendation") or {}
            signal = rec.get("signal")
            conf = float(rec.get("confidence") or 0)
            if signal == "BUY" and conf >= 0.75:
                buys.append({
                    "ticker": ticker,
                    "signal": signal,
                    "confidence": conf,
                    "reasoning": (rec.get("reasoning") or "")[:180] + "...",
                })
            elif signal == "SELL" and conf >= 0.75:
                sells.append({
                    "ticker": ticker,
                    "signal": signal,
                    "confidence": conf,
                    "reasoning": (rec.get("reasoning") or "")[:180] + "...",
                })
        except Exception:
            continue
    buys.sort(key=lambda x: x["confidence"], reverse=True)
    sells.sort(key=lambda x: x["confidence"], reverse=True)
    return {"buys": buys, "sells": sells}
