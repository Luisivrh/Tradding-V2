"""
Utilidades de formateo y validación de precios para el motor de trading.
Asegura el cumplimiento estricto de la regla SEC 612 (Sub-Penny Rule) y de Alpaca.
"""

from decimal import Decimal, ROUND_HALF_UP


def round_order_price(price: float, is_crypto: bool = False) -> float:
    """
    Formatea el precio límite según la regla SEC 612 (Sub-Penny) y requisitos de Alpaca:
    - Cripto estándar (>= $0.0001): 4 decimales.
    - Micro-cripto (< $0.0001, ej. PEPE, SHIB): hasta 8 decimales (mínimo > 0 para Alpaca).
    - Acciones con precio >= $1.00: 2 decimales ($0.01).
    - Acciones con precio < $1.00: 4 decimales ($0.0001).
    Usa Decimal(str(price)) para evitar artefactos de punto flotante binario.
    """
    if price is None or price <= 0:
        return 0.0
    d = Decimal(str(price))
    if is_crypto:
        if d >= Decimal("0.0001"):
            return float(d.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
        else:
            rounded = float(d.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP))
            return rounded if rounded > 0 else float(d)
    if d >= Decimal("1.00"):
        return float(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    else:
        return float(d.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))


def resolve_exit_price(
    reason: str,
    execution_price: float,
    quote: dict,
    opp_current_price: float,
    last_known_price: float
) -> float:
    """
    Resuelve el precio de salida usando una cadena estricta de respaldo:
    1. Si es STOP: cotización 'bid' en tiempo real (si bid > 0). Si es venta técnica: execution_price.
    2. Fallback 1: 'price' de quote o opp_current_price si bid no está disponible (ej. mercado cerrado).
    3. Fallback 2: last_known_price de la posición.
    4. Si todos son <= 0: devuelve 0.0 (indicando que NO se debe liquidar a cero).
    """
    candidate_price = quote.get("bid", 0.0) if (reason and reason.startswith("STOP")) else execution_price
    if candidate_price is None or candidate_price <= 0:
        candidate_price = quote.get("price", 0.0) or opp_current_price
    if candidate_price is None or candidate_price <= 0:
        candidate_price = last_known_price
        
    return max(0.0, float(candidate_price or 0.0))


def is_crypto_symbol(symbol: str) -> bool:
    """True si el símbolo es una criptomoneda (con guion, barra o continuo como DOGEUSD)."""
    if not symbol:
        return False
    from config import ASSETS
    sym_clean = symbol.upper().replace("-", "").replace("/", "")
    crypto_set = {c.upper().replace("-", "").replace("/", "") for c in ASSETS.get("crypto", [])}
    if sym_clean in crypto_set:
        return True
    if "-USD" in symbol.upper() or "/USD" in symbol.upper():
        return True
    if sym_clean.endswith("USD") and len(sym_clean) > 3:
        known_bases = {"BTC", "ETH", "SOL", "ADA", "XRP", "DOT", "AVAX", "LINK",
                       "DOGE", "LTC", "BCH", "UNI", "AAVE", "ARB", "RENDER", "SHIB",
                       "PEPE", "ONDO", "WIF", "POL"}
        if sym_clean[:-3] in known_bases:
            return True
    return False


def normalize_crypto_symbol(symbol: str) -> str:
    """Normaliza un símbolo cripto al formato canónico con guion (ej: DOGEUSD -> DOGE-USD, DOGE/USD -> DOGE-USD)."""
    if not symbol:
        return ""
    if "/" in symbol:
        return symbol.replace("/", "-")
    sym_clean = symbol.upper().replace("-", "").replace("/", "")
    if sym_clean.endswith("USD") and len(sym_clean) > 3:
        return f"{sym_clean[:-3]}-USD"
    return symbol


def to_alpaca_position_symbol(symbol: str) -> str:
    """
    Convierte el símbolo al formato requerido por los endpoints REST de posición en Alpaca
    (DELETE /v2/positions/{symbol_or_asset_id} y GET /v2/positions/{symbol_or_asset_id}).
    - Para criptomonedas: elimina barras y guiones (ej. 'RENDER-USD' -> 'RENDERUSD', 'BTC/USD' -> 'BTCUSD').
    - Para acciones / ETFs: se mantiene idéntico (ej. 'AAPL' -> 'AAPL').
    """
    if not symbol:
        return ""
    if is_crypto_symbol(symbol):
        return symbol.upper().replace("-", "").replace("/", "")
    return symbol

