"""
==============================================
CLIENTE BINANCE SPOT (CCXT) - AlphaPulse Pro
==============================================
Maneja la ejecución de órdenes en Binance Spot:
- Consulta de balance disponible en USDT y criptoactivos.
- Mapeo de símbolos canónicos a pares Spot (ej. BTC-USD -> BTC/USDT).
- Envío de órdenes LIMIT y MARKET con redondeo a lotes mínimos de Binance.
- Cancelación y consulta de estado de órdenes.
"""

import logging
import os
from typing import Optional, Dict, Any

try:
    import ccxt
except ImportError:
    ccxt = None

logger = logging.getLogger(__name__)


class BinanceClient:
    """Cliente para operaciones Spot en Binance vía CCXT."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        testnet: bool = False,
        exchange_instance: Optional[Any] = None
    ):
        self.api_key = api_key or os.environ.get("BINANCE_API_KEY", "")
        self.secret_key = secret_key or os.environ.get("BINANCE_SECRET_KEY", "")
        self.testnet = testnet
        self._markets_loaded = False

        if exchange_instance:
            self.exchange = exchange_instance
            return

        if not ccxt:
            logger.warning("CCXT no está instalado. BinanceClient deshabilitado.")
            self.exchange = None
            return

        if self.api_key and self.secret_key:
            try:
                config = {
                    "apiKey": self.api_key,
                    "secret": self.secret_key,
                    "enableRateLimit": True,
                    "options": {
                        "defaultType": "spot",
                        "adjustForTimeDifference": True,
                    }
                }
                self.exchange = ccxt.binance(config)
                if self.testnet:
                    self.exchange.set_sandbox_mode(True)
                logger.info(f"✅ BinanceClient conectado (Testnet={self.testnet}).")
            except Exception as e:
                logger.error(f"Error inicializando BinanceClient con CCXT: {e}")
                self.exchange = None
        else:
            self.exchange = None
            logger.info("BinanceClient: Credenciales no configuradas o incompletas (esperando BINANCE_API_KEY y BINANCE_SECRET_KEY en .env).")

    def is_ready(self) -> bool:
        """Indica si el cliente tiene credenciales activas y está listo para operar."""
        return bool(self.exchange and self.api_key and self.secret_key)

    @staticmethod
    def to_binance_symbol(symbol: str) -> str:
        """
        Convierte un símbolo canónico (ej. 'BTC-USD', 'BTCUSD', 'BTC/USD', 'BTC/USDT') al par Spot de Binance ('BTC/USDT').
        """
        if not symbol:
            return ""
        s = symbol.upper().strip()
        if "/" in s:
            parts = s.split("/")
            base = parts[0]
            quote = parts[1] if len(parts) > 1 else "USDT"
            quote = "USDT" if quote in ("USD", "USDT") else quote
            return f"{base}/{quote}"
        if "-" in s:
            parts = s.split("-")
            base = parts[0]
            quote = parts[1] if len(parts) > 1 else "USDT"
            quote = "USDT" if quote in ("USD", "USDT") else quote
            return f"{base}/{quote}"
        if s.endswith("USDT") and len(s) > 4:
            return f"{s[:-4]}/USDT"
        if s.endswith("USD") and len(s) > 3:
            return f"{s[:-3]}/USDT"
        return f"{s}/USDT"

    def load_markets_safe(self):
        """Carga la estructura de mercados y límites de Binance si no se ha hecho."""
        if self.exchange and not self._markets_loaded:
            try:
                self.exchange.load_markets()
                self._markets_loaded = True
            except Exception as e:
                logger.warning(f"Aviso cargando mercados de Binance: {e}")

    def get_usdt_balance(self) -> float:
        """Obtiene el saldo disponible (free) en USDT de la billetera Spot."""
        if not self.is_ready():
            return 0.0
        try:
            balance = self.exchange.fetch_balance()
            free_usdt = float(balance.get("free", {}).get("USDT", 0.0) or 0.0)
            return free_usdt
        except Exception as e:
            logger.error(f"Error obteniendo balance USDT de Binance: {e}")
            return 0.0

    def get_crypto_balance(self, symbol: str) -> float:
        """Obtiene el saldo disponible (free) del activo base (ej. 'BTC' para 'BTC-USD')."""
        if not self.is_ready():
            return 0.0
        try:
            base = symbol.upper().replace("-USD", "").replace("/USD", "").replace("USD", "")
            balance = self.exchange.fetch_balance()
            free_qty = float(balance.get("free", {}).get(base, 0.0) or 0.0)
            return free_qty
        except Exception as e:
            logger.error(f"Error obteniendo balance de {symbol} en Binance: {e}")
            return 0.0

    def format_amount(self, market_symbol: str, qty: float) -> float:
        """Ajusta la cantidad a los decimales y lot size permitidos por Binance."""
        if not self.exchange:
            return qty
        try:
            self.load_markets_safe()
            prec_str = self.exchange.amount_to_precision(market_symbol, qty)
            return float(prec_str)
        except Exception:
            return round(qty, 6)

    def format_price(self, market_symbol: str, price: float) -> float:
        """Ajusta el precio a los decimales permitidos por Binance."""
        if not self.exchange:
            return price
        try:
            self.load_markets_safe()
            prec_str = self.exchange.price_to_precision(market_symbol, price)
            return float(prec_str)
        except Exception:
            return round(price, 4) if price >= 1.0 else round(price, 8)

    def submit_buy_order(
        self,
        symbol: str,
        qty: float,
        limit_price: Optional[float] = None,
        order_type: str = "market"
    ) -> Dict[str, Any]:
        """
        Envía una orden de compra a Binance Spot.
        Por defecto utiliza MARKET BUY para ejecución inmediata al 100% sin quedar en órdenes abiertas.
        Si order_type es 'limit' y limit_price > 0, envía LIMIT BUY.
        """
        if not self.is_ready():
            raise RuntimeError("BinanceClient no está configurado con credenciales válidas.")

        market_symbol = self.to_binance_symbol(symbol)
        self.load_markets_safe()

        safe_qty = self.format_amount(market_symbol, qty)

        if order_type.lower() == "market" or not limit_price or limit_price <= 0:
            logger.info(f"Enviando orden MARKET BUY a Binance: {safe_qty} {market_symbol}")
            return self.exchange.create_market_buy_order(market_symbol, safe_qty)
        else:
            safe_price = self.format_price(market_symbol, limit_price)
            logger.info(f"Enviando orden LIMIT BUY a Binance: {safe_qty} {market_symbol} @ ${safe_price}")
            return self.exchange.create_limit_buy_order(market_symbol, safe_qty, safe_price)

    def submit_sell_order(self, symbol: str, qty: float, limit_price: Optional[float] = None) -> Dict[str, Any]:
        """
        Envía una orden de venta a Binance Spot.
        Si limit_price está presente y > 0, envía LIMIT SELL. Si es None o <= 0, envía MARKET SELL.
        """
        if not self.is_ready():
            raise RuntimeError("BinanceClient no está configurado con credenciales válidas.")

        market_symbol = self.to_binance_symbol(symbol)
        self.load_markets_safe()

        safe_qty = self.format_amount(market_symbol, qty)

        if limit_price and limit_price > 0:
            safe_price = self.format_price(market_symbol, limit_price)
            logger.info(f"Enviando orden LIMIT SELL a Binance: {safe_qty} {market_symbol} @ ${safe_price}")
            return self.exchange.create_limit_sell_order(market_symbol, safe_qty, safe_price)
        else:
            logger.info(f"Enviando orden MARKET SELL a Binance: {safe_qty} {market_symbol}")
            return self.exchange.create_market_sell_order(market_symbol, safe_qty)

    def get_order_status(self, order_id: str, symbol: str) -> Dict[str, Any]:
        """Consulta el estado de una orden en Binance."""
        if not self.is_ready():
            return {}
        market_symbol = self.to_binance_symbol(symbol)
        return self.exchange.fetch_order(order_id, market_symbol)

    def cancel_order(self, order_id: str, symbol: str) -> Dict[str, Any]:
        """Cancela una orden activa en Binance."""
        if not self.is_ready():
            return {}
        market_symbol = self.to_binance_symbol(symbol)
        return self.exchange.cancel_order(order_id, market_symbol)
