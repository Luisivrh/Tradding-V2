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


if __name__ == "__main__":
    unittest.main()
