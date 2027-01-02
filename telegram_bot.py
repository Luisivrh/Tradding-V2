import html
import requests
import logging
from datetime import datetime
from typing import Optional
from config import TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, STRATEGY_NAME, STRATEGY_VERSION

logger = logging.getLogger(__name__)

class TelegramNotifier:
    """Envía notificaciones del bot de trading a Telegram vía API HTTP cruda."""
    
    def __init__(self):
        self.token = TELEGRAM_TOKEN
        self.chat_id = TELEGRAM_CHAT_ID
        self.enabled = bool(self.token and self.chat_id)
        
        if not self.enabled:
            logger.info("Telegram Notifier: Deshabilitado (Faltan credenciales en .env)")

    def send_version_update_alert(self, version: str = STRATEGY_VERSION, strategy_name: str = STRATEGY_NAME, details: str = "") -> bool:
        """Envía una notificación cuando el bot se inicializa con una nueva versión."""
        hora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        safe_name = html.escape(str(strategy_name))
        safe_ver = html.escape(str(version))
        safe_details = html.escape(str(details)) if details else "Nueva versión desplegada y en ejecución."
        msg = (
            f"🚀 <b>NUEVA VERSIÓN DESPLEGADA</b> 🚀\n\n"
            f"<b>Sistema:</b> {safe_name}\n"
            f"<b>Versión:</b> <code>v{safe_ver}</code>\n"
            f"<b>Fecha/Hora:</b> {hora}\n\n"
            f"<b>Novedades y Ajustes:</b>\n<i>{safe_details}</i>"
        )
        return self.send_message(msg)

    def send_message(self, message: str) -> bool:
        """Envía un mensaje de texto al chat configurado."""
        if not self.enabled:
            return False
            
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": "HTML"
        }
        
        try:
            response = requests.post(url, json=payload, timeout=10)
            if response.status_code == 200:
                return True
            else:
                logger.error(f"Error enviando Telegram: {response.text}")
                # Fallback: reintentar en texto plano si Telegram rechazó entidades HTML
                if "parse" in response.text.lower():
                    payload.pop("parse_mode", None)
                    res_fallback = requests.post(url, json=payload, timeout=10)
                    return res_fallback.status_code == 200
                return False
        except Exception as e:
            logger.error(f"Excepción en Telegram API: {e}")
            return False

    def send_error(self, context: str, error_msg: str, traceback_str: Optional[str] = None) -> bool:
        """Envía una alerta de error crítico (API fallida, rechazo de broker)."""
        safe_ctx = html.escape(str(context))
        safe_err = html.escape(str(error_msg))
        msg = (
            f"⚠️ <b>ERROR CRÍTICO EN EL SISTEMA</b> ⚠️\n\n"
            f"<b>Contexto:</b> {safe_ctx}\n"
            f"<b>Detalle:</b>\n<code>{safe_err}</code>"
        )
        if traceback_str:
            clean_tb = str(traceback_str).strip()
            if len(clean_tb) > 2500:
                clean_tb = "... [inicio recortado] ...\n" + clean_tb[-2500:]
            safe_tb = html.escape(clean_tb)
            msg += f"\n\n<b>Traceback:</b>\n<pre>{safe_tb}</pre>"
        return self.send_message(msg)

    def send_fatal_error(self, context: str, error_msg: str, traceback_str: Optional[str] = None) -> bool:
        """Envía una alerta inmediata cuando una excepción no controlada detiene la ejecución del bot."""
        safe_ctx = html.escape(str(context))
        safe_err = html.escape(str(error_msg))
        hora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

        msg = (
            f"🚨 <b>EJECUCIÓN DEL BOT DETENIDA</b> 🚨\n\n"
            f"<b>Hora:</b> {hora}\n"
            f"<b>Contexto:</b> {safe_ctx}\n"
            f"<b>Error:</b> <code>{safe_err}</code>"
        )
        if traceback_str:
            clean_tb = str(traceback_str).strip()
            if len(clean_tb) > 2500:
                clean_tb = "... [inicio recortado] ...\n" + clean_tb[-2500:]
            safe_tb = html.escape(clean_tb)
            msg += f"\n\n<b>Traceback:</b>\n<pre>{safe_tb}</pre>"

        return self.send_message(msg)

    def send_ai_verdict(self, symbol: str, asset_type: str, approved: bool, score: float, reason: str) -> bool:
        """Formatea y envía el veredicto del Comité de Riesgo de IA a Telegram."""
        if not self.enabled:
            return False

        hora = datetime.now().strftime('%H:%M:%S')
        safe_sym = html.escape(str(symbol))
        safe_reason = html.escape(str(reason))

        if approved:
            titulo = "🛡️ <b>AUDITORÍA IA: COMPRA APROBADA</b>"
            estado = "✅ <b>APROBADO</b>"
        else:
            titulo = "🚨 <b>AUDITORÍA IA: COMPRA VETADA</b>"
            estado = "❌ <b>VETADO</b>"

        msg = (
            f"{titulo}\n\n"
            f"<b>Ticker:</b> {safe_sym}\n"
            f"<b>Tipo:</b> {asset_type.upper()}\n"
            f"<b>Score Bot:</b> {score:.2f}/10\n"
            f"<b>Veredicto:</b> {estado}\n"
            f"<b>Hora:</b> {hora}\n\n"
            f"<b>Tesis de la IA:</b>\n<i>{safe_reason}</i>"
        )
        return self.send_message(msg)

    def send_buy_alert(
        self,
        symbol: str,
        asset_type: str = "crypto",
        price: float = 0.0,
        qty: float = 0.0,
        cost: float = 0.0,
        score: float = 0.0,
        atr: float = 0.0,
        spread: float = 0.0,
        reason: str = "COMPRA",
        is_real: bool = True,
        entry_price: Optional[float] = None,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        **kwargs
    ):
        """Formatea y envía una alerta de COMPRA detallada."""
        if entry_price is not None and price == 0.0:
            price = float(entry_price)
        if "entry_price" in kwargs and price == 0.0:
            price = float(kwargs["entry_price"])
        if cost == 0.0 and price > 0 and qty > 0:
            cost = price * qty

        tipo_ejecucion = "🟢 REAL/PAPER (Limit Order)" if is_real else "🟡 SIMULACION INTERNA"
        hora = datetime.now().strftime('%H:%M:%S')

        # Formateo de precio dinámico para micro-criptos
        p_str = f"{price:.8f}".rstrip("0").rstrip(".") if price < 0.0001 else f"{price:.4f}"

        stops_txt = ""
        if stop_loss and stop_loss > 0:
            sl_str = f"{stop_loss:.8f}".rstrip("0").rstrip(".") if stop_loss < 0.0001 else f"{stop_loss:.4f}"
            stops_txt += f"<b>Stop Loss:</b> ${sl_str}\n"
        if take_profit and take_profit > 0:
            tp_str = f"{take_profit:.8f}".rstrip("0").rstrip(".") if take_profit < 0.0001 else f"{take_profit:.4f}"
            stops_txt += f"<b>Take Profit:</b> ${tp_str}\n"

        msg = (
            f"✅ <b>NUEVA POSICIÓN: COMPRA</b>\n\n"
            f"<b>Ticker:</b> {symbol}\n"
            f"<b>Tipo:</b> {asset_type.upper()}\n"
            f"<b>Precio Entrada:</b> ${p_str}\n"
            f"<b>Cantidad:</b> {qty:.6f}\n"
            f"<b>Inversión:</b> ${cost:.2f}\n"
            f"<b>Score Bot:</b> {score:.2f}/10\n"
            f"{stops_txt}"
            f"<b>Motivo:</b> {reason}\n"
            f"<b>ATR:</b> ${atr:.4f}\n"
            f"<b>Spread:</b> {spread*100:.2f}%\n"
            f"<b>Hora:</b> {hora}\n\n"
            f"<i>{STRATEGY_NAME} v{STRATEGY_VERSION} | Modo: {tipo_ejecucion}</i>"
        )
        self.send_message(msg)

    def send_sell_alert(
        self,
        symbol: str,
        entry_price: float = 0.0,
        exit_price: float = 0.0,
        qty: float = 0.0,
        pnl: float = 0.0,
        pnl_pct: float = 0.0,
        hold_time: float = 0.0,
        reason: str = "VENTA",
        atr: float = 0.0,
        spread: float = 0.0,
        is_real: bool = False,
        **kwargs
    ):
        """Formatea y envía una alerta de VENTA detallada."""
        # Compatibilidad de nombres de parámetros alternativos
        if "price" in kwargs and exit_price == 0.0:
            exit_price = float(kwargs["price"])
        if "holding_time" in kwargs and hold_time == 0.0:
            try:
                hold_time = float(str(kwargs["holding_time"]).replace("h", "").replace("hrs", "").strip())
            except Exception:
                hold_time = 0.0
                
        tipo_ejecucion = "🔴 REAL/PAPER (Market/Limit)" if is_real else "🟡 SIMULACION INTERNA"
        hora = datetime.now().strftime('%H:%M:%S')
        
        # Emoji dinámico según PnL
        icono = "🔥" if pnl > 0 else "🩸"
        
        msg = (
            f"{icono} <b>POSICIÓN CERRADA: VENTA</b>\n\n"
            f"<b>Ticker:</b> {symbol}\n"
            f"<b>Precio Entrada:</b> ${entry_price:.4f}\n"
            f"<b>Precio Salida:</b> ${exit_price:.4f}\n"
            f"<b>Rentabilidad:</b> {pnl_pct*100:+.2f}%\n"
            f"<b>PnL USD:</b> ${pnl:+.2f}\n"
            f"<b>Tiempo en pos.:</b> {hold_time:.1f} hrs\n"
            f"<b>Motivo Salida:</b> {reason}\n"
            f"<b>ATR Actual:</b> ${atr:.4f}\n"
            f"<b>Spread Salida:</b> {spread*100:.2f}%\n"
            f"<b>Hora:</b> {hora}\n\n"
            f"<i>{STRATEGY_NAME} v{STRATEGY_VERSION} | Modo: {tipo_ejecucion}</i>"
        )
        self.send_message(msg)

    def send_post_mortem_report(self, report_text: str):
        """Envía el reporte largo de Post-Mortem y Estadísticas Semanales."""
        # Telegram limite es de 4096 caracteres. 
        # Lo dividimos si es necesario.
        parts = [report_text[i:i+4000] for i in range(0, len(report_text), 4000)]
        for part in parts:
            self.send_message(part)

    def send_summary(self, detected: int, executed: int, capital: float, config_details: dict, evaluations: list, validations: list = None, portfolio_summary: str = ""):
        """Envía el resumen al finalizar el escaneo por lotes con detalles del sistema y tabla de resultados."""

        ia_status = "✅ Activada" if config_details.get("ia_enabled") else "❌ Desactivada"
        live_status = "🟢 REAL/PAPER" if config_details.get("live_trading") else "🟡 SIMULACIÓN INTERNA"

        # Truncar listas inmensas para no romper el límite de Telegram
        max_items = 40
        if evaluations and len(evaluations) > max_items:
            evaluations = evaluations[:max_items] + [f"... y {len(evaluations)-max_items} más ocultos."]
        evals_text = html.escape("\n".join(evaluations)) if evaluations else "Sin datos procesados."
        
        vals_text = ""
        if validations:
            if len(validations) > max_items:
                validations = validations[:max_items] + [f"... y {len(validations)-max_items} más ocultos."]
            safe_vals = html.escape("\n".join(validations))
            vals_text = "<b>Validaciones:</b>\n<pre>" + safe_vals + "</pre>\n\n"

        safe_portfolio = html.escape(str(portfolio_summary))

        msg = (
            f"📊 <b>REPORTE DE ESCANEO COMPLETADO</b>\n"
            f"━━━━━━━━━━━━━━━━━━━\n"
            f"<b>Sistema:</b> {STRATEGY_NAME} <code>v{STRATEGY_VERSION}</code>\n\n"
            f"<b>Resumen de Operaciones:</b>\n"
            f"• Señales encontradas: {detected}\n"
            f"• Trades ejecutados: {executed}\n"
            f"• Capital Actual: ${capital:,.2f}\n\n"
            f"<b>Configuración del Sistema:</b>\n"
            f"• Ejecución: {live_status}\n"
            f"• Inteligencia Artificial: {ia_status}\n"
            f"• Umbral Compra/Venta: {config_details.get('buy_threshold')}/10\n"
            f"• Activos Escaneados: {config_details.get('total_assets')}\n\n"
            f"<b>Resultados del Escaneo:</b>\n"
            f"<pre>{evals_text}</pre>\n\n"
            f"{vals_text}"
            f"<b>Estado del Portafolio:</b>\n"
            f"<pre>{safe_portfolio}</pre>"
        )
        self.send_message(msg)