"""
Risk Manager
- Max risk per trade: configurable % of wallet
- Max daily loss: stop trading if breached
- Max concurrent positions: configurable
- Leverage cap
"""
import json
import os
import time
from datetime import datetime


RISK_STATE_FILE = "risk_state.json"


class RiskManager:
    def __init__(self,
                 risk_per_trade_pct: float = 1.0,    # % of wallet per trade
                 max_daily_loss_pct: float = 5.0,    # stop if daily loss > this %
                 max_positions: int = 3,
                 max_leverage: int = 5):
        self.risk_per_trade_pct = risk_per_trade_pct
        self.max_daily_loss_pct = max_daily_loss_pct
        self.max_positions = max_positions
        self.max_leverage = max_leverage
        self._state = self._load_state()

    # ── Persistence ──────────────────────────────────────────────
    def _load_state(self) -> dict:
        today = datetime.utcnow().strftime("%Y-%m-%d")
        if os.path.exists(RISK_STATE_FILE):
            with open(RISK_STATE_FILE) as f:
                state = json.load(f)
            if state.get("date") == today:
                return state
        return {"date": today, "daily_pnl": 0.0, "trades_today": 0}

    def _save_state(self):
        with open(RISK_STATE_FILE, "w") as f:
            json.dump(self._state, f)

    def record_trade_pnl(self, pnl_usd: float, wallet_usd: float):
        self._state["daily_pnl"] += pnl_usd
        self._state["trades_today"] += 1
        self._save_state()

    # ── Checks ───────────────────────────────────────────────────
    def daily_loss_breached(self, wallet_usd: float) -> bool:
        loss_pct = (self._state["daily_pnl"] / wallet_usd) * 100 if wallet_usd else 0
        return loss_pct <= -self.max_daily_loss_pct

    def can_trade(self, open_positions: int, wallet_usd: float) -> tuple[bool, str]:
        if self.daily_loss_breached(wallet_usd):
            return False, f"Daily loss limit hit ({self.max_daily_loss_pct}%)"
        if open_positions >= self.max_positions:
            return False, f"Max positions ({self.max_positions}) reached"
        if wallet_usd < 10:
            return False, "Wallet too low (<$10)"
        return True, "OK"

    # ── Position sizing ───────────────────────────────────────────
    def calc_contracts(self, wallet_usd: float, price: float,
                       sl_pct: float, contract_value: float = 1.0) -> int:
        """
        Risk $ = wallet * risk_per_trade_pct / 100
        Contracts = Risk$ / (price * sl_pct/100 * contract_value)
        """
        risk_usd = wallet_usd * (self.risk_per_trade_pct / 100)
        sl_usd_per_contract = price * (sl_pct / 100) * contract_value
        if sl_usd_per_contract <= 0:
            return 1
        contracts = int(risk_usd / sl_usd_per_contract)
        return max(1, contracts)

    @property
    def daily_pnl(self):
        return round(self._state["daily_pnl"], 4)

    @property
    def trades_today(self):
        return self._state["trades_today"]
