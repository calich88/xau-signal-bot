"""
XAU/USD Intraday Scalping Signal Engine
---------------------------------------
Educational/research tool. Not financial advice.

Data source notes:
- DEFAULT_SYMBOL can be "GC=F" (COMEX Gold Futures) or "XAUUSD=X" if Yahoo returns spot FX data.
- yfinance intraday data may be delayed or unavailable depending on Yahoo feed.
- No true broker DOM/order-flow is used. Volume is Yahoo/futures volume only when available.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from typing import Dict, List, Tuple, Optional
import math
import os
import pytz
import numpy as np
import pandas as pd
import requests
import feedparser
import yfinance as yf

VN_TZ = pytz.timezone("Asia/Ho_Chi_Minh")
UTC = pytz.utc


@dataclass
class TimeContext:
    vn_now: datetime
    utc_now: datetime
    session: str
    liquidity: str
    session_note: str


@dataclass
class SignalResult:
    symbol: str
    spot_proxy: float
    timestamp_vn: str
    session: str
    liquidity: str
    decision: str
    confluence_score: int
    confidence: str
    entry_zone: str
    stop_loss: str
    take_profit: str
    invalidation: str
    rr_note: str
    reasons: List[str]
    warnings: List[str]
    watchlist_long: List[str]
    watchlist_short: List[str]
    levels: Dict[str, float]
    score_table: Dict[str, int]
    technical_summary: Dict[str, str]
    intermarket_summary: Dict[str, str]
    news_headlines: List[str]


def get_time_context(now_utc: Optional[datetime] = None) -> TimeContext:
    utc_now = now_utc or datetime.now(tz=UTC)
    vn_now = utc_now.astimezone(VN_TZ)
    t = vn_now.time()

    # Approximate session windows in Vietnam time.
    if time(6, 0) <= t < time(13, 30):
        session = "Asia"
        liquidity = "Low–Medium"
        note = "Asia session; XAU/USD often has thinner liquidity and more range behavior."
    elif time(13, 30) <= t < time(15, 0):
        session = "Asia–London transition"
        liquidity = "Medium"
        note = "Transition into London; fake breakout risk is elevated."
    elif time(15, 0) <= t < time(19, 30):
        session = "London"
        liquidity = "Medium–High"
        note = "London session; better liquidity for XAU/USD intraday setups."
    elif time(19, 30) <= t < time(23, 30):
        session = "London–New York overlap / New York"
        liquidity = "High"
        note = "Highest liquidity window, but US data/news can create sharp spikes."
    else:
        session = "Late New York / rollover"
        liquidity = "Low"
        note = "Thin liquidity/rollover risk; avoid tight scalps unless using broker-grade execution."

    return TimeContext(vn_now=vn_now, utc_now=utc_now, session=session, liquidity=liquidity, session_note=note)


def safe_download(symbol: str, interval: str, period: str = "5d") -> pd.DataFrame:
    df = yf.download(symbol, period=period, interval=interval, progress=False, auto_adjust=False, threads=False)
    if df is None or df.empty:
        return pd.DataFrame()
    if isinstance(df.columns, pd.MultiIndex):
        # yfinance may return multi-index even for one symbol.
        df.columns = [c[0] for c in df.columns]
    df = df.rename(columns=str.title)
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    return df


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    out["EMA20"] = out["Close"].ewm(span=20, adjust=False).mean()
    out["EMA50"] = out["Close"].ewm(span=50, adjust=False).mean()
    out["EMA200"] = out["Close"].ewm(span=200, adjust=False).mean()
    delta = out["Close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1/14, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1/14, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out["RSI14"] = 100 - (100 / (1 + rs))
    ema12 = out["Close"].ewm(span=12, adjust=False).mean()
    ema26 = out["Close"].ewm(span=26, adjust=False).mean()
    out["MACD"] = ema12 - ema26
    out["MACD_SIGNAL"] = out["MACD"].ewm(span=9, adjust=False).mean()
    out["MACD_HIST"] = out["MACD"] - out["MACD_SIGNAL"]
    high_low = out["High"] - out["Low"]
    high_close = (out["High"] - out["Close"].shift()).abs()
    low_close = (out["Low"] - out["Close"].shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    out["ATR14"] = tr.ewm(alpha=1/14, adjust=False).mean()
    out["BODY"] = (out["Close"] - out["Open"]).abs()
    out["RANGE"] = out["High"] - out["Low"]
    out["UPPER_WICK"] = out["High"] - out[["Open", "Close"]].max(axis=1)
    out["LOWER_WICK"] = out[["Open", "Close"]].min(axis=1) - out["Low"]
    return out


def last_price(df: pd.DataFrame) -> float:
    return float(df["Close"].dropna().iloc[-1])


def pct_change_bars(df: pd.DataFrame, bars: int) -> float:
    if df.empty or len(df) <= bars:
        return float("nan")
    return (df["Close"].iloc[-1] / df["Close"].iloc[-bars-1] - 1) * 100


def swing_levels(df: pd.DataFrame, lookback: int = 96) -> Dict[str, float]:
    recent = df.tail(min(len(df), lookback))
    if recent.empty:
        return {}
    return {
        "intraday_high": float(recent["High"].max()),
        "intraday_low": float(recent["Low"].min()),
        "recent_resistance": float(recent["High"].tail(24).max()),
        "recent_support": float(recent["Low"].tail(24).min()),
        "mid_range": float((recent["High"].max() + recent["Low"].min()) / 2),
    }


def candle_pattern(df: pd.DataFrame) -> str:
    if len(df) < 3:
        return "Not enough candles"
    prev = df.iloc[-2]
    cur = df.iloc[-1]
    bullish = cur["Close"] > cur["Open"]
    bearish = cur["Close"] < cur["Open"]
    prev_bullish = prev["Close"] > prev["Open"]
    prev_bearish = prev["Close"] < prev["Open"]

    if bullish and prev_bearish and cur["Close"] > prev["Open"] and cur["Open"] < prev["Close"]:
        return "Bullish engulfing"
    if bearish and prev_bullish and cur["Close"] < prev["Open"] and cur["Open"] > prev["Close"]:
        return "Bearish engulfing"
    if cur["RANGE"] > 0 and cur["BODY"] / cur["RANGE"] < 0.2:
        return "Doji / indecision candle"
    if cur["RANGE"] > 0 and cur["LOWER_WICK"] / cur["RANGE"] > 0.55 and bullish:
        return "Bullish pin bar / rejection wick"
    if cur["RANGE"] > 0 and cur["UPPER_WICK"] / cur["RANGE"] > 0.55 and bearish:
        return "Bearish pin bar / rejection wick"
    if cur["BODY"] > df["BODY"].tail(20).median() * 1.8:
        return "Momentum candle"
    return "No strong candle pattern"


def structure_summary(df: pd.DataFrame) -> str:
    if len(df) < 60:
        return "Not enough data"
    close = df["Close"].iloc[-1]
    ema20 = df["EMA20"].iloc[-1]
    ema50 = df["EMA50"].iloc[-1]
    ema200 = df["EMA200"].iloc[-1]
    recent_high = df["High"].iloc[-24:-1].max()
    recent_low = df["Low"].iloc[-24:-1].min()
    prev_high = df["High"].iloc[-48:-24].max()
    prev_low = df["Low"].iloc[-48:-24].min()

    if close > ema20 > ema50 and close > recent_high:
        return "Bullish breakout / possible BOS up"
    if close < ema20 < ema50 and close < recent_low:
        return "Bearish breakdown / possible BOS down"
    if recent_high <= prev_high and recent_low >= prev_low:
        return "Compression / inside range"
    if close > ema20 > ema50 > ema200:
        return "Short-term uptrend"
    if close < ema20 < ema50 < ema200:
        return "Short-term downtrend"
    return "Range / mixed structure"


def timeframe_summary(df: pd.DataFrame, label: str) -> Dict[str, str]:
    if df.empty or len(df) < 60:
        return {f"{label}_status": "No/insufficient data"}
    last = df.iloc[-1]
    hist_slope = df["MACD_HIST"].iloc[-1] - df["MACD_HIST"].iloc[-4]
    rsi = last["RSI14"]
    if rsi > 70:
        rsi_note = f"RSI {rsi:.1f}: overbought risk"
    elif rsi < 30:
        rsi_note = f"RSI {rsi:.1f}: oversold risk"
    elif rsi >= 55:
        rsi_note = f"RSI {rsi:.1f}: bullish momentum"
    elif rsi <= 45:
        rsi_note = f"RSI {rsi:.1f}: bearish momentum"
    else:
        rsi_note = f"RSI {rsi:.1f}: neutral"

    macd_note = "MACD bullish" if last["MACD"] > last["MACD_SIGNAL"] else "MACD bearish"
    macd_note += ", histogram expanding" if hist_slope > 0 else ", histogram contracting"
    ema_note = (
        f"Close {last['Close']:.2f}; EMA20 {last['EMA20']:.2f}; "
        f"EMA50 {last['EMA50']:.2f}; EMA200 {last['EMA200']:.2f}"
    )
    return {
        f"{label}_structure": structure_summary(df),
        f"{label}_candle": candle_pattern(df),
        f"{label}_rsi": rsi_note,
        f"{label}_macd": macd_note,
        f"{label}_ema": ema_note,
    }


def download_intermarket() -> Dict[str, Dict[str, float]]:
    tickers = {
        "DXY": "DX-Y.NYB",
        "US10Y": "^TNX",
        "VIX": "^VIX",
        "BrentOil": "BZ=F",
        "S&P500": "^GSPC",
        "Nasdaq100": "^NDX",
    }
    out = {}
    for name, ticker in tickers.items():
        try:
            df = safe_download(ticker, "15m", "5d")
            if df.empty or len(df) < 20:
                continue
            out[name] = {
                "last": float(df["Close"].iloc[-1]),
                "change_1h_pct": pct_change_bars(df, 4),
                "change_4h_pct": pct_change_bars(df, 16),
            }
        except Exception:
            continue
    return out


def intermarket_text(market: Dict[str, Dict[str, float]]) -> Dict[str, str]:
    txt = {}
    for k, v in market.items():
        txt[k] = f"{v['last']:.2f}; 1H {v['change_1h_pct']:.2f}%; 4H {v['change_4h_pct']:.2f}%"
    return txt


def fetch_headlines() -> List[str]:
    # Free, no-key RSS source. It is not guaranteed to be exhaustive or perfectly realtime.
    query = "XAUUSD OR gold Fed DXY Iran Hormuz oil"
    url = "https://news.google.com/rss/search?q=" + requests.utils.quote(query + " when:1d") + "&hl=en-US&gl=US&ceid=US:en"
    try:
        feed = feedparser.parse(url)
        return [entry.title for entry in feed.entries[:6]]
    except Exception:
        return []


def score_signal(df5: pd.DataFrame, df15: pd.DataFrame, market: Dict[str, Dict[str, float]], manual_news_risk: str = "Medium") -> Tuple[Dict[str, int], List[str], str]:
    warnings = []
    if df5.empty or df15.empty or len(df5) < 80 or len(df15) < 80:
        warnings.append("Insufficient M5/M15 data from Yahoo/yfinance. Signal must default to NO TRADE.")
        return {
            "Trend alignment M5/M15": 0,
            "Price action clarity": 0,
            "Support/resistance quality": 3,
            "Indicator confirmation": 0,
            "Intermarket confirmation": 3,
            "News/sentiment confirmation": 2,
            "Risk-to-reward quality": 0,
            "Timing/session quality": 3,
        }, warnings, "NO_DATA"

    l5, l15 = df5.iloc[-1], df15.iloc[-1]
    price = float(l5["Close"])

    bull5 = price > l5["EMA20"] > l5["EMA50"]
    bull15 = l15["Close"] > l15["EMA20"] > l15["EMA50"]
    bear5 = price < l5["EMA20"] < l5["EMA50"]
    bear15 = l15["Close"] < l15["EMA20"] < l15["EMA50"]

    # Direction guess: not a trade instruction yet.
    if bull5 and bull15:
        bias = "LONG"
    elif bear5 and bear15:
        bias = "SHORT"
    else:
        bias = "MIXED"

    trend = 8 if bias in ["LONG", "SHORT"] else 4

    c5 = candle_pattern(df5)
    c15 = candle_pattern(df15)
    pa = 4
    if bias == "LONG" and ("Bullish" in c5 or "Bullish" in c15 or "Momentum" in c5):
        pa += 3
    if bias == "SHORT" and ("Bearish" in c5 or "Bearish" in c15 or "Momentum" in c5):
        pa += 3
    if "Doji" in c5 or "Doji" in c15:
        pa -= 1
    pa = max(0, min(10, pa))

    levels = swing_levels(df5, 288)
    sr_quality = 6
    if levels:
        rng = levels["intraday_high"] - levels["intraday_low"]
        if rng > 0:
            pos = (price - levels["intraday_low"]) / rng
            # extremes are actionable, middle range is noisy.
            sr_quality = 7 if pos < 0.25 or pos > 0.75 else 4

    ind = 4
    if bias == "LONG":
        if l5["RSI14"] > 52 and l15["RSI14"] > 52: ind += 2
        if l5["MACD"] > l5["MACD_SIGNAL"] and l15["MACD"] > l15["MACD_SIGNAL"]: ind += 2
    elif bias == "SHORT":
        if l5["RSI14"] < 48 and l15["RSI14"] < 48: ind += 2
        if l5["MACD"] < l5["MACD_SIGNAL"] and l15["MACD"] < l15["MACD_SIGNAL"]: ind += 2
    ind = max(0, min(10, ind))

    inter = 5
    dxy = market.get("DXY")
    us10 = market.get("US10Y")
    vix = market.get("VIX")
    oil = market.get("BrentOil")
    if bias == "LONG":
        if dxy and dxy["change_1h_pct"] < 0: inter += 1
        if us10 and us10["change_1h_pct"] < 0: inter += 1
        if vix and vix["change_1h_pct"] > 0: inter += 1
        if oil and oil["change_1h_pct"] > 0: inter += 1
    elif bias == "SHORT":
        if dxy and dxy["change_1h_pct"] > 0: inter += 1
        if us10 and us10["change_1h_pct"] > 0: inter += 1
        if vix and vix["change_1h_pct"] < 0: inter += 1
    else:
        inter -= 1
    inter = max(0, min(10, inter))

    news = {"Low": 7, "Medium": 5, "High": 2}.get(manual_news_risk, 5)
    rr = 6 if bias in ["LONG", "SHORT"] and sr_quality >= 6 else 3
    tctx = get_time_context()
    timing = 8 if "London" in tctx.session or "New York" in tctx.session else 4

    scores = {
        "Trend alignment M5/M15": trend,
        "Price action clarity": pa,
        "Support/resistance quality": sr_quality,
        "Indicator confirmation": ind,
        "Intermarket confirmation": inter,
        "News/sentiment confirmation": news,
        "Risk-to-reward quality": rr,
        "Timing/session quality": timing,
    }
    return scores, warnings, bias


def build_trade_plan(symbol: str = "GC=F", manual_news_risk: str = "Medium", min_score: int = 80) -> SignalResult:
    tctx = get_time_context()
    warnings = []
    try:
        df5 = add_indicators(safe_download(symbol, "5m", "5d"))
        df15 = add_indicators(safe_download(symbol, "15m", "10d"))
    except Exception as e:
        df5, df15 = pd.DataFrame(), pd.DataFrame()
        warnings.append(f"Market data download failed: {e}")

    price = float("nan")
    if not df5.empty:
        price = last_price(df5)
    elif not df15.empty:
        price = last_price(df15)

    market = download_intermarket()
    headlines = fetch_headlines()
    scores, score_warnings, bias = score_signal(df5, df15, market, manual_news_risk=manual_news_risk)
    warnings.extend(score_warnings)
    total_score = int(round(sum(scores.values()) / 80 * 100))

    if total_score >= 90:
        confidence = "Very High"
    elif total_score >= 80:
        confidence = "High"
    elif total_score >= 60:
        confidence = "Medium"
    else:
        confidence = "Low"

    levels = swing_levels(df5 if not df5.empty else df15, 288) if (not df5.empty or not df15.empty) else {}
    atr = float(df5["ATR14"].iloc[-1]) if not df5.empty and not math.isnan(df5["ATR14"].iloc[-1]) else float("nan")

    decision = "KHÔNG TRADE"
    entry_zone = "No valid entry"
    sl = "No valid SL"
    tp = "No valid TP"
    invalidation = "No valid setup"
    rr_note = "R:R not evaluated because setup is not valid."
    reasons = []

    if total_score >= min_score and bias in ["LONG", "SHORT"] and not math.isnan(price) and levels:
        # ATR-aware technical plan. It still requires manual broker confirmation.
        buffer = max(atr * 0.15, 0.8) if not math.isnan(atr) else 1.5
        if bias == "LONG":
            entry_low = max(levels.get("recent_resistance", price), price - buffer)
            entry_high = entry_low + max(buffer, 1.2)
            stop = min(levels.get("recent_support", price - 2 * buffer), entry_low - 2 * buffer)
            risk = entry_high - stop
            tp1 = entry_high + 2.5 * risk
            tp2 = entry_high + 4.0 * risk
            decision = "LONG"
            entry_zone = f"{entry_low:.2f} – {entry_high:.2f} after breakout/retest confirmation"
            sl = f"{stop:.2f}"
            tp = f"TP1 {tp1:.2f}; TP2 {tp2:.2f}"
            invalidation = f"M5/M15 closes back below {entry_low:.2f} or breaks recent support."
            rr_note = "Planned from structure; confirm spread/slippage with broker before entry."
        else:
            entry_high = min(levels.get("recent_support", price), price + buffer)
            entry_low = entry_high - max(buffer, 1.2)
            stop = max(levels.get("recent_resistance", price + 2 * buffer), entry_high + 2 * buffer)
            risk = stop - entry_low
            tp1 = entry_low - 2.5 * risk
            tp2 = entry_low - 4.0 * risk
            decision = "SHORT"
            entry_zone = f"{entry_low:.2f} – {entry_high:.2f} after breakdown/retest confirmation"
            sl = f"{stop:.2f}"
            tp = f"TP1 {tp1:.2f}; TP2 {tp2:.2f}"
            invalidation = f"M5/M15 closes back above {entry_high:.2f} or breaks recent resistance."
            rr_note = "Planned from structure; confirm spread/slippage with broker before entry."
    else:
        reasons.append(f"Confluence Score {total_score}/100 is below the required threshold {min_score}/100.")
        if bias == "MIXED":
            reasons.append("M5/M15 trend alignment is mixed; no clean directional edge.")
        if warnings:
            reasons.extend(warnings[:2])

    if not reasons:
        reasons = [
            f"Directional bias: {bias}",
            f"Confluence Score: {total_score}/100",
            f"Session: {tctx.session}; liquidity {tctx.liquidity}",
            "Technical plan requires final confirmation from broker chart before execution.",
        ]

    technical_summary = {}
    technical_summary.update(timeframe_summary(df5, "M5"))
    technical_summary.update(timeframe_summary(df15, "M15"))
    if not df5.empty:
        technical_summary["M5_1H_change"] = f"{pct_change_bars(df5, 12):.2f}%"
        technical_summary["M5_4H_change"] = f"{pct_change_bars(df5, 48):.2f}%"

    watchlist_long = [
        "Wait for M5/M15 close above recent resistance, then retest holds.",
        "RSI > 50 on both M5 and M15; MACD histogram expands positive.",
        "DXY and US10Y do not rise aggressively during entry window.",
        "Avoid entry 30–60 minutes before high-impact US data/Fed speech.",
    ]
    watchlist_short = [
        "Wait for liquidity sweep into resistance followed by bearish rejection.",
        "M5/M15 CHoCH down or close below recent support after failed breakout.",
        "RSI loses 50; MACD turns bearish or histogram contracts strongly.",
        "DXY/US10Y strength supports downside pressure on gold.",
    ]

    return SignalResult(
        symbol=symbol,
        spot_proxy=price,
        timestamp_vn=tctx.vn_now.strftime("%Y-%m-%d %H:%M:%S %Z"),
        session=tctx.session,
        liquidity=tctx.liquidity,
        decision=decision,
        confluence_score=total_score,
        confidence=confidence,
        entry_zone=entry_zone,
        stop_loss=sl,
        take_profit=tp,
        invalidation=invalidation,
        rr_note=rr_note,
        reasons=reasons,
        warnings=warnings,
        watchlist_long=watchlist_long,
        watchlist_short=watchlist_short,
        levels=levels,
        score_table=scores,
        technical_summary=technical_summary,
        intermarket_summary=intermarket_text(market),
        news_headlines=headlines,
    )


def result_to_markdown(result: SignalResult) -> str:
    lines = []
    lines.append(f"# XAU/USD Signal Report — {result.timestamp_vn}")
    lines.append("")
    lines.append(f"**Symbol/feed:** {result.symbol}")
    lines.append(f"**Current price proxy:** {result.spot_proxy:.2f}" if not math.isnan(result.spot_proxy) else "**Current price proxy:** N/A")
    lines.append(f"**Session:** {result.session} | **Liquidity:** {result.liquidity}")
    lines.append(f"**Decision:** {result.decision}")
    lines.append(f"**Confluence Score:** {result.confluence_score}/100 | **Confidence:** {result.confidence}")
    lines.append("")
    lines.append("## Trade Plan")
    lines.append(f"- Entry zone: {result.entry_zone}")
    lines.append(f"- Stop Loss: {result.stop_loss}")
    lines.append(f"- Take Profit: {result.take_profit}")
    lines.append(f"- Invalidation: {result.invalidation}")
    lines.append(f"- R:R note: {result.rr_note}")
    lines.append("")
    lines.append("## Main Reasons")
    for r in result.reasons:
        lines.append(f"- {r}")
    lines.append("")
    lines.append("## Score Table")
    for k, v in result.score_table.items():
        lines.append(f"- {k}: {v}/10")
    lines.append("")
    lines.append("## Technical Summary")
    for k, v in result.technical_summary.items():
        lines.append(f"- {k}: {v}")
    lines.append("")
    lines.append("## Intermarket")
    for k, v in result.intermarket_summary.items():
        lines.append(f"- {k}: {v}")
    lines.append("")
    if result.news_headlines:
        lines.append("## Headlines")
        for h in result.news_headlines[:6]:
            lines.append(f"- {h}")
        lines.append("")
    if result.warnings:
        lines.append("## Warnings")
        for w in result.warnings:
            lines.append(f"- {w}")
        lines.append("")
    lines.append("## Risk")
    lines.append("Educational tool only. Risk max 0.5–1% per trade. Confirm with broker-grade chart before execution.")
    return "\n".join(lines)
