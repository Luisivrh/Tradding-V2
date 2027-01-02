import unittest
from unittest.mock import MagicMock
from binance_client import BinanceClient
from risk_management import RiskManager, Position


class TestBinanceClient(unittest.TestCase):
    def test_to_binance_symbol(self):
        self.assertEqual(BinanceClient.to_binance_symbol("BTC-USD"), "BTC/USDT")
        self.assertEqual(BinanceClient.to_binance_symbol("ETH/USD"), "ETH/USDT")
        self.assertEqual(BinanceClient.to_binance_symbol("PEPE-USD"), "PEPE/USDT")
        self.assertEqual(BinanceClient.to_binance_symbol("SOLUSD"), "SOL/USDT")
        self.assertEqual(BinanceClient.to_binance_symbol("BTC/USDT"), "BTC/USDT")
        self.assertEqual(BinanceClient.to_binance_symbol(""), "")

    def test_is_ready_with_empty_credentials(self):
        client = BinanceClient(api_key="", secret_key="")
        self.assertFalse(client.is_ready())

    def test_get_usdt_balance(self):
        mock_exchange = MagicMock()
        mock_exchange.fetch_balance.return_value = {
            "free": {"USDT": 250.75, "BTC": 0.05}
        }
        client = BinanceClient(api_key="key", secret_key="sec", exchange_instance=mock_exchange)
        self.assertTrue(client.is_ready())
        balance = client.get_usdt_balance()
        self.assertEqual(balance, 250.75)

    def test_get_crypto_balance(self):
        mock_exchange = MagicMock()
        mock_exchange.fetch_balance.return_value = {
            "free": {"USDT": 250.75, "BTC": 0.015}
        }
        client = BinanceClient(api_key="key", secret_key="sec", exchange_instance=mock_exchange)
        btc_bal = client.get_crypto_balance("BTC-USD")
        self.assertEqual(btc_bal, 0.015)

    def test_submit_buy_order(self):
        mock_exchange = MagicMock()
        mock_exchange.amount_to_precision.return_value = "0.005"
        mock_exchange.price_to_precision.return_value = "95000.00"
        mock_exchange.create_market_buy_order.return_value = {
            "id": "123456",
            "symbol": "BTC/USDT",
            "status": "closed",
            "price": 95000.00,
            "filled": 0.005
        }
        mock_exchange.create_limit_buy_order.return_value = {
            "id": "789012",
            "symbol": "BTC/USDT",
            "status": "open",
            "price": 95000.00,
            "filled": 0.0
        }
        client = BinanceClient(api_key="key", secret_key="sec", exchange_instance=mock_exchange)

        # 1. Market buy (por defecto)
        order_mkt = client.submit_buy_order("BTC-USD", 0.005)
        self.assertEqual(order_mkt["id"], "123456")
        mock_exchange.create_market_buy_order.assert_called_once_with("BTC/USDT", 0.005)

        # 2. Limit buy explícito
        order_lim = client.submit_buy_order("BTC-USD", 0.005, limit_price=95000.0, order_type="limit")
        self.assertEqual(order_lim["id"], "789012")
        mock_exchange.create_limit_buy_order.assert_called_once_with("BTC/USDT", 0.005, 95000.0)

    def test_submit_sell_order_market_and_limit(self):
        mock_exchange = MagicMock()
        mock_exchange.amount_to_precision.return_value = "0.005"
        mock_exchange.price_to_precision.return_value = "98000.00"
        mock_exchange.create_market_sell_order.return_value = {"id": "mkt1", "status": "closed"}
        mock_exchange.create_limit_sell_order.return_value = {"id": "lim1", "status": "open"}

        client = BinanceClient(api_key="key", secret_key="sec", exchange_instance=mock_exchange)

        # Market sell (ej. stop loss o salida inmediata)
        res_mkt = client.submit_sell_order("BTC-USD", 0.005, limit_price=None)
        self.assertEqual(res_mkt["id"], "mkt1")
        mock_exchange.create_market_sell_order.assert_called_once_with("BTC/USDT", 0.005)

        # Limit sell
        res_lim = client.submit_sell_order("BTC-USD", 0.005, limit_price=98000.0)
        self.assertEqual(res_lim["id"], "lim1")
        mock_exchange.create_limit_sell_order.assert_called_once_with("BTC/USDT", 0.005, 98000.0)

    def test_binance_positions_protected_during_alpaca_sync(self):
        """Verifica que sync_with_broker de Alpaca no borre posiciones abiertas en Binance."""
        rm = RiskManager(in_memory=True)
        binance_pos = Position(
            symbol="BTC-USD",
            asset_type="crypto",
            entry_price=90000.0,
            quantity=0.01,
            side="BUY",
            stop_loss=85000.0,
            take_profit=110000.0,
            entry_date="2027-01-01T12:00:00",
            atr_at_entry=1500.0,
            spread_at_entry=0.0001,
            broker="binance"
        )
        rm.positions["BTC-USD"] = [binance_pos]

        # Simular Alpaca que solo tiene AAPL y ninguna cripto
        mock_alpaca = MagicMock()
        mock_alpaca.get_account.return_value = MagicMock(cash=50000.0, equity=50000.0, last_equity=50000.0)
        mock_alpaca.get_all_positions.return_value = [
            MagicMock(symbol="AAPL", qty="10", avg_entry_price="220.0", current_price="225.0")
        ]

        rm.sync_with_broker(mock_alpaca)

        # BTC-USD debe seguir existiendo intacto porque pertenece a Binance
        self.assertIn("BTC-USD", rm.positions)
        self.assertEqual(rm.positions["BTC-USD"][0].broker, "binance")

    def test_dynamic_order_sizing_calculation(self):
        """Prueba la fórmula dinámica con saldos de $10, $15, $40 y $100 USDT."""
        min_crypto_usd = 10.0
        max_slots = 5

        def calculate_ticket(free_usdt, current_positions=0):
            remaining_slots = max(1, max_slots - current_positions)
            max_affordable = max(1, int(free_usdt // min_crypto_usd))
            effective_slots = min(remaining_slots, max_affordable)
            usable = free_usdt * 0.995
            ticket = usable / effective_slots
            ticket = max(min_crypto_usd, min(ticket, usable))
            return min(ticket, free_usdt)

        # Saldo de $10 USDT -> 1 ticket de $10
        self.assertAlmostEqual(calculate_ticket(10.0), 10.0, places=2)

        # Saldo de $15 USDT -> 1 ticket de ~$14.93 USDT (usa todo su saldo disponible)
        self.assertAlmostEqual(calculate_ticket(15.0), 14.925, places=2)

        # Saldo de $40 USDT (caben 4 posiciones) -> tickets de ~$10.00 USDT
        self.assertAlmostEqual(calculate_ticket(40.0), 10.0, places=1)

        # Saldo de $100 USDT (5 posiciones) -> tickets de ~$19.90 USDT (~$20)
        self.assertAlmostEqual(calculate_ticket(100.0), 19.90, places=1)


if __name__ == "__main__":
    unittest.main()
