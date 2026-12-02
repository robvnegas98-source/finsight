import contextlib
from agents.scanner import get_universe, scan_tickers
from agents.options import (
    explain_how_to,
    prob_profit_approx,
    get_options_chain,
    suggest_strategies,
    filter_liquid,
    expected_move,
    payoff_chart,
)

import streamlit as st
import streamlit.components.v1 as components
import plotly.graph_objects as go
import pandas as pd

from agents.ownership import load_ownership
from agents.daytrade import (
    DAYTRADE_STEPS,
    add_entry_exit_lines,
    analyze_session,
    daytrade_levels_table,
    daytrade_trend_table,
    entry_exit_table,
    fetch_intraday,
    intraday_entry_chart,
    swing_entry_exit,
)
from core.explain import (
    entry_advice,
    explain_fundamental,
    explain_recommendation,
    explain_sentiment,
    explain_technical,
)
from core.graph import build_graph, initial_state
from core.labels import DISCLAIMER, price_source_label, scenario_label
from core.prices import history_to_frame
from core.tradingview import tradingview_symbol, tradingview_widget_html
from core.tables import (
    fundamental_table,
    headlines_table,
    indicators_table,
    pressure_table,
    scenarios_table,
    sentiment_table,
    summary_table,
    weights_table,
)

st.set_page_config(page_title="La Bobina Bursátil", layout="wide")

st.markdown(
    """
    <style>
    .stApp {
      background:
        radial-gradient(900px 280px at 0% -10%, rgba(15, 118, 110, 0.16), transparent 60%),
        radial-gradient(700px 240px at 100% 0%, rgba(180, 83, 9, 0.12), transparent 55%),
        linear-gradient(180deg, #e7eef8 0%, #f7f4ef 240px, #f5f7fb 100%);
    }
    h1, h2, h3 { color: #0f2744; letter-spacing: -0.02em; }
    div[data-testid="stCaption"] { color: #3d4c63; }
    div[data-testid="stDataFrame"] {
      border: 1px solid #dbe3ef;
      border-radius: 12px;
      overflow: hidden;
      background: #ffffff;
    }
    .fs-banner {
      background: linear-gradient(120deg, #0f2744 0%, #0f766e 62%, #b45309 140%);
      color: #f8fafc;
      border-radius: 16px;
      padding: 22px 26px 18px;
      margin-bottom: 12px;
      box-shadow: 0 10px 30px rgba(15, 39, 68, 0.16);
    }
    .fs-banner h1 { color: #ffffff; margin: 0 0 4px; font-size: 2rem; }
    .fs-banner p { margin: 0; color: #dbe7f5; }
    .fs-signal {
      border-radius: 12px;
      padding: 12px 16px;
      margin: 8px 0 16px;
      font-weight: 650;
      border: 1px solid transparent;
    }
    div.stButton > button[kind="primary"] {
      background: #0f766e;
      border: none;
      border-radius: 10px;
    }
    </style>
    <div class="fs-banner">
      <h1>LA BOBINA BURSATIL</h1>
      <p>Analizador multi-agente · Acciones, ETFs, criptomonedas y futuros</p>
    </div>
    """,
    unsafe_allow_html=True,
)
st.caption(DISCLAIMER)


def _paint(value) -> str:
    text = str(value).lower()
    if any(word in text for word in ("compra", "alcista", "ganancia", "por encima")):
        return "background-color: #d1fae5; color: #065f46"
    if any(word in text for word in ("venta", "bajista", "pérdida", "por debajo")):
        return "background-color: #fee2e2; color: #991b1b"
    if any(word in text for word in ("mantienen", "tenedor", "hold", "lateral", "normal")):
        return "background-color: #e0e7ff; color: #1e3a8a"
    return ""


def _show_table(frame: pd.DataFrame, color_column: str = "") -> None:
    if frame is None or frame.empty:
        st.caption("Sin datos para esta tabla.")
        return
    styled = frame
    if color_column and color_column in frame.columns:
        styled = frame.style.map(_paint, subset=[color_column])
    st.dataframe(styled, hide_index=True, width="stretch")


@st.cache_resource
def get_analysis_graph():
    return build_graph()


ticker = st.text_input(
    "Ticker (ej: AAPL, SPY, BTC-USD, oro: GC=F o XAUUSD)",
    value="AAPL",
).upper().strip()

if "analysis_result" not in st.session_state:
    st.session_state.analysis_result = None

if st.button("Analizar", type="primary") and ticker:
    with st.spinner("Ejecutando los 6 agentes..."):
        st.session_state.analysis_result = get_analysis_graph().invoke(initial_state(ticker))

result = st.session_state.analysis_result

# Información básica del stock (antes de las pestañas)
if result is not None:
    raw = result.get("raw_data") or {}
    info = raw.get("info") or {}
    if info:
        st.subheader("Información del stock")
        name = info.get("longName") or info.get("shortName") or ticker
        st.markdown(f"**{name}**")
        meta = []
        if info.get("sector"):
            meta.append(f"Sector: {info['sector']}")
        if info.get("industry"):
            meta.append(f"Industria: {info['industry']}")
        if info.get("fullTimeEmployees"):
            try:
                meta.append(f"Empleados: {int(info['fullTimeEmployees']):,}")
            except Exception:
                pass
        if meta:
            st.caption(" · ".join(meta))

        cols = st.columns(4)
        metrics = [
            ("Market Cap", info.get("marketCap"), lambda v: f"${v/1e9:.1f}B" if v and v > 1e9 else (f"${v:,.0f}" if v else "—")),
            ("PER (TTM)", info.get("trailingPE"), lambda v: f"{v:.1f}" if v else "—"),
            ("PER Forward", info.get("forwardPE"), lambda v: f"{v:.1f}" if v else "—"),
            ("Beta", info.get("beta"), lambda v: f"{v:.2f}" if v else "—"),
        ]
        for col, (label, value, fmt) in zip(cols, metrics):
            col.metric(label, fmt(value))

        cols2 = st.columns(4)
        metrics2 = [
            ("52w High", info.get("fiftyTwoWeekHigh"), lambda v: f"{v:.2f}" if v else "—"),
            ("52w Low", info.get("fiftyTwoWeekLow"), lambda v: f"{v:.2f}" if v else "—"),
            ("Vol. promedio", info.get("averageVolume"), lambda v: f"{v:,.0f}" if v else "—"),
            ("Dividend Yield", info.get("dividendYield"), lambda v: f"{v*100:.2f}%" if v else "—"),
        ]
        for col, (label, value, fmt) in zip(cols2, metrics2):
            col.metric(label, fmt(value))

        summary = info.get("longBusinessSummary")
        if summary:
            st.write(summary[:900] + ("..." if len(summary) > 900 else ""))
        if info.get("website"):
            st.caption(f"Web: {info['website']}")
        st.divider()

tab_analisis, tab_opciones, tab_scanner = st.tabs(["Análisis (Day / Mediano-Largo)", "Opciones", "Scanner Nasdaq / S&P 500"])

with tab_analisis:
    modo = st.radio(
        "Horizonte",
        ["Day trading", "Varias semanas"],
        horizontal=True,
        key="modo_radio",
    )
    if result is None:
        st.info("Introduce un ticker y pulsa Analizar. Prueba con **AAPL**, **SPY**, **GLD**.")
    else:

        rec = result.get("final_recommendation") or {}
        tech = result.get("technical") or {}
        fund = result.get("fundamental") or {}
        sent = result.get("sentiment") or {}
        raw = result.get("raw_data") or {}

        source = price_source_label(
            raw.get("price_source"),
            raw.get("ccxt_symbol") or "",
            raw.get("ccxt_exchange") or "",
        )

        day_plan = None
        intraday = None
        if modo == "Day trading":
            intraday, intraday_notes = fetch_intraday(result.get("ticker") or ticker, result.get("asset_type") or "")
            day_plan = analyze_session(intraday, tech)
            if intraday_notes:
                day_plan["notes"] = intraday_notes
                if intraday is None:
                    day_plan["detail"] = (
                        "TradingView puede mostrar velas, pero la fuente de precios del programa no las entregó. "
                        + " ".join(intraday_notes)
                    )
        swing_levels = None if day_plan is not None else swing_entry_exit(tech, rec.get("signal"))

        advice = day_plan if day_plan is not None else entry_advice(rec)
        advice_styles = {
            "compra": ("#ecfdf5", "#047857", "#a7f3d0"),
            "venta": ("#fef2f2", "#b91c1c", "#fecaca"),
            "esperar": ("#fffbeb", "#b45309", "#fde68a"),
        }
        background, ink, border = advice_styles[advice["action"]]
        st.markdown(
            f"""
            <div class="fs-signal" style="background:{background};color:{ink};border-color:{border};">
              <div style="font-size:0.95rem;letter-spacing:0.04em;text-transform:uppercase;">Consejo de entrada</div>
              <div style="font-size:1.35rem;margin-top:4px;">{advice["title"]}</div>
              <div style="font-weight:500;margin-top:8px;">{advice["detail"]}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # Comunicación entre sistemas de certeza
        st.subheader("Comunicación entre sistemas")
        vp = tech.get("volume_profile") or {}
        delta = tech.get("delta") or {}
        gex = tech.get("net_gex") or {}
        indicators = tech.get("indicators") or {}
        conf = rec.get("confidence") or 0
        final_sig = rec.get("signal") or "NEUTRAL"
        aligned = []
        if delta.get("bias"):
            aligned.append(f"Delta: {delta['bias']}")
        if gex.get("regime"):
            aligned.append(f"GEX: {gex['regime']}")
        if vp.get("current_position"):
            aligned.append(f"Volume Profile: {vp['current_position']}")
        if indicators.get("trend"):
            aligned.append(f"Tendencia: {indicators['trend']}")
        if indicators.get("rsi_14") is not None:
            aligned.append(f"RSI: {indicators['rsi_14']}")
        st.write(" · ".join(aligned) if aligned else "Sin datos cruzados suficientes")

        # Consenso simple
        bullish_votes = 0
        bearish_votes = 0
        total_votes = 0
        if "comprador" in (delta.get("bias") or "").lower():
            bullish_votes += 1
        elif "vendedor" in (delta.get("bias") or "").lower():
            bearish_votes += 1
        if delta.get("bias"):
            total_votes += 1
        if "positiva" in (gex.get("regime") or "").lower():
            bullish_votes += 1
        elif "negativa" in (gex.get("regime") or "").lower():
            bearish_votes += 1
        if gex.get("regime"):
            total_votes += 1
        if indicators.get("trend") == "Alcista":
            bullish_votes += 1
        elif indicators.get("trend") == "Bajista":
            bearish_votes += 1
        if indicators.get("trend"):
            total_votes += 1

        consensus = ""
        if total_votes:
            if bullish_votes > bearish_votes:
                consensus = f"Consenso alcista ({bullish_votes}/{total_votes} sistemas)"
            elif bearish_votes > bullish_votes:
                consensus = f"Consenso bajista ({bearish_votes}/{total_votes} sistemas)"
            else:
                consensus = "Consenso mixto / lateral"
        if consensus:
            st.caption(consensus)

        if final_sig in ("BUY", "SELL") and conf >= 0.75:
            st.success(f"Factibilidad ≥ 75% ({conf:.0%}). Los sistemas coinciden lo suficiente para considerar una {final_sig}.")
        else:
            st.warning(f"Factibilidad actual {conf:.0%}. Se requiere al menos 75% para una compra o venta clara. Recomendación: esperar o reducir tamaño.")


        if day_plan is not None:
            candle_chart = intraday_entry_chart(intraday, day_plan)
            if candle_chart is not None:
                st.subheader("Velas de 5 minutos")
                st.plotly_chart(candle_chart, width="stretch")
                st.caption(
                    "Cada vela son 5 minutos. Verde: el precio cerró arriba. Rojo: cerró abajo. "
                    "Si hay operación, la línea azul es la entrada, la verde la salida con ganancia "
                    "y la roja la salida con pérdida."
                )
            if day_plan.get("entry") is not None:
                st.subheader("Entrada y salida de hoy")
                _show_table(entry_exit_table(day_plan))
            trend_col, plan_col = st.columns(2)
            with trend_col:
                st.subheader("Tendencia del día")
                _show_table(daytrade_trend_table(day_plan), "Lectura")
            with plan_col:
                st.subheader("Plan del día")
                _show_table(daytrade_levels_table(day_plan))
            st.subheader("Cómo se hace un day trade")
            for step in DAYTRADE_STEPS:
                st.write(f"- {step}")
            for note in day_plan.get("notes") or []:
                st.caption(note)
        elif swing_levels and swing_levels.get("entry") is not None:
            st.subheader("Entrada y salida")
            st.write(swing_levels.get("detail"))
            _show_table(entry_exit_table(swing_levels))

        ownership = load_ownership(
            result.get("ticker") or ticker,
            result.get("asset_type") or "",
            tech.get("buying_pressure") or {},
        )
        own_left, own_right = st.columns(2)
        with own_left:
            st.subheader("Compra, venta y quién mantiene")
            _show_table(ownership["situation"], "Situación")
        with own_right:
            st.subheader("Diez mayores tenedores")
            _show_table(ownership["holders"])
        if not ownership["trades"].empty:
            st.subheader("Compras y ventas declaradas, con cantidades")
            _show_table(ownership["trades"], "Operación")
        st.caption(ownership["note"])

        tv_symbol = tradingview_symbol(result.get("ticker") or ticker, result.get("asset_type") or "")
        tv_interval = "5" if day_plan is not None else "D"
        st.subheader("Gráfico en vivo (TradingView)")
        if day_plan is not None:
            st.caption(
                "Velas de 5 minutos con los cinco indicadores que más se repiten en los foros de day trading: "
                "VWAP, medias exponenciales, RSI, MACD y volumen. "
                "Esos dibujos viven en el gráfico. Los precios de entrada y salida los calcula el programa, "
                "porque TradingView no deja leer esos números sin una licencia de pago. "
                "En el acceso gratuito algunos símbolos van con retraso."
            )
        else:
            st.caption(
                "Gráfico diario con los cinco que más se repiten para un plazo de semanas: "
                "media simple, RSI, MACD, Bandas de Bollinger y volumen. "
                "La entrada y la salida de la tabla las calcula el programa. "
                "En el acceso gratuito algunos símbolos van con retraso."
            )
        components.html(tradingview_widget_html(tv_symbol, height=560, interval=tv_interval), height=570)

        swing_box = (
            st.expander("Contexto de varias semanas", expanded=False)
            if day_plan is not None
            else contextlib.nullcontext()
        )
        with swing_box:
            st.subheader("Resumen")
            _show_table(summary_table(result, source))

            left, right = st.columns(2)
            with left:
                st.subheader("Tendencia e indicadores")
                _show_table(indicators_table(tech))
            with right:
                st.subheader("Escenarios")
                _show_table(scenarios_table(tech))
                st.subheader("Presión compradora")
                _show_table(pressure_table(tech))


            # Volume Profile, Delta y Net GEX
            vp = tech.get("volume_profile") or {}
            delta_info = tech.get("delta") or {}
            gex_info = tech.get("net_gex") or {}

            if vp or delta_info.get("available") or gex_info:
                st.subheader("Indicadores de precisión")
                cols = st.columns(3)
                with cols[0]:
                    if vp:
                        st.metric("POC", vp.get("poc", "—"))
                        st.metric("VA Low", vp.get("value_area_low", "—"))
                        st.metric("VA High", vp.get("value_area_high", "—"))
                        st.caption(vp.get("current_position", ""))
                with cols[1]:
                    if delta_info.get("available"):
                        st.metric("Delta reciente", f"{delta_info.get('recent_delta', 0):,.0f}")
                        st.metric("Sesgo", delta_info.get("bias", "—"))
                        st.caption(f"{delta_info.get('delta_pct', 0)}% del volumen reciente")
                        st.caption(delta_info.get("note", ""))
                with cols[2]:
                    if gex_info.get("available"):
                        st.metric("Net GEX (aprox)", f"{gex_info.get('net_gex', 0):,.0f}")
                        st.caption(gex_info.get("regime", ""))
                        walls = []
                        if gex_info.get("call_wall"):
                            walls.append(f"Call Wall: {gex_info['call_wall']}")
                        if gex_info.get("put_wall"):
                            walls.append(f"Put Wall: {gex_info['put_wall']}")
                        if walls:
                            st.caption(" · ".join(walls))
                        st.caption(gex_info.get("note", ""))
                    elif gex_info.get("note"):
                        st.caption(f"Net GEX: {gex_info['note']}")

            st.subheader("Gráfico de precio y escenarios")
            frame = history_to_frame(raw.get("history"))
            if frame is None:
                frame = history_to_frame((raw.get("sources") or {}).get("yfinance", {}).get("history"))
            scenarios = tech.get("scenarios") or {}
            probs = scenarios.get("probabilities") or {}

            if frame is not None and "Close" in frame.columns and scenarios and probs:
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=frame.index, y=frame["Close"],
                    mode="lines", name="Precio histórico",
                    line=dict(color="#1f77b4", width=2),
                ))

                future_dates = pd.to_datetime(scenarios["dates"])
                for key, color in (("optimistic", "green"), ("base", "orange"), ("pessimistic", "red")):
                    fig.add_trace(go.Scatter(
                        x=future_dates,
                        y=scenarios[key],
                        mode="lines",
                        name=f"{scenario_label(key)} ({probs.get(key, 0)}%)",
                        line=dict(color=color, dash="dash", width=2),
                    ))

                best = scenarios.get("best_scenario", "base")
                best_prob = probs.get(best, 0)
                best_name = scenario_label(best)

                sr = tech.get("support_resistance") or {}
                if sr.get("support"):
                    fig.add_hline(y=sr["support"], line_dash="dot", line_color="green")
                if sr.get("resistance"):
                    fig.add_hline(y=sr["resistance"], line_dash="dot", line_color="red")

                vp = tech.get("volume_profile") or {}
                if vp.get("poc"):
                    fig.add_hline(y=vp["poc"], line_dash="dash", line_color="purple", annotation_text="POC")
                if vp.get("value_area_low"):
                    fig.add_hline(y=vp["value_area_low"], line_dash="dot", line_color="gray")
                if vp.get("value_area_high"):
                    fig.add_hline(y=vp["value_area_high"], line_dash="dot", line_color="gray")

                if swing_levels and swing_levels.get("entry") is not None:
                    add_entry_exit_lines(fig, swing_levels)

                fig.update_layout(
                    height=520,
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="#ffffff",
                    font=dict(color="#1e293b"),
                    margin=dict(l=0, r=0, t=40, b=0),
                    legend=dict(orientation="h", yanchor="bottom", y=1.02),
                )
                fig.update_xaxes(gridcolor="#e2e8f0")
                fig.update_yaxes(gridcolor="#e2e8f0")
                st.plotly_chart(fig, width="stretch")
                st.caption(
                    f"Línea verde: soporte. Línea roja: resistencia. "
                    f"El camino más probable es {best_name} ({best_prob} %). Fuente: {source}."
                )
            else:
                st.info("No se obtuvieron datos suficientes para graficar escenarios.")

            fund_col, sent_col = st.columns(2)
            with fund_col:
                st.subheader("Fundamental")
                _show_table(fundamental_table(fund))
            with sent_col:
                st.subheader("Sentimiento y macro")
                _show_table(sentiment_table(sent))

            news = headlines_table(sent)
            if not news.empty:
                st.subheader("Titulares")
                st.dataframe(
                    news,
                    hide_index=True,
                    width="stretch",
                    column_config={"Enlace": st.column_config.LinkColumn("Enlace", display_text="Abrir")},
                )

            st.subheader("Cómo se armó la señal")
            _show_table(weights_table(rec))

            with st.expander("Detalle técnico completo"):
                for paragraph in explain_technical(tech):
                    st.write(paragraph)
            with st.expander("Detalle fundamental"):
                for paragraph in explain_fundamental(fund):
                    st.write(paragraph)
            with st.expander("Detalle de sentimiento y macro"):
                for paragraph in explain_sentiment(sent):
                    st.write(paragraph)
            with st.expander("Recomendación final"):
                for paragraph in explain_recommendation(rec, result.get("asset_type")):
                    st.write(paragraph)

        if result.get("errors"):
            st.warning("Advertencias:")
            for err in result["errors"]:
                st.write(f"- {err}")

with tab_opciones:
    if result is None:
        st.info("Primero analiza un ticker en la pestaña de Análisis para ver opciones relacionadas.")
    else:
        st.subheader("Cadena de opciones y estrategias")
        tech = result.get("technical") or {}
        rec = result.get("final_recommendation") or {}
        signal = rec.get("signal") or tech.get("signal") or "NEUTRAL"
        current_price = (tech.get("indicators") or {}).get("price")
        vp = tech.get("volume_profile") or {}
        gex = tech.get("net_gex") or {}

        chain_data = get_options_chain(ticker)
        if not chain_data.get("available"):
            st.warning(chain_data.get("note", "No hay opciones disponibles"))
        else:
            expirations = chain_data["expirations"]
            selected_exp = st.selectbox("Expiración", expirations, index=0, key="opt_exp")
            if selected_exp != chain_data["expiration"]:
                chain_data = get_options_chain(ticker, selected_exp)

            dte = chain_data.get("dte", 0)
            st.caption(f"{chain_data.get('note', '')} · Señal actual: **{signal}**")

            # Expected move
            calls_raw = chain_data["calls"]
            if current_price and not calls_raw.empty:
                atm_idx = (calls_raw["strike"] - current_price).abs().idxmin()
                atm_iv = calls_raw.loc[atm_idx].get("impliedVolatility")
                if pd.notna(atm_iv) and atm_iv > 0:
                    em = expected_move(current_price, float(atm_iv), dte)
                    st.metric("Expected Move (1σ)", f"±{em:.2f}", help="Aproximación con IV ATM")

            min_vol = st.slider("Volumen mínimo para filtrar", 0, 500, 20, key="min_vol")
            min_oi = st.slider("Open Interest mínimo", 0, 2000, 50, key="min_oi")

            calls = filter_liquid(chain_data["calls"], min_vol, min_oi)
            puts = filter_liquid(chain_data["puts"], min_vol, min_oi)

            col1, col2 = st.columns(2)
            show_cols = ["strike", "lastPrice", "mid", "volume", "openInterest", "impliedVolatility"]
            with col1:
                st.markdown("**Calls (filtradas)**")
                if not calls.empty:
                    cols = [c for c in show_cols if c in calls.columns]
                    st.dataframe(calls[cols].head(25), hide_index=True, width="stretch")
                else:
                    st.caption("Sin calls líquidas con el filtro actual")
            with col2:
                st.markdown("**Puts (filtradas)**")
                if not puts.empty:
                    cols = [c for c in show_cols if c in puts.columns]
                    st.dataframe(puts[cols].head(25), hide_index=True, width="stretch")
                else:
                    st.caption("Sin puts líquidas con el filtro actual")

            st.subheader("Sugerencias contextualizadas")
            suggestions = suggest_strategies(ticker, signal, current_price, chain_data, tech)
            if suggestions:
                for s in suggestions:
                    st.markdown(f"**{s['name']}** · {s['bias']}")
                    st.write(s["description"])
                    if s.get("levels"):
                        st.caption(s["levels"])
                    st.caption(f"Riesgo: {s['risk']} · Recompensa: {s['reward']}")
                    if s.get("note"):
                        st.caption(s["note"])
                    with st.expander("Cómo hacerlo (explicación simple)"):
                        st.markdown(explain_how_to(s))
                    st.divider()
            else:
                st.info("No se generaron sugerencias. Prueba con un ticker más líquido (SPY, QQQ, AAPL).")

            st.info(
                "**Importante:** Esto es solo análisis y educación. "
                "No es una recomendación de compra/venta. "
                "Opera siempre con dinero que puedas permitirte perder y verifica los precios en tu broker."
            )

            # Payoff y probabilidad
            if current_price and not calls.empty:
                atm = calls.iloc[(calls["strike"] - current_price).abs().argsort()[:1]]
                if not atm.empty:
                    strike = float(atm.iloc[0]["strike"])
                    premium = float(atm.iloc[0].get("mid") or atm.iloc[0].get("lastPrice") or 0)
                    iv = float(atm.iloc[0].get("impliedVolatility") or 0)
                    if premium > 0:
                        breakeven = strike + premium
                        pop = prob_profit_approx(current_price, breakeven, iv, dte, is_call=True) if iv > 0 else None
                        extra = {}
                        if vp.get("poc"):
                            extra["POC"] = float(vp["poc"])
                        if vp.get("value_area_high"):
                            extra["VA High"] = float(vp["value_area_high"])
                        fig = payoff_chart(
                            "Payoff · Long Call ATM",
                            current_price,
                            [strike],
                            [premium],
                            ["long_call"],
                            extra,
                        )
                        st.plotly_chart(fig, width="stretch")
                        cols = st.columns(3)
                        cols[0].metric("Breakeven", f"{breakeven:.2f}")
                        cols[1].metric("Prima", f"{premium:.2f}")
                        if pop is not None:
                            cols[2].metric("PoP aprox.", f"{pop*100:.1f}%")

            # Intento de Bull Call Spread si hay datos
            if current_price and not calls.empty:
                higher = calls[calls["strike"] > current_price * 1.03].sort_values("strike")
                if not higher.empty and not calls.empty:
                    long_row = calls.iloc[(calls["strike"] - current_price).abs().argsort()[:1]].iloc[0]
                    short_row = higher.iloc[0]
                    long_strike = float(long_row["strike"])
                    short_strike = float(short_row["strike"])
                    long_prem = float(long_row.get("mid") or long_row.get("lastPrice") or 0)
                    short_prem = float(short_row.get("mid") or short_row.get("lastPrice") or 0)
                    net_debit = long_prem - short_prem
                    if net_debit > 0 and short_strike > long_strike:
                        fig_spread = payoff_chart(
                            "Payoff · Bull Call Spread",
                            current_price,
                            [long_strike, short_strike],
                            [long_prem, short_prem],
                            ["long_call", "short_call"],
                            {"POC": float(vp["poc"])} if vp.get("poc") else None,
                        )
                        st.plotly_chart(fig_spread, width="stretch")
                        max_profit = (short_strike - long_strike) - net_debit
                        st.caption(f"Debit neto ≈ {net_debit:.2f} · Máx. ganancia ≈ {max_profit:.2f} · Breakeven ≈ {long_strike + net_debit:.2f}")


with tab_scanner:
    st.subheader("Scanner de alta factibilidad")
    st.caption(
        "Analiza acciones de Nasdaq y S&P 500 con todos los agentes e indicadores. "
        "Solo muestra compras con factibilidad ≥ 75% (pensado para exchanges donde solo se puede comprar, como Bitso). "
        "Objetivo: maximizar la probabilidad de capitalizar."
    )
    index_choice = st.radio("Universo", ["S&P 500", "Nasdaq", "Ambos"], horizontal=True, key="scan_index")
    max_scan = st.slider("Máximo de tickers a escanear (para no saturar)", 5, 40, 15, key="max_scan")
    if st.button("Ejecutar Scanner", type="primary", key="run_scan"):
        universe = get_universe(index_choice)
        with st.spinner(f"Escaneando {min(max_scan, len(universe))} acciones..."):
            results = scan_tickers(universe, get_analysis_graph(), max_results=max_scan)
        st.session_state.scan_results = results

    results = st.session_state.get("scan_results")
    if results:
        st.markdown("### Compras (≥75%)")
        buys = results.get("buys") or []
        if not buys:
            st.info("Ninguna compra alcanza el 75% en este escaneo.")
        for item in buys:
            st.success(f"**{item['ticker']}** · {item['confidence']:.0%}")
            st.caption(item["reasoning"])
            st.divider()
        st.info(
            "Estos resultados usan el mismo sistema multi-agente (técnico, fundamental, sentimiento, "
            "Volume Profile, Delta, GEX, etc.). Mayor confianza = mayor probabilidad de que el movimiento "
            "favorezca la dirección. Siempre verifica en tu broker y gestiona el riesgo."
        )

        # Widget ligero de TradingView
        all_tickers = [item["ticker"] for item in (results.get("buys") or [])]
        if all_tickers:
            st.subheader("Gráfico TradingView del ticker seleccionado")
            chosen = st.selectbox("Ver gráfico de", all_tickers, key="scanner_tv")
            if chosen:
                tv_symbol = tradingview_symbol(chosen)
                components.html(
                    tradingview_widget_html(tv_symbol, height=480, interval="D"),
                    height=500,
                )
                st.caption("Gráfico diario de TradingView para validar visualmente la señal.")
    else:
        st.info("Pulsa **Ejecutar Scanner** para analizar el universo seleccionado.")

# Firma
# Firma

# Recuadro inferior con información básica del ticker
if result is not None:
    raw = result.get("raw_data") or {}
    info = raw.get("info") or {}
    st.markdown("---")
    with st.container(border=True):
        name = info.get("longName") or info.get("shortName") or result.get("ticker") or ticker
        asset = result.get("asset_type") or ""
        st.markdown(f"### Información básica de {name}")
        if asset and asset not in ("stock", "etf"):
            st.caption(f"Tipo de activo: {asset.upper()} (no es una empresa cotizada)")
        c1, c2, c3 = st.columns(3)
        c1.write(f"**Sector:** {info.get('sector') or '—'}")
        c2.write(f"**Industria:** {info.get('industry') or '—'}")
        mcap = info.get("marketCap")
        if mcap and isinstance(mcap, (int, float)):
            mcap_str = f"${mcap/1e9:.1f}B" if mcap > 1e9 else f"${mcap:,.0f}"
        else:
            mcap_str = "—"
        c3.write(f"**Market Cap:** {mcap_str}")
        summary = info.get("longBusinessSummary")
        if summary:
            st.write(summary[:700] + ("..." if len(summary) > 700 else ""))
        elif asset in ("stock", "etf"):
            st.caption("Descripción no disponible en este momento.")
        else:
            st.caption("Los futuros, materias primas y criptomonedas no tienen descripción de empresa.")

# Firma
st.markdown(
    """
    <div style="text-align: right; margin-top: 40px; padding-top: 10px; border-top: 1px solid #e2e8f0;">
        <span style="font-size: 0.75em; color: #94a3b8; letter-spacing: 0.05em;">elbobbie_98</span>
    </div>
    """,
    unsafe_allow_html=True,
)
