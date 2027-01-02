"""
==============================================
UTILIDADES DE LOGGING - AlphaPulse Pro
==============================================
Manejador de archivos de log con particionado mensual automático:
- Genera archivos de log separados por mes (ej. logs/trading_2027_01.log).
- Rota automáticamente al cambiar de mes sin requerir reinicio del bot.
- Hereda de logging.FileHandler para compatibilidad total con el ecosistema.
"""

import os
import logging
from datetime import datetime
from pathlib import Path
from typing import Union


class MonthlyFileHandler(logging.FileHandler):
    """
    Handler de logging que escribe en archivos separados por mes.
    Ejemplo: logs/trading_2027_01.log, logs/trading_2027_02.log.
    Rota de forma fluida y automática en tiempo de ejecución al cambiar de mes.
    """

    def __init__(
        self,
        log_dir: Union[str, Path] = "logs",
        prefix: str = "trading",
        encoding: str = "utf-8"
    ):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.prefix = prefix
        self.current_month = datetime.now().strftime("%Y_%m")
        filename = self.get_filename_for_month(self.current_month)
        super().__init__(str(filename), encoding=encoding)

    def get_filename_for_month(self, month_str: str) -> Path:
        """Devuelve la ruta completa del archivo de log para el mes dado (formato YYYY_MM)."""
        return self.log_dir / f"{self.prefix}_{month_str}.log"

    def emit(self, record):
        """
        Emite el registro de log. Si el registro corresponde a un mes diferente
        al actual, cierra el archivo previo y abre el del nuevo mes.
        """
        record_month = datetime.fromtimestamp(record.created).strftime("%Y_%m")
        if record_month != self.current_month:
            self.current_month = record_month
            self.close()
            new_file = self.get_filename_for_month(record_month)
            self.baseFilename = os.path.abspath(str(new_file))
            self.stream = self._open()
        super().emit(record)
