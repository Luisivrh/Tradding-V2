import unittest
import tempfile
import logging
from datetime import datetime, timezone
from pathlib import Path
from logging_utils import MonthlyFileHandler


class TestLoggingUtils(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.log_dir = Path(self.temp_dir.name)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_monthly_file_handler_creates_current_month_file(self):
        handler = MonthlyFileHandler(log_dir=self.log_dir, prefix="trading_test")
        current_month = datetime.now().strftime("%Y_%m")
        expected_file = self.log_dir / f"trading_test_{current_month}.log"

        self.assertTrue(expected_file.exists())
        self.assertTrue(isinstance(handler, logging.FileHandler))
        handler.close()

    def test_monthly_file_handler_writes_content(self):
        handler = MonthlyFileHandler(log_dir=self.log_dir, prefix="test")
        formatter = logging.Formatter("%(levelname)s - %(message)s")
        handler.setFormatter(formatter)

        logger = logging.getLogger("test_logger_monthly")
        logger.setLevel(logging.INFO)
        logger.addHandler(handler)

        logger.info("Prueba de registro de log mensual")
        handler.flush()
        handler.close()
        logger.removeHandler(handler)

        current_month = datetime.now().strftime("%Y_%m")
        log_file = self.log_dir / f"test_{current_month}.log"
        content = log_file.read_text(encoding="utf-8")
        self.assertIn("INFO - Prueba de registro de log mensual", content)

    def test_monthly_file_handler_rotates_on_new_month(self):
        handler = MonthlyFileHandler(log_dir=self.log_dir, prefix="rotate")
        formatter = logging.Formatter("%(message)s")
        handler.setFormatter(formatter)

        # 1. Simular registro en mes anterior (diciembre 2026)
        dt_dec = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
        record_dec = logging.LogRecord(
            name="test", level=logging.INFO, pathname=__file__, lineno=1,
            msg="Mensaje de Diciembre 2026", args=(), exc_info=None
        )
        record_dec.created = dt_dec.timestamp()
        handler.emit(record_dec)

        # 2. Simular registro en mes siguiente (enero 2027)
        dt_jan = datetime(2027, 1, 15, 12, 0, 0, tzinfo=timezone.utc)
        record_jan = logging.LogRecord(
            name="test", level=logging.INFO, pathname=__file__, lineno=1,
            msg="Mensaje de Enero 2027", args=(), exc_info=None
        )
        record_jan.created = dt_jan.timestamp()
        handler.emit(record_jan)

        handler.close()

        file_dec = self.log_dir / "rotate_2026_12.log"
        file_jan = self.log_dir / "rotate_2027_01.log"

        self.assertTrue(file_dec.exists(), "El archivo de diciembre 2026 debió crearse")
        self.assertTrue(file_jan.exists(), "El archivo de enero 2027 debió crearse")

        self.assertIn("Mensaje de Diciembre 2026", file_dec.read_text(encoding="utf-8"))
        self.assertIn("Mensaje de Enero 2027", file_jan.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
