# Delta Exchange India — Auto Trading Bot

**Strategy:** Supertrend + RSI + EMA + ATR-based Dynamic Stop Loss  
**Assets:** BTCUSD, ETHUSD, SOLUSD (configurable)  
**Deploy:** Render / Railway (24/7 Worker)

---

## Setup Steps

### 1. Delta Exchange API Key తీసుకోండి

1. [india.delta.exchange](https://india.delta.exchange) → Login
2. Settings → API Management → Create API Key
3. Permissions: **Read Data ✅ + Trading ✅** enable చెయ్యండి
4. IP Whitelist: Render deploy అయిన తర్వాత Render IP add చెయ్యండి

### 2. Product IDs Confirm చెయ్యండి

Browser లో open చెయ్యండి:
```
https://api.india.delta.exchange/v2/products
```
Search for: BTCUSD, ETHUSD, SOLUSD — `id` field నోట్ చెయ్యండి.

### 3. Testnet తో మొదలు పెట్టండి (Recommended)

```bash
# testnet.delta.exchange లో account చేసుకోండి
# .env లో TESTNET=true పెట్టండి
```

---

## Render Deploy

### Step 1: GitHub కి push చెయ్యండి
```
delta-bot/
├── bot.py
├── delta_client.py
├── strategy.py
├── risk_manager.py
├── requirements.txt
└── render.yaml
```

### Step 2: Render.com లో
1. New → **Background Worker** (Worker, not Web Service!)
2. Connect GitHub repo
3. Build: `pip install -r requirements.txt`
4. Start: `python bot.py`
5. Environment Variables set చెయ్యండి (render.yaml లో list ఉంది)

### Step 3: Render IP తీసుకోండి
Render dashboard → Service → Outbound IPs → Delta Exchange API key లో whitelist చెయ్యండి

---

## Railway Deploy

```bash
# railway.toml
[build]
builder = "NIXPACKS"

[deploy]
startCommand = "python bot.py"
```

Environment Variables → Add చెయ్యండి (.env.example చూడండి)

---

## Risk Settings

| Setting | Default | Meaning |
|---------|---------|---------|
| RISK_PER_TRADE_PCT | 1% | Wallet లో 1% per trade risk |
| MAX_DAILY_LOSS_PCT | 5% | Daily -5% అయితే trading stop |
| MAX_POSITIONS | 3 | Max 3 trades same time |
| MAX_LEVERAGE | 5 | 5x కంటే ఎక్కువ వాడదు |

---

## Strategy Logic

```
BUY signal when:
  ✅ Supertrend turns Bullish (flip up)
  ✅ EMA20 > EMA50 (uptrend)
  ✅ RSI < 65 (not overbought)

SELL signal when:
  ✅ Supertrend turns Bearish (flip down)
  ✅ EMA20 < EMA50 (downtrend)
  ✅ RSI > 35 (not oversold)

Stop Loss  = ATR × 1.5 (dynamic, capped 0.5%–3%)
Take Profit = ATR × 3.0 (dynamic, capped 1%–6%)
Risk:Reward = 1:2 minimum
```

---

## ⚠️ Disclaimer
Trading involves financial risk. Testnet తో test చేసిన తర్వాతే live trading పెట్టండి.
