"""
UPDATE PRICES - Local Edition
==============================
Ejecuta el scraper de Bolsa de Santiago y guarda los precios en prices.json.
Diseñado para correr en PC local cada 5 minutos via Tarea Programada Windows.

Características:
- Solo commitea al repo si el precio cambió >0.1%
- Loggea todo en update.log para diagnóstico
- Tolerante a fallos (si BCS está caído, conserva precio previo como stale)
- Hace git pull antes (por si Streamlit modificó algo) y push después
"""

import asyncio
import json
import sys
import logging
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from bcs_scraper import fetch_bcs_resumen, extraer_datos_precio

# Ruta alternativa de precio: API JSON de la BCS.
# El captcha bloquea el navegador headless, pero no bloquea este endpoint.
try:
    from precio_historico_bcs import obtener_precio_cierre
except Exception:
    obtener_precio_cierre = None

# Configuración logging: archivo + consola
SCRIPT_DIR = Path(__file__).parent
# Log va a una subcarpeta logs\ dentro del repo (gitignored)
LOG_DIR = SCRIPT_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "update.log"

# Si el log es muy grande (>5MB), rotarlo
try:
    if LOG_FILE.exists() and LOG_FILE.stat().st_size > 5_000_000:
        backup = LOG_DIR / "update.log.old"
        if backup.exists():
            backup.unlink()
        LOG_FILE.rename(backup)
except Exception:
    pass

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler(sys.stdout),
    ],
    # Sin force=True esta llamada NO hace nada: bcs_scraper y
    # precio_historico_bcs ya configuraron el root logger al importarse,
    # y update.log llevaba 6 meses vacio mientras el script si corria.
    force=True
)
log = logging.getLogger(__name__)

# Configuración
TICKERS = ["CFISPETF", "CFINASDAQ", "CFIETFBTC"]
OUTPUT_FILE = SCRIPT_DIR / "prices.json"
UMBRAL_CAMBIO_PCT = 0.1  # Solo commitea si cambia >0.1%


def precio_cambió_significativamente(precio_anterior, precio_nuevo):
    """Devuelve True si el precio cambió más del umbral."""
    if precio_anterior is None or precio_nuevo is None:
        return True
    if precio_anterior == 0:
        return True
    cambio_pct = abs((precio_nuevo - precio_anterior) / precio_anterior * 100)
    return cambio_pct >= UMBRAL_CAMBIO_PCT


def _precio_via_api(ticker):
    """Ultimo cierre segun la API JSON de la BCS. Devuelve None si no hay dato."""
    if obtener_precio_cierre is None:
        log.warning("  precio_historico_bcs no disponible: sin respaldo de API")
        return None
    try:
        p = obtener_precio_cierre(ticker)
    except Exception as e:
        log.warning(f"  API BCS fallo para {ticker}: {e}")
        return None
    if p and p > 0:
        log.info(f"  Precio de {ticker} via API BCS: ${p:,.0f}")
        return p
    log.warning(f"  API BCS sin precio para {ticker}")
    return None


def _precio_via_yahoo(ticker):
    """Ultimo cierre en Yahoo ({ticker}.SN). Desde la nube la BCS bloquea el
    navegador y la API; Yahoo si responde (con el cierre del dia habil anterior
    o del mismo dia). Devuelve (precio, fecha) o (None, None)."""
    try:
        import yfinance as yf
        h = yf.Ticker(f"{ticker}.SN").history(period="1mo", auto_adjust=False)
        c = h["Close"].dropna() if h is not None and len(h) else None
        if c is not None and len(c):
            f = c.index[-1]
            log.info(f"  Precio de {ticker} via Yahoo: ${float(c.iloc[-1]):,.2f} al {f:%Y-%m-%d}")
            return float(c.iloc[-1]), f
    except Exception as e:
        log.warning(f"  Yahoo fallo para {ticker}: {e}")
    return None, None


def _datos_desde_api(ticker, precio, ant):
    """Arma el registro de precio con el mismo esquema que el scraper."""
    return {
        "ticker": ticker,
        "precio_cierre": precio,
        "precio_actual": precio,
        "razon_social": (ant or {}).get("razon_social"),
        "moneda": "CLP",
        "variacion_pct": None,
        "monto_transado": None,
        "fecha_dato": datetime.now().isoformat(),
        "fuente": "bcs_api",
        "error": None,
        "stale": False,
    }


from git_lock import git_lock  # serializa acceso a git entre tareas


def ejecutar_git(args, cwd=None):
    """Ejecuta un comando git y devuelve (exit_code, stdout, stderr)."""
    cwd = cwd or SCRIPT_DIR
    try:
        result = subprocess.run(
            ['git'] + args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=60,
            encoding='utf-8',
            errors='replace',
        )
        return result.returncode, result.stdout.strip(), result.stderr.strip()
    except subprocess.TimeoutExpired:
        return -1, "", "TIMEOUT"
    except Exception as e:
        return -1, "", str(e)


async def main():
    log.info("=" * 60)
    log.info("=== Update Prices LOCAL ===")
    log.info(f"Hora: {datetime.now().isoformat()}")


    # 2. Cargar precios previos
    previous_data = {}
    if OUTPUT_FILE.exists():
        try:
            with open(OUTPUT_FILE, 'r', encoding='utf-8') as f:
                previous_data = json.load(f)
            log.info("Cargado prices.json previo")
        except Exception as e:
            log.warning(f"No se pudo cargar prices.json: {e}")

    # 3. Scrapear cada ticker
    new_prices = {}
    # Forzamos hubo_cambios=True para que SIEMPRE commitee tras cada run exitoso.
    # Esto garantiza que el indicador de frescura del dashboard refleje la realidad.
    # Los logs igual indican si los precios cambiaron o no (informativo).
    hubo_cambios = True
    errores = []

    for ticker in TICKERS:
        log.info(f"--- Scraping {ticker} ---")
        ant = previous_data.get("prices", {}).get(ticker, {}) or {}
        try:
            # Intento 1: navegador (BCS web). Puede caer por captcha.
            try:
                resumen = await fetch_bcs_resumen(ticker)
                datos = extraer_datos_precio(resumen, ticker)
            except Exception as e_nav:
                log.warning(f"  Navegador fallo para {ticker}: {e_nav}")
                datos = {}

            precio_actual = datos.get("precio_cierre") or datos.get("precio_actual")

            # Intento 2: API JSON de la BCS, que el captcha no bloquea.
            if precio_actual is None:
                p_api = _precio_via_api(ticker)
                if p_api is not None:
                    precio_actual = p_api
                    datos = _datos_desde_api(ticker, p_api, ant)

            # Intento 3: cierre en Yahoo, solo si es mas nuevo que el dato previo
            if precio_actual is None:
                p_y, f_y = _precio_via_yahoo(ticker)
                prev_f = None
                try:
                    prev_f = datetime.fromisoformat(str(ant.get("fecha_dato") or "")[:19])
                except ValueError:
                    pass
                if p_y is not None:
                    if prev_f is None or f_y.date() >= prev_f.date():
                        precio_actual = round(p_y, 2)
                        datos = _datos_desde_api(ticker, precio_actual, ant)
                        datos["fuente"] = "yahoo_sn"
                        # cierre de la Bolsa de Santiago (~16:00 hora Chile)
                        datos["fecha_dato"] = f_y.strftime("%Y-%m-%dT16:00:00")
                    elif ant.get("precio_cierre") or ant.get("precio_actual"):
                        # Yahoo va un dia atras: el precio previo sigue siendo el ultimo cierre
                        precio_actual = ant.get("precio_cierre") or ant.get("precio_actual")
                        datos = dict(ant)
                        datos["stale"] = False
                        log.info(f"  Se mantiene {ticker} ${precio_actual:,.2f} ({ant.get('fecha_dato')}), mas nuevo que Yahoo")

            if precio_actual is not None:
                # Comparar con precio anterior
                precio_anterior = ant.get("precio_cierre") or ant.get("precio_actual")

                if precio_cambió_significativamente(precio_anterior, precio_actual):
                    log.info(f"  PRECIO CAMBIÓ: {precio_anterior} -> {precio_actual}")
                    hubo_cambios = True
                else:
                    log.info(f"  Sin cambios significativos (anterior: {precio_anterior}, nuevo: {precio_actual})")

                new_prices[ticker] = datos
            else:
                errores.append(f"{ticker}: sin precio")
                log.warning(f"  Sin precio para {ticker}")
                # Conservar dato previo como stale
                if ticker in previous_data.get("prices", {}):
                    new_prices[ticker] = previous_data["prices"][ticker]
                    new_prices[ticker]["stale"] = True
        except Exception as e:
            errores.append(f"{ticker}: {str(e)}")
            log.error(f"  ERROR: {e}")
            if ticker in previous_data.get("prices", {}):
                new_prices[ticker] = previous_data["prices"][ticker]
                new_prices[ticker]["stale"] = True

    # 4. Construir output
    output_data = {
        "updated_at_utc": datetime.now(timezone.utc).isoformat(),
        "updated_at_local": datetime.now().isoformat(),
        "tickers_solicitados": TICKERS,
        "errores": errores,
        "prices": new_prices,
    }

    # 5. Guardar siempre (aunque no haya cambios, para refrescar timestamp)
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(output_data, f, indent=2, ensure_ascii=False, default=str)
    log.info(f"Guardado en {OUTPUT_FILE.name}")

    # 6. Si hubo cambios significativos, commit + push
    if hubo_cambios:
        log.info("--- Hay cambios significativos: committing ---")
        # push con lock compartido para evitar choques entre tareas
        if False:  # [PLAN-B] git neutralizado: publicar.py se encarga del push
            code, out, err = ejecutar_git(['add', 'prices.json'])
            if code != 0:
                log.error(f"git add falló: {err}")
                return 1
    
            ts = datetime.now().strftime("%Y-%m-%d %H:%M")
            code, out, err = ejecutar_git(['commit', '-m', f"chore: update BCS prices {ts} [skip ci]"])
            if code != 0:
                # Puede ser "nothing to commit" si solo cambió el timestamp
                log.warning(f"git commit dijo: {out or err}")
            else:
                log.info("git commit OK")
    
            code, out, err = ejecutar_git(['push'])
            if code != 0:
                log.error(f"git push falló: {err}")
                return 1
            log.info("git push OK")
    else:
        log.info("Sin cambios significativos, no commiteo")

    # 7. Resumen final
    log.info("Resumen:")
    for ticker, data in new_prices.items():
        precio = data.get("precio_cierre") or data.get("precio_actual") or "N/A"
        stale = " (STALE)" if data.get("stale") else ""
        log.info(f"  {ticker}: ${precio} CLP{stale}")

    log.info(f"=== FIN ({datetime.now().strftime('%H:%M:%S')}) ===\n")
    return 0


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
