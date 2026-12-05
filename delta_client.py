import hashlib
import hmac
import time
import requests
from colorama import Fore, Style, init

init(autoreset=True)

BASE_URL = "https://api.india.delta.exchange"
TESTNET_URL = "https://cdn-ind.testnet.deltaex.org"


class DeltaClient:
    def __init__(self, api_key: str, api_secret: str, testnet: bool = False):
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = TESTNET_URL if testnet else BASE_URL
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json", "Content-Type": "application/json"})

    def _sign(self, method: str, path: str, query: str = "", body: str = "") -> dict:
        timestamp = str(int(time.time()))
        message = method + timestamp + path + query + body
        signature = hmac.new(
            self.api_secret.encode(), message.encode(), hashlib.sha256
        ).hexdigest()
        return {
            "api-key": self.api_key,
            "timestamp": timestamp,
            "signature": signature,
        }

    def _get(self, path: str, params: dict = None, auth: bool = False) -> dict:
        query = ""
        if params:
            query = "?" + "&".join(f"{k}={v}" for k, v in params.items())
        headers = self._sign("GET", path, query) if auth else {}
        resp = self.session.get(self.base_url + path + query, headers=headers)
        return resp.json()

    def _post(self, path: str, body: dict) -> dict:
        import json
        body_str = json.dumps(body, separators=(",", ":"))
        headers = self._sign("POST", path, "", body_str)
        resp = self.session.post(self.base_url + path, headers=headers, data=body_str)
        return resp.json()

    def _delete(self, path: str, body: dict) -> dict:
        import json
        body_str = json.dumps(body, separators=(",", ":"))
        headers = self._sign("DELETE", path, "", body_str)
        resp = self.session.delete(self.base_url + path, headers=headers, data=body_str)
        return resp.json()

    # ── Market Data ──────────────────────────────────────────────
    def get_products(self):
        return self._get("/v2/products")

    def get_ticker(self, symbol: str):
        return self._get("/v2/tickers", {"symbol": symbol})

    def get_candles(self, symbol: str, resolution: str = "5", limit: int = 100):
        """resolution: 1, 5, 15, 60, D"""
        now = int(time.time())
        start = now - (limit * int(resolution) * 60 if resolution != "D" else limit * 86400)
        return self._get("/v2/history/candles", {
            "symbol": symbol,
            "resolution": resolution,
            "start": start,
            "end": now
        })

    def get_orderbook(self, symbol: str):
        return self._get("/v2/l2orderbook", {"symbol": symbol})

    # ── Account ──────────────────────────────────────────────────
    def get_wallet(self):
        return self._get("/v2/wallet/balances", auth=True)

    def get_positions(self):
        return self._get("/v2/positions/margined", auth=True)

    def get_open_orders(self, symbol: str = None):
        params = {}
        if symbol:
            params["product_symbol"] = symbol
        return self._get("/v2/orders", params, auth=True)

    # ── Trading ──────────────────────────────────────────────────
    def place_order(self, product_id: int, side: str, size: int,
                    order_type: str = "market_order", limit_price: float = None,
                    stop_price: float = None, reduce_only: bool = False) -> dict:
        body = {
            "product_id": product_id,
            "side": side,          # "buy" | "sell"
            "size": size,
            "order_type": order_type,
            "reduce_only": reduce_only,
        }
        if limit_price:
            body["limit_price"] = str(limit_price)
        if stop_price:
            body["stop_price"] = str(stop_price)
        return self._post("/v2/orders", body)

    def place_bracket_order(self, product_id: int, side: str, size: int,
                             entry_price: float, take_profit: float, stop_loss: float) -> dict:
        body = {
            "product_id": product_id,
            "side": side,
            "size": size,
            "order_type": "limit_order",
            "limit_price": str(entry_price),
            "bracket_order": {
                "take_profit_price": str(take_profit),
                "stop_loss_price": str(stop_loss),
            }
        }
        return self._post("/v2/orders", body)

    def cancel_order(self, order_id: int, product_id: int) -> dict:
        return self._delete("/v2/orders", {"id": order_id, "product_id": product_id})

    def cancel_all_orders(self, product_id: int) -> dict:
        return self._delete("/v2/orders/all", {"product_id": product_id})

    def close_position(self, product_id: int, size: int, side: str) -> dict:
        """Close position with market order"""
        close_side = "sell" if side == "buy" else "buy"
        return self.place_order(product_id, close_side, size,
                                order_type="market_order", reduce_only=True)

    def log(self, msg: str, level: str = "INFO"):
        colors = {"INFO": Fore.CYAN, "SUCCESS": Fore.GREEN,
                  "WARNING": Fore.YELLOW, "ERROR": Fore.RED}
        c = colors.get(level, Fore.WHITE)
        print(f"{c}[{level}] {time.strftime('%H:%M:%S')} | {msg}{Style.RESET_ALL}")
