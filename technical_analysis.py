"""
==============================================
ANALISIS TECNICO - BOT TRADING
==============================================
Calcula indicadores avanzados y genera señales
basadas en puntuación ponderada.
"""

import pandas as pd
import numpy as np
import logging
from typing import Tuple, Dict, Optional
from config import INDICATORS, SIGNAL_CONFIG

logger = logging.getLogger(__name__)

# ==========================================
# INDICADORES TECNICOS
# ==========================================

class TechnicalAnalyzer:
    """Calcula todos los indicadores técnicos."""
    
    @staticmethod
    def calculate_sma(df: pd.DataFrame, period: int) -> pd.Series:
        """Media Móvil Simple."""
        return df['Close'].rolling(window=period).mean()
    
    @staticmethod
    def calculate_rsi(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        Índice de Fuerza Relativa (RSI).
        Rango: 0-100
        < 30: Sobreventa (potencial compra)
        > 70: Sobrecompra (potencial venta)
        """
        delta = df['Close'].diff()
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)
        
        avg_gain = gain.rolling(period).mean()
        avg_loss = loss.rolling(period).mean()
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    @staticmethod
    def calculate_macd(df: pd.DataFrame, 
                      fast: int = 12, 
                      slow: int = 26, 
                      signal: int = 9) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """
        MACD (Moving Average Convergence Divergence).
        Returns: MACD line, Signal line, Histogram
        """
        ema_fast = df['Close'].ewm(span=fast, adjust=False).mean()
        ema_slow = df['Close'].ewm(span=slow, adjust=False).mean()
        
        macd = ema_fast - ema_slow
        macd_signal = macd.ewm(span=signal, adjust=False).mean()
        histogram = macd - macd_signal
        
        return macd, macd_signal, histogram
    
    @staticmethod
    def calculate_bollinger_bands(df: pd.DataFrame, 
                                  period: int = 20, 
                                  std_dev: int = 2) -> Tuple[pd.Series, pd.Series, pd.Series]:
        """
        Bandas de Bollinger.
        Returns: Upper band, Middle line, Lower band
        """
        sma = df['Close'].rolling(period).mean()
        std = df['Close'].rolling(period).std()
        
        upper = sma + (std_dev * std)
        lower = sma - (std_dev * std)
        
        return upper, sma, lower
    
    @staticmethod
    def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        Average True Range - Volatilidad.
        Valores altos = mercado volátil.
        """
        high_low = df['High'] - df['Low']
        high_close = np.abs(df['High'] - df['Close'].shift())
        low_close = np.abs(df['Low'] - df['Close'].shift())
        
        tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr = tr.rolling(period).mean()
        
        return atr
    
    @staticmethod
    def calculate_obv(df: pd.DataFrame) -> pd.Series:
        """
        On-Balance Volume - Confirmación de tendencia.
        """
        obv = (np.sign(df['Close'].diff()) * df['Volume']).fillna(0).cumsum()
        return obv
    
    @staticmethod
    def calculate_adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        Average Directional Index - Fuerza de la tendencia.
        > 25: Tendencia fuerte
        < 20: Tendencia débil
        """
        high_diff = df['High'].diff()
        low_diff = -df['Low'].diff()
        
        plus_dm = np.where((high_diff > low_diff) & (high_diff > 0), high_diff, 0)
        minus_dm = np.where((low_diff > high_diff) & (low_diff > 0), low_diff, 0)
        
        tr = (df['High'] - df['Low']).rolling(period).mean()
        plus_di = 100 * pd.Series(plus_dm).rolling(period).mean() / tr
        minus_di = 100 * pd.Series(minus_dm).rolling(period).mean() / tr
        
        adx_raw = 100 * np.abs(plus_di - minus_di) / (plus_di + minus_di)
        adx = adx_raw.rolling(period).mean()
        
        return adx.fillna(0)
    
    @staticmethod
    def calculate_stochastic(df: pd.DataFrame, period: int = 14) -> Tuple[pd.Series, pd.Series]:
        """
        Estocástico - Momentum.
        Returns: %K y %D (signal)
        """
        low_min = df['Low'].rolling(period).min()
        high_max = df['High'].rolling(period).max()
        
        k_percent = 100 * (df['Close'] - low_min) / (high_max - low_min)
        d_percent = k_percent.rolling(3).mean()
        
        return k_percent, d_percent


# ==========================================
# ANÁLISIS Y SCORING DE SEÑALES
# ==========================================

class SignalAnalyzer:
    """Analiza señales y genera score de compra/venta."""
    
    def __init__(self, df: pd.DataFrame, symbol: str, asset_type: str = "normal", source: str = "unknown"):
        self.df = df.copy()
        self.symbol = symbol
        self.asset_type = asset_type
        self.source = source
        self.latest = self.df.iloc[-1]
        self.score = {}
        self.is_speculative = self.asset_type in ["warrant", "penny"] or "speculative" in self.source
        
        # Calcular todos los indicadores
        self._calculate_all_indicators()
    
    def _calculate_all_indicators(self):
        """Calcula todos los indicadores una sola vez."""
        # SMA
        for period in INDICATORS["sma_periods"]:
            self.df[f"SMA_{period}"] = TechnicalAnalyzer.calculate_sma(self.df, period)
        
        # RSI
        self.df["RSI"] = TechnicalAnalyzer.calculate_rsi(self.df, INDICATORS["rsi_period"])
        
        # MACD
        macd, signal, histogram = TechnicalAnalyzer.calculate_macd(
            self.df,
            INDICATORS["macd_short"],
            INDICATORS["macd_long"],
            INDICATORS["macd_signal"]
        )
        self.df["MACD"] = macd
        self.df["MACD_Signal"] = signal
        self.df["MACD_Histogram"] = histogram
        
        # Bollinger Bands
        upper, middle, lower = TechnicalAnalyzer.calculate_bollinger_bands(
            self.df,
            INDICATORS["bb_period"],
            INDICATORS["bb_std_dev"]
        )
        self.df["BB_Upper"] = upper
        self.df["BB_Middle"] = middle
        self.df["BB_Lower"] = lower
        
        # ATR
        self.df["ATR"] = TechnicalAnalyzer.calculate_atr(self.df, INDICATORS["atr_period"])
        
        # Volume
        self.df["Volume_SMA"] = self.df["Volume"].rolling(INDICATORS["volume_period"]).mean()
        
        # OBV
        self.df["OBV"] = TechnicalAnalyzer.calculate_obv(self.df)
        
        # ADX
        self.df["ADX"] = TechnicalAnalyzer.calculate_adx(self.df, 14)
        
        # Stochastic
        k, d = TechnicalAnalyzer.calculate_stochastic(self.df, 14)
        self.df["Stoch_K"] = k
        self.df["Stoch_D"] = d
        
        self.latest = self.df.iloc[-1]
    
    def _score_trend(self) -> float:
        """Evalúa la tendencia (0-3 puntos)."""
        score = 0
        price = self.latest["Close"]
        sma20 = self.latest["SMA_20"]
        sma50 = self.latest["SMA_50"]
        sma200 = self.latest["SMA_200"]
        
        # Uptrend: precio > SMAs
        if price > sma20:
            score += 1
        if price > sma50:
            score += 1
        if price > sma200:
            score += 1
        
        # Ordenamiento correcto de SMAs
        if sma20 > sma50 > sma200:
            score += 1
        
        return min(score / 4 * 3, 3)  # Max 3 puntos
    
    def _score_momentum(self) -> float:
        """Evalúa el momentum (0-2 puntos)."""
        score = 0
        rsi = self.latest["RSI"]
        macd = self.latest["MACD"]
        macd_signal = self.latest["MACD_Signal"]
        
        # RSI: 30-70 es zona neutral, extremos indican oportunidad
        if 30 < rsi < 70:
            score += 0.5
        elif rsi < 30 or rsi > 70:
            score += 1  # Posible reversión
        
        # MACD: crossing indica momentum
        if macd > macd_signal:
            score += 1
        
        return min(score, 2)  # Max 2 puntos
    
    def _score_support_resistance(self) -> float:
        """Evalúa soporte/resistencia (0-2 puntos)."""
        score = 0
        price = self.latest["Close"]
        bb_upper = self.latest["BB_Upper"]
        bb_lower = self.latest["BB_Lower"]
        bb_middle = self.latest["BB_Middle"]
        rsi = self.latest.get("RSI", 50)
        
        # Rebote en soporte o zona baja
        if price <= bb_lower * 1.02:
            score += 1.0  # Soporte (posible compra por rebote)
        elif price >= bb_upper * 0.98:
            # Solo penalizar si hay sobrecompra extrema (RSI > 75)
            if rsi > 75:
                score -= 0.5
            else:
                score += 0.5  # Breakout con impulso sano
        
        # Precio sobre el medio (zona compradora institucional)
        if price > bb_middle:
            score += 0.5
        elif abs(price - bb_middle) / bb_middle < 0.05:
            score += 0.5
        
        return min(max(score, 0), 2)  # Max 2 puntos
    
    def _score_volume(self) -> float:
        """Evalúa el volumen (0-1 punto)."""
        score = 0
        volume = self.latest["Volume"]
        volume_sma = self.latest["Volume_SMA"]
        
        if volume > volume_sma * 1.2:
            score = 1  # Volumen alto = confirmación
        elif volume > volume_sma:
            score = 0.5
        
        return min(score, 1)
    
    def _score_multi_timeframe(self) -> float:
        """Validación multi-timeframe (0-2 puntos)."""
        # En producción, esto analizaría múltiples timeframes
        # Por ahora, usamos ADX para validar fuerza de tendencia
        adx = self.latest["ADX"]
        
        if adx > 25:
            return 2  # Tendencia fuerte confirmada
        elif adx > 20:
            return 1  # Tendencia moderada
        else:
            return 0  # Tendencia débil

    def _calculate_speculative_score(self) -> float:
        """Motor V2 para Warrants y Penny Stocks explosivos."""
        from config import SPECULATIVE_CONFIG
        score_base = 0
        
        volume = self.latest["Volume"]
        volume_sma = self.latest["Volume_SMA"]
        volume_ratio = volume / volume_sma if volume_sma > 0 else 0
        price = self.latest["Close"]
        sma20 = self.latest["SMA_20"]
        rsi = self.latest["RSI"]
        macd, macd_signal = self.latest["MACD"], self.latest["MACD_Signal"]

        min_abs_vol = SPECULATIVE_CONFIG.get("min_absolute_volume", 500000)
        min_vol_ratio = SPECULATIVE_CONFIG.get("min_volume_ratio", 2.5)

        # Filtro letal de microestructura para especulación
        if volume < min_abs_vol or price < SPECULATIVE_CONFIG.get("min_price", 0.10):
            self.score = {"type": "speculative", "reason": "Low absolute volume or price", "total": 0}
            return 0.0

        # 1. Relative Volume (Crítico para especulación) - Hasta 4 puntos
        if volume_ratio > min_vol_ratio:
            score_base += 4
        elif volume_ratio > 1.5:
            score_base += 2
        
        # 2. Breakout Reciente (Precio > SMA20) - Hasta 2 puntos
        if price > sma20:
            score_base += 2
            
        # 3. Momentum Corto Plazo (MACD) - Hasta 2 puntos
        if macd > macd_signal:
            score_base += 2
            
        # 4. RSI (Evitar comprar el tope absoluto) - Hasta 2 puntos
        if 40 < rsi < 80: # Amplio rango para momentum, pero penaliza > 80 (parabólico tardío)
            score_base += 2
            
        self.score = {
            "type": "speculative",
            "volume_ratio": volume_ratio,
            "total": score_base
        }

        return float(score_base)

    def _calculate_buy_the_dip_bonus(self) -> Tuple[float, dict]:
        """
        Detecta rebotes por sobreventa extrema en activos maduros (Buy-The-Dip).
        Cuando un activo líder o maduro experimenta capitulación o pánico (RSI <= 28 y precio
        en o bajo la banda inferior de Bollinger), la estrategia seguidora de tendencia
        castiga las medias móviles. Este módulo reconoce la oportunidad de reversión
        a la media otorgando una bonificación para permitir la compra en el piso.
        """
        dip_cfg = SIGNAL_CONFIG.get("buy_the_dip", {})
        if not dip_cfg.get("enabled", True):
            return 0.0, {}

        price = self.latest["Close"]
        rsi = self.latest.get("RSI", 50.0)
        bb_lower = self.latest.get("BB_Lower", 0.0)
        volume = self.latest.get("Volume", 0.0)
        volume_sma = self.latest.get("Volume_SMA", 0.0)
        stoch_k = self.latest.get("Stoch_K", 50.0)

        is_crypto = self.asset_type == "crypto" or "-USD" in self.symbol or "/" in self.symbol
        if is_crypto:
            from config import CRYPTO_CONFIG
            max_rsi = CRYPTO_CONFIG.get("dip_max_rsi", 32.0)
            bb_tol = CRYPTO_CONFIG.get("dip_bb_tolerance", 1.08)
        else:
            max_rsi = dip_cfg.get("max_rsi", 28.0)
            bb_tol = dip_cfg.get("bb_tolerance", 1.03)

        # Validar condiciones de sobreventa y contacto con banda inferior
        if rsi > max_rsi or bb_lower <= 0 or price > (bb_lower * bb_tol):
            return 0.0, {}

        # 1. Base por nivel de sobreventa (hasta 4.5 pts)
        if rsi <= 15.0:
            base_bonus = 4.5  # Caso NVIDIA ($127, RSI 14): capitulación extrema
        elif rsi <= 20.0:
            base_bonus = 4.0
        elif rsi <= 25.0:
            base_bonus = 3.5
        else:
            base_bonus = 2.5

        # 2. Confirmación por volumen de capitulación (pánico vendedor absorbido)
        vol_bonus = 0.0
        if volume_sma > 0 and volume > (volume_sma * 1.3):
            vol_bonus = 0.5

        # 3. Confirmación estocástica de piso (K < 20)
        stoch_bonus = 0.0
        if stoch_k < 20.0:
            stoch_bonus = 0.5

        total_bonus = min(base_bonus + vol_bonus + stoch_bonus, 5.0)

        meta = {
            "is_buy_the_dip": True,
            "dip_bonus": round(total_bonus, 2),
            "dip_rsi": round(float(rsi), 2),
            "dip_bb_dist_pct": round(float((price - bb_lower) / bb_lower), 4) if bb_lower > 0 else 0.0
        }
        return total_bonus, meta

    def _calculate_institutional_score(self) -> float:
        """Lógica institucional madura (SMA200, MACD, etc.) con soporte para Buy-The-Dip."""
        trend_score = self._score_trend()
        momentum_score = self._score_momentum()
        support_score = self._score_support_resistance()
        volume_score = self._score_volume()
        multi_tf_score = self._score_multi_timeframe()

        # Aplicar pesos
        weights = SIGNAL_CONFIG["weights"]
        total_weight = sum(weights.values())

        base_score = (
            (trend_score / 3 * weights["trend"]) +
            (momentum_score / 2 * weights["momentum"]) +
            (support_score / 2 * weights["support_resistance"]) +
            (volume_score / 1 * weights["volume"]) +
            (multi_tf_score / 2 * weights["multi_timeframe"])
        ) / total_weight * 10

        dip_bonus, dip_meta = self._calculate_buy_the_dip_bonus()
        final_score = min(base_score + dip_bonus, 10.0)

        self.score = {
            "type": "institutional",
            "total": final_score,
            "base_score": base_score,
            "trend": trend_score,
            "momentum": momentum_score,
            "support_resistance": support_score,
            "volume": volume_score,
            "multi_timeframe": multi_tf_score,
        }
        if dip_bonus > 0:
            self.score.update(dip_meta)

        return float(final_score)
    
    def calculate_signal_score(self) -> float:
        """
        Calcula score total de la señal en escala absoluta (0-10) usando el motor adecuado.
        """
        if self.is_speculative:
            return self._calculate_speculative_score()
        else:
            return self._calculate_institutional_score()
    
    def evaluate_signal(self) -> Tuple[Optional[str], float, dict]:
        """
        Estrategia Profesional de Scoring (0-10):
        Si el score >= buy_threshold es BUY. 
        Si el score <= sell_threshold (ej. 3.5) es SELL.
        """
        price = self.latest["Close"]
        
        details = {
            "price": price,
            "rsi": self.latest["RSI"],
            "macd": self.latest["MACD"],
            "adx": self.latest["ADX"],
            "atr": self.latest.get("ATR", 0.0),
            "volume_ratio": self.latest["Volume"] / self.latest["Volume_SMA"] if self.latest["Volume_SMA"] > 0 else 0,
            "source": self.source,
            "asset_type": self.asset_type
        }
        
        # Calcular el score ponderado real en escala absoluta (0 a 10)
        absolute_score = self.calculate_signal_score()
        
        details.update(self.score)
        
        from config import SIGNAL_CONFIG, SPECULATIVE_CONFIG, CRYPTO_CONFIG
        buy_threshold = SIGNAL_CONFIG.get("buy_threshold", 6.8)
        sell_threshold = 10.0 - SIGNAL_CONFIG.get("sell_threshold", 7.0) 
        
        is_crypto = self.asset_type == "crypto" or "-USD" in self.symbol or "/" in self.symbol
        if self.is_speculative:
            min_buy_threshold = SPECULATIVE_CONFIG.get("buy_threshold", 8.0)
        elif is_crypto:
            min_buy_threshold = CRYPTO_CONFIG.get("buy_threshold", 6.5)
        else:
            min_buy_threshold = buy_threshold

        action = None
        if absolute_score >= min_buy_threshold:
            action = "BUY"
        elif absolute_score <= sell_threshold and not self.is_speculative and not is_crypto:
            # En modo especulativo y cripto, nunca vender por oscilación de score bajo;
            # las salidas las gestiona SL/TP/Trailing/Ratchet Stop/MaxHold
            action = "SELL"
            
        # Si está en modo calibración especulativa, marcamos el flag para que main.py intercepte y documente
        if action == "BUY" and self.is_speculative and SPECULATIVE_CONFIG.get("calibration_mode", False):
            logger.info(f"[CALIBRACION ESPECULATIVA] {self.symbol} superó el umbral ({absolute_score:.1f}). Señal marcada para tracking virtual.")
            details["is_calibration"] = True
        else:
            details["is_calibration"] = False

        return action, absolute_score, details
    
    def print_analysis(self):
        """Imprime análisis detallado sin emojis."""
        engine_name = "ESPECULATIVO" if self.is_speculative else "INSTITUCIONAL"
        print(f"\n{'='*60}")
        print(f"ANALISIS TECNICO [{engine_name}]: {self.symbol} (Source: {self.source})")
        print(f"{'='*60}")
        print(f"Precio: {self.latest['Close']:.2f}")
        print(f"SMA20:  {self.latest['SMA_20']:.2f} | SMA50:  {self.latest['SMA_50']:.2f} | SMA200: {self.latest['SMA_200']:.2f}")
        print(f"RSI:    {self.latest['RSI']:.2f} | ADX: {self.latest['ADX']:.2f}")
        print(f"MACD:   {self.latest['MACD']:.4f} | Signal: {self.latest['MACD_Signal']:.4f}")
        print(f"Volume: {self.latest['Volume']:.0f} (SMA: {self.latest['Volume_SMA']:.0f})")
        print(f"Score Total: {self.score.get('total', 0):.2f}/10.0")
        print(f"{'='*60}\n")
