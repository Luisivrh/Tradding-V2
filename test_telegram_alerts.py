import unittest
from unittest.mock import patch, MagicMock
from telegram_bot import TelegramNotifier
import main


class TestTelegramAlerts(unittest.TestCase):
    def test_send_fatal_error_formats_and_escapes(self):
        bot = TelegramNotifier()
        with patch.object(bot, "send_message", return_value=True) as mock_send:
            res = bot.send_fatal_error(
                context="Error en <module> test",
                error_msg="Invalid <tag> & symbols",
                traceback_str='File "<stdin>", line 1, in <module>\nValueError: test'
            )
            self.assertTrue(res)
            self.assertTrue(mock_send.called)
            msg = mock_send.call_args[0][0]
            # Verificar que se escaparon los caracteres HTML conflictivos
            self.assertIn("&lt;module&gt;", msg)
            self.assertIn("&lt;tag&gt;", msg)
            self.assertIn("&amp;", msg)
            self.assertIn("🚨 <b>EJECUCIÓN DEL BOT DETENIDA</b> 🚨", msg)

    def test_send_fatal_error_truncates_long_traceback(self):
        bot = TelegramNotifier()
        long_tb = "A" * 4000
        with patch.object(bot, "send_message", return_value=True) as mock_send:
            bot.send_fatal_error("Context", "Error", traceback_str=long_tb)
            msg = mock_send.call_args[0][0]
            self.assertIn("[inicio recortado]", msg)
            # Longitud total debe ser menor al límite de Telegram (4096)
            self.assertLess(len(msg), 3500)

    def test_send_message_html_fallback(self):
        bot = TelegramNotifier()
        bot.enabled = True
        bot.token = "fake_token"
        bot.chat_id = "fake_chat_id"

        mock_resp_fail = MagicMock()
        mock_resp_fail.status_code = 400
        mock_resp_fail.text = '{"ok":false,"error_code":400,"description":"Bad Request: can\'t parse entities"}'

        mock_resp_ok = MagicMock()
        mock_resp_ok.status_code = 200

        with patch("requests.post", side_effect=[mock_resp_fail, mock_resp_ok]) as mock_post:
            res = bot.send_message("<b>test</b>")
            self.assertTrue(res)
            self.assertEqual(mock_post.call_count, 2)
            # El segundo llamado no debe tener parse_mode="HTML"
            second_call_payload = mock_post.call_args_list[1][1]["json"]
            self.assertNotIn("parse_mode", second_call_payload)

    def test_main_notifies_telegram_on_fatal_exception(self):
        with patch("argparse.ArgumentParser.parse_args") as mock_args, \
             patch("main.mode_auto", side_effect=ValueError("Fallo simulado en monitor_exits")), \
             patch("main.TelegramNotifier") as mock_notifier_cls, \
             patch("sys.exit") as mock_exit:
            
            mock_args.return_value = MagicMock(mode="auto", dry_run=False, symbol=None)
            mock_notifier = MagicMock()
            mock_notifier_cls.return_value = mock_notifier

            main.main()

            self.assertTrue(mock_notifier.send_fatal_error.called)
            call_kwargs = mock_notifier.send_fatal_error.call_args[1]
            self.assertIn("Fallo simulado en monitor_exits", call_kwargs["error_msg"])
            self.assertIn("auto", call_kwargs["context"])
            mock_exit.assert_called_with(1)

    def test_send_ai_verdict_approved_and_vetoed(self):
        bot = TelegramNotifier()
        with patch.object(bot, "send_message", return_value=True) as mock_send:
            # Caso 1: Aprobado
            bot.send_ai_verdict("MBX", "normal", approved=True, score=8.2, reason="Ensayos clínicos de fase 1 exitosos.")
            self.assertTrue(mock_send.called)
            msg_app = mock_send.call_args[0][0]
            self.assertIn("AUDITORÍA IA: COMPRA APROBADA", msg_app)
            self.assertIn("MBX", msg_app)
            self.assertIn("APROBADO", msg_app)

            # Caso 2: Vetado
            bot.send_ai_verdict("FFAI", "warrant", approved=False, score=8.5, reason="Riesgo de desliste en Nasdaq.")
            msg_veto = mock_send.call_args[0][0]
            self.assertIn("AUDITORÍA IA: COMPRA VETADA", msg_veto)
            self.assertIn("FFAI", msg_veto)
            self.assertIn("VETADO", msg_veto)

    def test_execute_trades_notifies_telegram_on_internal_error(self):
        """Verifica que si ocurre una excepción en execute_trades, se alerte vía send_error."""
        from main import TradingBot
        bot = TradingBot(dry_run=False)
        bot.risk_manager.in_memory = True
        bot.risk_manager.positions.clear()
        bot.telegram = MagicMock()
        bot.telegram.enabled = True

        opp = {
            "symbol": "MBX",
            "signal_type": "BUY",
            "score": 8.0,
            "current_price": 20.0,
            "details": {
                "asset_type": "normal",
                "atr": 1.0
            }
        }

        # Forzar un fallo intencional en can_open_position
        with patch.object(bot, "_get_real_time_quote", return_value={"bid": 20.0, "ask": 20.02, "spread_pct": 0.001, "price": 20.01}):
            with patch.object(bot.risk_manager, "can_open_position", side_effect=RuntimeError("Fallo simulado en broker")):
                bot.execute_trades([opp])

                self.assertTrue(bot.telegram.send_error.called)
                call_kwargs = bot.telegram.send_error.call_args[1]
                self.assertIn("MBX", call_kwargs["context"])
                self.assertIn("Fallo simulado en broker", call_kwargs["error_msg"])

    def test_send_version_update_alert(self):
        """Verifica que send_version_update_alert formatee versión y detalles."""
        bot = TelegramNotifier()
        with patch.object(bot, "send_message", return_value=True) as mock_send:
            res = bot.send_version_update_alert(version="2.3.0", strategy_name="AlphaPulse Pro", details="Prueba de update")
            self.assertTrue(res)
            self.assertTrue(mock_send.called)
            msg = mock_send.call_args[0][0]
            self.assertIn("NUEVA VERSIÓN DESPLEGADA", msg)
            self.assertIn("AlphaPulse Pro", msg)
            self.assertIn("v2.3.0", msg)
            self.assertIn("Prueba de update", msg)

    def test_close_position_error_notifies_telegram(self):
        """Verifica que si close_position lanza una excepción, se alerte a Telegram vía send_error."""
        from main import TradingBot
        bot = TradingBot(dry_run=False)
        bot.risk_manager.in_memory = True
        bot.risk_manager.positions.clear()
        bot.live_trading = True
        bot.alpaca_client = MagicMock()
        bot.order_manager = MagicMock()
        bot.order_manager.has_pending_order.return_value = False
        bot.stop_manager = None
        bot.telegram = MagicMock()
        bot.telegram.enabled = True

        bot.risk_manager.open_position(
            symbol="DOT-USD",
            price=0.55,
            side="BUY",
            atr=0.03,
            spread_pct=0.001,
            score=7.0,
            entry_date="2026-12-21T12:00:00",
            forced_quantity=4000.0,
            bypass_filters=True
        )

        exit_opp = [{
            "symbol": "DOT-USD",
            "signal_type": "SELL",
            "score": 0.0,
            "current_price": 0.52,
            "details": {
                "reason": "STOP_LOSS_ATR",
                "asset_type": "crypto"
            }
        }]

        bot.alpaca_client.close_position.side_effect = Exception("Not Found (404)")

        bot.execute_trades(exit_opp)

        self.assertTrue(bot.telegram.send_error.called)
        call_kwargs = bot.telegram.send_error.call_args[1]
        self.assertIn("DOT-USD", call_kwargs["context"])
        self.assertIn("Not Found (404)", call_kwargs["error_msg"])

    def test_send_summary_escapes_html_entities(self):
        bot = TelegramNotifier()
        with patch.object(bot, "send_message", return_value=True) as mock_send:
            bot.send_summary(
                detected=5,
                executed=1,
                capital=50000.0,
                config_details={"ia_enabled": True, "live_trading": True, "buy_threshold": 7.0, "total_assets": 20},
                evaluations=["Score > 7.0 detectado", "PEPE < $0.0001 (RSI < 15)"],
                validations=["Validacion: Price > SMA200 & Score > 7.5"],
                portfolio_summary="Portafolio: Capital < $100K & 3 posiciones"
            )
            self.assertTrue(mock_send.called)
            msg = mock_send.call_args[0][0]
            self.assertIn("&gt;", msg)
            self.assertIn("&lt;", msg)
            self.assertIn("&amp;", msg)
            self.assertNotIn("< 15", msg)
            self.assertNotIn("< $0.0001", msg)


if __name__ == "__main__":
    unittest.main()
