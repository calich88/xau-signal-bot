# XAU/USD Intraday Scalping Signal Bot

A Streamlit web app + scheduled email bot for **XAU/USD / Gold intraday analysis** on M5–M15.

> Educational/research tool only. Not financial advice. The app does not execute trades and does not guarantee profit.

## What it does

- Pulls intraday gold data from Yahoo Finance via `yfinance`.
- Supports symbols:
  - `GC=F`: COMEX Gold Futures proxy
  - `XAUUSD=X`: Yahoo spot proxy if available
  - `MGC=F`: Micro Gold Futures proxy
- Calculates:
  - EMA20, EMA50, EMA200
  - RSI(14)
  - MACD
  - ATR(14)
  - candle pattern approximation
  - swing support/resistance
- Checks intermarket proxies:
  - DXY
  - US10Y
  - VIX
  - Brent oil
  - S&P 500
  - Nasdaq 100
- Generates:
  - LONG / SHORT / KHÔNG TRADE
  - confluence score /100
  - entry zone, SL, TP1/TP2 if valid
  - watchlist scenarios
  - email report

## Important limitations

- `yfinance` is free but not broker-grade. Data can be delayed, missing, or different from your broker's XAU/USD price.
- The app **does not have true order book, DOM, institutional order flow, or tick-level volume**.
- News headlines come from a free RSS feed and are not a substitute for a professional economic calendar.
- Streamlit Community Cloud does not run a reliable 24/7 background bot by itself. Use the included GitHub Actions workflow for scheduled email checks.

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Configure email locally

1. Copy:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

2. Edit `.streamlit/secrets.toml`:

```toml
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_USER = "your_sender_email@gmail.com"
SMTP_PASSWORD = "your_16_digit_gmail_app_password"
EMAIL_TO = "calich88@gmail.com"
DEFAULT_SYMBOL = "GC=F"
```

For Gmail, use a **Gmail App Password**, not your normal Google password.

## Deploy free to Streamlit Community Cloud

1. Create a GitHub repository, for example: `xau-signal-bot`.
2. Upload all files in this project to that repository.
3. Go to Streamlit Community Cloud.
4. Create a new app from the GitHub repository.
5. Main file path: `app.py`.
6. In Streamlit app settings, add secrets:

```toml
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587
SMTP_USER = "your_sender_email@gmail.com"
SMTP_PASSWORD = "your_16_digit_gmail_app_password"
EMAIL_TO = "calich88@gmail.com"
DEFAULT_SYMBOL = "GC=F"
```

7. Deploy. Your app will have a public URL ending in `streamlit.app`.

## Enable automatic email bot with GitHub Actions

The repository includes:

```text
.github/workflows/xau_signal_email.yml
```

This runs `python bot.py` every 15 minutes.

Add these GitHub repository secrets:

- `SMTP_HOST` = `smtp.gmail.com`
- `SMTP_PORT` = `587`
- `SMTP_USER` = your sender Gmail
- `SMTP_PASSWORD` = Gmail app password
- `EMAIL_TO` = `calich88@gmail.com`
- `DEFAULT_SYMBOL` = `GC=F` or `XAUUSD=X`
- `MIN_SCORE_TO_EMAIL` = `80`
- `SEND_NO_TRADE_EMAIL` = `false`

If `SEND_NO_TRADE_EMAIL=false`, the bot only emails when it finds a valid LONG/SHORT candidate. If you want every report, set it to `true`.

## Recommended improvements for real trading

For more accurate scalping, replace `yfinance` with a broker or market-data API, such as:

- OANDA
- FXCM
- Twelve Data
- Polygon
- Alpha Vantage
- MetaTrader 5 local bridge

Then update `safe_download()` in `signal_engine.py`.

## Risk rule

Use max **0.5–1% capital per trade**. Avoid trading around high-impact news unless your strategy is explicitly designed for news volatility.
