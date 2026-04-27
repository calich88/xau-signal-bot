from __future__ import annotations

import math
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from signal_engine import (
    safe_download,
    add_indicators,
    build_trade_plan,
    result_to_markdown,
    get_time_context,
)
from email_utils import send_email, get_secret

st.set_page_config(page_title="XAU/USD Scalping Signal Bot", layout="wide")

st.title("XAU/USD Intraday Scalping Signal Bot")
st.caption("Educational/research tool only. Not financial advice. Confirm all signals with broker-grade M5/M15 charts before execution.")

with st.sidebar:
    st.header("Settings")
    default_symbol = get_secret("DEFAULT_SYMBOL", "GC=F") or "GC=F"
    symbol = st.selectbox(
        "Data feed symbol",
        options=["GC=F", "XAUUSD=X", "MGC=F"],
        index=["GC=F", "XAUUSD=X", "MGC=F"].index(default_symbol) if default_symbol in ["GC=F", "XAUUSD=X", "MGC=F"] else 0,
        help="GC=F is COMEX Gold Futures. XAUUSD=X may return spot proxy if Yahoo supports it."
    )
    min_score = st.slider("Minimum confluence score to allow signal", 60, 95, 80, 5)
    manual_news_risk = st.selectbox("Manual news/headline risk", ["Low", "Medium", "High"], index=1)
    email_to = st.text_input("Email recipient", value=get_secret("EMAIL_TO", "calich88@gmail.com") or "calich88@gmail.com")
    send_all_reports = st.checkbox("Allow sending KHÔNG TRADE report", value=True)
    run_btn = st.button("Refresh analysis", type="primary")

# Always run once on load; rerun with button.
result = build_trade_plan(symbol=symbol, manual_news_risk=manual_news_risk, min_score=min_score)

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Decision", result.decision)
col2.metric("Confluence", f"{result.confluence_score}/100")
col3.metric("Confidence", result.confidence)
col4.metric("Session", result.session)
col5.metric("Price proxy", "N/A" if math.isnan(result.spot_proxy) else f"{result.spot_proxy:.2f}")

if result.decision == "KHÔNG TRADE":
    st.warning("KẾT LUẬN: KHÔNG TRADE — setup chưa đạt chuẩn confluence hoặc dữ liệu chưa đủ xác nhận.")
else:
    st.success(f"Signal candidate: {result.decision}. Confirm on broker chart before execution.")

st.subheader("Trade Plan")
plan_cols = st.columns(4)
plan_cols[0].write("**Entry zone**")
plan_cols[0].write(result.entry_zone)
plan_cols[1].write("**Stop Loss**")
plan_cols[1].write(result.stop_loss)
plan_cols[2].write("**Take Profit**")
plan_cols[2].write(result.take_profit)
plan_cols[3].write("**Invalidation**")
plan_cols[3].write(result.invalidation)

st.subheader("Confluence Score")
st.dataframe(pd.DataFrame([{"Factor": k, "Score /10": v} for k, v in result.score_table.items()]), use_container_width=True)

st.subheader("Main Reasons")
for r in result.reasons:
    st.write(f"- {r}")

if result.warnings:
    st.subheader("Warnings / Data limitations")
    for w in result.warnings:
        st.write(f"- {w}")

st.subheader("Technical Summary")
st.dataframe(pd.DataFrame([{"Item": k, "Value": v} for k, v in result.technical_summary.items()]), use_container_width=True)

st.subheader("Intermarket Summary")
st.dataframe(pd.DataFrame([{"Market": k, "Latest / 1H / 4H": v} for k, v in result.intermarket_summary.items()]), use_container_width=True)

st.subheader("Key Levels")
if result.levels:
    st.dataframe(pd.DataFrame([{"Level": k, "Price": round(v, 2)} for k, v in result.levels.items()]), use_container_width=True)
else:
    st.write("No reliable level data available.")

st.subheader("Chart")
try:
    df5 = add_indicators(safe_download(symbol, "5m", "5d"))
    if df5.empty:
        st.error("No M5 data returned from Yahoo/yfinance.")
    else:
        chart_df = df5.tail(160).copy()
        fig = go.Figure()
        fig.add_trace(go.Candlestick(
            x=chart_df.index,
            open=chart_df["Open"],
            high=chart_df["High"],
            low=chart_df["Low"],
            close=chart_df["Close"],
            name="M5 candles"
        ))
        fig.add_trace(go.Scatter(x=chart_df.index, y=chart_df["EMA20"], name="EMA20"))
        fig.add_trace(go.Scatter(x=chart_df.index, y=chart_df["EMA50"], name="EMA50"))
        fig.add_trace(go.Scatter(x=chart_df.index, y=chart_df["EMA200"], name="EMA200"))
        fig.update_layout(height=620, xaxis_rangeslider_visible=False, title=f"{symbol} M5 Price + EMA")
        st.plotly_chart(fig, use_container_width=True)
except Exception as e:
    st.error(f"Chart error: {e}")

st.subheader("News / Headlines")
if result.news_headlines:
    for h in result.news_headlines:
        st.write(f"- {h}")
else:
    st.write("No RSS headlines returned. Check a professional economic calendar before trading.")

st.subheader("Watchlist Scenarios")
left, right = st.columns(2)
with left:
    st.markdown("**LONG scenario requires:**")
    for x in result.watchlist_long:
        st.write(f"- {x}")
with right:
    st.markdown("**SHORT scenario requires:**")
    for x in result.watchlist_short:
        st.write(f"- {x}")

st.subheader("Email Signal")
report = result_to_markdown(result)
with st.expander("Preview email report"):
    st.markdown(report)

if st.button("Send email report now"):
    try:
        if result.decision == "KHÔNG TRADE" and not send_all_reports:
            st.error("Current report is KHÔNG TRADE. Enable 'Allow sending KHÔNG TRADE report' in sidebar if you still want to send it.")
        else:
            subject = f"XAU Signal: {result.decision} | Score {result.confluence_score}/100 | {result.timestamp_vn}"
            send_email(subject=subject, markdown_body=report, to_email=email_to)
            st.success(f"Email sent to {email_to}")
    except Exception as e:
        st.error(f"Email failed: {e}")

st.divider()
st.caption("Risk rule: max 0.5–1% capital per trade. The app does not execute trades and does not guarantee accuracy or profit.")
