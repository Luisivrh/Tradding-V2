"""
==============================================
ASISTENTE DE CONFIGURACIÓN DE KEYS (.ENV)
==============================================
Permite ingresar o actualizar las credenciales del bot (Binance, Alpaca, Telegram)
directamente desde la terminal sin tener que editar manualmente el archivo .env con nano o vi.

Uso interactivo:
    python setup_keys.py

Uso rápido por parámetros:
    python setup_keys.py --binance-key TU_KEY --binance-secret TU_SECRET
"""

import sys
import os
import argparse
from pathlib import Path


def update_env_variable(env_path: Path, key: str, value: str):
    """Actualiza una variable en .env si ya existe, o la agrega al final si no."""
    key = key.strip()
    value = value.strip()
    
    if not env_path.exists():
        env_path.write_text(f"{key}={value}\n", encoding="utf-8")
        print(f"✅ Creado archivo .env con {key}")
        return

    lines = env_path.read_text(encoding="utf-8").splitlines()
    found = False
    new_lines = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith(f"{key}=") or stripped.startswith(f"export {key}="):
            prefix = "export " if stripped.startswith("export ") else ""
            new_lines.append(f"{prefix}{key}={value}")
            found = True
        else:
            new_lines.append(line)

    if not found:
        new_lines.append(f"{key}={value}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    print(f"✅ {key} actualizado correctamente en {env_path.name}")


def main():
    parser = argparse.ArgumentParser(description="Actualiza claves en el archivo .env de forma fácil y segura.")
    parser.add_argument("--binance-key", help="Valor de BINANCE_API_KEY")
    parser.add_argument("--binance-secret", help="Valor de BINANCE_SECRET_KEY")
    parser.add_argument("--env-file", default=".env", help="Ruta al archivo .env (por defecto: .env)")
    args = parser.parse_args()

    env_path = Path(args.env_file)

    # Si se pasaron por argumentos de línea de comando
    if args.binance_key or args.binance_secret:
        if args.binance_key:
            update_env_variable(env_path, "BINANCE_API_KEY", args.binance_key)
        if args.binance_secret:
            update_env_variable(env_path, "BINANCE_SECRET_KEY", args.binance_secret)
        print("\n🚀 Configuración completada exitosamente.")
        return

    # Modo interactivo
    print("=" * 60)
    print("🔑 ASISTENTE DE CONFIGURACIÓN DE KEYS PARA BINANCE")
    print("=" * 60)
    print("Pega tus claves directamente. Se guardarán en el archivo .env sin romper nada.\n")

    b_key = input("👉 Pega tu BINANCE_API_KEY (deja vacío para omitir): ").strip()
    if b_key:
        update_env_variable(env_path, "BINANCE_API_KEY", b_key)

    b_sec = input("👉 Pega tu BINANCE_SECRET_KEY (deja vacío para omitir): ").strip()
    if b_sec:
        update_env_variable(env_path, "BINANCE_SECRET_KEY", b_sec)

    print("\n🎉 ¡Listo! Tus claves han sido configuradas en .env.")


if __name__ == "__main__":
    main()
