import requests
import pandas as pd
import time


class BinanceREST:
    BASE = "https://fapi.binance.com"

    def __init__(self):
        self._symbols = None

    def symbols_all(self):
        if self._symbols is None:
            info = requests.get(self.BASE + "/fapi/v1/exchangeInfo", timeout=10).json()
            self._symbols = [s["symbol"] for s in info["symbols"] if s.get("contractType") == "PERPETUAL" and s.get("quoteAsset") == "USDT"]
        return self._symbols

    def ticker(self, symbol: str):
        try:
            r = requests.get(self.BASE + "/fapi/v1/ticker/bookTicker", params={"symbol": symbol}, timeout=10).json()
            last = requests.get(self.BASE + "/fapi/v1/ticker/price", params={"symbol": symbol}, timeout=10).json()
            return {"bid": float(r.get("bidPrice", 0) or 0), "ask": float(r.get("askPrice", 0) or 0), "last": float(last.get("price", 0) or 0)}
        except Exception:
            return None

    def klines(self, symbol: str, interval: str, limit: int = 300):
        # interval: "15m", "1h"
        url = self.BASE + "/fapi/v1/klines"
        while True:
            try:
                data = requests.get(url, params={"symbol": symbol, "interval": interval, "limit": limit}, timeout=10).json()
                cols = ["open_time","open","high","low","close","volume","close_time","qav","trades","taker_base","taker_quote","ignore"]
                df = pd.DataFrame(data, columns=cols)
                for col in ["open","high","low","close","volume"]:
                    df[col] = df[col].astype(float)
                df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
                df.set_index("open_time", inplace=True)
                return df[["open","high","low","close","volume"]]
            except Exception:
                time.sleep(1)
                continue
