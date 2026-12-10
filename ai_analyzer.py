"""
==============================================
ANALIZADOR DE IA (GEMINI) - BOT TRADING
==============================================
Módulo para auditoría fundamental de riesgo, catalizadores,
noticias financieras en tiempo real y veto de operaciones
utilizando Google Gemini.
Opera con esquemas JSON estructurados y fallback robusto
de noticias web (Yahoo Finance RSS + NewsAPI).
"""

import os
import sys
import json
import time
import logging
import requests
import xml.etree.ElementTree as ET
from typing import Dict, Optional, Tuple
from google import genai

from config import GEMINI_API_KEY, NEWSAPI_KEY, AI_CONFIG

logger = logging.getLogger(__name__)


RISK_AUDIT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "approved": {"type": "BOOLEAN"},
        "conviction_score": {"type": "NUMBER"},
        "is_transitory_dip": {"type": "BOOLEAN"},
        "bankruptcy_risk": {"type": "BOOLEAN"},
        "dilution_risk": {"type": "BOOLEAN"},
        "delisting_risk": {"type": "BOOLEAN"},
        "reason": {"type": "STRING"}
    },
    "required": ["approved", "reason"]
}


class AIAnalyzer:
    """Comité de Riesgos, Catalizadores y Auditoría Fundamental con Google Gemini."""

    def __init__(self):
        self.enabled = AI_CONFIG.get("enabled", True)
        self.model_name = AI_CONFIG.get("model", "gemini-3.5-flash-lite")
        self.gemini_key = GEMINI_API_KEY
        self.newsapi_key = NEWSAPI_KEY
        self.client = None
        self._setup()

    def _setup(self):
        """Configura el cliente de Gemini con opciones seguras."""
        if not self.enabled:
            logger.info("IA deshabilitada en la configuración.")
            return

        if not self.gemini_key:
            logger.warning("GEMINI_API_KEY no encontrada. La IA será desactivada.")
            self.enabled = False
            return

        try:
            # En Windows con certificados locales, client_args permite operar
            opts = {"client_args": {"verify": False}} if sys.platform == "win32" else {}
            self.client = genai.Client(api_key=self.gemini_key, http_options=opts)
            self.model_name = self.model_name if "gemini" in self.model_name else "gemini-3.5-flash-lite"
            logger.info(f"Cliente Gemini configurado correctamente. Usando modelo: '{self.model_name}'")
        except Exception as e:
            logger.error(f"Error al configurar Gemini: {e}")
            self.enabled = False

    def _fetch_yahoo_rss(self, symbol: str) -> Optional[str]:
        """
        Obtiene noticias financieras en tiempo real vía Yahoo Finance RSS.
        Gratuito, en vivo, sin límites de cuota y sin requerir API keys externas.
        """
        if "-USD" in symbol:
            clean_sym = symbol
        else:
            clean_sym = symbol.split("-")[0].replace("=X", "")
        url = f"https://finance.yahoo.com/rss/headline?s={clean_sym}"
        try:
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
            resp = requests.get(url, headers=headers, timeout=5)
            if resp.status_code == 200 and resp.content:
                root = ET.fromstring(resp.content)
                items = root.findall(".//item")
                if items:
                    headlines = []
                    for item in items[:6]:
                        title_el = item.find("title")
                        pub_el = item.find("pubDate")
                        if title_el is not None and title_el.text:
                            pub_txt = f" ({pub_el.text})" if pub_el is not None and pub_el.text else ""
                            headlines.append(f"- {title_el.text.strip()}{pub_txt}")
                    if headlines:
                        return "\n".join(headlines)
        except Exception as e:
            logger.debug(f"Aviso en Yahoo RSS para {symbol}: {e}")
        return None

    def fetch_news(self, symbol: str) -> str:
        """
        Obtiene las noticias más recientes para un símbolo.
        Estrategia de capas:
        1. Yahoo Finance RSS en tiempo real (directo de la web).
        2. NewsAPI (si está configurada y disponible).
        3. Fallback inteligente para que Gemini evalúe con base de conocimiento sectorial.
        """
        # 1. Intentar Yahoo Finance RSS en vivo
        yahoo_news = self._fetch_yahoo_rss(symbol)
        if yahoo_news:
            return f"[Fuente: Yahoo Finance en Vivo]\n{yahoo_news}"

        # 2. Fallback a NewsAPI
        if self.newsapi_key:
            query = symbol.split("-")[0]
            if query == "BTC": query = "Bitcoin"
            if query == "ETH": query = "Ethereum"

            url = f"https://newsapi.org/v2/everything?q={query}&language=en&sortBy=publishedAt&pageSize=5&apiKey={self.newsapi_key}"
            try:
                response = requests.get(url, timeout=5)
                data = response.json()
                if data.get("status") == "ok" and data.get("articles"):
                    headlines = [article["title"] for article in data["articles"] if article.get("title")]
                    if headlines:
                        return f"[Fuente: NewsAPI]\n" + "\n".join(f"- {h}" for h in headlines[:5])
            except Exception as e:
                logger.warning(f"Error consultando NewsAPI para {symbol}: {e}")

        # 3. Fallback de contexto sectorial
        return (
            f"Titulares web no disponibles en este momento. "
            f"Audita el activo '{symbol}' utilizando tu base de conocimiento sobre su modelo de negocio, "
            f"posición competitiva en la industria y factores de riesgo macroeconómicos."
        )

    def audit_risk_veto(self, symbol: str, asset_type: str, technical_details: Dict) -> Tuple[bool, str]:
        """
        [FASE 3] Comité de Riesgos y Catalizadores con IA (Poder de Veto).
        
        Aplica auditoría diferenciada según la naturaleza del activo:
        1. Activos Especulativos (Pennys/Warrants): Auditoría forense de solvencia, quiebra,
           dilución masiva (reverse splits) y desliste inminente.
        2. Activos Institucionales y Líderes (Normal/Watchlist/Tech): Auditoría fundamental
           de catalizadores, diagnóstico de sobreventa (deterioro estructural vs pánico
           transitorio) y asimetría riesgo/beneficio.
        
        Retorna:
            - approved (bool): True si la compra está aprobada; False si está VETADA.
            - reason (str): Explicación ejecutiva del veredicto.
        """
        if not self.enabled or not getattr(self, "client", None):
            if asset_type in ["warrant", "penny"]:
                return False, "VETO_PREVENTIVO: IA deshabilitada; prohibido operar activos especulativos sin auditoría."
            return True, "APROBADO: IA deshabilitada; permitido para activo institucional."

        news_text = self.fetch_news(symbol)
        price = technical_details.get("price", 0.0)
        rsi = technical_details.get("rsi", 50.0)
        is_speculative = asset_type in ["warrant", "penny"] or "speculative" in technical_details.get("source", "")
        is_crypto = asset_type == "crypto" or "-USD" in symbol or "/" in symbol
        is_dip = technical_details.get("is_buy_the_dip", False)

        # Resumen técnico seguro para dar contexto a Gemini
        tech_summary = {
            "symbol": symbol,
            "price": round(price, 4),
            "rsi": round(rsi, 1),
            "asset_type": asset_type,
            "is_buy_the_dip": is_dip
        }
        if "atr" in technical_details:
            tech_summary["atr"] = round(float(technical_details["atr"]), 4)

        if is_speculative:
            prompt = f"""
            Eres el Director de Riesgo Forense y Anti-Fraude de un fondo algorítmico.
            Tu misión es auditar y vetar compras en activos de alto riesgo que presenten peligro de pérdida total.

            Activo a auditar: {symbol} (Categoría: {asset_type.upper()})
            Precio actual: ${price:.4f}
            RSI actual: {rsi:.1f}
            Datos técnicos: {json.dumps(tech_summary)}

            Noticias / Titulares Web Recientes:
            {news_text}

            BANDERAS ROJAS CRÍTICAS:
            1. ¿Existe riesgo inminente de bancarrota, quiebra, Chapter 11 o insolvencia operativa?
            2. ¿Hay riesgo severo de dilución masiva destructiva (reverse splits continuos, notas convertibles predatorias)?
            3. ¿Existe notificación formal de desliste (Delisting notice) de Nasdaq o NYSE?
            4. ¿Hay investigación de la SEC por fraude contable, falsedad financiera o esquema pump-and-dump artificial?

            REGLA DE DECISIÓN:
            - approved = false (VETO OBLIGATORIO) si detectas CUALQUIERA de las 4 banderas rojas anteriores.
            - approved = true si es una microcap especulativa con riesgo normal de mercado pero sin insolvencia o fraude inminente.
            - conviction_score: asigna una nota de 1.0 a 10.0 según la solidez del activo.

            Debes responder EXCLUSIVAMENTE con este formato JSON:
            {{
                "approved": true o false,
                "conviction_score": número entre 1.0 y 10.0,
                "bankruptcy_risk": true o false,
                "dilution_risk": true o false,
                "delisting_risk": true o false,
                "is_transitory_dip": false,
                "reason": "Explicación directa de 1 o 2 oraciones justificando el veredicto."
            }}
            """
        elif is_crypto:
            dip_info = (
                "⚠️ CONDICIÓN ESPECIAL: Setup Buy-The-Dip detectado en criptoactivo (sobreventa extrema en banda inferior)."
                if is_dip
                else "Condición: Impulso alcista, consolidación o rebote técnico en criptoactivo."
            )

            prompt = f"""
            Eres el Estratega Cuantitativo y Auditor de Riesgos de Criptoactivos de un fondo algorítmico.
            Tu misión es evaluar la salud técnica/fundamental del protocolo y descartar riesgos catastróficos para comprar este criptoactivo.

            Activo a auditar: {symbol} (Categoría: CRIPTO)
            Precio actual: ${price:.4f}
            RSI actual: {rsi:.1f}
            {dip_info}
            Datos técnicos: {json.dumps(tech_summary)}

            Noticias / Titulares Web Recientes:
            {news_text}

            BANDERAS ROJAS CRÍTICAS (VETO OBLIGATORIO):
            1. ¿Existe un hackeo crítico, exploit de contrato inteligente o compromiso severo de seguridad en la red/protocolo?
            2. ¿Hay una acción regulatoria destructiva inminente (sanción penal, prohibición gubernamental total o desliste masivo de exchanges)?
            3. ¿Existe pérdida de paridad (de-peg), riesgo de corrida de liquidez en cascada o insolvencia del custodio principal?

            REGLA DE DECISIÓN:
            - approved = false (VETO OBLIGATORIO) si detectas CUALQUIERA de las 3 banderas rojas.
            - approved = true si es volatilidad normal de mercado cripto, corrección cíclica o rebote técnico con red y liquidez operativa activas.
            - conviction_score: asigna una nota de 1.0 a 10.0 (calificaciones >= 6.5 indican buena convicción).
            - is_transitory_dip: true si la caída o nivel actual representa una sobreventa atractiva para rebote; false si está en caída libre estructural.

            Debes responder EXCLUSIVAMENTE con este formato JSON:
            {{
                "approved": true o false,
                "conviction_score": número entre 1.0 y 10.0,
                "is_transitory_dip": true o false,
                "bankruptcy_risk": false,
                "dilution_risk": false,
                "delisting_risk": false,
                "reason": "Tesis ejecutiva de 1 o 2 oraciones justificando la decisión para este criptoactivo."
            }}
            """
        else:
            dip_info = (
                "⚠️ CONDICIÓN ESPECIAL: Setup Buy-The-Dip detectado (sobreventa extrema con RSI bajo y precio en banda inferior de Bollinger)."
                if is_dip
                else "Condición: Seguimiento de tendencia o consolidación en activo maduro."
            )

            prompt = f"""
            Eres el Estratega Jefe de Inversión Fundamental de un fondo cuantitativo.
            Tu misión es evaluar la calidad de negocio, los catalizadores y el riesgo/beneficio para una compra en un activo líder/institucional.

            Activo a auditar: {symbol} (Categoría: {asset_type.upper()})
            Precio actual: ${price:.2f}
            RSI actual: {rsi:.1f}
            {dip_info}
            Datos técnicos: {json.dumps(tech_summary)}

            Noticias y Titulares Financieros Recientes:
            {news_text}

            CRITERIOS DE AUDITORÍA FUNDAMENTAL:
            1. DIAGNÓSTICO DE LA CAÍDA O MOVIMIENTO:
               ¿La debilidad reciente del precio o del sector se debe a un deterioro estructural irreversible del negocio o es una sobrerreacción transitoria de pánico de mercado, rotación sectorial o toma de beneficios?
            2. CATALIZADORES Y SALUD DEL NEGOCIO:
               ¿Los fundamentos subyacentes (demanda de productos/servicios, posición competitiva, cuota de mercado, márgenes) respaldan una recuperación o continuación alcista?
            3. RELACIÓN RIESGO / BENEFICIO:
               ¿El punto de entrada actual ofrece un margen de seguridad razonable para compradores de mediano plazo?

            REGLA DE DECISIÓN:
            - approved = true si el negocio está sano y la relación riesgo/beneficio es atractiva (especialmente en rebotes de sobreventa extrema con negocio intacto).
            - approved = false si hay deterioro estructural permanente, pérdida masiva de clientes clave o escándalo corporativo que destruya el valor.
            - conviction_score: asigna una calificación de 1.0 a 10.0 (notas >= 7.5 indican alta convicción fundamental en la compra).
            - is_transitory_dip: true si la caída reciente es un pánico temporal con alta probabilidad de rebote; false en caso contrario.

            Debes responder EXCLUSIVAMENTE con este formato JSON:
            {{
                "approved": true o false,
                "conviction_score": número entre 1.0 y 10.0,
                "is_transitory_dip": true o false,
                "bankruptcy_risk": false,
                "dilution_risk": false,
                "delisting_risk": false,
                "reason": "Tesis ejecutiva de inversión de 1 o 2 oraciones con el fundamento clave."
            }}
            """

        from google.genai import types
        gen_config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=RISK_AUDIT_SCHEMA,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True)
        )

        candidate_models = [
            "gemini-flash-lite-latest",
            self.model_name,
            "gemini-3.5-flash-lite",
            "gemini-flash-latest",
            "gemini-3.8-flash"
        ]
        seen = set()
        candidate_models = [m for m in candidate_models if not (m in seen or seen.add(m))]

        max_retries = 3
        for attempt in range(max_retries):
            for model_id in candidate_models:
                try:
                    resp = self.client.models.generate_content(
                        model=model_id,
                        contents=prompt,
                        config=gen_config
                    )
                    text = resp.text.strip()
                    data = json.loads(text)
                    approved = bool(data.get("approved", False))
                    reason = str(data.get("reason", "Auditoría completada."))
                    conviction = float(data.get("conviction_score", 7.0 if approved else 3.0))

                    # Enriquecer technical_details para trazabilidad completa
                    technical_details["ai_score"] = conviction
                    technical_details["ai_explanation"] = reason
                    technical_details["ai_approved"] = approved
                    technical_details["is_transitory_dip"] = bool(data.get("is_transitory_dip", False))

                    return approved, reason
                except Exception as e:
                    logger.warning(f"Intento {attempt+1} con modelo {model_id} para {symbol} falló: {e}")
                    continue
            time.sleep(2 ** attempt)

        # Política de Fallo (Fail-Safe) si se agotan todos los reintentos:
        if is_speculative:
            logger.error(f"❌ [VETO FAIL-SAFE] IA no disponible tras {max_retries} intentos para {symbol} ({asset_type}). Compra vetada.")
            technical_details["ai_score"] = 2.0
            technical_details["ai_explanation"] = "Veto por indisponibilidad de IA en activo especulativo."
            return False, "VETO_FAILSAFE: IA no disponible tras reintentos para activo especulativo."
        else:
            logger.warning(f"⚠️ [FALLBACK APROBADO] IA no disponible para {symbol} ({asset_type}). Aprobado por solidez institucional.")
            technical_details["ai_score"] = 6.0
            technical_details["ai_explanation"] = "Aprobado por fallback institucional ante indisponibilidad temporal de IA."
            return True, "APROBADO_FALLBACK: IA no disponible tras reintentos; permitido por categoría institucional."

    def analyze_batch_sentiment(self, asset_group_name: str, symbols_data: Dict[str, Dict]) -> Dict[str, Tuple[float, str]]:
        """Compatibilidad legacy."""
        return {sym: (5.0, "Auditoría diferida a fase de veto.") for sym in symbols_data.keys()}

    def analyze_sentiment(self, symbol: str, technical_details: Dict) -> Tuple[float, str]:
        """Compatibilidad legacy con análisis de sentimiento."""
        approved, reason = self.audit_risk_veto(symbol, "normal", technical_details)
        score = technical_details.get("ai_score", 8.0 if approved else 2.0)
        return score, reason


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    analyzer = AIAnalyzer()
    dummy = {"price": 127.71, "rsi": 14.0, "is_buy_the_dip": True}
    app, reas = analyzer.audit_risk_veto("NVDA", "normal", dummy)
    print(f"NVDA Aprobado: {app} | Convicción: {dummy.get('ai_score')} | Razón: {reas}")
