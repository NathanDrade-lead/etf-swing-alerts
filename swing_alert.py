import os
import smtplib
from datetime import datetime
from email.message import EmailMessage
import numpy as np
import pandas as pd
from scipy.signal import find_peaks
import yfinance as yf

# --- UPDATE THESE BALANCES WHENEVER YOU DEPOSIT OR AN ORDER FILLS ---
TICKERS = ["BJL8.DE", "ASWJ.DE"]
MY_CASH = {"BJL8.DE": 7.45, "ASWJ.DE": 5.05}  # Leftover cash after initial €100 orders
MY_SHARES = {"BJL8.DE": 0, "ASWJ.DE": 0}       # Update once your Buy Limit orders fill
MIN_ORDER_EUR = 100.0
FEE_PER_ORDER = 0.99
TARGET_QUANTILE = 0.25
MIN_DAYS_BETWEEN = 5


def build_email_report():
    today = datetime.today()
    ytd_start = pd.Timestamp(year=today.year, month=1, day=1)
    start_date = (ytd_start - pd.DateOffset(months=6)).strftime("%Y-%m-%d")

    lines = [
        f"ETF HYBRID SWING REPORT — {today.strftime('%Y-%m-%d')}",
        f"Data Window: {start_date} to {today.strftime('%Y-%m-%d')}\n",
        "-" * 55
    ]

    urgent_alerts = []

    for t in TICKERS:
        df = yf.download(t, start=start_date, interval="1d", progress=False)
        closes = df["Close"].squeeze().dropna()
        prices = closes.values
        current_price = float(prices[-1])

        peak_idx, _ = find_peaks(prices, distance=MIN_DAYS_BETWEEN)
        trough_idx, _ = find_peaks(-prices, distance=MIN_DAYS_BETWEEN)

        raw_peaks = prices[peak_idx]
        raw_troughs = prices[trough_idx]

        high_cutoff = np.percentile(raw_peaks, (1 - TARGET_QUANTILE) * 100)
        low_cutoff = np.percentile(raw_troughs, TARGET_QUANTILE * 100)

        sell_high = float(np.mean(raw_peaks[raw_peaks >= high_cutoff]))
        buy_low = float(np.mean(raw_troughs[raw_troughs <= low_cutoff]))

        cash = MY_CASH.get(t, 0.0)
        shares = MY_SHARES.get(t, 0)

        if shares > 0 and current_price >= sell_high:
            gross = shares * current_price
            fee = 0.0 if gross >= 250.0 else FEE_PER_ORDER
            action = f"SELL NOW: {shares} shares @ Limit €{sell_high:.2f} (Est. Fee: €{fee:.2f})"
            urgent_alerts.append(f"{t}: SELL ZONE HIT (€{current_price:.2f})")
        elif shares > 0:
            gross_target = shares * sell_high
            fee = 0.0 if gross_target >= 250.0 else FEE_PER_ORDER
            action = f"HOLD & KEEP SELL LIMIT: {shares} shares @ €{sell_high:.2f} (Est. Fee: €{fee:.2f})"
        elif cash >= MIN_ORDER_EUR:
            est_shares = int(cash // buy_low)
            fee = 0.0 if (est_shares * buy_low) >= 250.0 else FEE_PER_ORDER
            final_shares = int((cash - fee) // buy_low)
            if current_price <= buy_low and final_shares >= 1:
                action = f"BUY NOW: {final_shares} shares @ Limit €{buy_low:.2f} (Fee: €{fee:.2f})"
                urgent_alerts.append(f"{t}: BUY ZONE HIT (€{current_price:.2f})")
            elif final_shares >= 1:
                action = f"PLACE BUY LIMIT: {final_shares} shares @ €{buy_low:.2f} (360d EIX)"
            else:
                action = f"WAIT: Cash (€{cash:.2f}) insufficient for 1 share + fee"
        else:
            needed = MIN_ORDER_EUR - cash
            action = f"WAIT / STACK CASH: Need +€{needed:.2f} to reach €{MIN_ORDER_EUR:.0f} min"

        lines.extend([
            f"ETF: {t}",
            f"  Live Price:   €{current_price:.2f}",
            f"  Buy Limit:    €{buy_low:.2f}   |   Sell Limit: €{sell_high:.2f}",
            f"  My Cash:      €{cash:.2f}   |   My Shares:  {shares}",
            f"  ACTION:       {action}",
            "-" * 55
        ])

    subject_prefix = "ACTION NEEDED: " if urgent_alerts else "Weekly ETF Check: "
    subject = f"{subject_prefix}BJL8.DE & ASWJ.DE ({today.strftime('%Y-%m-%d')})"
    body = "\n".join(lines)
    return subject, body


def send_email(subject, body):
    sender = os.environ["EMAIL_USER"]
    app_password = os.environ["EMAIL_PASS"]

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = sender
    msg.set_content(body)

    with smtplib.SMTP_SSL("https://gmail.com", 465) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(msg)


if __name__ == "__main__":
    subj, report = build_email_report()
    print(report)
    send_email(subj, report)
