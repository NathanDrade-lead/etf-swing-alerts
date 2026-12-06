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
TARGET_QUANTILE = 0.25
MIN_DAYS_BETWEEN = 5


def build_report():
    today = datetime.today()
    ytd_start = pd.Timestamp(year=today.year, month=1, day=1)
    start_date = (ytd_start - pd.DateOffset(months=6)).strftime("%Y-%m-%d")

    lines = [
        f"Cash **€{MY_CASH:.0f}**\n"
    ]
    urgent_alerts = []

    for t in TICKERS:
        df = yf.download(t, start=start_date, interval="1d", progress=False)
        if df.empty or "Close" not in df:
            lines.append(f"**{t}**: Data unavailable\n")
            continue

        closes = df["Close"].squeeze().dropna()
        prices = closes.values
        current_price = float(prices[-1])
        prev_price = float(prices[-2]) if len(prices) >= 2 else current_price
        day_chg = ((current_price - prev_price) / prev_price) * 100 if prev_price else 0.0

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
        holdings_val = shares * current_price

        if shares > 0 and current_price >= sell_high:
            action = f"SELL NOW: **{shares} sh @ €{sell_high:.2f}**"
            urgent_alerts.append(f"{t} SELL")
        elif shares > 0:
            action = f"SELL LIMIT: **{shares} sh @ €{sell_high:.2f}**"
        elif cash >= MIN_ORDER_EUR:
            est_shares = int(cash // buy_low)
            fee = 0.0 if (est_shares * buy_low) >= 250.0 else FEE_PER_ORDER
            final_shares = int((cash - fee) // buy_low)
            if current_price <= buy_low and final_shares >= 1:
                action = f"BUY NOW: **{final_shares} sh @ €{buy_low:.2f}**"
                urgent_alerts.append(f"{t} BUY")
            elif final_shares >= 1:
                action = f"BUY LIMIT: **{final_shares} sh @ €{buy_low:.2f}**"
            else:
                action = f"WAIT: €{cash:.2f} < 1 sh"
        else:
            needed = MIN_ORDER_EUR - cash
            action = f"STACK: Need +€{needed:.2f}"

        lines.append(
            f"**{t}** ({int(WEIGHTS[t]*100)}%) | **€{current_price:.2f}** ({day_chg:+.1f}%)\n"
            f"• Buy **€{buy_low:.2f}** | Sell **€{sell_high:.2f}**\n"
            f"• Cash €{cash:.0f} | Sh {shares} (**€{holdings_val:.2f}**)\n"
            f"• {action}\n"
        )

    title = (
        f"ACTION: {', '.join(urgent_alerts)}"
        if urgent_alerts
        else f"ETF Check | {today.strftime('%d.%m.%y')}"
    )
    priority = "high" if urgent_alerts else "low"
    return title, "\n".join(lines).strip(), priority


def send_ntfy(title, body, priority="low"):
    slash = chr(47)
    raw_secret = os.environ["NTFY_TOPIC"].strip().rstrip(slash)
    topic = raw_secret.split(slash)[-1]
    target_url = f"https:{slash}{slash}ntfy.sh{slash}{topic}"

    resp = requests.post(
        target_url,
        data=body.encode("utf-8"),
        headers={
            "Title": title.encode("ascii", "ignore").decode("ascii"),
            "Priority": priority,
            "Tags": "rotating_light" if priority == "high" else "chart_with_upwards_trend",
            "Markdown": "yes",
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
