"""
==============================================
CONFIGURACION CENTRALIZADA - BOT TRADING
==============================================
Este archivo contiene TODOS los parametros del bot.
Ajusta aqui sin tocar el codigo principal.
"""

import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()

try:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())
except ImportError:
    pass

# ==========================================
# ACTIVOS A MONITOREAR
# ==========================================
ASSETS = {
    # CRIPTOMONEDAS (Negociables en Alpaca y monitoreadas vía Binance/Alpaca)
    "crypto": [
        "BTC-USD", "ETH-USD", "SOL-USD", "ADA-USD", "XRP-USD", "AVAX-USD", "LINK-USD", "DOGE-USD",
        "SHIB-USD", "ARB-USD", "RENDER-USD", "UNI-USD", "ONDO-USD", "PEPE-USD", "WIF-USD", "POL-USD"
    ],
    
    # ACCIONES TECH Y ETFs (AlphaVantage/Tiingo)
    "stocks": ["AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "GOOGL", "SPY", "QQQ", "NU"],
    
    # DIVISAS (Forex vía Tiingo - tickers sin guion)
    "forex": ["EURUSD=X", "GBPUSD=X", "JPY=X", "AUDUSD=X", "USDMXN=X", "EURMXN=X", "GBPMXN=X", "CADMXN=X" ],
}

# ==========================================
# SCREENER DINÁMICO
# ==========================================
SCREENER_CONFIG = {
    "enabled": True,
    "max_dynamic_stocks": 120, # Ampliado para soportar hasta 120 candidatos (Screener V2)
    # Asignación de cuotas por universo (Screener V2)
    "allocation": {
        "speculative": 20,    # Universo A: Movers, Gainers, Active
        "institutional": 60,  # Universo B: Momentum Real / Relative Strength
        "highs": 20,          # Universo C: 52 Week Highs
        "watchlist": 20       # Universo D: Lista fija institucional / Mid-Caps investigadas
    },
    "min_dollar_volume": 5000000, # Filtro de liquidez: mínimo $5M USD volumen diario en institucional
    "watchlist": [
        # Líderes Institucionales & Semiconductores
        "NVDA", "META", "AMZN", "MSFT", "GOOGL", "AVGO", "TSM", "COST",
        # Crecimiento, Ciberseguridad & AI Infrastructure
        "PLTR", "CRWD", "COIN", "AMD", "VRT", "APP", "NOW",
        # Energía y Materias Primas de Alta Liquidez
        "FANG", "EOG"
    ]
}

# Parámetros para el motor especulativo (Screener V2)
SPECULATIVE_CONFIG = {
    "min_volume_ratio": 2.5,         # Volumen relativo mínimo vs SMA
    "min_absolute_volume": 500000,   # Volumen absoluto mínimo (500k acciones) para evitar manipulación
    "min_price": 0.10,               # Evitar basura extrema
    "ignore_sma200": True,           # Permitir operar breakouts sin tendencia larga madura
    "calibration_mode": False,       # False para ejecutar compras reales en el broker
    "buy_threshold": 8.0,            # Exigir score alto (>= 8.0) para asegurar impulso explosivo
    "max_hold_days": 2,              # Salida rápida: máximo 2 días si no despega
}

# ==========================================
# CONFIGURACIÓN ESPECÍFICA PARA CRIPTO
# ==========================================
CRYPTO_CONFIG = {
    "enabled": True,
    "timeframe": "4h",               # Velas 4H para mayor agilidad y capturar giros con precisión
    "buy_threshold": 6.5,            # Umbral de compra ajustado para criptomonedas (0-10)
    "allow_buy_the_dip": True,       # Habilitar compras en sobreventa severa / capitulación
    "dip_max_rsi": 32.0,             # RSI para calificar sobreventa en cripto
    "dip_bb_tolerance": 1.08,        # Margen sobre banda inferior (+8% por mayor volatilidad)
    "scan_interval_hours": 4,        # Escanear compras de cripto cada 4 horas en modo auto
    "min_order_usd": 10.0,           # Mínimo nocional exigido por Binance ($10 USD)
    "dynamic_sizing": True,          # Asignación 100% dinámica según saldo disponible en Binance (sin quemar montos fijos)
    "max_buys_per_scan": 3,          # Máximo de compras de cripto por escaneo (evita sobreexposición)

    # Ratchet Trailing Stop dinámico (Protección de Ganancias Cripto por Fases)
    "ratchet_stop": {
        "enabled": True,
        # Fase 1: Break-Even (alcanzar +5% de ganancia máxima)
        "be_trigger_pct": 0.05,
        "be_lock_pct": 0.005,        # Asegurar +0.5% (cubre spread/comisión)
        # Fase 2: Profit Lock (alcanzar +10% de ganancia máxima)
        "lock_trigger_pct": 0.10,
        "lock_profit_pct": 0.07,     # Bloquear +7.0% de ganancia
        # Fase 3: Trailing Ceñido (alcanzar +15% de ganancia máxima)
        "tight_trigger_pct": 0.15,
        "tight_atr_mult": 1.0,       # Ceñir trailing a 1.0x ATR (en vez del 2.0x normal)
    }
}

# ==========================================
# FILTRO DE FUERZA RELATIVA (RELATIVE STRENGTH VS BENCHMARK)
# ==========================================
RELATIVE_STRENGTH_CONFIG = {
    "enabled": True,
    "stock_benchmark": "SPY",             # Benchmark para acciones institucionales
    "stock_lookback_days": 20,            # Ventana de 20 días para comparar rendimiento vs SPY
    "min_stock_rs_ratio": 1.0,            # Retorno acción >= Retorno SPY (alpha >= 0)
    "crypto_benchmark": "BTC-USD",        # Benchmark para altcoins
    "crypto_lookback_days": 14,           # Ventana de 14 días para altcoins vs BTC
    "min_crypto_rs_ratio": 0.95,          # Retorno Altcoin >= 95% del retorno de BTC
    "allow_buy_the_dip": True,            # Permitir compras en sobreventa extrema (Buy-The-Dip) sin penalizar por RS
    "exempt_asset_types": ["warrant", "penny"] # ¡Penny stocks y warrants 100% EXENTOS de este filtro!
}

# ==========================================
# PARAMETROS DE DESCARGA DE DATOS
# ==========================================
DATA_CONFIG = {
    "days_history": 730,           # 2 años de histórico
    "cache_enabled": False,         # Activado temporalmente para evadir limites de API
    "cache_dir": "./data_cache",    # Directorio de cache
}

# ==========================================
# INDICADORES TECNICOS
# ==========================================
INDICATORS = {
    # SMA (Media Móvil Simple)
    "sma_periods": [20, 50, 200],
    
    # RSI (Índice de Fuerza Relativa)
    "rsi_period": 14,
    "rsi_oversold": 30,     # RSI < 30 = posible compra
    "rsi_overbought": 70,   # RSI > 70 = posible venta
    
    # MACD (Moving Average Convergence Divergence)
    "macd_short": 12,
    "macd_long": 26,
    "macd_signal": 9,
    
    # Bollinger Bands
    "bb_period": 20,
    "bb_std_dev": 2,
    
    # ATR (Average True Range) - para volatilidad
    "atr_period": 14,
    
    # Volume
    "volume_period": 20,
}

# ==========================================
# LOGICA DE SEÑALES (SCORING)
# ==========================================
SIGNAL_CONFIG = {
    # Umbral minimo de puntuacion para generar alerta
    "buy_threshold": 6.8,    # 0-10 (calibrado para breakouts y tendencias institucionales)
    "sell_threshold": 7.0,   # 0-10
    
    # Pesos para cada indicador (suma = 10)
    "weights": {
        "trend": 3,           # Tendencia (precio > SMA50/200)
        "momentum": 2,        # RSI + MACD
        "support_resistance": 2,  # Bollinger Bands
        "volume": 1,          # Volumen
        "multi_timeframe": 2,  # Validación en multiples timeframes
    },

    # Configuración de rebotes en sobreventa extrema (Buy The Dip)
    "buy_the_dip": {
        "enabled": True,
        "max_rsi": 28.0,          # Umbral de RSI para calificar sobreventa severa
        "bb_tolerance": 1.03,     # Margen sobre la banda inferior de Bollinger (+3%)
    }
}

# ==========================================
# MICROESTRUCTURA Y CATEGORIZACION DE ACTIVOS
# ==========================================
MICROSTRUCTURE_CONFIG = {
    # Definición de riesgo, spread máximo y multiplicadores ATR por categoría
    "warrant": {
        "max_pos_pct": 0.02,        # Máximo 2% del capital en 1 warrant (~$970)
        "max_spread_pct": 0.15,     # Rechazar si el spread Bid/Ask > 15%
        "atr_sl_mult": 3.5,         # Stop Loss inicial a 3.5x ATR
        "atr_ts_mult": 3.0,         # Trailing Stop a 3.0x ATR
        "take_profit_pct": 0.20,    # Take Profit fijo al +20%
        "max_hold_days": 1          # Intradía: máx 1 día (cierre forzoso 15:50 NY, cero overnight)
    },
    "penny": {
        "max_pos_pct": 0.03,        # Máximo 3% del capital en 1 penny stock (~$1,450)
        "max_spread_pct": 0.08,     # Rechazar si el spread > 8%
        "atr_sl_mult": 2.5,
        "atr_ts_mult": 2.0,
        "take_profit_pct": 0.20,    # Take Profit fijo al +20%
        "max_hold_days": 1          # Intradía: máx 1 día (cierre forzoso 15:50 NY, cero overnight)
    },
    "normal": {
        "max_pos_pct": 0.08,        # Máximo 8% del capital (~$3,880) para dar liquidez a acciones líderes
        "max_spread_pct": 0.02,     # Rechazar si el spread > 2%
        "atr_sl_mult": 2.0,
        "atr_ts_mult": 1.5,
        "take_profit_pct": 0.20,    # Take profit objetivo +20%
        "max_hold_days": 30,        # Dejar correr la tendencia institucional

        # Ratchet Trailing Stop dinámico (Protección de Ganancias para Acciones)
        "ratchet_stop": {
            "enabled": True,
            # Fase 1: Break-Even (alcanzar +3.5% de ganancia máxima)
            "be_trigger_pct": 0.035,
            "be_lock_pct": 0.002,       # Asegurar +0.2% (cubre spread/comisión)
            # Fase 2: Profit Lock (alcanzar +7.0% de ganancia máxima)
            "lock_trigger_pct": 0.070,
            "lock_profit_pct": 0.045,   # Bloquear +4.5% de ganancia neta
            # Fase 3: Trailing Ceñido (alcanzar +12.0% de ganancia máxima)
            "tight_trigger_pct": 0.120,
            "tight_atr_mult": 1.0,      # Ceñir trailing a 1.0x ATR desde el máximo
        }
    },
    "crypto": {
        "max_pos_pct": 0.05,
        "max_spread_pct": 0.03,
        "atr_sl_mult": 3.0,             # Stop Loss inicial a 3.0x ATR para absorber volatilidad en rebotes Buy-the-Dip
        "atr_ts_mult": 2.0,
        "take_profit_pct": 0.20,
        "max_hold_days": 14
    },
    "forex": {
        "max_pos_pct": 0.05,
        "max_spread_pct": 0.01,
        "atr_sl_mult": 1.5,
        "atr_ts_mult": 1.0,
        "take_profit_pct": 0.05,
        "max_hold_days": 14
    }
}

# ==========================================
# GESTION DE RIESGOS
# ==========================================
RISK_CONFIG = {
    # Portfolio
    "starting_capital": 100000,
    "forex_starting_capital": 10000,
    "risk_per_trade": 0.01,         # Riesgamos 1% del capital base por trade (Risk Parity)
    "max_positions_per_type": {
        "stocks": 20,
        "crypto": 5,
        "forex": 5
    },
    "max_buys_per_scan": 5,         # Máximo de candidatos BUY auditados y ejecutados para acciones por escaneo
    "max_drawdown": 0.15,           # Detener si pierde 15% del capital

    # Los Stops fijos ya no se usan directamente, se usa ATR.
    # Se mantienen por si falla el calculo del ATR (Fallback)
    "stop_loss_pct": 0.10,          
    "take_profit_pct": 0.20,

    # Trailing Stop adaptativo basado en ATR activo por defecto
    "trailing_stop_enabled": True,
    
    # [FASE 2] Blindaje Especulativo (Sandbox Control)
    "max_speculative_dollars": 500.0,       # Máximo $500 USD por posición en warrants y pennys
    "max_speculative_portfolio_pct": 0.10,  # Máximo 10% del portafolio invertido en warrants y pennys
    
    # Time-based exit
    "max_hold_days": 30,            # Cerrar si pasa 1 mes
}

# ==========================================
# REGIMEN DE MERCADO (FILTRO MACRO)
# ==========================================
MARKET_REGIME_CONFIG = {
    "enabled": True,
    "benchmark": "SPY",                  # Índice rector de Wall Street
    "sma_period": 200,                   # Media móvil simple de 200 días
    "allow_stocks_if_bearish": False,    # Si SPY < SMA200, bloquear compras generales de acciones
    "allow_speculative_if_bearish": True, # Permitir especulativas con volumen/momentum propio
    "allow_buy_the_dip_if_bearish": True, # Permitir rebotes institucionales en capitulación extrema
    "bearish_min_score": 8.0,            # Exigir score >= 8.0 (alta convicción) si SPY < SMA200
    "bearish_max_spread_pct": 0.02,      # Máximo spread 2.0% en mercado bajista para evitar trampas
    "bearish_position_size_mult": 0.5,   # Reducir tamaño al 50% en régimen bajista (modo defensivo)
}

# ==========================================
# FRENO DE EMERGENCIA POR PERDIDAS (CIRCUIT BREAKER)
# ==========================================
CIRCUIT_BREAKER_CONFIG = {
    "enabled": True,
    "max_daily_loss_pct": 0.02,          # Congelar compras si la cuenta pierde >= 2.0% en el día
    "max_weekly_loss_pct": 0.05,         # Congelar compras si la cuenta pierde >= 5.0% en la semana
}

# ==========================================
# HORARIOS (MODO AUTO) Y STOPS EN EL BROKER
# ==========================================
# El cron corre `python main.py --mode auto` cada 15 minutos y el código decide qué hacer:
# - Escaneo completo de acciones 1 vez al día cerca del cierre (vela diaria casi completa = igual que el backtest).
# - Escaneo de cripto/forex 1 vez al día después del cierre de la vela diaria UTC.
# - En las demás corridas: solo monitor de salidas (SL/TP/timeout) y actualización de stops en Alpaca.
SCHEDULE_CONFIG = {
    "timezone": "America/New_York",
    "stocks_scan_time": "15:40",          # Hora NY del escaneo diario de acciones institucionales
    "pennies_scan_time": "10:00",         # Hora NY del escaneo matutino de momentum en penny stocks
    "pennies_force_close_time": "15:50",  # Hora NY de cierre forzoso intradía para penny stocks (cero overnight)
    "min_minutes_before_close": 5,        # No escanear si faltan menos minutos para el cierre
    "daily_24h_scan_time_utc": "00:05",   # Escaneo diario de cripto y forex (hora UTC)
    "crypto_scan_interval_hours": 4,      # Intervalo entre escaneos de compras de cripto (sincronizado con velas de 4h)
    "state_file": "scheduler_state.json",
    # Stops de protección en Alpaca (opción A)
    "protective_stops_enabled": True,
    "stop_replace_min_pct": 0.002,        # Reemplazar el stop solo si sube al menos 0.2%
}

# ==========================================
# INTEGRACION CON IA (GEMINI)
# ==========================================
AI_CONFIG = {
    "enabled": True,
    "model": "gemini-3.5-flash-lite",
    "use_for_validation": True,    # Validar señales con IA
    "use_for_news": True,           # Analizar noticias
    "sentiment_impact": 0.15,       # Impacto del sentimiento (15%) para no hundir señales técnicas con 5.0 neutral
    "max_audits_per_scan": 5,       # Auditar con IA hasta los 5 mejores candidatos técnicos
}

# ==========================================
# MONITOR EXTERNO (DEAD MAN'S SWITCH)
# ==========================================
HEALTHCHECK_CONFIG = {
    "enabled": True,
    "url": os.environ.get("HEALTHCHECK_URL", ""),  # URL ping de healthchecks.io o similar
}
# ==========================================
# NOTICIAS Y MACRO
# ==========================================
NEWS_CONFIG = {
    "enabled": True,
    "check_frequency_minutes": 60,  # Buscar noticias cada hora
    "language": "en",
    "news_lookback_days": 7,
}

# ==========================================
# BACKTESTING
# ==========================================
BACKTEST_CONFIG = {
    "enabled": False,
    "start_date": "2024-01-01",     # Fecha inicio backtest
    "end_date": "2026-12-31",       # Fecha fin backtest
    "initial_capital": 20000,
    "commission": 0.001,            # 0.1% comisión por trade
    "slippage_pct": 0.002,          # 0.2% slippage
}

# ==========================================
# LOGGING Y ALERTAS (ARCHIVOS MENSUALES)
# ==========================================
LOGGING_CONFIG = {
    "log_dir": os.environ.get("LOGS_DIR", "logs"),
    "log_prefix": "trading",
    "log_file": "logs/trading.log",  # Compatibilidad y fallback
    "monthly_logs": True,            # True para crear archivos separados por mes (ej: logs/trading_2027_01.log)
    "log_level": "INFO",
    "console_output": True,
    "save_daily_report": False,
}

# ==========================================
# APIS Y CREDENCIALES
# ==========================================
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TIINGO_API_KEY = os.environ.get("TIINGO_API_KEY")
NEWSAPI_KEY = os.environ.get("NEWSAPI_KEY")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
BINANCE_API_KEY = os.environ.get("BINANCE_API_KEY", "")
BINANCE_SECRET_KEY = os.environ.get("BINANCE_SECRET_KEY", "")

# ==========================================
# BROKERS (ARQUITECTURA HÍBRIDA: BINANCE REAL / ALPACA PAPER)
# ==========================================
BROKERS_CONFIG = {
    "live_trading_enabled": True,  # CAMBIA A TRUE PARA ENVIAR ORDENES REALES/PAPER

    # ALPACA (Para Acciones y ETFs - Simulación / Paper Trading)
    "alpaca": {
        "api_key": os.environ.get("ALPACA_API_KEY", ""),
        "secret_key": os.environ.get("ALPACA_SECRET_KEY", ""),
        "paper": True, # True para usar https://paper-api.alpaca.markets
    },

    # BINANCE (Para Criptomonedas - Operativa en Real Spot con USDT)
    "binance": {
        "api_key": os.environ.get("BINANCE_API_KEY", ""),
        "secret_key": os.environ.get("BINANCE_SECRET_KEY", ""),
        "testnet": os.environ.get("BINANCE_TESTNET", "false").lower() == "true",
        "enabled": True,
        # Símbolos activos en Binance. Lista vacía [] = todo el catálogo en ASSETS["crypto"] (BTC, ETH, altcoins, memecoins)
        "target_symbols": [],
    }
}

# ==========================================
# TIMEFRAMES PARA ANALISIS
# ==========================================
TIMEFRAMES = {
    "1h": "1H",
    "4h": "4H",
    "1d": "1D",  # Principal
    "1w": "1W",
}

# ==========================================
# ESTRATEGIA (Combina todo)
# ==========================================
STRATEGY_NAME = "AlphaPulse Pro"
STRATEGY_VERSION = "2.3.0"

def print_config():
    """Imprime la configuración actual para debugging."""
    print("=" * 50)
    print("CONFIGURACION ACTIVA DEL BOT")
    print("=" * 50)
    print(f"Activos: {sum(len(v) for v in ASSETS.values())}")
    print(f"Capital inicial: ${RISK_CONFIG['starting_capital']}")
    print(f"Riesgo por trade: {RISK_CONFIG['risk_per_trade']*100}%")
    print(f"Stop Loss: {RISK_CONFIG['stop_loss_pct']*100}%")
    print(f"Take Profit: {RISK_CONFIG['take_profit_pct']*100}%")
    print(f"Señal compra threshold: {SIGNAL_CONFIG['buy_threshold']}/10")
    print(f"IA Enabled: {AI_CONFIG['enabled']}")
    print("=" * 50)
