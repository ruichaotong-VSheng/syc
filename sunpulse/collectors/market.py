"""加密主流币种与波场生态行情快照采集器（BTC / ETH / TRX）。

用于与孙宇晨言论时间线对照。采用多源自动降级：
CoinGecko -> Binance -> CryptoCompare -> Kraken
"""

from __future__ import annotations

from sunpulse.http_client import HttpClient
from sunpulse.models import MarketAssetQuote


class MarketSnapshotCollector:
    def __init__(self, http: HttpClient) -> None:
        self.http = http

    def fetch(self) -> tuple[list[MarketAssetQuote], str]:
        for name, fn in (
            ("Gate.io", self._from_gateio),
            ("CoinGecko", self._from_coingecko),
            ("Binance", self._from_binance),
            ("CryptoCompare", self._from_cryptocompare),
            ("Kraken", self._from_kraken),
        ):
            try:
                quotes = fn()
                if quotes:
                    return quotes, name
            except Exception:
                continue
        return [], "unavailable"

    def _from_gateio(self) -> list[MarketAssetQuote]:
        quotes: list[MarketAssetQuote] = []
        for sym in ("BTC", "ETH", "TRX", "HTX"):
            url = f"https://api.gateio.ws/api/v4/spot/tickers?currency_pair={sym}_USDT"
            rows = self.http.get_json(url)
            if rows and isinstance(rows, list):
                r = rows[0]
                quotes.append(
                    MarketAssetQuote(
                        symbol=sym,
                        price_usd=float(r["last"]),
                        change_24h_pct=round(float(r.get("change_percentage", 0.0)), 2),
                        source="Gate.io",
                    )
                )
        return quotes

    def _from_coingecko(self) -> list[MarketAssetQuote]:
        url = (
            "https://api.coingecko.com/api/v3/simple/price"
            "?ids=bitcoin,ethereum,tron&vs_currencies=usd&include_24hr_change=true"
        )
        data = self.http.get_json(url)
        mapping = [("BTC", "bitcoin"), ("ETH", "ethereum"), ("TRX", "tron")]
        quotes: list[MarketAssetQuote] = []
        for sym, cid in mapping:
            if cid in data and "usd" in data[cid]:
                quotes.append(
                    MarketAssetQuote(
                        symbol=sym,
                        price_usd=float(data[cid]["usd"]),
                        change_24h_pct=round(float(data[cid].get("usd_24h_change", 0.0)), 2),
                        source="CoinGecko",
                    )
                )
        return quotes

    def _from_binance(self) -> list[MarketAssetQuote]:
        url = 'https://api.binance.com/api/v3/ticker/24hr?symbols=%5B%22BTCUSDT%22,%22ETHUSDT%22,%22TRXUSDT%22%5D'
        data = self.http.get_json(url)
        quotes: list[MarketAssetQuote] = []
        for row in data:
            sym = row["symbol"].replace("USDT", "")
            quotes.append(
                MarketAssetQuote(
                    symbol=sym,
                    price_usd=float(row["lastPrice"]),
                    change_24h_pct=round(float(row["priceChangePercent"]), 2),
                    source="Binance",
                )
            )
        return quotes

    def _from_cryptocompare(self) -> list[MarketAssetQuote]:
        url = "https://min-api.cryptocompare.com/data/pricemultifull?fsyms=BTC,ETH,TRX&tsyms=USD"
        data = self.http.get_json(url).get("RAW", {})
        quotes: list[MarketAssetQuote] = []
        for sym in ("BTC", "ETH", "TRX"):
            if sym in data and "USD" in data[sym]:
                info = data[sym]["USD"]
                quotes.append(
                    MarketAssetQuote(
                        symbol=sym,
                        price_usd=float(info["PRICE"]),
                        change_24h_pct=round(float(info.get("CHANGEPCT24HOUR", 0.0)), 2),
                        source="CryptoCompare",
                    )
                )
        return quotes

    def _from_kraken(self) -> list[MarketAssetQuote]:
        url = "https://api.kraken.com/0/public/Ticker?pair=XBTUSD,ETHUSD,TRXUSD"
        res = self.http.get_json(url).get("result", {})
        pair_map = {"XXBTZUSD": "BTC", "XETHZUSD": "ETH", "TRXUSD": "TRX"}
        quotes: list[MarketAssetQuote] = []
        for pair, info in res.items():
            sym = pair_map.get(pair)
            if not sym:
                continue
            last_price = float(info["c"][0])
            open_price = float(info["o"])
            chg = ((last_price - open_price) / open_price * 100.0) if open_price else 0.0
            quotes.append(
                MarketAssetQuote(
                    symbol=sym,
                    price_usd=last_price,
                    change_24h_pct=round(chg, 2),
                    source="Kraken",
                )
            )
        return quotes
