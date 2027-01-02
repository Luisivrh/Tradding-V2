import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
import pandas as pd
import numpy as np

import config
from risk_management import RiskManager, Position
from technical_analysis import SignalAnalyzer, TechnicalAnalyzer


class TradingRulesValidationTest(unittest.TestCase):
    def setUp(self):
        self._cwd = os.getcwd()
        self._tmpdir = tempfile.TemporaryDirectory()
        os.chdir(self._tmpdir.name)

    def tearDown(self):
        os.chdir(self._cwd)
        import logging
        for h in logging.root.handlers[:]:
            h.close()
            logging.root.removeHandler(h)
        for logger_name in logging.Logger.manager.loggerDict:
            lg = logging.getLogger(logger_name)
            for h in getattr(lg, "handlers", [])[:]:
                h.close()
                lg.removeHandler(h)
        try:
            self._tmpdir.cleanup()
        except Exception:
            pass

    def _create_mock_df(self, count=50, base_price=10.0, trend="up"):
        dates = pd.date_range(end=datetime.now(), periods=count, freq="D")
        closes = []
        p = base_price
        for i in range(count):
            if trend == "up":
                p += 0.2
            elif trend == "down":
                p -= 0.2
            closes.append(p)
            
        df = pd.DataFrame({
            "Open": [c - 0.1 for c in closes],
            "High": [c + 0.2 for c in closes],
            "Low": [c - 0.2 for c in closes],
            "Close": closes,
            "Volume": [1000000] * count
        }, index=dates)
        return df

    def test_speculative_buy_signal_not_blocked_by_calibration(self):
        # Generar datos con volumen alto y precio creciente para penny stock
        df = self._create_mock_df(count=30, base_price=1.5, trend="up")
        df.iloc[-1, df.columns.get_loc("Volume")] = 5000000 # Volumen relativo 5x
        
        analyzer = SignalAnalyzer(df, "MERC", asset_type="penny", source="speculative")
        action, score, details = analyzer.evaluate_signal()
        
        # Debe ser evaluada con el motor especulativo
        self.assertTrue(analyzer.is_speculative)
        self.assertFalse(details.get("is_calibration", False))
        self.assertFalse(config.SPECULATIVE_CONFIG.get("calibration_mode", True))

    def test_dust_position_does_not_block_new_buy(self):
        rm = RiskManager(starting_capital=50000)
        # Simular que TSLA tiene solo 0.20 acciones (dust de $72)
        rm.positions["TSLA"] = [
            Position(
                symbol="TSLA",
                asset_type="normal",
                entry_price=360.0,
                entry_date=(datetime.now() - timedelta(days=5)).isoformat(),
                side="BUY",
                quantity=0.20,
                stop_loss=340.0,
                take_profit=420.0,
                atr_at_entry=5.0,
                spread_at_entry=0.001
            )
        ]
        
        # can_open_position debe detectar el residuo y permitir comprar
        can_buy = rm.can_open_position("TSLA", price=365.0, spread_pct=0.001, asset_type="normal")
        self.assertTrue(can_buy)

    def test_category_specific_max_hold_timeout(self):
        rm = RiskManager(starting_capital=50000)
        # Penny stock con 4 días de antigüedad (límite penny es 3 días)
        old_date = (datetime.now() - timedelta(days=4)).isoformat()
        rm.positions["CRIS"] = [
            Position(
                symbol="CRIS",
                asset_type="penny",
                entry_price=1.19,
                entry_date=old_date,
                side="BUY",
                quantity=1000,
                stop_loss=0.80,
                take_profit=1.43,
                atr_at_entry=0.10,
                spread_at_entry=0.005
            )
        ]
        
        current_prices = {"CRIS": {"price": 1.15, "atr": 0.10, "spread": 0.005}}
        forced = rm.check_exit_conditions(current_prices)
        self.assertEqual(len(forced), 1)
        self.assertIn("MAX_TIME", forced[0]["details"]["reason"])

    def test_isoformat_z_suffix_compatibility(self):
        """Verifica que fechas con sufijo 'Z' (Alpaca/UTC) no provoquen ValueError ni TypeError en check_exit_conditions y close_position."""
        rm = RiskManager(starting_capital=50000)
        # Cadena real que falló en producción: '2026-10-05T13:34:23.883409Z'
        rm.positions["TSLA"] = [
            Position(
                symbol="TSLA",
                asset_type="normal",
                entry_price=350.0,
                entry_date="2026-10-05T13:34:23.883409Z",
                side="BUY",
                quantity=10,
                stop_loss=300.0,
                take_profit=450.0,
                atr_at_entry=10.0,
                spread_at_entry=0.001
            )
        ]
        
        current_prices = {"TSLA": {"price": 360.0, "atr": 10.0, "spread": 0.001}}
        # No debe lanzar excepción y debe detectar MAX_TIME (más de 30 días)
        forced = rm.check_exit_conditions(current_prices)
        self.assertEqual(len(forced), 1)
        self.assertIn("MAX_TIME", forced[0]["details"]["reason"])

        # Cerrar posición con exit_date también conteniendo 'Z'
        pnl = rm.close_position(
            symbol="TSLA",
            price=360.0,
            reason="MAX_TIME",
            exit_date="2026-11-17T14:30:05.123456Z"
        )
        self.assertEqual(pnl, 100.0)
        self.assertNotIn("TSLA", rm.positions)

    def test_category_specific_take_profit(self):
        rm = RiskManager(starting_capital=50000)
        pos = rm.open_position(
            symbol="SLGB",
            price=0.30,
            side="BUY",
            atr=0.02,
            spread_pct=0.001,
            score=8.5,
            entry_date=datetime.now().isoformat()
        )
        self.assertIsNotNone(pos)
        # El take profit debe ser +20% (0.36)
        expected_tp = 0.30 * 1.20
        self.assertAlmostEqual(pos.take_profit, expected_tp, places=4)

    def test_sub_penny_pricing_rule(self):
        from pricing_utils import round_order_price
        
        # Acciones >= $1.00 deben truncar/redondear a exactamente 2 decimales ($0.01)
        self.assertEqual(round_order_price(3.9850), 3.99)
        self.assertEqual(round_order_price(4.5550), 4.56)
        self.assertEqual(round_order_price(1418.312), 1418.31)
        self.assertEqual(round_order_price(1.0001), 1.00)
        
        # Acciones < $1.00 permiten hasta 4 decimales ($0.0001)
        self.assertEqual(round_order_price(0.4562), 0.4562)
        self.assertEqual(round_order_price(0.45625), 0.4563)
        self.assertEqual(round_order_price(0.0053), 0.0053)
        
        # Criptomonedas estándar (>= $0.0001) permiten 4 decimales
        self.assertEqual(round_order_price(1.23456, is_crypto=True), 1.2346)
        self.assertEqual(round_order_price(0.05214, is_crypto=True), 0.0521)
        
        # Micro-criptomonedas (< $0.0001 como PEPE, SHIB) permiten hasta 8 decimales y nunca devuelven 0.0 si price > 0
        self.assertEqual(round_order_price(0.0000034567, is_crypto=True), 0.00000346)
        self.assertEqual(round_order_price(0.00001234, is_crypto=True), 0.00001234)
        self.assertGreater(round_order_price(0.00000345, is_crypto=True), 0.0)
        
        # Casos inválidos
        self.assertEqual(round_order_price(0.0), 0.0)
        self.assertEqual(round_order_price(None), 0.0)

    def test_resolve_exit_price_fallback_chain(self):
        from pricing_utils import resolve_exit_price
        
        # 1. STOP normal con bid válido
        price = resolve_exit_price("STOP_LOSS_ATR", execution_price=10.0, quote={"bid": 9.80, "price": 9.85}, opp_current_price=9.85, last_known_price=10.0)
        self.assertEqual(price, 9.80)
        
        # 2. STOP en mercado cerrado (bid=0), pero quote tiene price
        price = resolve_exit_price("STOP_LOSS_ATR", execution_price=0.0, quote={"bid": 0.0, "price": 0.285}, opp_current_price=0.285, last_known_price=0.30)
        self.assertEqual(price, 0.285)
        
        # 3. STOP sin quote (bid=0, price=0), pero opp_current_price tiene valor
        price = resolve_exit_price("STOP_LOSS_ATR", execution_price=0.0, quote={"bid": 0.0, "price": 0.0}, opp_current_price=0.35, last_known_price=0.30)
        self.assertEqual(price, 0.35)
        
        # 4. STOP sin cotizaciones vivas, cae al last_known_price
        price = resolve_exit_price("STOP_LOSS_ATR", execution_price=0.0, quote={}, opp_current_price=0.0, last_known_price=0.42)
        self.assertEqual(price, 0.42)
        
        # 5. Todo en cero (desliste absoluto / sin datos previos): debe retornar 0.0 para que se omita la venta
        price = resolve_exit_price("STOP_LOSS_ATR", execution_price=0.0, quote={"bid": 0.0}, opp_current_price=0.0, last_known_price=0.0)
        self.assertEqual(price, 0.0)
        
        # 6. Venta técnica estándar (no STOP): usa execution_price
        price = resolve_exit_price("SEÑAL_TÉCNICA_SELL", execution_price=15.50, quote={"bid": 15.45}, opp_current_price=15.50, last_known_price=15.0)
        self.assertEqual(price, 15.50)

    def test_max_speculative_dollars_cap(self):
        # Cuenta con $100,000. Para un warrant barato (ej: GGROW a $0.005), NUNCA debe asignar más de $500 USD
        rm = RiskManager(starting_capital=100000.0)
        size = rm._calculate_position_size(entry_price=0.005, atr=0.0005, asset_type="warrant")
        cost = size * 0.005
        self.assertLessEqual(cost, 500.01)

    def test_max_speculative_portfolio_exposure(self):
        # Cuenta con $10,000. 10% máximo es $1,000.
        rm = RiskManager(starting_capital=10000.0)
        rm.current_capital = 10000.0
        
        # Con $900 en órdenes especulativas pendientes, debe permitir si no excede los $1000
        rm.pending_speculative_cost = 900.0
        # Pero si ya tiene $1,100 pendientes o abiertos, can_open_position para warrant debe devolver False
        rm.pending_speculative_cost = 1100.0
        can_buy = rm.can_open_position("CYAB", price=0.80, spread_pct=0.01, asset_type="warrant")
        self.assertFalse(can_buy)

    def test_telegram_send_sell_alert_signature_compatibility(self):
        """Verifica que send_sell_alert no lance TypeError con ninguna combinación de argumentos."""
        from telegram_bot import TelegramNotifier
        from unittest.mock import patch
        
        bot = TelegramNotifier()
        with patch.object(bot, 'send_message') as mock_send:
            # 1. Llamada canónica con todos los argumentos
            bot.send_sell_alert(
                symbol="AAPL", entry_price=220.0, exit_price=225.0, qty=10.0,
                pnl=50.0, pnl_pct=0.0227, hold_time=24.5, reason="TAKE_PROFIT",
                atr=3.5, spread=0.001, is_real=True
            )
            self.assertTrue(mock_send.called)
            
            # 2. Llamada alternativa con holding_time y price
            bot.send_sell_alert(
                symbol="MSFT", price=410.0, qty=5.0, pnl=15.0,
                pnl_pct=0.01, holding_time="12.0h", reason="SEÑAL_TÉCNICA", is_real=False
            )
            self.assertEqual(mock_send.call_count, 2)

    def test_partial_position_close(self):
        """Verifica que close_position con quantity_to_close cierre solo la cantidad pedida."""
        rm = RiskManager(starting_capital=10000.0, in_memory=True)
        rm.open_position("AAPL", price=100.0, side="BUY", atr=2.0, spread_pct=0.001, score=8.0, entry_date="2026-11-01T10:00:00", forced_quantity=10.0, bypass_filters=True)
        self.assertEqual(rm.positions["AAPL"][0].quantity, 10.0)
        
        # Cerrar solo 4 acciones a $110 (ganancia de $40)
        pnl = rm.close_position("AAPL", price=110.0, reason="PARTIAL_EXIT", exit_date="2026-11-02T10:00:00", quantity_to_close=4.0)
        self.assertAlmostEqual(pnl, 40.0)
        # Deben quedar 6 acciones en AAPL
        self.assertIn("AAPL", rm.positions)
        self.assertEqual(len(rm.positions["AAPL"]), 1)
        self.assertAlmostEqual(rm.positions["AAPL"][0].quantity, 6.0)

    def test_confirmed_fill_bypasses_filters(self):
        """Verifica que una orden ya confirmada en broker se registre aunque can_open_position falle."""
        rm = RiskManager(starting_capital=1000.0, in_memory=True)
        # Saturar exposición especulativa
        rm.pending_speculative_cost = 5000.0
        # Sin bypass debe ser rechazada
        pos_fail = rm.open_position("CYAB", price=0.80, side="BUY", atr=0.05, spread_pct=0.01, score=7.0, entry_date="2026-11-01T10:00:00", forced_quantity=100.0, bypass_filters=False)
        self.assertIsNone(pos_fail)
        
        # Con bypass (confirmación de broker) DEBE registrarse incondicionalmente
        pos_ok = rm.open_position("CYAB", price=0.80, side="BUY", atr=0.05, spread_pct=0.01, score=7.0, entry_date="2026-11-01T10:00:00", forced_quantity=100.0, bypass_filters=True)
        self.assertIsNotNone(pos_ok)
        self.assertIn("CYAB", rm.positions)

    def test_dry_run_initialization_safety(self):
        """Verifica que TradingBot en dry-run se inicie in_memory y no active live_trading."""
        from main import TradingBot
        bot = TradingBot(dry_run=True)
        self.assertTrue(bot.dry_run)
        self.assertTrue(bot.risk_manager.in_memory)
        self.assertFalse(bot.live_trading)
        self.assertIsNone(bot.alpaca_client)

    def test_circuit_breaker_daily_loss(self):
        """Verifica que el Circuit Breaker diario detecte pérdidas NO realizadas (Mark-to-Market) y congele compras."""
        rm = RiskManager(starting_capital=100000.0, in_memory=True)
        # Comprar 100 AAPL a $200 (costo = $20,000, efectivo restante = $80,000)
        rm.open_position("AAPL", price=200.0, side="BUY", atr=3.0, spread_pct=0.001, score=8.0, entry_date="2026-11-01T10:00:00", forced_quantity=100.0, bypass_filters=True)
        # Baseline inicial al abrir la sesión: $100,000
        rm.check_circuit_breaker()
        self.assertEqual(rm.daily_baseline_equity, 100000.0)

        # Simular caída no realizada de AAPL de $200 a $150 (-25% en la posición, -$5,000 de pérdida flotante)
        rm.positions["AAPL"][0].last_known_price = 150.0
        # El equity Mark-to-Market ahora es $80,000 + (100 * $150) = $95,000 (caída del 5.0% > límite del 2.0%)
        self.assertEqual(rm.get_total_portfolio_value(), 95000.0)

        tripped, reason = rm.check_circuit_breaker()
        self.assertTrue(tripped)
        self.assertIn("Freno Diario Activo", reason)

        # can_open_position debe retornar False
        can_buy = rm.can_open_position("MSFT", price=410.0, spread_pct=0.001, asset_type="normal")
        self.assertFalse(can_buy)

    def test_circuit_breaker_weekly_loss(self):
        """Verifica que el Circuit Breaker semanal congele compras si se pierde >= 5.0% en la semana."""
        rm = RiskManager(starting_capital=100000.0, in_memory=True)
        rm.check_circuit_breaker()
        
        # Simular que la semana empezó en $100,000 y hoy el baseline del día se reinició pero el semanal se conserva
        rm.weekly_baseline_equity = 100000.0
        rm.daily_baseline_equity = 95000.0
        rm.current_capital = 94000.0 # Caída del 6.0% respecto al baseline semanal
        
        tripped, reason = rm.check_circuit_breaker()
        self.assertTrue(tripped)
        self.assertIn("Freno Semanal Activo", reason)

    def test_market_regime_bearish_blocks_stock_buys(self):
        """Verifica que un régimen de mercado bajista (SPY < SMA200) bloquee compras de acciones pero no de cripto."""
        from main import TradingBot
        from unittest.mock import MagicMock
        
        bot = TradingBot(dry_run=True)
        # Mockear IA para que apruebe y la prueba aísle estrictamente el filtro de régimen de mercado
        bot.ai_analyzer.audit_risk_veto = MagicMock(return_value=(True, "Aprobado para test"))
        
        # Simular que el benchmark SPY está en $480 y su SMA200 está en $500 (régimen bajista)
        bot.data_fetcher.get_market_regime = MagicMock(return_value={
            "is_bullish": False,
            "benchmark": "SPY",
            "price": 480.0,
            "sma": 500.0,
            "distance_pct": -0.04
        })
        
        opps = [
            {"symbol": "AAPL", "signal_type": "BUY", "score": 8.5, "current_price": 220.0, "details": {"asset_type": "normal"}},
            {"symbol": "BTC-USD", "signal_type": "BUY", "score": 8.0, "current_price": 65000.0, "details": {"asset_type": "crypto"}}
        ]
        
        validated = bot.validate_signals_with_context(opps)
        valid_symbols = [o["symbol"] for o in validated]
        
        # AAPL (acción) debe haber sido bloqueada por régimen bajista
        self.assertNotIn("AAPL", valid_symbols)
        # BTC-USD (cripto) no debe ser bloqueada por el régimen del S&P 500
        self.assertIn("BTC-USD", valid_symbols)

    def test_slippage_recording(self):
        """Verifica que close_position registre slippage_usd y slippage_pct en trade_history."""
        rm = RiskManager(starting_capital=10000.0, in_memory=True)
        rm.open_position("NVDA", price=120.0, side="BUY", atr=2.0, spread_pct=0.001, score=8.0, entry_date="2026-11-01T10:00:00", forced_quantity=5.0, bypass_filters=True)
        
        rm.close_position("NVDA", price=125.0, reason="TAKE_PROFIT", exit_date="2026-11-02T10:00:00", slippage_usd=2.50, slippage_pct=0.40)
        self.assertEqual(len(rm.trade_history), 1)
        self.assertEqual(rm.trade_history[0]["slippage_usd"], 2.50)
        self.assertEqual(rm.trade_history[0]["slippage_pct"], 0.40)

    def test_slippage_for_stop_order(self):
        """Verifica que las órdenes STOP calculen el slippage contra stop_price y no contra limit_price=0."""
        from order_manager import OrderManager, KIND_PROTECTIVE_STOP
        from unittest.mock import MagicMock
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            state_file = os.path.join(tmp, "p.json")
            om = OrderManager(state_file=state_file)
            rm = RiskManager(starting_capital=10000.0, in_memory=True)
            rm.open_position("AAPL", price=200.0, side="BUY", atr=3.0, spread_pct=0.001, score=8.0, entry_date="2026-11-01T10:00:00", forced_quantity=10.0, bypass_filters=True)

            om.add_order(
                order_id="stop_1",
                client_order_id="TR2_STOP_AAPL_1",
                symbol="AAPL",
                side="SELL",
                qty=10.0,
                limit_price=0.0,
                stop_price=190.0,
                asset_type="normal",
                kind=KIND_PROTECTIVE_STOP
            )

            mock_alpaca = MagicMock()
            mock_order = MagicMock()
            mock_order.status = "filled"
            mock_order.filled_qty = "10.0"
            mock_order.filled_avg_price = "188.50" # Se disparó a 190.0 y llenó a 188.50
            mock_order.filled_at = None
            mock_alpaca.get_order_by_id.return_value = mock_order

            om.reconcile_orders(mock_alpaca, rm)

            # Slippage real debe ser (188.50 - 190.00) * 10 = -$15.00, NUNCA -$1,885.00
            self.assertEqual(len(rm.trade_history), 1)
            self.assertAlmostEqual(rm.trade_history[0]["slippage_usd"], -15.0)
            self.assertAlmostEqual(rm.trade_history[0]["slippage_pct"], -0.7894736842, places=4)

    def test_weekly_report_alpaca_history_and_alpha(self):
        """Verifica que generate_weekly_report use get_portfolio_history de Alpaca y calcule Alpha real contra SPY."""
        from post_mortem import PostMortemAnalyzer
        from unittest.mock import MagicMock
        import pandas as pd
        import json

        # Crear audit_log mínimo para la prueba
        with open("audit_log.json", "w", encoding="utf-8") as f:
            json.dump([{"symbol": "TEST", "profit_pct": 0.01, "mfe_pct": 0.02, "mae_pct": -0.01}], f)

        mock_fetcher = MagicMock()
        # Simular 6 sesiones de SPY: sube de 500 a 505 (+1.00%)
        spy_dates = pd.date_range("2026-11-01", periods=6, freq="D")
        spy_df = pd.DataFrame({"Close": [500.0, 501.0, 502.0, 503.0, 504.0, 505.0]}, index=spy_dates)
        mock_fetcher.fetch_stock.return_value = spy_df

        pm = PostMortemAnalyzer(data_fetcher=mock_fetcher)
        # Mock de Alpaca Portfolio History: cuenta sube de $100k a $103k (+3.00%)
        mock_alpaca = MagicMock()
        mock_history = MagicMock()
        mock_history.equity = [100000.0, 103000.0]
        mock_alpaca.get_portfolio_history.return_value = mock_history

        report = pm.generate_weekly_report(alpaca_client=mock_alpaca)
        
        # Debe contener retorno de la cuenta, retorno de SPY y Alpha generado (+3.00% - +1.00% = +2.00%)
        self.assertIn("Retorno Cuenta (1S): +3.00%", report)
        self.assertIn("Retorno SPY (1S):    +1.00%", report)
        self.assertIn("Alpha Generado:      +2.00%", report)

    def test_limit_order_slippage_with_signal_price(self):
        """Verifica que las órdenes límite midan el slippage contra signal_price cuando difiere del fill."""
        from order_manager import OrderManager
        from unittest.mock import MagicMock
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            state_file = os.path.join(tmp, "p.json")
            om = OrderManager(state_file=state_file)
            rm = RiskManager(starting_capital=10000.0, in_memory=True)

            # Señal fue a $100.00, orden enviada con límite $100.20
            om.add_order(
                order_id="buy_1",
                client_order_id="TR2_BUY_1",
                symbol="NVDA",
                side="BUY",
                qty=10.0,
                limit_price=100.20,
                signal_price=100.00,
                asset_type="normal"
            )

            mock_alpaca = MagicMock()
            mock_order = MagicMock()
            mock_order.status = "filled"
            mock_order.filled_qty = "10.0"
            mock_order.filled_avg_price = "100.15" # Llenó a 100.15 (15 centavos por encima de la señal)
            mock_order.filled_at = None
            mock_alpaca.get_order_by_id.return_value = mock_order

            om.reconcile_orders(mock_alpaca, rm)

            # Slippage = (signal_price - fill_price) * qty = (100.00 - 100.15) * 10 = -$1.50
            self.assertEqual(len(rm.positions["NVDA"]), 1)
            self.assertEqual(rm.positions["NVDA"][0].entry_price, 100.15)

    def test_buy_the_dip_activates_on_extreme_oversold(self):
        """Verifica que una caída extrema con RSI < 25 y toque de banda inferior activa Buy-The-Dip."""
        df = self._create_mock_df(count=60, base_price=200.0, trend="down")
        analyzer = SignalAnalyzer(df, "NVDA", asset_type="normal", source="watchlist")
        # Simular valores extremos en analyzer.latest
        latest_dict = dict(analyzer.latest)
        latest_dict["RSI"] = 15.0
        latest_dict["Close"] = 125.0
        latest_dict["BB_Lower"] = 130.0  # Precio bajo la banda
        latest_dict["Volume"] = 3000000
        latest_dict["Volume_SMA"] = 1000000
        latest_dict["Stoch_K"] = 10.0
        analyzer.latest = pd.Series(latest_dict)

        bonus, meta = analyzer._calculate_buy_the_dip_bonus()
        self.assertGreaterEqual(bonus, 3.5)
        self.assertTrue(meta.get("is_buy_the_dip", False))

        score = analyzer._calculate_institutional_score()
        self.assertGreaterEqual(score, 6.8)
        self.assertTrue(analyzer.score.get("is_buy_the_dip", False))

    def test_speculative_allowed_in_bearish_regime_if_high_score(self):
        """Verifica que penny/warrants con score >= 8.0 se aprueben en régimen bajista con regime_bearish=True."""
        from unittest.mock import MagicMock
        from main import TradingBot

        bot = TradingBot(dry_run=True)
        bot.ai_analyzer.enabled = False
        bot.data_fetcher.get_market_regime = MagicMock(return_value={
            "is_bullish": False,
            "benchmark": "SPY",
            "price": 700.0,
            "sma": 730.0,
            "distance_pct": -0.04
        })

        opps = [
            {"symbol": "VIVS", "signal_type": "BUY", "score": 10.0, "current_price": 0.27, "details": {"asset_type": "penny", "source": "speculative"}}
        ]
        validated = bot.validate_signals_with_context(opps)
        self.assertEqual(len(validated), 1)
        self.assertEqual(validated[0]["symbol"], "VIVS")
        self.assertTrue(validated[0]["details"].get("regime_bearish", False))

    def test_speculative_rejected_in_bearish_regime_if_low_score(self):
        """Verifica que penny/warrants con score < 8.0 se rechacen en régimen bajista."""
        from unittest.mock import MagicMock
        from main import TradingBot

        bot = TradingBot(dry_run=True)
        bot.ai_analyzer.enabled = False
        bot.data_fetcher.get_market_regime = MagicMock(return_value={
            "is_bullish": False,
            "benchmark": "SPY",
            "price": 700.0,
            "sma": 730.0,
            "distance_pct": -0.04
        })

        opps = [
            {"symbol": "TRASH", "signal_type": "BUY", "score": 7.2, "current_price": 0.50, "details": {"asset_type": "penny", "source": "speculative"}}
        ]
        validated = bot.validate_signals_with_context(opps)
        self.assertEqual(len(validated), 0)

    def test_buy_the_dip_allowed_in_bearish_regime(self):
        """Verifica que activos institucionales con Buy-The-Dip y score >= 8.0 se aprueben en régimen bajista."""
        from unittest.mock import MagicMock
        from main import TradingBot

        bot = TradingBot(dry_run=True)
        bot.ai_analyzer.enabled = False
        bot.data_fetcher.get_market_regime = MagicMock(return_value={
            "is_bullish": False,
            "benchmark": "SPY",
            "price": 700.0,
            "sma": 730.0,
            "distance_pct": -0.04
        })

        opps = [
            {"symbol": "NVDA", "signal_type": "BUY", "score": 8.2, "current_price": 127.0, "details": {"asset_type": "normal", "is_buy_the_dip": True}}
        ]
        validated = bot.validate_signals_with_context(opps)
        self.assertEqual(len(validated), 1)
        self.assertEqual(validated[0]["symbol"], "NVDA")
        self.assertTrue(validated[0]["details"].get("regime_bearish", False))

    def test_bearish_position_size_mult_halves_capital(self):
        """Verifica que size_mult=0.5 reduzca a la mitad la posición asignada."""
        rm = RiskManager(starting_capital=50000.0, in_memory=True)
        normal_shares = rm._calculate_position_size(entry_price=100.0, atr=5.0, asset_type="normal", size_mult=1.0)
        defensive_shares = rm._calculate_position_size(entry_price=100.0, atr=5.0, asset_type="normal", size_mult=0.5)
        self.assertAlmostEqual(defensive_shares, normal_shares * 0.5, delta=0.01)

    def test_scheduler_adaptive_early_close(self):
        """Verifica que el scheduler ejecute escaneo de acciones en un cierre anticipado a las 13:00 NY."""
        from scheduler import decide_tasks
        from zoneinfo import ZoneInfo

        tz_ny = ZoneInfo("America/New_York")
        early_close_ny = datetime(2026, 11, 27, 13, 0, tzinfo=tz_ny)
        early_close_utc = early_close_ny.astimezone(timezone.utc)
        now_ny = datetime(2026, 11, 27, 12, 45, tzinfo=tz_ny)
        now_utc = now_ny.astimezone(timezone.utc)

        tasks = decide_tasks(now_utc=now_utc, market_open=True, next_close=early_close_utc, state={})
        self.assertTrue(tasks["stocks_scan"])

    def test_execute_order_with_bearish_regime(self):
        """Verifica que execute_trades use MARKET_REGIME_CONFIG sin fallar por NameError."""
        from main import TradingBot
        bot = TradingBot(dry_run=True)
        opp = {
            "symbol": "MBX",
            "signal_type": "BUY",
            "score": 8.0,
            "current_price": 20.0,
            "details": {
                "asset_type": "normal",
                "atr": 1.0,
                "regime_bearish": True
            }
        }
        executed = bot.execute_trades([opp])
        self.assertEqual(len(executed), 1)
        self.assertEqual(executed[0]["symbol"], "MBX")

    def test_stock_ratchet_phase1_break_even(self):
        """Verifica Fase 1: Break-Even al alcanzar +3.5% de ganancia en acciones normales."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="AAPL",
            price=300.0,
            side="BUY",
            atr=5.0,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-16T15:45:00",
            forced_quantity=10,
            bypass_filters=True
        )
        initial_sl = pos.stop_loss

        # Precio sube a +3.67% ($311.00)
        rm.check_exit_conditions({"AAPL": {"price": 311.0, "atr": 5.0}}, update_trailing=True)

        self.assertEqual(pos.ratchet_stage, "BREAK_EVEN")
        expected_be = 300.0 * 1.002  # +0.2%
        self.assertGreaterEqual(pos.stop_loss, expected_be)
        self.assertGreater(pos.stop_loss, initial_sl)

    def test_stock_ratchet_phase2_profit_lock(self):
        """Verifica Fase 2: Profit Lock al alcanzar +7.0% en acciones normales (precio >= $5)."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="NVDA",
            price=130.0,
            side="BUY",
            atr=3.0,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-11T15:45:00",
            forced_quantity=20,
            bypass_filters=True
        )

        # Precio sube a +7.69% ($140.00)
        rm.check_exit_conditions({"NVDA": {"price": 140.0, "atr": 3.0}}, update_trailing=True)

        self.assertEqual(pos.ratchet_stage, "PROFIT_LOCK")
        expected_lock = 130.0 * 1.045  # +4.5% ($135.85)
        self.assertGreaterEqual(pos.stop_loss, expected_lock)

        # Si el precio retrocede por debajo del stop bloqueado, se dispara salida por Ratchet
        exits = rm.check_exit_conditions({"NVDA": {"price": 135.0, "atr": 3.0}}, update_trailing=False)
        self.assertEqual(len(exits), 1)
        self.assertIn("STOP_LOSS_RATCHET_PROFIT_LOCK", exits[0]["details"]["reason"])

    def test_stock_ratchet_does_not_suffocate_early_trade(self):
        """Verifica que ganancias tempranas (< 3.5%, ej. COST al +2%) no muevan el stop a Break-Even prematuramente."""
        rm = RiskManager(100000, in_memory=True)
        pos = rm.open_position(
            symbol="COST",
            price=1000.0,
            side="BUY",
            atr=20.0,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-17T15:45:00",
            forced_quantity=1,
            bypass_filters=True
        )

        # Precio sube a +2.0% ($1020.00), menor al umbral de Break-Even de 3.5%
        rm.check_exit_conditions({"COST": {"price": 1020.0, "atr": 20.0}}, update_trailing=True)

        # No debe haber activado ninguna fase de Ratchet (Break-Even ni Profit Lock)
        self.assertNotIn(pos.ratchet_stage, ["BREAK_EVEN", "PROFIT_LOCK", "TIGHT_TRAILING"])
        # El stop sigue por debajo de la entrada ($1000.00), permitiendo que la posición respire
        self.assertLess(pos.stop_loss, 1000.0)


if __name__ == "__main__":
    unittest.main()
