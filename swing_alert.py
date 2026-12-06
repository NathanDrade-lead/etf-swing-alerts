import os
from datetime import datetime
import numpy as np
import pandas as pd
import requests
from scipy.signal import find_peaks
import yfinance as yf

# --- CONTROL PANEL: UPDATE THESE WHEN YOU DEPOSIT OR AN ORDER FILLS ---
TICKERS = ["BJL8.DE", "ASWJ.DE"]
WEIGHTS = {"BJL8.DE": 0.70, "ASWJ.DE": 0.30}  # Automatic 70/30 split
MY_CASH = 100.0                               # Total uninvested cash in Scalable (€)
MY_SHARES = {"BJL8.DE": 0, "ASWJ.DE": 0}      # Whole shares currently owned
MIN_ORDER_EUR = 0.0
FEE_PER_ORDER = 0.99
TARGET_QUANTILE = 0.30
MIN_DAYS_BETWEEN = 5


def build_report():
    today = datetime.today()
    ytd_start = pd.Timestamp(year=today.year, month=1, day=1)
    start_date = (ytd_start - pd.DateOffset(months=6)).strftime("%d.%m.%Y")

    lines = [
        f"Window: {start_date} to {today.strftime('%d.%m.%Y')}",
        f"Total Uninvested Cash: €{MY_CASH:.2f} (70/30 split)\n"
        ]
    
    urgent_alerts = []

    for t in TICKERS:
        df = yf.download(t, start=start_date, interval="1d", progress=False)
        closes = df["Close"].squeeze().dropna()
        prices = closes.values
        current_price = float(prices[-1])

        # Dynamic Sell High & Dynamic Buy Low from YTD + 6M peaks and troughs
        peak_idx, _ = find_peaks(prices, distance=MIN_DAYS_BETWEEN)
        trough_idx, _ = find_peaks(-prices, distance=MIN_DAYS_BETWEEN)

        raw_peaks = prices[peak_idx]
        raw_troughs = prices[trough_idx]

        high_cutoff = np.percentile(raw_peaks, (1 - TARGET_QUANTILE) * 100)
        low_cutoff = np.percentile(raw_troughs, TARGET_QUANTILE * 100)

        sell_high = float(np.mean(raw_peaks[raw_peaks >= high_cutoff]))
        buy_low = float(np.mean(raw_troughs[raw_troughs <= low_cutoff]))

        cash = MY_CASH * WEIGHTS.get(t, 0.5)
        shares = MY_SHARES.get(t, 0)

        if shares > 0 and current_price >= sell_high:
            gross = shares * current_price
            fee = 0.0 if gross >= 250.0 else FEE_PER_ORDER
            action = f"SELL NOW: {shares} sh @ €{sell_high:.2f} (Fee €{fee:.2f})"
            urgent_alerts.append(f"{t} SELL HIT")
        elif shares > 0:
            gross_target = shares * sell_high
            fee = 0.0 if gross_target >= 250.0 else FEE_PER_ORDER
            action = f"HOLD -> Sell Limit {shares} sh @ €{sell_high:.2f} (Est. Fee €{fee:.2f})"
        elif cash >= MIN_ORDER_EUR:
            est_shares = int(cash // buy_low)
            fee = 0.0 if (est_shares * buy_low) >= 250.0 else FEE_PER_ORDER
            final_shares = int((cash - fee) // buy_low)
            if current_price <= buy_low and final_shares >= 1:
                action = f"BUY NOW: {final_shares} sh @ €{buy_low:.2f} (Fee €{fee:.2f})"
                urgent_alerts.append(f"{t} BUY HIT")
            elif final_shares >= 1:
                action = f"SET BUY LIMIT: {final_shares} sh @ €{buy_low:.2f} (360d EIX)"
            else:
                action = f"WAIT: Allocated €{cash:.2f} too low for 1 sh"
        else:
            needed = MIN_ORDER_EUR - cash
            action = f"STACK CASH: Need +€{needed:.2f} in bucket for €{MIN_ORDER_EUR:.0f} min"

        lines.append(
            f"{t} ({int(WEIGHTS[t]*100)}%): €{current_price:.2f} (Buy €{buy_low:.2f} / Sell €{sell_high:.2f})\n"
            f"  Bucket Cash €{cash:.2f} | Sh {shares}\n"
            f"  -> {action}\n"
        )

    title = (
        f"ACTION: {', '.join(urgent_alerts)}"
        if urgent_alerts
        else f"ETF Swing Check ({today.strftime('%d.%m.%Y')})"
    )
    priority = "high" if urgent_alerts else "default"
    return title, "\n".join(lines).strip(), priority


def send_ntfy(title, body, priority="default"):
    slash = chr(47)
    raw_secret = os.environ["NTFY_TOPIC"].strip().rstrip(slash)
    topic = raw_secret.split(slash)[-1]
    target_url = f"https:{slash}{slash}ntfy.sh{slash}{topic}"

    resp = requests.post(
        target_url,
        data=body.encode("utf-8"),
        headers={
            "Title": title,
            "Priority": priority,
            "Tags": "chart_with_upwards_trend",
        },
        timeout=15,
    )
    resp.raise_for_status()
    print("Notification sent successfully!")


if __name__ == "__main__":
    title, msg, prio = build_report()
    print(title)
    print(msg)
    send_ntfy(title, msg, prio)
