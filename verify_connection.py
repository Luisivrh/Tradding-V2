"""
==============================================
VERIFICADOR DE CONEXIÓN A BROKERS (AlphaPulse Pro)
==============================================
Valida la conectividad y credenciales de Binance Spot y Alpaca Paper:
- Comprueba autenticación y permisos de API.
- Consulta balances en tiempo real (USDT en Binance, Cash en Alpaca).
- Verifica la preparación para el arranque en modo Híbrido.

Uso:
    python verify_connection.py
"""

import os
import sys
from pathlib import Path

# Cargar variables de entorno (con soporte nativo si no está instalada la librería python-dotenv)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    env_file = Path(".env")
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def mask_key(key: str) -> str:
    """Oculta parte de la clave por seguridad."""
    if not key or len(key) < 8:
        return "****"
    return f"{key[:4]}...{key[-4:]}"


def verify_binance():
    print("\n" + "=" * 50)
    print("🟡 VERIFICANDO CONEXIÓN A BINANCE SPOT")
    print("=" * 50)

    api_key = os.environ.get("BINANCE_API_KEY", "").strip()
    secret_key = os.environ.get("BINANCE_SECRET_KEY", "").strip()

    if not api_key or not secret_key:
        print("❌ ERROR: Faltan BINANCE_API_KEY o BINANCE_SECRET_KEY en el archivo .env")
        return False

    print(f"🔑 API Key detectada: {mask_key(api_key)}")
    print(f"🔒 Secret Key detectada: {mask_key(secret_key)}")

    try:
        from binance_client import BinanceClient
        client = BinanceClient(api_key=api_key, secret_key=secret_key)

        if not client.is_ready():
            print("❌ ERROR: BinanceClient no pudo inicializarse.")
            return False

        # 1. Probar consulta de balance
        print("📡 Conectando a los servidores de Binance Spot...")
        balance_data = client.exchange.fetch_balance()
        usdt_free = float(balance_data.get("free", {}).get("USDT", 0.0) or 0.0)
        usdt_total = float(balance_data.get("total", {}).get("USDT", 0.0) or 0.0)

        print(f"✅ ¡Conexión exitosa con Binance Spot!")
        print(f"💵 Saldo disponible (free):  ${usdt_free:,.2f} USDT")
        print(f"💰 Saldo total en USDT:      ${usdt_total:,.2f} USDT")

        # Mostrar otros saldos activos si existen
        non_zero = {
            k: v for k, v in balance_data.get("total", {}).items()
            if v and float(v) > 0 and k != "USDT"
        }
        if non_zero:
            print("\n🪙 Otros saldos detectados en tu Spot:")
            for coin, amount in list(non_zero.items())[:5]:
                print(f"   • {coin}: {float(amount):.6f}")

        # 2. Validar si el saldo cubre el mínimo operativo
        if usdt_free < 10.0:
            print(f"\n⚠️  AVISO DE SALDO: Tu saldo libre es de ${usdt_free:.2f} USDT.")
            print("   Binance requiere un mínimo de $10 USDT por orden de compra.")
            print("   Para que el bot pueda comprar, asegúrate de tener al menos $10 - $50 USDT libres.")
        else:
            cupos = min(5, int(usdt_free // 10))
            ticket_estimado = (usdt_free * 0.995) / max(1, cupos)
            print(f"\n🎯 ASIGNACIÓN DINÁMICA LISTA:")
            print(f"   • Cupos calculados: {cupos} posiciones")
            print(f"   • Ticket estimado por compra: ~${ticket_estimado:.2f} USDT")

        return True

    except Exception as e:
        err_msg = str(e)
        print(f"\n❌ ERROR DE CONEXIÓN CON BINANCE: {err_msg}")
        if "API-key format invalid" in err_msg:
            print("   👉 Revisa que la BINANCE_API_KEY no tenga espacios o caracteres extraños.")
        elif "Signature for this request is not valid" in err_msg:
            print("   👉 La BINANCE_SECRET_KEY no coincide con la API Key.")
        elif "IP" in err_msg:
            print("   👉 Tu API Key tiene restricción de IP activada en Binance y tu IP cambió.")
        return False


def verify_alpaca():
    print("\n" + "=" * 50)
    print("🦙 VERIFICANDO CONEXIÓN A ALPACA (PAPER TRADING)")
    print("=" * 50)

    api_key = os.environ.get("ALPACA_API_KEY", "").strip()
    secret_key = os.environ.get("ALPACA_SECRET_KEY", "").strip()

    if not api_key or not secret_key:
        print("⚠️ AVISO: Faltan credenciales de Alpaca en .env (Acciones operarán en simulación interna).")
        return True

    try:
        from alpaca.trading.client import TradingClient
        from config import BROKERS_CONFIG

        is_paper = BROKERS_CONFIG.get("alpaca", {}).get("paper", True)
        client = TradingClient(api_key=api_key, secret_key=secret_key, paper=is_paper)
        account = client.get_account()

        mode_str = "PAPER TRADING (Simulado)" if is_paper else "REAL TRADING"
        print(f"✅ ¡Conexión exitosa con Alpaca!")
        print(f"📋 Modo: {mode_str}")
        print(f"💵 Efectivo disponible:  ${float(account.cash):,.2f} USD")
        print(f"📈 Valor del portafolio: ${float(account.portfolio_value):,.2f} USD")
        return True
    except Exception as e:
        print(f"⚠️ Aviso conectando a Alpaca: {e}")
        return False


def main():
    print("🔍 INICIANDO DIAGNÓSTICO DE BROKERS...")
    b_ok = verify_binance()
    a_ok = verify_alpaca()

    print("\n" + "=" * 50)
    print("🏁 RESUMEN DEL DIAGNÓSTICO")
    print("=" * 50)
    if b_ok:
        print("✅ BINANCE SPOT: Listo para operar Criptomonedas.")
    else:
        print("❌ BINANCE SPOT: Revisar credenciales.")

    if a_ok:
        print("✅ ALPACA: Listo para operar Acciones.")
    else:
        print("⚠️ ALPACA: Revisar credenciales.")

    if b_ok and a_ok:
        print("\n🚀 ¡TODO EL SISTEMA HÍBRIDO ESTÁ LISTO PARA CORRER!")
    print("=" * 50 + "\n")


if __name__ == "__main__":
    main()
