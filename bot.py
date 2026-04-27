"""
Scheduled email bot.
Run locally:
    python bot.py

Run on GitHub Actions:
    Add repository secrets first:
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, EMAIL_TO, DEFAULT_SYMBOL
"""
from __future__ import annotations

import os
from signal_engine import build_trade_plan, result_to_markdown
from email_utils import send_email


def str_to_bool(x: str | None, default: bool = False) -> bool:
    if x is None:
        return default
    return str(x).strip().lower() in {"1", "true", "yes", "y", "on"}


def main() -> None:
    symbol = os.getenv("DEFAULT_SYMBOL", "GC=F")
    min_score = int(os.getenv("MIN_SCORE_TO_EMAIL", "80"))
    send_no_trade = str_to_bool(os.getenv("SEND_NO_TRADE_EMAIL"), default=False)
    manual_news_risk = os.getenv("MANUAL_NEWS_RISK", "Medium")

    result = build_trade_plan(symbol=symbol, manual_news_risk=manual_news_risk, min_score=min_score)
    body = result_to_markdown(result)

    should_send = result.decision != "KHÔNG TRADE" or send_no_trade
    print(body)
    print("\nShould send email:", should_send)

    if should_send:
        subject = f"XAU Signal: {result.decision} | Score {result.confluence_score}/100 | {result.timestamp_vn}"
        send_email(subject=subject, markdown_body=body)
        print("Email sent.")
    else:
        print("No trade signal. Email skipped. Set SEND_NO_TRADE_EMAIL=true to receive all reports.")


if __name__ == "__main__":
    main()
