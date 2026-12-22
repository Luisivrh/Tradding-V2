"""
==============================================
DESCARGA DE DATOS - BOT TRADING
==============================================
Obtiene datos históricos de múltiples fuentes:
- Criptomonedas: Binance (CCXT)
- Acciones: AlphaVantage
- Divisas: Disponibles en futuras versiones
"""

import pandas as pd
import os
import numpy as np
import logging
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Tuple
import requests
import yfinance as yf
import time
import random
import ssl

# --- CONFIGURACIÓN DE CERTIFICADOS SSL SEGUROS ---
try:
    import certifi
    os.environ.setdefault('REQUESTS_CA_BUNDLE', certifi.where())
    os.environ.setdefault('SSL_CERT_FILE', certifi.where())
except ImportError:
    pass
# -------------------------------------------------

try:
    import ccxt
except ImportError:
    ccxt = None

from config import DATA_CONFIG, TIINGO_API_KEY, ASSETS, BROKERS_CONFIG

logger = logging.getLogger(__name__)

# Configurar Tiingo API Key en la variable de entorno global que lee pandas-datareader
if TIINGO_API_KEY:
    os.environ["TIINGO_API_KEY"] = TIINGO_API_KEY
import pandas_datareader as pdr

# Importaciones de Alpaca
from alpaca.data.historical import StockHistoricalDataClient, CryptoHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from alpaca.data.enums import DataFeed

# ==========================================
# DATA FETCHER CON CACHE
# ==========================================

class DataFetcher:
    """Descarga y cachea datos de mercado."""
    
    def __init__(self):
        self.cache_dir = Path(DATA_CONFIG["cache_dir"])
        self.cache_enabled = DATA_CONFIG["cache_enabled"]
        self.days_history = DATA_CONFIG["days_history"]
        
        if self.cache_enabled:
            self.cache_dir.mkdir(exist_ok=True)
        
        # Inicializar APIs
        binance_config = {}
        try:
            import certifi
            binance_config["cafile"] = certifi.where()
        except ImportError:
            pass
        self.binance = ccxt.binance(binance_config) if ccxt else None
        
        self.alpaca_client = None
        self.crypto_client = None
        if BROKERS_CONFIG["alpaca"]["api_key"]:
            try:
                self.alpaca_client = StockHistoricalDataClient(
                    api_key=BROKERS_CONFIG["alpaca"]["api_key"],
                    secret_key=BROKERS_CONFIG["alpaca"]["secret_key"]
                )
            except Exception as e:
                logger.error(f"Error inicializando cliente de datos de Alpaca: {e}")
            try:
                self.crypto_client = CryptoHistoricalDataClient(
                    api_key=BROKERS_CONFIG["alpaca"]["api_key"],
                    secret_key=BROKERS_CONFIG["alpaca"]["secret_key"]
                )
            except Exception as e_c:
                logger.warning(f"Error inicializando cliente de datos cripto de Alpaca: {e_c}")
        
        # Limpieza automática del caché viejo
        if self.cache_enabled:
            self._cleanup_old_cache()
            
    def _cleanup_old_cache(self, max_days_old: int = 7):
        """Elimina archivos de caché que tengan más de X días de antigüedad para ahorrar espacio."""
        try:
            now = datetime.now()
            deleted_count = 0
            for file_path in self.cache_dir.glob("*.parquet"):
                # Revisar la fecha de modificación del archivo
                modified_time = datetime.fromtimestamp(file_path.stat().st_mtime)
                if (now - modified_time).days > max_days_old:
                    file_path.unlink()
                    deleted_count += 1
            
            if deleted_count > 0:
                logger.info(f"🧹 Limpieza automática: {deleted_count} archivos de caché viejos eliminados.")
        except Exception as e:
            logger.error(f"Error durante limpieza de caché: {e}")
    
    def _get_cache_path(self, symbol: str, timeframe: str = "1d") -> Path:
        """Ruta del archivo de caché diferenciada por símbolo y timeframe."""
        safe_symbol = symbol.replace("/", "_").replace("-", "_")
        suffix = f"_{timeframe}" if timeframe != "1d" else ""
        return self.cache_dir / f"{safe_symbol}{suffix}_data.parquet"
    
    def _load_from_cache(self, symbol: str, timeframe: str = "1d") -> pd.DataFrame:
        """Carga datos del caché si existen y están vigentes."""
        if not self.cache_enabled:
            return None
        
        cache_path = self._get_cache_path(symbol, timeframe=timeframe)
        
        if not cache_path.exists():
            return None
        
        try:
            df = pd.read_parquet(cache_path)
            # Para 4h el caché vence en 2 horas; para 1d en 24 horas
            max_age_hours = 2 if timeframe == "4h" else 24
            if 'last_updated' in df.columns:
                last_update = pd.to_datetime(df['last_updated'].iloc[-1])
                if datetime.now() - last_update < timedelta(hours=max_age_hours):
                    logger.info(f"[CACHE] {symbol} ({timeframe}) - Datos cargados desde caché")
                    return df.drop(columns=['last_updated'], errors='ignore')
        except Exception as e:
            logger.warning(f"Error al cargar caché de {symbol}: {e}")
        
        return None
    
    def _save_to_cache(self, symbol: str, df: pd.DataFrame, timeframe: str = "1d"):
        """Guarda datos en caché."""
        if not self.cache_enabled or df.empty:
            return
        
        try:
            cache_path = self._get_cache_path(symbol, timeframe=timeframe)
            df['last_updated'] = datetime.now()
            df.to_parquet(cache_path)
        except Exception as e:
            logger.warning(f"Error al guardar caché de {symbol}: {e}")
    
    def fetch_crypto(self, symbol: str, timeframe: Optional[str] = None) -> pd.DataFrame:
        """
        Descarga datos de criptomonedas con arquitectura resiliente de 3 capas:
        1. Binance (CCXT)
        2. Alpaca Crypto Historical Data (Fallback primario)
        3. Yahoo Finance (Fallback secundario)
        Soporta timeframes como '4h' o '1d' (por defecto según CRYPTO_CONFIG).
        """
        if timeframe is None:
            from config import CRYPTO_CONFIG
            timeframe = CRYPTO_CONFIG.get("timeframe", "4h")

        # Intentar caché
        cached_df = self._load_from_cache(symbol, timeframe=timeframe)
        if cached_df is not None:
            return cached_df

        # --- CAPA 1: Binance (CCXT) ---
        if self.binance:
            try:
                logger.info(f"Descargando datos de cripto desde Binance: {symbol} ({timeframe})")
                market = symbol.replace("-USD", "/USDT")
                limit = 1000 if timeframe == "4h" else self.days_history
                ohlcv = self.binance.fetch_ohlcv(market, timeframe=timeframe, limit=limit)
                if ohlcv and len(ohlcv) > 0:
                    df = pd.DataFrame(
                        ohlcv,
                        columns=["Timestamp", "Open", "High", "Low", "Close", "Volume"]
                    )
                    df["Date"] = pd.to_datetime(df["Timestamp"], unit="ms")
                    df = df.set_index("Date")
                    df = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
                    if not df.empty and len(df) > 5:
                        self._save_to_cache(symbol, df, timeframe=timeframe)
                        logger.info(f"[OK] {symbol}: {len(df)} velas descargadas (Binance {timeframe})")
                        return df
            except Exception as e:
                logger.warning(f"Aviso descargando {symbol} de Binance: {e}. Intentando fallback...")

        # --- CAPA 2: Alpaca Crypto Historical Data ---
        if self.crypto_client:
            try:
                alpaca_sym = symbol.replace("-USD", "/USD") if "-USD" in symbol else symbol
                logger.info(f"Descargando datos de cripto desde Alpaca: {alpaca_sym} ({timeframe})")
                from datetime import timezone
                if timeframe == "4h":
                    alpaca_tf = TimeFrame(4, TimeFrameUnit.Hour)
                    start_dt = datetime.now(timezone.utc) - timedelta(days=180)
                else:
                    alpaca_tf = TimeFrame.Day
                    start_dt = datetime.now(timezone.utc) - timedelta(days=self.days_history)

                req = CryptoBarsRequest(
                    symbol_or_symbols=alpaca_sym,
                    timeframe=alpaca_tf,
                    start=start_dt
                )
                bars = self.crypto_client.get_crypto_bars(req)
                bars_list = bars.data.get(alpaca_sym, []) if hasattr(bars, "data") else getattr(bars, alpaca_sym, [])
                if bars_list:
                    records = []
                    for b in bars_list:
                        records.append({
                            "Date": pd.to_datetime(b.timestamp).tz_localize(None),
                            "Open": float(b.open),
                            "High": float(b.high),
                            "Low": float(b.low),
                            "Close": float(b.close),
                            "Volume": float(b.volume)
                        })
                    df = pd.DataFrame(records).set_index("Date")
                    df = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
                    if not df.empty and len(df) > 5:
                        self._save_to_cache(symbol, df, timeframe=timeframe)
                        logger.info(f"[OK] {symbol}: {len(df)} velas descargadas (Alpaca Crypto Fallback)")
                        return df
            except Exception as e_alp:
                logger.warning(f"Aviso descargando {symbol} de Alpaca Crypto: {e_alp}. Probando yfinance...")

        # --- CAPA 3: Yahoo Finance ---
        try:
            import yfinance as yf
            yf_sym = symbol if "-USD" in symbol else f"{symbol}-USD"
            interval = "1h" if timeframe == "4h" else "1d"
            period = "60d" if timeframe == "4h" else f"{min(self.days_history, 730)}d"
            logger.info(f"Descargando datos de cripto desde Yahoo Finance: {yf_sym}")
            raw_df = yf.download(yf_sym, period=period, interval=interval, progress=False)
            if not raw_df.empty and len(raw_df) > 5:
                if isinstance(raw_df.columns, pd.MultiIndex):
                    raw_df.columns = raw_df.columns.get_level_values(0)
                raw_df.index = pd.to_datetime(raw_df.index).tz_localize(None)
                if timeframe == "4h" and interval == "1h":
                    df = raw_df.resample("4h").agg({
                        "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
                    }).dropna()
                else:
                    df = raw_df[["Open", "High", "Low", "Close", "Volume"]].astype(float)

                if not df.empty and len(df) > 5:
                    self._save_to_cache(symbol, df, timeframe=timeframe)
                    logger.info(f"[OK] {symbol}: {len(df)} velas descargadas (Yahoo Finance Fallback)")
                    return df
        except Exception as e_yf:
            logger.error(f"Error descargando {symbol} de Yahoo Finance: {e_yf}")

        logger.error(f"❌ Fallaron todas las fuentes de datos para la criptomoneda: {symbol}")
        return pd.DataFrame()

    def calculate_relative_strength(
        self,
        symbol_df: Optional[pd.DataFrame] = None,
        symbol: Optional[str] = None,
        benchmark: str = "SPY",
        lookback_days: int = 20,
        is_crypto: bool = False
    ) -> dict:
        """
        Calcula la Fuerza Relativa (Alpha) de un activo frente a su benchmark (SPY para acciones, BTC para cripto).
        Retorna dict con retorno del activo, retorno del benchmark, alpha y ratio.
        """
        try:
            if symbol_df is None and symbol is not None:
                symbol_df = self.fetch_crypto(symbol) if is_crypto else self.fetch_stock(symbol)

            if symbol_df is None or symbol_df.empty or len(symbol_df) < lookback_days:
                return {"valid": False, "alpha": 0.0, "ratio": 1.0, "reason": "Insuficientes datos del activo"}

            if not hasattr(self, "_benchmark_cache"):
                self._benchmark_cache = {}

            bench_key = (benchmark, is_crypto)
            if bench_key in self._benchmark_cache:
                bench_df = self._benchmark_cache[bench_key]
            else:
                bench_df = self.fetch_crypto(benchmark, timeframe="1d") if is_crypto else self.fetch_stock(benchmark)
                if bench_df is not None and not bench_df.empty:
                    self._benchmark_cache[bench_key] = bench_df

            if bench_df is None or bench_df.empty or len(bench_df) < lookback_days:
                return {"valid": False, "alpha": 0.0, "ratio": 1.0, "reason": "Insuficientes datos del benchmark"}

            sym_close = symbol_df["Close"].dropna()
            bench_close = bench_df["Close"].dropna()

            sym_ret = (float(sym_close.iloc[-1]) - float(sym_close.iloc[-lookback_days])) / float(sym_close.iloc[-lookback_days])
            bench_ret = (float(bench_close.iloc[-1]) - float(bench_close.iloc[-lookback_days])) / float(bench_close.iloc[-lookback_days])

            alpha = sym_ret - bench_ret
            ratio = (1.0 + sym_ret) / (1.0 + bench_ret) if (1.0 + bench_ret) != 0 else 1.0

            return {
                "valid": True,
                "symbol_return": sym_ret,
                "benchmark_return": bench_ret,
                "alpha": alpha,
                "ratio": ratio,
                "benchmark": benchmark
            }
        except Exception as e:
            logger.warning(f"Error calculando Fuerza Relativa vs {benchmark}: {e}")
            return {"valid": False, "alpha": 0.0, "ratio": 1.0, "reason": str(e)}
    
    def fetch_stock(self, symbol: str) -> pd.DataFrame:
        """
        Descarga datos de una sola acción usando Alpaca API. 
        Si falla o no es acción de EEUU (ej. Forex), usa yfinance como respaldo.
        """
        # Intentar caché
        cached_df = self._load_from_cache(symbol)
        if cached_df is not None:
            return cached_df
            
        # Intentar con Alpaca primero si está disponible y no es Forex (=X)
        if self.alpaca_client and not symbol.endswith("=X"):
            try:
                logger.info(f"Descargando datos de accion (Alpaca): {symbol}")
                end_dt = datetime.now()
                start_dt = end_dt - timedelta(days=self.days_history)
                
                request_params = StockBarsRequest(
                    symbol_or_symbols=symbol,
                    timeframe=TimeFrame.Day,
                    start=start_dt,
                    end=end_dt,
                    feed=DataFeed.IEX
                )
                
                bars = self.alpaca_client.get_stock_bars(request_params)
                if bars.df.empty:
                    logger.warning(f"Alpaca no devolvió datos para {symbol}. Intentando respaldo...")
                else:
                    df = bars.df.reset_index()
                    df = df.rename(columns={
                        'timestamp': 'Date',
                        'open': 'Open',
                        'high': 'High',
                        'low': 'Low',
                        'close': 'Close',
                        'volume': 'Volume'
                    })
                    df['Date'] = pd.to_datetime(df['Date']).dt.tz_localize(None)
                    df = df.set_index('Date')
                    df = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
                    
                    if len(df) >= 50:
                        self._save_to_cache(symbol, df)
                        logger.info(f"[OK] {symbol}: {len(df)} velas descargadas (Alpaca)")
                        return df
            except Exception as e:
                logger.warning(f"Fallo Alpaca para {symbol}: {e}.")
        
        # [FASE 4] Respaldo de yfinance reservado exclusivamente para Forex (=X)
        if not symbol.endswith("=X") and symbol not in ASSETS.get("forex", []):
            logger.info(f"Omitiendo yfinance para acción {symbol} (exclusión intencional de OTC/no listadas en Alpaca).")
            return pd.DataFrame()

        # Respaldo: yfinance para Forex
        try:
            logger.info(f"Descargando datos de accion (yfinance fallback): {symbol}")
            
            # yfinance usa sufijos diferentes o ninguno. 
            yf_symbol = symbol.replace("/", "-")
            period_str = f"{self.days_history}d"
            
            time.sleep(random.uniform(3.0, 5.0))
            
            session = requests.Session()
            
            df = yf.download(yf_symbol, period=period_str, progress=False, session=session)
            
            if df.empty:
                logger.warning(f"No se encontraron datos en Yahoo Finance para {symbol}")
                return pd.DataFrame()
            
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.droplevel(1)
                
            df.index.name = "Date"
            df = df.rename(columns={
                'Open': 'Open',
                'High': 'High',
                'Low': 'Low',
                'Close': 'Close',
                'Volume': 'Volume'
            })
            
            if df.index.tz is not None:
                df.index = df.index.tz_localize(None)
                
            df = df.sort_index(ascending=True)
            df = df[["Open", "High", "Low", "Close", "Volume"]].astype(float)
            
            if len(df) < 50:
                logger.warning(f"Insuficientes datos para {symbol} (Solo {len(df)} velas)")
                return pd.DataFrame()
                
            self._save_to_cache(symbol, df)
            logger.info(f"[OK] {symbol}: {len(df)} velas descargadas (yfinance)")
            
            return df
        
        except Exception as e:
            logger.error(f"Error descargando {symbol} con yfinance: {e}")
            return pd.DataFrame()
            
    def fetch_stocks_batch(self, symbols: list) -> dict:
        """
        Descarga datos de múltiples acciones a la vez usando Alpaca para evitar rate limits.
        Retorna un diccionario {symbol: DataFrame}.
        """
        results = {}
        symbols_to_fetch = []
        
        # Primero revisamos caché para todos
        for sym in symbols:
            cached_df = self._load_from_cache(sym)
            if cached_df is not None:
                results[sym] = cached_df
            elif not sym.endswith("=X"): # Separar Forex
                symbols_to_fetch.append(sym)
            else:
                # Si es Forex, lo mandamos directo al fallback individual
                results[sym] = self.fetch_stock(sym)

        if not symbols_to_fetch:
            return results
            
        if self.alpaca_client:
            try:
                logger.info(f"Descargando {len(symbols_to_fetch)} acciones en LOTE usando Alpaca...")
                end_dt = datetime.now()
                start_dt = end_dt - timedelta(days=self.days_history)
                
                # Alpaca permite hasta cierto límite por request, si son muchos es mejor partirlos,
                # pero para ~50-60 acciones generalmente un solo request funciona bien.
                request_params = StockBarsRequest(
                    symbol_or_symbols=symbols_to_fetch,
                    timeframe=TimeFrame.Day,
                    start=start_dt,
                    end=end_dt,
                    feed=DataFeed.IEX
                )
                
                bars = self.alpaca_client.get_stock_bars(request_params)
                if not bars.df.empty:
                    # El DataFrame multi-index tiene (symbol, timestamp)
                    df_multi = bars.df
                    for sym in symbols_to_fetch:
                        try:
                            # Extraer datos específicos del símbolo
                            if sym in df_multi.index.get_level_values('symbol'):
                                df_sym = df_multi.xs(sym, level='symbol').copy()
                                df_sym = df_sym.reset_index()
                                df_sym = df_sym.rename(columns={
                                    'timestamp': 'Date',
                                    'open': 'Open',
                                    'high': 'High',
                                    'low': 'Low',
                                    'close': 'Close',
                                    'volume': 'Volume'
                                })
                                df_sym['Date'] = pd.to_datetime(df_sym['Date']).dt.tz_localize(None)
                                df_sym = df_sym.set_index('Date')
                                df_sym = df_sym[["Open", "High", "Low", "Close", "Volume"]].astype(float)
                                
                                if len(df_sym) >= 50:
                                    self._save_to_cache(sym, df_sym)
                                    results[sym] = df_sym
                                    logger.info(f"[OK] {sym}: {len(df_sym)} velas descargadas (Alpaca Batch)")
                                else:
                                    logger.warning(f"[{sym}] Insuficientes datos en Alpaca Batch.")
                        except Exception as e:
                            logger.error(f"Error procesando {sym} en batch Alpaca: {e}")
            except Exception as e:
                logger.error(f"Error en Alpaca Batch Fetch: {e}. Cayendo a descarga individual...")
                
        # Fallback individual para los que fallaron en batch o si Alpaca falló por completo
        for sym in symbols_to_fetch:
            if sym not in results:
                logger.info(f"Fallback individual para: {sym}")
                res = self.fetch_stock(sym)
                if not res.empty:
                    results[sym] = res
                    
        return results

    def fetch_forex_batch(self, symbols: list) -> dict:
        """
        Descarga datos de divisas (Forex) usando Tiingo API en LOTE (1 sola petición).
        Evita por completo los bloqueos de Yahoo Finance.
        Retorna un diccionario {symbol: DataFrame}.
        """
        results = {}
        symbols_to_fetch = []
        
        # Revisamos caché
        for sym in symbols:
            cached_df = self._load_from_cache(sym)
            if cached_df is not None:
                results[sym] = cached_df
            else:
                symbols_to_fetch.append(sym)
                
        if not symbols_to_fetch:
            return results
            
        logger.info(f"Descargando {len(symbols_to_fetch)} divisas en LOTE usando Tiingo API...")
        
        token = os.environ.get("TIINGO_API_KEY")
        if not token:
            logger.error("TIINGO_API_KEY no encontrada en las variables de entorno.")
            return results
            
        end_dt = datetime.now()
        start_dt = end_dt - timedelta(days=self.days_history)
        start_str = start_dt.strftime("%Y-%m-%d")
        
        # Convertir formato de Yahoo a Tiingo (EURUSD=X -> eurusd) y mantener mapa
        tiingo_to_original = {sym.replace("=X", "").lower(): sym for sym in symbols_to_fetch}
        tickers_str = ",".join(tiingo_to_original.keys())
        
        try:
            url = f"https://api.tiingo.com/tiingo/fx/prices?tickers={tickers_str}&startDate={start_str}&resampleFreq=1day&token={token}"
            response = requests.get(url)
            
            if response.status_code == 200:
                data = response.json()
                if not data:
                    logger.warning("No se encontraron datos en Tiingo Batch para las divisas solicitadas.")
                    return results
                    
                df_all = pd.DataFrame(data)
                
                # Procesar cada símbolo desde el DataFrame combinado
                for tiingo_sym, original_sym in tiingo_to_original.items():
                    df_sym = df_all[df_all['ticker'] == tiingo_sym].copy()
                    
                    if df_sym.empty:
                        logger.warning(f"No se encontraron datos en Tiingo Batch para {original_sym}")
                        continue
                        
                    df_sym['Date'] = pd.to_datetime(df_sym['date']).dt.tz_localize(None)
                    df_sym = df_sym.set_index('Date')
                    
                    df_sym = df_sym.rename(columns={
                        'open': 'Open',
                        'high': 'High',
                        'low': 'Low',
                        'close': 'Close'
                    })
                    
                    # Forex no suele tener volumen confiable en Tiingo, agregamos 0 si falta
                    if 'volume' not in df_sym.columns:
                        df_sym['Volume'] = 0.0
                        
                    df_sym = df_sym[["Open", "High", "Low", "Close", "Volume"]].astype(float)
                    df_sym = df_sym.sort_index(ascending=True)
                    
                    if len(df_sym) >= 50:
                        self._save_to_cache(original_sym, df_sym)
                        results[original_sym] = df_sym
                        logger.info(f"[OK] {original_sym}: {len(df_sym)} velas descargadas (Tiingo Batch)")
                    else:
                        logger.warning(f"[{original_sym}] Insuficientes datos en Tiingo Batch ({len(df_sym)} velas)")
            else:
                logger.error(f"Error en Tiingo Batch: HTTP {response.status_code} - {response.text}")
                
        except Exception as e:
            logger.error(f"Error procesando Tiingo Batch: {e}")
            
        return results
    
    def fetch_market_data(self, symbol: str) -> pd.DataFrame:
        """
        Descarga datos de cualquier símbolo.
        Auto-detecta el tipo (crypto/stock/forex) y usa el método apropiado.
        """
        # Criptomonedas (tienen guion medio en nuestro formato de Binance, ej BTC-USD)
        if "-USD" in symbol or "/" in symbol:
            return self.fetch_crypto(symbol)
        else:
            # Acciones y Forex pasan por Tiingo
            return self.fetch_stock(symbol)
    
    def fetch_all_assets(self) -> dict:
        """Descarga datos de todos los activos configurados usando métodos batch."""
        data = {}
        
        # 1. Criptomonedas (Se mantienen individuales por Binance API)
        if "crypto" in ASSETS:
            logger.info("\n[+] Descargando sector crypto...")
            for symbol in ASSETS["crypto"]:
                df = self.fetch_crypto(symbol)
                if not df.empty:
                    data[symbol] = df
                else:
                    logger.warning(f"No se obtuvieron datos para {symbol}")

        # 2. Acciones (Batch via Alpaca)
        if "stocks" in ASSETS:
            logger.info("\n[+] Descargando sector stocks (Batch)...")
            stock_data = self.fetch_stocks_batch(ASSETS["stocks"])
            data.update(stock_data)
            
        # 3. Forex (Batch via Tiingo)
        if "forex" in ASSETS:
            logger.info("\n[+] Descargando sector forex (Batch)...")
            forex_data = self.fetch_forex_batch(ASSETS["forex"])
            data.update(forex_data)
            
        return data

    def get_market_regime(self, benchmark: str = "SPY", sma_period: int = 200) -> dict:
        """
        Determina si el mercado general está en régimen ALCISTA o BAJISTA
        comparando el precio actual del benchmark (SPY) contra su SMA de 200 días.
        """
        try:
            df = self.fetch_stock(benchmark)
            if df.empty or len(df) < sma_period:
                logger.warning(f"No hay suficientes datos de {benchmark} ({len(df)}/{sma_period}). Asumiendo régimen neutral.")
                return {"is_bullish": True, "benchmark": benchmark, "price": 0.0, "sma": 0.0, "distance_pct": 0.0}

            sma_series = df["Close"].rolling(window=sma_period).mean()
            last_price = float(df["Close"].iloc[-1])
            sma_val = float(sma_series.iloc[-1])
            is_bullish = last_price >= sma_val
            distance_pct = (last_price - sma_val) / sma_val if sma_val > 0 else 0.0

            status_str = "🟢 ALCISTA (BULL)" if is_bullish else "🔴 BAJISTA / DEFENSIVO (BEAR)"
            logger.info(f"🌐 Régimen de Mercado ({benchmark}): {status_str} | Precio: ${last_price:.2f} | SMA{sma_period}: ${sma_val:.2f} ({distance_pct*100:+.2f}%)")

            return {
                "is_bullish": is_bullish,
                "benchmark": benchmark,
                "price": last_price,
                "sma": sma_val,
                "distance_pct": distance_pct
            }
        except Exception as e:
            logger.error(f"Error calculando régimen de mercado para {benchmark}: {e}")
            return {"is_bullish": True, "benchmark": benchmark, "price": 0.0, "sma": 0.0, "distance_pct": 0.0}


# ==========================================
# PREPARACION DE DATOS
# ==========================================

class DataPreprocessor:
    """Prepara y valida datos."""
    
    @staticmethod
    def validate_data(df: pd.DataFrame, symbol: str, min_candles: int = 200) -> bool:
        """Valida que los datos sean suficientes y válidos."""
        if df.empty:
            logger.warning(f"{symbol}: DataFrame vacío")
            return False
        
        if len(df) < min_candles:
            logger.warning(f"{symbol}: Insuficientes datos ({len(df)} < {min_candles})")
            return False
        
        if df['Close'].isna().sum() > 0:
            logger.warning(f"{symbol}: Valores NaN encontrados")
            df = df.dropna()
        
        if (df['High'] < df['Low']).any():
            logger.warning(f"{symbol}: High < Low detectado")
            return False
        
        return True
    
    @staticmethod
    def remove_outliers(df: pd.DataFrame, column: str = 'Close', std_dev: float = 3) -> pd.DataFrame:
        """Elimina outliers usando desviación estándar."""
        mean = df[column].mean()
        std = df[column].std()
        
        mask = (df[column] >= mean - std_dev * std) & (df[column] <= mean + std_dev * std)
        removed_count = len(df) - mask.sum()
        
        if removed_count > 0:
            logger.info(f"Outliers removidos: {removed_count}")
        
        return df[mask]
    
    @staticmethod
    def fill_gaps(df: pd.DataFrame) -> pd.DataFrame:
        """Rellena posibles gaps en los datos."""
        df = df.fillna(method='ffill')  # Forward fill
        df = df.dropna()
        return df


# ==========================================
# UTILIDADES
# ==========================================

def get_current_price(symbol: str) -> float:
    """Obtiene el precio actual de un símbolo."""
    try:
        df = yf.download(symbol, period="1d", progress=False)
        if not df.empty:
            return float(df['Close'].iloc[-1])
    except:
        pass
    
    return None


def compare_timeframes(symbol: str) -> dict:
    """
    Compara un activo en diferentes timeframes.
    Útil para análisis multi-timeframe.
    """
    try:
        data_1d = yf.download(symbol, period="60d", interval="1d", progress=False)
        data_1h = yf.download(symbol, period="30d", interval="1h", progress=False)
        
        return {
            "1d": data_1d[-20:],  # Últimas 20 velas diarias
            "1h": data_1h[-168:],  # Últimas 168 velas horarias
        }
    except:
        return {}


if __name__ == "__main__":
    # Test
    logging.basicConfig(level=logging.INFO)
    
    fetcher = DataFetcher()
    
    # Descargar datos
    data = fetcher.fetch_all_assets()
    
    # Validar
    preprocessor = DataPreprocessor()
    for symbol, df in data.items():
        is_valid = preprocessor.validate_data(df, symbol)
        print(f"{symbol}: {'✅ Válido' if is_valid else '❌ Inválido'}")
