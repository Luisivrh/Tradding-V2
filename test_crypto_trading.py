"""
==============================================
TESTS DE TRADING Y ANÁLISIS DE CRIPTOMONEDAS
==============================================
Verifica que:
1. DataFetcher descargue o utilice fallbacks para criptomonedas y calcule fuerza relativa.
2. SignalAnalyzer aplique CRYPTO_CONFIG y buy_the_dip adaptado a cripto.
3. RiskManager permita tamaños fraccionales (< 1.0) para criptomonedas.
4. Scheduler programe el escaneo periódico de cripto (crypto_scan).
5. AIAnalyzer genere prompts especializados de riesgo de protocolo para cripto.
6. Filtro de Fuerza Relativa exima a warrants/pennys y filtre acciones débiles vs SPY.
"""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import pandas as pd
import numpy as np

from config import ASSETS, CRYPTO_CONFIG, MICROSTRUCTURE_CONFIG, SCHEDULE_CONFIG, RELATIVE_STRENGTH_CONFIG, SCREENER_CONFIG
from technical_analysis import SignalAnalyzer
from risk_management import RiskManager
from scheduler import decide_tasks
from ai_analyzer import AIAnalyzer
from data_fetcher import DataFetcher


class TestCryptoTrading(unittest.TestCase):

    def setUp(self):
        # Crear un dataframe sintético de 250 velas diarias
        dates = pd.date_range(end=datetime.now(), periods=250, freq="D")
        np.random.seed(42)
        close = np.linspace(60000, 45000, 250) + np.random.normal(0, 500, 250)
        high = close + np.random.uniform(100, 1000, 250)
        low = close - np.random.uniform(100, 1000, 250)
        open_p = close + np.random.normal(0, 200, 250)
        volume = np.random.uniform(1000, 5000, 250)

        self.df = pd.DataFrame({
            "Open": open_p,
            "High": high,
            "Low": low,
            "Close": close,
            "Volume": volume
        }, index=dates)

    def test_expanded_crypto_catalog_count(self):
        """Verifica que el catálogo cripto contenga al menos 16 activos líquidos."""
        self.assertGreaterEqual(len(ASSETS["crypto"]), 16)
        # Comprobar tokens clave
        for token in ["BTC-USD", "ETH-USD", "SOL-USD", "DOGE-USD", "AVAX-USD", "ARB-USD"]:
            self.assertIn(token, ASSETS["crypto"])

    def test_expanded_screener_allocation(self):
        """Verifica que el screener dinámico soporte 120 activos."""
        self.assertEqual(SCREENER_CONFIG["max_dynamic_stocks"], 120)
        total_alloc = sum(SCREENER_CONFIG["allocation"].values())
        self.assertEqual(total_alloc, 120)

    def test_crypto_buy_the_dip_tolerance(self):
        """Verifica que el margen Bollinger de Buy-The-Dip se adapte a la volatilidad cripto."""
        df_dip = self.df.copy()
        df_dip.iloc[-5:, df_dip.columns.get_loc("Close")] = [40000, 38000, 35000, 33000, 32000]
        df_dip.iloc[-5:, df_dip.columns.get_loc("Low")] = [39000, 37000, 34000, 32000, 31000]

        analyzer = SignalAnalyzer(df_dip, "BTC-USD", asset_type="crypto")
        bonus, meta = analyzer._calculate_buy_the_dip_bonus()

        self.assertTrue(analyzer.latest["RSI"] < 35.0)
        if analyzer.latest["Close"] <= analyzer.latest["BB_Lower"] * CRYPTO_CONFIG.get("dip_bb_tolerance", 1.08):
            self.assertGreater(bonus, 0.0)
            self.assertTrue(meta.get("is_buy_the_dip", False))

    def test_crypto_fractional_position_size(self):
        """Verifica que RiskManager admita cantidades menores a 1.0 unidad (fracciones) para cripto."""
        rm = RiskManager(starting_capital=50000, in_memory=True)
        price = 50000.0
        atr = 2000.0
        qty = rm._calculate_position_size(entry_price=price, atr=atr, asset_type="crypto")

        self.assertGreater(qty, 0.0)
        self.assertLess(qty, 1.0)
        self.assertAlmostEqual(qty * price, 2500.0, delta=100.0)

    def test_non_crypto_rejects_sub_unit(self):
        """Verifica que acciones normales sigan requiriendo al menos 1 acción entera."""
        rm = RiskManager(starting_capital=1000, in_memory=True)
        price = 2000.0
        atr = 50.0
        qty = rm._calculate_position_size(entry_price=price, atr=atr, asset_type="normal")
        self.assertEqual(qty, 0.0)

    def test_scheduler_crypto_interval_due(self):
        """Verifica que el planificador active crypto_scan si transcurrieron más de crypto_scan_interval_hours."""
        now_utc = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        last_scan = (now_utc - timedelta(hours=5)).isoformat()
        state = {"last_crypto_scan_utc": last_scan, "daily_24h_scan_date": "2026-12-08"}

        tasks = decide_tasks(now_utc, market_open=True, next_close=None, state=state)
        self.assertTrue(tasks["crypto_scan"])
        self.assertFalse(tasks["monitor_crypto"])

    def test_scheduler_crypto_interval_not_due(self):
        """Verifica que si el escaneo cripto fue reciente, monitor_crypto tome el control."""
        now_utc = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        last_scan = (now_utc - timedelta(hours=1)).isoformat()
        state = {"last_crypto_scan_utc": last_scan, "daily_24h_scan_date": "2026-12-08"}

        tasks = decide_tasks(now_utc, market_open=True, next_close=None, state=state)
        self.assertFalse(tasks["crypto_scan"])
        self.assertTrue(tasks["monitor_crypto"])

    def test_ai_analyzer_crypto_prompt(self):
        """Verifica que AIAnalyzer use el prompt especializado de auditoría de protocolo para cripto."""
        ai = AIAnalyzer()
        ai.enabled = True
        ai.client = MagicMock()

        mock_response = MagicMock()
        mock_response.text = '{"approved": true, "conviction_score": 8.0, "is_transitory_dip": true, "reason": "Red saludable"}'
        ai.client.models.generate_content.return_value = mock_response

        with patch.object(ai, "fetch_news", return_value="Titulares de prueba BTC"):
            approved, reason = ai.audit_risk_veto("BTC-USD", "crypto", {"price": 47000.0, "rsi": 25.0})

        self.assertTrue(approved)
        call_args = ai.client.models.generate_content.call_args
        prompt_sent = call_args.kwargs.get("contents", "")
        self.assertIn("CRIPTO", prompt_sent)
        self.assertIn("hackeo", prompt_sent.lower())

    def test_relative_strength_calculation(self):
        """Verifica el cálculo de Alpha y Fuerza Relativa en DataFetcher."""
        fetcher = DataFetcher()

        # Mock de benchmark df (+10% retorno)
        dates = pd.date_range(end=datetime.now(), periods=30, freq="D")
        bench_prices = np.linspace(100, 110, 30)
        bench_df = pd.DataFrame({"Close": bench_prices}, index=dates)

        # Mock de activo (+20% retorno -> Outperforming)
        sym_strong_prices = np.linspace(100, 120, 30)
        sym_strong_df = pd.DataFrame({"Close": sym_strong_prices}, index=dates)

        # Mock de activo (+5% retorno -> Underperforming)
        sym_weak_prices = np.linspace(100, 105, 30)
        sym_weak_df = pd.DataFrame({"Close": sym_weak_prices}, index=dates)

        with patch.object(fetcher, "fetch_stock", return_value=bench_df):
            # Activo fuerte
            rs_strong = fetcher.calculate_relative_strength(sym_strong_df, benchmark="SPY", lookback_days=20)
            self.assertTrue(rs_strong["valid"])
            self.assertGreater(rs_strong["alpha"], 0.0)

            # Activo débil
            rs_weak = fetcher.calculate_relative_strength(sym_weak_df, benchmark="SPY", lookback_days=20)
            self.assertTrue(rs_weak["valid"])
            self.assertLess(rs_weak["alpha"], 0.0)

    def test_relative_strength_exempts_pennys_and_warrants(self):
        """Verifica que las penny stocks y warrants queden 100% exentas del filtro de Fuerza Relativa vs SPY."""
        from main import TradingBot
        bot = TradingBot(dry_run=True)

        # Señal de Warrant con score alto (8.5) pero sin Fuerza Relativa
        opp_warrant = {
            "symbol": "CYABW",
            "signal_type": "BUY",
            "score": 8.5,
            "current_price": 0.50,
            "details": {
                "asset_type": "warrant",
                "source": "speculative",
                "atr": 0.05
            }
        }

        # Simular que el benchmark tiene retorno mayor para que fallara si no estuviera exento
        with patch.object(bot.data_fetcher, "get_market_regime", return_value={"is_bullish": True}):
            with patch.object(bot.ai_analyzer, "audit_risk_veto", return_value=(True, "Mock Aprobado")):
                with patch.object(bot.data_fetcher, "calculate_relative_strength", return_value={"valid": True, "alpha": -0.15, "ratio": 0.8}):
                    validated = bot.validate_signals_with_context([opp_warrant])
                    self.assertEqual(len(validated), 1)
                    self.assertEqual(validated[0]["symbol"], "CYABW")

    def test_relative_strength_rejects_weak_institutional_stock(self):
        """Verifica que acciones institucionales débiles frente a SPY sean rechazadas."""
        from main import TradingBot
        bot = TradingBot(dry_run=True)

        opp_stock = {
            "symbol": "INTC",
            "signal_type": "BUY",
            "score": 7.5,
            "current_price": 30.0,
            "details": {
                "asset_type": "normal",
                "source": "institutional",
                "atr": 1.0
            }
        }

        # Simular que INTC tiene alpha negativo vs SPY (-10%)
        with patch.object(bot.data_fetcher, "get_market_regime", return_value={"is_bullish": True}):
            with patch.object(bot.ai_analyzer, "audit_risk_veto", return_value=(True, "Mock Aprobado")):
                with patch.object(bot.data_fetcher, "calculate_relative_strength", return_value={
                    "valid": True, "alpha": -0.10, "ratio": 0.88, "symbol_return": -0.05, "benchmark_return": +0.05
                }):
                    validated = bot.validate_signals_with_context([opp_stock])
                    self.assertEqual(len(validated), 0)  # Rechazado por debilidad relativa vs SPY

    def test_crypto_ratchet_phase1_break_even(self):
        """Verifica Fase 1: Break-Even al alcanzar +5% de ganancia en cripto."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="DOGE-USD",
            price=0.0447,
            side="BUY",
            atr=0.002,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-15T12:00:00",
            forced_quantity=1000,
            bypass_filters=True
        )
        initial_sl = pos.stop_loss

        # Precio sube a +5.15% ($0.0470)
        rm.check_exit_conditions({"DOGE-USD": {"price": 0.0470, "atr": 0.002}}, update_trailing=True)

        self.assertEqual(pos.ratchet_stage, "BREAK_EVEN")
        expected_be = 0.0447 * 1.005  # +0.5%
        self.assertGreaterEqual(pos.stop_loss, expected_be)
        self.assertGreater(pos.stop_loss, initial_sl)

    def test_crypto_ratchet_phase2_profit_lock(self):
        """Verifica Fase 2: Profit Lock al alcanzar +10% de ganancia en cripto (caso DOGE)."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="DOGE-USD",
            price=0.0447,
            side="BUY",
            atr=0.0025,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-15T12:00:00",
            forced_quantity=1000,
            bypass_filters=True
        )

        # Precio sube a +11.86% ($0.0500)
        rm.check_exit_conditions({"DOGE-USD": {"price": 0.0500, "atr": 0.0025}}, update_trailing=True)

        self.assertEqual(pos.ratchet_stage, "PROFIT_LOCK")
        expected_lock = 0.0447 * 1.07  # +7.0%
        self.assertGreaterEqual(pos.stop_loss, expected_lock)

        # Si el precio retrocede por debajo del stop bloqueado, se dispara salida por Ratchet
        exits = rm.check_exit_conditions({"DOGE-USD": {"price": 0.0470, "atr": 0.0025}}, update_trailing=False)
        self.assertEqual(len(exits), 1)
        self.assertIn("STOP_LOSS_RATCHET_PROFIT_LOCK", exits[0]["details"]["reason"])

    def test_crypto_ratchet_phase3_tight_trailing(self):
        """Verifica Fase 3: Trailing Ceñido (1.0x ATR) al alcanzar +15% de ganancia."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="DOGE-USD",
            price=0.0447,
            side="BUY",
            atr=0.0010,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-15T12:00:00",
            forced_quantity=1000,
            bypass_filters=True
        )

        # Precio sube a +16.33% ($0.0520)
        rm.check_exit_conditions({"DOGE-USD": {"price": 0.0520, "atr": 0.0010}}, update_trailing=True)

        self.assertEqual(pos.ratchet_stage, "TIGHT_TRAILING")
        # Trailing ceñido a 1.0x ATR desde el máximo: 0.0520 - 0.0010 = 0.0510
        self.assertAlmostEqual(pos.stop_loss, 0.0510, places=4)

    def test_crypto_ratchet_stop_never_moves_down(self):
        """Verifica que el Stop Loss de cripto nunca baje al retroceder el precio."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="DOGE-USD",
            price=0.0447,
            side="BUY",
            atr=0.0025,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-15T12:00:00",
            forced_quantity=1000,
            bypass_filters=True
        )

        # Sube a +12% y bloquea en Fase 2
        rm.check_exit_conditions({"DOGE-USD": {"price": 0.0500, "atr": 0.0025}}, update_trailing=True)
        locked_sl = pos.stop_loss

        # Retrocede a $0.0490 con ATR mayor
        rm.check_exit_conditions({"DOGE-USD": {"price": 0.0490, "atr": 0.0030}}, update_trailing=True)
        self.assertEqual(pos.stop_loss, locked_sl)

    def test_to_alpaca_position_symbol(self):
        """Verifica que to_alpaca_position_symbol normalice cripto a símbolo continuo sin barra ni guion."""
        from pricing_utils import to_alpaca_position_symbol
        self.assertEqual(to_alpaca_position_symbol("RENDER-USD"), "RENDERUSD")
        self.assertEqual(to_alpaca_position_symbol("RENDER/USD"), "RENDERUSD")
        self.assertEqual(to_alpaca_position_symbol("BTC-USD"), "BTCUSD")
        self.assertEqual(to_alpaca_position_symbol("DOT-USD"), "DOTUSD")
        self.assertEqual(to_alpaca_position_symbol("AAPL"), "AAPL")
        self.assertEqual(to_alpaca_position_symbol("COST"), "COST")

    def test_crypto_exempt_from_score_sell(self):
        """Verifica que criptomonedas no generen señales SELL por oscilación de score bajo."""
        # Dataframe bajista donde el score sería <= 3.0
        df_bear = self.df.copy()
        analyzer = SignalAnalyzer(df_bear, "BTC-USD", asset_type="crypto")
        action, score, details = analyzer.evaluate_signal()
        # Aunque el score sea bajo, para cripto la acción de venta debe ser None (salidas gestionadas por SL/TP/Ratchet)
        if score <= 3.0:
            self.assertIsNone(action)
            self.assertNotEqual(action, "SELL")

    def test_crypto_does_not_tighten_stop_loss_in_loss(self):
        """Verifica que posiciones de cripto en pérdida o < +5% no recorten su Stop Loss inicial (3.0x ATR)."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="AVAX-USD",
            price=5.70,
            side="BUY",
            atr=0.20,
            spread_pct=0.001,
            score=7.5,
            entry_date="2026-12-22T00:00:00",
            forced_quantity=100,
            bypass_filters=True
        )
        initial_sl = pos.stop_loss
        expected_sl = 5.70 - (0.20 * 3.0)  # 3.0x ATR inicial = 5.10
        self.assertAlmostEqual(initial_sl, expected_sl, places=4)

        # Precio cae a $5.50 (-3.5% en pérdida) y se evalúa con update_trailing=True
        exits = rm.check_exit_conditions({"AVAX-USD": {"price": 5.50, "atr": 0.20}}, update_trailing=True)

        # No debe haber salida forzosa (5.50 > 5.10)
        self.assertEqual(len(exits), 0)
        # El stop loss NO debe haberse movido hacia arriba ni recortado el margen
        self.assertEqual(pos.stop_loss, initial_sl)
        # La etapa de ratchet no debe ser TRAILING_ATR
        self.assertEqual(pos.ratchet_stage, "")

    def test_close_position_crypto_uses_continuous_symbol(self):
        """Verifica que execute_trades en salida forzosa llame a close_position con el símbolo sin barra."""
        from main import TradingBot
        bot = TradingBot(dry_run=True)
        bot.risk_manager.positions.clear()
        bot.live_trading = True
        bot.alpaca_client = MagicMock()
        bot.order_manager = MagicMock()
        bot.order_manager.has_pending_order.return_value = False
        bot.stop_manager = None
        bot.telegram = None

        # Abrir posición en risk manager
        bot.risk_manager.open_position(
            symbol="RENDER-USD",
            price=0.989,
            side="BUY",
            atr=0.05,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-22T06:00:00",
            forced_quantity=2484.0,
            bypass_filters=True
        )

        exit_opp = [{
            "symbol": "RENDER-USD",
            "signal_type": "SELL",
            "score": 0.0,
            "current_price": 1.0582,
            "details": {
                "reason": "STOP_LOSS_RATCHET_PROFIT_LOCK",
                "asset_type": "crypto"
            }
        }]

        mock_market_order = MagicMock()
        mock_market_order.id = "mock-order-123"
        mock_market_order.status = "OrderStatus.ACCEPTED"
        bot.alpaca_client.close_position.return_value = mock_market_order

        bot.execute_trades(exit_opp)

        # Debe llamar con "RENDERUSD" (sin barra ni guion), NUNCA con "RENDER/USD" ni "RENDER-USD"
        bot.alpaca_client.close_position.assert_called_once_with("RENDERUSD")

    def test_ai_audits_top_5_and_caps_crypto_to_3(self):
        """Verifica que la IA audita hasta los 5 mejores candidatos y compra máx 3 para cripto."""
        from main import TradingBot
        bot = TradingBot(dry_run=True)
        bot.risk_manager.positions.clear()
        bot.risk_manager.current_capital = 50000.0
        bot.ai_analyzer = MagicMock()
        bot.ai_analyzer.enabled = True
        # La IA aprueba a todos los candidatos
        bot.ai_analyzer.audit_risk_veto.return_value = (True, "Protocolo saludable")

        opps = []
        crypto_symbols = ["BTC-USD", "ETH-USD", "SOL-USD", "ADA-USD", "DOT-USD", "AVAX-USD"]
        for i, sym in enumerate(crypto_symbols):
            opps.append({
                "symbol": sym,
                "signal_type": "BUY",
                "score": 9.0 - (i * 0.2),
                "current_price": 100.0,
                "details": {"asset_type": "crypto"}
            })

        with patch.object(bot.data_fetcher, "get_market_regime", return_value={"is_bullish": True}):
            with patch.object(bot.data_fetcher, "calculate_relative_strength", return_value={"valid": True, "alpha": 0.05, "ratio": 1.0}):
                validated = bot.validate_signals_with_context(opps)

        # La IA debió auditar exactamente 5 (top 5)
        self.assertEqual(bot.ai_analyzer.audit_risk_veto.call_count, 5)
        # Y solo deben pasar 3 compras de cripto a la fase de ejecución (según CRYPTO_CONFIG max_buys_per_scan: 3)
        self.assertEqual(len(validated), 3)

    def test_validate_signals_rejects_already_open_and_full_capacity(self):
        """Verifica que si un activo ya está abierto o el cupo está lleno, se rechace antes de pasar a la IA."""
        from main import TradingBot
        bot = TradingBot(dry_run=True)
        bot.risk_manager.positions.clear()
        bot.ai_analyzer = MagicMock()
        bot.ai_analyzer.enabled = True

        # Abrir 5 posiciones en crypto para llenar el cupo
        for sym in ["BTC-USD", "ETH-USD", "SOL-USD", "ADA-USD", "DOT-USD"]:
            bot.risk_manager.open_position(
                symbol=sym, price=100.0, side="BUY", atr=5.0, spread_pct=0.001,
                score=8.0, entry_date="2026-12-22T00:00:00", forced_quantity=10.0, bypass_filters=True
            )

        # Caso 1: Intentar comprar ADA-USD (ya existe en portafolio)
        opp_existing = [{"symbol": "ADA-USD", "signal_type": "BUY", "score": 9.5, "current_price": 0.13, "details": {"asset_type": "crypto"}}]
        validated = bot.validate_signals_with_context(opp_existing)
        self.assertEqual(len(validated), 0)
        # La IA no debe haber sido consultada
        bot.ai_analyzer.audit_risk_veto.assert_not_called()

        # Caso 2: Intentar comprar AVAX-USD (nuevo pero cupo de 5 criptos lleno)
        opp_new = [{"symbol": "AVAX-USD", "signal_type": "BUY", "score": 9.5, "current_price": 5.7, "details": {"asset_type": "crypto"}}]
        validated_new = bot.validate_signals_with_context(opp_new)
        self.assertEqual(len(validated_new), 0)
        bot.ai_analyzer.audit_risk_veto.assert_not_called()


if __name__ == "__main__":
    unittest.main()
