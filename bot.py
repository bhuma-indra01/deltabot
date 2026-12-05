"""
Delta Exchange India — Full Automation Trading Bot
Strategy  : Supertrend + RSI + EMA + ATR Stop-Loss
Assets    : Multiple (configurable)
Deploy    : Render / Railway (24/7)
"""

import os
import time
import pandas as pd
from dotenv import load_dotenv
from colorama import Fore, Style, init

from delta_client import DeltaClient
from strategy import generate_signal
from risk_manager import RiskManager

load_dotenv()
init(autoreset=True)

# ── Config ────────────────────────────────────────────────────────
API_KEY    = os.getenv("DELTA_API_KEY", "")
API_SECRET = os.getenv("DELTA_API_SECRET", "")
TESTNET    = os.getenv("TESTNET", "false").lower() == "true"

# Assets to trade — symbol: product_id mapping
# Find product_id from: GET /v2/products (filter by symbol)
ASSETS = {
    "BTCUSD":  int(os.getenv("BTCUSD_PRODUCT_ID", "27")),
    "ETHUSD":  int(os.getenv("ETHUSD_PRODUCT_ID", "3136")),
    "SOLUSD":  int(os.getenv("SOLUSD_PRODUCT_ID", "14")),
}

CANDLE_INTERVAL   = os.getenv("CANDLE_INTERVAL", "5")       # 5-min candles
LOOP_SLEEP_SEC    = int(os.getenv("LOOP_SLEEP_SEC", "300")) # check every 5 min
RISK_PER_TRADE    = float(os.getenv("RISK_PER_TRADE_PCT", "1.0"))
MAX_DAILY_LOSS    = float(os.getenv("MAX_DAILY_LOSS_PCT", "5.0"))
MAX_POSITIONS     = int(os.getenv("MAX_POSITIONS", "3"))
MAX_LEVERAGE      = int(os.getenv("MAX_LEVERAGE", "5"))

# ── Init ──────────────────────────────────────────────────────────
client = DeltaClient(API_KEY, API_SECRET, testnet=TESTNET)
risk   = RiskManager(RISK_PER_TRADE, MAX_DAILY_LOSS, MAX_POSITIONS, MAX_LEVERAGE)

# Track open positions locally {symbol: {side, size, entry, sl, tp, product_id}}
open_trades: dict = {}


# ── Helpers ───────────────────────────────────────────────────────
def banner():
    print(f"""
{Fore.CYAN}╔══════════════════════════════════════════════╗
║   DELTA EXCHANGE INDIA — AUTO TRADING BOT    ║
║   Strategy : Supertrend + RSI + ATR-SL       ║
║   Mode     : {'TESTNET' if TESTNET else 'LIVE  '}                        ║
║   Assets   : {', '.join(ASSETS.keys())}{'  ' * (3 - len(ASSETS))}              ║
╚══════════════════════════════════════════════╝{Style.RESET_ALL}
""")


def get_wallet_balance() -> float:
    try:
        resp = client.get_wallet()
        balances = resp.get("result", [])
        for b in balances:
            if b.get("asset_symbol") == "USDT":
                return float(b.get("available_balance", 0))
        return 0.0
    except Exception as e:
        client.log(f"Wallet fetch error: {e}", "ERROR")
        return 0.0


def fetch_candles_df(symbol: str) -> pd.DataFrame | None:
    try:
        resp = client.get_candles(symbol, CANDLE_INTERVAL, limit=120)
        candles = resp.get("result", [])
        if not candles:
            return None
        df = pd.DataFrame(candles, columns=["time", "open", "high", "low", "close", "volume"])
        df = df.astype({"open": float, "high": float, "low": float,
                        "close": float, "volume": float})
        return df.sort_values("time").reset_index(drop=True)
    except Exception as e:
        client.log(f"Candle fetch error [{symbol}]: {e}", "ERROR")
        return None


def get_open_position_count() -> int:
    try:
        resp = client.get_positions()
        positions = resp.get("result", [])
        return sum(1 for p in positions if float(p.get("size", 0)) != 0)
    except:
        return len(open_trades)


def enter_trade(symbol: str, product_id: int, signal: dict, wallet: float):
    side = "buy" if signal["signal"] == "BUY" else "sell"
    price = signal["price"]
    sl_pct = signal["sl_pct"]
    tp_pct = signal["tp_pct"]

    # Position sizing
    size = risk.calc_contracts(wallet, price, sl_pct)

    # SL / TP prices
    if side == "buy":
        sl_price = round(price * (1 - sl_pct / 100), 2)
        tp_price = round(price * (1 + tp_pct / 100), 2)
    else:
        sl_price = round(price * (1 + sl_pct / 100), 2)
        tp_price = round(price * (1 - tp_pct / 100), 2)

    client.log(f"[{symbol}] {signal['signal']} | Price:{price} | Size:{size} | "
               f"SL:{sl_price} | TP:{tp_price} | RSI:{signal['rsi']}", "SUCCESS")

    try:
        resp = client.place_bracket_order(
            product_id=product_id,
            side=side,
            size=size,
            entry_price=price,
            take_profit=tp_price,
            stop_loss=sl_price
        )
        if resp.get("success"):
            open_trades[symbol] = {
                "side": side, "size": size, "entry": price,
                "sl": sl_price, "tp": tp_price, "product_id": product_id,
                "order_id": resp["result"].get("id"),
            }
            client.log(f"[{symbol}] Order placed ✓ ID:{resp['result'].get('id')}", "SUCCESS")
        else:
            client.log(f"[{symbol}] Order failed: {resp}", "ERROR")
    except Exception as e:
        client.log(f"[{symbol}] Order exception: {e}", "ERROR")


def check_exit_conditions(symbol: str, trade: dict, current_price: float):
    """Manual SL/TP check as fallback (bracket order handles it on exchange side)"""
    side = trade["side"]
    if side == "buy":
        if current_price <= trade["sl"]:
            client.log(f"[{symbol}] SL triggered at {current_price}", "WARNING")
            close_trade(symbol, trade)
        elif current_price >= trade["tp"]:
            client.log(f"[{symbol}] TP hit at {current_price}", "SUCCESS")
            close_trade(symbol, trade)
    else:
        if current_price >= trade["sl"]:
            client.log(f"[{symbol}] SL triggered at {current_price}", "WARNING")
            close_trade(symbol, trade)
        elif current_price <= trade["tp"]:
            client.log(f"[{symbol}] TP hit at {current_price}", "SUCCESS")
            close_trade(symbol, trade)


def close_trade(symbol: str, trade: dict):
    try:
        resp = client.close_position(trade["product_id"], trade["size"], trade["side"])
        if resp.get("success"):
            pnl = estimate_pnl(trade)
            risk.record_trade_pnl(pnl, get_wallet_balance())
            client.log(f"[{symbol}] Position closed | Est PnL: {pnl:+.2f} USDT", "INFO")
            open_trades.pop(symbol, None)
        else:
            client.log(f"[{symbol}] Close failed: {resp}", "ERROR")
    except Exception as e:
        client.log(f"[{symbol}] Close exception: {e}", "ERROR")


def estimate_pnl(trade: dict) -> float:
    """Rough PnL estimate — exchange will show actual"""
    return 0.0  # Exchange-side bracket handles exact PnL


def print_status(wallet: float):
    print(f"\n{Fore.CYAN}{'─'*55}")
    print(f"  Wallet     : ${wallet:.2f} USDT")
    print(f"  Daily PnL  : {'+' if risk.daily_pnl >= 0 else ''}{risk.daily_pnl:.4f} USDT")
    print(f"  Trades/day : {risk.trades_today}")
    print(f"  Open trades: {list(open_trades.keys()) or 'None'}")
    print(f"  Time (UTC) : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'─'*55}{Style.RESET_ALL}\n")


# ── Main Loop ─────────────────────────────────────────────────────
def main():
    banner()

    if not API_KEY or not API_SECRET:
        print(f"{Fore.RED}[ERROR] Set DELTA_API_KEY and DELTA_API_SECRET in .env{Style.RESET_ALL}")
        return

    client.log("Bot starting...", "INFO")

    while True:
        try:
            wallet = get_wallet_balance()
            open_pos_count = get_open_position_count()
            print_status(wallet)

            # ── Check daily loss limit ───────────────────────────
            can, reason = risk.can_trade(open_pos_count, wallet)
            if not can and open_pos_count >= risk.max_positions:
                client.log(f"Skipping new entries: {reason}", "WARNING")

            # ── Scan each asset ──────────────────────────────────
            for symbol, product_id in ASSETS.items():
                df = fetch_candles_df(symbol)
                if df is None or len(df) < 60:
                    client.log(f"[{symbol}] Insufficient candle data, skipping", "WARNING")
                    continue

                sig = generate_signal(df)
                client.log(f"[{symbol}] Signal:{sig['signal']} RSI:{sig.get('rsi','?')} "
                           f"ST:{'▲' if sig.get('supertrend_bull') else '▼'} "
                           f"Price:{sig.get('price','?')}", "INFO")

                # Check exit on existing trades
                if symbol in open_trades:
                    check_exit_conditions(symbol, open_trades[symbol], sig["price"])
                    continue

                # Enter new trade
                if sig["signal"] in ("BUY", "SELL"):
                    can, reason = risk.can_trade(get_open_position_count(), wallet)
                    if can:
                        enter_trade(symbol, product_id, sig, wallet)
                    else:
                        client.log(f"[{symbol}] Cannot trade: {reason}", "WARNING")

            # ── Wait for next candle ─────────────────────────────
            client.log(f"Sleeping {LOOP_SLEEP_SEC}s until next scan...", "INFO")
            time.sleep(LOOP_SLEEP_SEC)

        except KeyboardInterrupt:
            client.log("Bot stopped by user.", "WARNING")
            break
        except Exception as e:
            client.log(f"Main loop error: {e}", "ERROR")
            time.sleep(30)


if __name__ == "__main__":
    main()
