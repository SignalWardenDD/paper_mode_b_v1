from .utils import bps_to_mult

class PaperBroker:
    def __init__(self, exchange, portfolio, costs):
        self.ex = exchange
        self.portfolio = portfolio
        self.costs = costs

    def sim_place_order(self, sym: str, side: str, group: str):
        # Simplified: fill at mid * entry_slip
        book = self.ex.ticker(sym)
        if not book:
            return None, 0.0, 0.0
        mid = 0.5 * (book["bid"] + book["ask"]) if book["bid"] and book["ask"] else book["last"]
        px = mid * bps_to_mult(self.costs["slip_entry_bps"])
        # compute qty and fees
        size_usdt = self.portfolio.sizing["notional_usdt"]
        qty = size_usdt / px
        open_fee = (px * qty) * self.costs["fee_open"]
        return px, qty, open_fee

    def current_price(self, sym: str):
        book = self.ex.ticker(sym)
        if not book:
            return None
        mid = 0.5 * (book["bid"] + book["ask"]) if book["bid"] and book["ask"] else book["last"]
        return mid * bps_to_mult(self.costs["slip_exit_bps"])  # valuation

    def last_trade(self, sym: str):
        book = self.ex.ticker(sym)
        return book and book.get("last") or None

    def commission_roundtrip_estimate(self, notional: float):
        return notional * (self.costs["fee_open"] + self.costs["fee_close"])  # round-trip approx