"""
==============================================
SCREENER DINÁMICO HÍBRIDO (ALPACA + YAHOO)
==============================================
Encuentra oportunidades en tiempo real buscando
acciones con alto volumen o grandes movimientos.
"""

import logging
import requests
from typing import List
from config import BROKERS_CONFIG, SCREENER_CONFIG

logger = logging.getLogger(__name__)

class DynamicScreener:
    def __init__(self):
        self.enabled = SCREENER_CONFIG.get("enabled", False)
        # Leer configuración V2
        self.max_stocks = SCREENER_CONFIG.get("max_dynamic_stocks", 120)
        self.allocation = SCREENER_CONFIG.get("allocation", {
            "speculative": 20, "institutional": 60, "highs": 20, "watchlist": 20
        })
        self.watchlist = SCREENER_CONFIG.get("watchlist", [])
        
        self.alpaca_client = None
        self._init_alpaca()

    def _init_alpaca(self):
        """Inicializa Alpaca si hay credenciales disponibles."""
        try:
            api_key = BROKERS_CONFIG["alpaca"]["api_key"]
            secret_key = BROKERS_CONFIG["alpaca"]["secret_key"]
            if api_key and secret_key:
                from alpaca.data.historical import StockHistoricalDataClient
                self.alpaca_client = StockHistoricalDataClient(api_key, secret_key)
        except Exception as e:
            logger.warning(f"Screener: No se pudo inicializar Alpaca Data Client: {e}")

    def get_dynamic_tickers(self) -> List[dict]:
        """Obtiene candidatos etiquetados desde 4 universos (Screener V2)."""
        if not self.enabled:
            return []

        candidates = []
        seen = set()

        # Universo D: Watchlist (Prioridad más alta)
        for sym in self.watchlist:
            if sym not in seen:
                candidates.append({"symbol": sym, "source": "watchlist"})
                seen.add(sym)

        # Universo A: Especulativo (Movers/Gainers)
        try:
            spec_quota = self.allocation.get("speculative", 15)
            spec_tickers = self._get_alpaca_movers() + self._get_alpaca_most_actives()
            if not spec_tickers:
                spec_tickers = self._get_yahoo_gainers()
            added_spec = 0
            for sym in spec_tickers:
                if sym not in seen and added_spec < spec_quota:
                    candidates.append({"symbol": sym, "source": "speculative"})
                    seen.add(sym)
                    added_spec += 1
        except Exception as e:
            logger.error(f"Error obteniendo Universo A (Especulativo): {e}")

        # Universo C: 52 Week Highs
        try:
            highs_quota = self.allocation.get("highs", 5)
            highs_tickers = self._get_52_week_highs()
            added_highs = 0
            for sym in highs_tickers:
                if sym not in seen and added_highs < highs_quota:
                    candidates.append({"symbol": sym, "source": "52_week_highs"})
                    seen.add(sym)
                    added_highs += 1
        except Exception as e:
            logger.error(f"Error obteniendo Universo C (52W Highs): {e}")

        # Universo B: Institucional (Momentum / Relative Strength proxies)
        try:
            inst_quota = self.allocation.get("institutional", 10)
            inst_tickers = self._get_institutional_momentum_proxy(inst_quota * 2)
            added_inst = 0
            for sym in inst_tickers:
                if sym not in seen and added_inst < inst_quota:
                    candidates.append({"symbol": sym, "source": "institutional"})
                    seen.add(sym)
                    added_inst += 1
        except Exception as e:
            logger.error(f"Error obteniendo Universo B (Institucional): {e}")

        logger.info(f"Screener V2 generó {len(candidates)} candidatos.")
        return candidates

    def _get_alpaca_movers(self) -> List[str]:
        if not self.alpaca_client:
            return []
        try:
            import requests
            headers = {
                "APCA-API-KEY-ID": BROKERS_CONFIG["alpaca"]["api_key"],
                "APCA-API-SECRET-KEY": BROKERS_CONFIG["alpaca"]["secret_key"]
            }
            url = "https://data.alpaca.markets/v1beta1/screener/stocks/movers"
            resp = requests.get(url, headers=headers, params={"top": 15})
            if resp.status_code == 200:
                data = resp.json()
                gainers = [item['symbol'] for item in data.get('gainers', [])]
                return gainers
        except Exception as e:
            logger.debug(f"Alpaca movers error: {e}")
        return []

    def _get_alpaca_most_actives(self, top: int = 15) -> List[str]:
        if not self.alpaca_client:
            return []
        try:
            import requests
            headers = {
                "APCA-API-KEY-ID": BROKERS_CONFIG["alpaca"]["api_key"],
                "APCA-API-SECRET-KEY": BROKERS_CONFIG["alpaca"]["secret_key"]
            }
            url = "https://data.alpaca.markets/v1beta1/screener/stocks/most-actives"
            resp = requests.get(url, headers=headers, params={"by": "volume", "top": top})
            if resp.status_code == 200:
                data = resp.json()
                actives = [item['symbol'] for item in data.get('most_actives', [])]
                return actives
        except Exception as e:
            logger.debug(f"Alpaca most-actives error: {e}")
        return []

    def _get_yahoo_gainers(self) -> List[str]:
        try:
            from yahoo_fin import stock_info as si
            tickers = []
            df_gainers = si.get_day_gainers()
            if not df_gainers.empty:
                tickers.extend(df_gainers['Symbol'].head(15).tolist())
            clean_tickers = [t.split('.')[0] for t in tickers if isinstance(t, str)]
            return clean_tickers
        except Exception as e:
            logger.debug(f"Yahoo gainers error: {e}")
            return []
            
    def _get_52_week_highs(self) -> List[str]:
        """Intenta obtener 52-week highs (o usa un proxy estático robusto si falla yahoo_fin)."""
        try:
            import pandas as pd
            url = "https://en.wikipedia.org/wiki/Nasdaq-100"
            tables = pd.read_html(url)
            df = tables[4] # Indice de componentes suele ser la tabla 4
            return df['Ticker'].head(15).tolist() # Proxy temporal
        except Exception:
            return [
                "AVGO", "NVDA", "TSM", "PLTR", "NOW", "VRT", "APP", 
                "CRWD", "COST", "LLY", "META", "AMZN", "MSFT", "AAPL", "NFLX"
            ]

    def _get_institutional_momentum_proxy(self, count: int) -> List[str]:
        """
        Devuelve líderes institucionales basados en Momentum Real y Fuerza Relativa.
        Descarga historial reciente con Alpaca Batch Bars y filtra Precio > SMA50 ordenando por retorno.
        """
        pool = [
            # Mega-Caps & Software Líder
            "AAPL", "MSFT", "NVDA", "AVGO", "META", "AMZN", "GOOGL", "NFLX",
            "CRM", "ORCL", "ADBE", "NOW", "INTU", "UBER", "IBM",
            # Semiconductores, Ciberseguridad & AI Infrastructure
            "TSM", "AMD", "QCOM", "AMAT", "MU", "LRCX", "KLAC", "ADI", "TXN",
            "ARM", "VRT", "SMCI", "DELL", "CRWD", "PANW", "NET", "PLTR", "COIN", "APP",
            # Finanzas & Pagos Globales
            "JPM", "V", "MA", "GS", "MS", "AXP", "BLK", "SCHW", "BAC", "WFC",
            # Salud & Biotecnología
            "LLY", "UNH", "ABBV", "ISRG", "TMO", "DHR", "MRK", "JNJ", "SYK",
            # Industria, Defensa & Aeroespacial
            "CAT", "GE", "LIN", "LMT", "RTX", "GD", "NOC", "TDG", "HON", "BA",
            # Consumo Fuerte & Retail
            "COST", "WMT", "HD", "MCD", "DIS",
            # Energía & Infraestructura
            "XOM", "CVX", "COP", "EOG", "FANG", "SLB"
        ]
        # Quitar duplicados preservando orden
        pool = list(dict.fromkeys(pool))

        try:
            logger.info("Calculando momentum institucional en tiempo real usando Alpaca Batch...")
            min_dollar_vol = SCREENER_CONFIG.get("min_dollar_volume", 5000000)
            momentum_list = []

            # 1. Alpaca Batch Bars (Alta velocidad, sin rate limits)
            if self.alpaca_client:
                from datetime import datetime, timedelta
                from alpaca.data.requests import StockBarsRequest
                from alpaca.data.timeframe import TimeFrame
                from alpaca.data.enums import DataFeed

                end_dt = datetime.now()
                start_dt = end_dt - timedelta(days=90)

                req = StockBarsRequest(
                    symbol_or_symbols=pool,
                    timeframe=TimeFrame.Day,
                    start=start_dt,
                    end=end_dt,
                    feed=DataFeed.IEX
                )
                bars = self.alpaca_client.get_stock_bars(req)
                if not bars.df.empty:
                    df_multi = bars.df
                    for ticker in pool:
                        if ticker in df_multi.index.get_level_values('symbol'):
                            try:
                                ticker_df = df_multi.xs(ticker, level='symbol').dropna()
                                if len(ticker_df) >= 20:
                                    current = float(ticker_df['close'].iloc[-1])
                                    avg_vol = float(ticker_df['volume'].tail(20).mean())
                                    dollar_vol = current * avg_vol
                                    if dollar_vol < min_dollar_vol:
                                        continue

                                    sma50 = float(ticker_df['close'].tail(50).mean()) if len(ticker_df) >= 50 else float(ticker_df['close'].mean())
                                    past = float(ticker_df['close'].iloc[0])
                                    if current > sma50 and past > 0:
                                        momentum = (current - past) / past
                                        momentum_list.append((ticker, momentum))
                            except Exception as e_sym:
                                logger.debug(f"Error procesando {ticker} en screener Alpaca: {e_sym}")

            # 2. Fallback a yfinance solo si no hay Alpaca o falló
            if not momentum_list and not self.alpaca_client:
                import yfinance as yf
                import pandas as pd
                logger.info("Fallback a yfinance para momentum institucional...")
                data = yf.download(pool, period="3mo", progress=False)
                if not data.empty and 'Close' in data:
                    closes = data['Close']
                    volumes = data['Volume'] if 'Volume' in data else pd.DataFrame()
                    for ticker in pool:
                        if ticker in closes.columns:
                            ticker_closes = closes[ticker].dropna()
                            if len(ticker_closes) > 20:
                                current = float(ticker_closes.iloc[-1])
                                if not volumes.empty and ticker in volumes.columns:
                                    ticker_vols = volumes[ticker].dropna()
                                    if len(ticker_vols) > 0:
                                        avg_vol = float(ticker_vols.tail(20).mean())
                                        if (current * avg_vol) < min_dollar_vol:
                                            continue
                                sma50 = float(ticker_closes.tail(50).mean()) if len(ticker_closes) >= 50 else float(ticker_closes.mean())
                                past = float(ticker_closes.iloc[0])
                                if current > sma50 and past > 0:
                                    momentum = (current - past) / past
                                    momentum_list.append((ticker, momentum))

            if momentum_list:
                momentum_list.sort(key=lambda x: x[1], reverse=True)
                return [t[0] for t in momentum_list[:count]]

            import random
            return random.sample(pool, min(count, len(pool)))

        except Exception as e:
            logger.error(f"Error en filtro de momentum institucional: {e}")
            import random
            return random.sample(pool, min(count, len(pool)))

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    screener = DynamicScreener()
    cands = screener.get_dynamic_tickers()
    for c in cands:
        print(c)