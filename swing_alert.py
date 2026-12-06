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
        f"📅 {start_date} → {today.strftime('%d.%m.%Y')} | Pool: **€{MY_CASH:.2f}**\n"
    ]
    urgent_alerts = []

    for t in TICKERS:
        df = yf.download(t, start=start_date, interval="1d", progress=False)
        if df.empty or "Close" not in df:
            lines.append(f"**{t}**: ⚠️ Price data unavailable\n")
            continue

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

        # Calculate percentage distance to targets & net swing profit after fees
        dist_buy = ((buy_low - current_price) / current_price) * 100
        dist_sell = ((sell_high - current_price) / current_price) * 100

        if shares > 0 and current_price >= sell_high:
            gross = shares * current_price
            fee = 0.0 if gross >= 250.0 else FEE_PER_ORDER
            action = f"SELL NOW: **{shares} sh @ €{sell_high:.2f}** (Fee €{fee:.2f})"
            urgent_alerts.append(f"{t} SELL HIT")
            plan_shares = shares
        elif shares > 0:
            gross_target = shares * sell_high
            fee = 0.0 if gross_target >= 250.0 else FEE_PER_ORDER
            action = f"HOLD → Sell Limit **{shares} sh @ €{sell_high:.2f}** (Fee €{fee:.2f})"
            plan_shares = shares
        elif cash >= MIN_ORDER_EUR:
            est_shares = int(cash // buy_low)
            fee = 0.0 if (est_shares * buy_low) >= 250.0 else FEE_PER_ORDER
            final_shares = int((cash - fee) // buy_low)
            plan_shares = final_shares
            if current_price <= buy_low and final_shares >= 1:
                action = f"BUY NOW: **{final_shares} sh @ €{buy_low:.2f}** (Fee €{fee:.2f})"
                urgent_alerts.append(f"{t} BUY HIT")
            elif final_shares >= 1:
                action = f"SET BUY LIMIT: **{final_shares} sh @ €{buy_low:.2f}** (360d EIX)"
            else:
                action = f"WAIT: Bucket €{cash:.2f} too low for 1 sh"
        else:
            needed = MIN_ORDER_EUR - cash
            plan_shares = 0
            action = f"STACK CASH: Need +€{needed:.2f} for €{MIN_ORDER_EUR:.0f} min"

        # Estimate net profit of a full buy-low -> sell-high cycle
        if plan_shares > 0:
            buy_fee = 0.0 if (plan_shares * buy_low) >= 250.0 else FEE_PER_ORDER
            sell_fee = 0.0 if (plan_shares * sell_high) >= 250.0 else FEE_PER_ORDER
            net_profit = (plan_shares * (sell_high - buy_low)) - (buy_fee + sell_fee)
            profit_str = f"Est. Net Swing: **€{net_profit:+.2f}**"
        else:
            profit_str = "Est. Net Swing: —"

        status_icon = "🚨" if any(t in alert for alert in urgent_alerts) else "⏳"

        lines.append(
            f"**{t}** ({int(WEIGHTS[t]*100)}%) — Now: **€{current_price:.2f}**\n"
            f"• Buy: **€{buy_low:.2f}** ({dist_buy:+.1f}%) | Sell: **€{sell_high:.2f}** ({dist_sell:+.1f}%)\n"
            f"• Bucket: €{cash:.2f} | Sh: {shares} | {profit_str}\n"
            f"• {status_icon} {action}\n"
        )
    title = (
        f"ACTION: {', '.join(urgent_alerts)}"
        if urgent_alerts
        else f"ETF Swing Check | {today.strftime('%d.%m.%Y')}"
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
