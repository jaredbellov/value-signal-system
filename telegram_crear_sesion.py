# -*- coding: utf-8 -*-
"""
CREA LA LLAVE DE SESION DE TELEGRAM PARA EL RESUMEN DEL GRUPO
=============================================================
Correlo UNA vez en tu computador (no en GitHub). Te pide:
  1. tu api_id y api_hash (los creas en https://my.telegram.org > API development tools)
  2. tu numero de telefono
  3. el codigo que Telegram te manda a la app (y tu clave de verificacion en dos pasos, si la tienes)

Al final muestra:
  - la LLAVE DE SESION (texto largo) -> va al secreto TELEGRAM_SESION de GitHub
  - el numero del grupo "El CLUB de los DIVIDENDOS" -> va al secreto TELEGRAM_GRUPO_ID

Este programa no escribe en ningun chat, no se une a nada y no guarda nada en disco.
Aparecera en Telegram > Ajustes > Dispositivos como "Value Signal (solo lectura)":
desde ahi lo cierras cuando quieras y la llave deja de servir.

Uso:
    pip install "telethon>=1.36,<2"
    python telegram_crear_sesion.py
"""
import asyncio
import getpass
import sys

try:
    from telethon import TelegramClient
    from telethon.sessions import StringSession
except ImportError:
    print("Falta la libreria de Telegram. Instalala con:")
    print('    pip install "telethon>=1.36,<2"')
    sys.exit(1)

NOMBRE_DISPOSITIVO = "Value Signal (solo lectura)"
BUSCAR = "DIVIDEND"


async def main():
    print("Llave de sesion de Telegram para Value Signal")
    print("---------------------------------------------")
    api_id = input("api_id (numero de my.telegram.org): ").strip()
    if not api_id.isdigit():
        print("ERROR: el api_id es solo numeros.")
        return 1
    api_hash = getpass.getpass("api_hash (no se muestra al escribir): ").strip()
    if len(api_hash) < 20:
        print("ERROR: el api_hash parece incompleto.")
        return 1

    client = TelegramClient(StringSession(), int(api_id), api_hash,
                            device_model=NOMBRE_DISPOSITIVO,
                            app_version="1.0", receive_updates=False)
    # start() pide el telefono, el codigo que llega a tu app de Telegram y,
    # si la tienes, la clave de verificacion en dos pasos (sin mostrarla).
    await client.start()
    yo = await client.get_me()
    print("\nSesion iniciada como: %s" % (yo.first_name or "tu cuenta"))

    # Buscar el grupo por nombre (solo lee los nombres de tus chats; no abre mensajes).
    grupos = []
    async for d in client.iter_dialogs():
        titulo = (d.title or "")
        if BUSCAR in titulo.upper():
            grupos.append((d.entity.id, titulo))

    llave = client.session.save()
    await client.disconnect()   # desconecta SIN cerrar la sesion (cerrarla invalidaria la llave)

    print("\n================ GRUPO ================")
    if grupos:
        for gid, titulo in grupos:
            print("  %s  ->  %s" % (gid, titulo))
        print("Copia el numero del grupo 'El CLUB de los DIVIDENDOS' al secreto TELEGRAM_GRUPO_ID.")
    else:
        print("No encontre un chat con 'DIVIDEND' en el nombre. Revisa que sigas en el grupo.")

    print("\n============ LLAVE DE SESION ============")
    print("Copiala COMPLETA al secreto TELEGRAM_SESION de GitHub. No la compartas con nadie:")
    print("quien la tenga puede leer y escribir en tu cuenta de Telegram.\n")
    print(llave)
    print("\nCuando la hayas guardado en GitHub, cierra esta ventana (no la guardes en un archivo).")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
