# -*- coding: utf-8 -*-
"""
CHILE NUBE - actualiza las acciones chilenas desde GitHub Actions, sin el PC.

La Bolsa de Santiago bloquea a GitHub (pagina de verificacion anti-bots), asi
que en la nube no se usa la BCS. Este script toma el acciones_chilenas.json
publicado y actualiza lo que cambia todos los dias:

  - Precio de cierre, CAGR 3/5/10 anos y serie mensual: Yahoo Finance (<nemo>.SN).
    Si el PC publico un precio de la BCS en las ultimas 20 horas, se respeta ese.
  - DY con la formula de Jared: promedio DEFINITIVO + PROVISORIO de los ultimos
    3 anos completos / precio. Los dividendos clasificados vienen de
    dividendos_respaldo.json (la BCS, via el PC). Yahoo no distingue
    definitivo/provisorio/adicional, asi que solo se usa para AVISAR de pagos
    nuevos posteriores al respaldo (campo yahoo_divs_nuevos), no para el DY.
  - PER con el BPA del ultimo cierre anual, benchmark y puerta de calidad.

Los estados financieros CMF (cmf, calidad, bpa_5y, flujos_5y) quedan tal como
los publico el PC: cambian una vez por trimestre.

Uso: python chile_nube.py      (lo llama update_chile.yml)
"""
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import buffett

REPO = Path(__file__).resolve().parent
JSON_PATH = REPO / "acciones_chilenas.json"
RESPALDO_PATH = REPO / "dividendos_respaldo.json"
HORAS_PRECIO_PC = 20          # un precio BCS del PC de un dia posterior al ultimo cierre Yahoo se respeta
SALTO_MAXIMO = 0.5            # se descarta un precio Yahoo que difiera >50% del anterior

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("chile-nube")


# --- mismo calculo que acciones_chilenas.py -------------------------------
def calcular_dy_jared(divs, precio_actual):
    ano_actual = datetime.now().year
    por_ano = {}
    for d in divs:
        if d.get("tipo") in ("DEFINITIVO", "PROVISORIO") and d.get("fecha_pago") \
                and int(d["fecha_pago"][:4]) < ano_actual:
            a = d["fecha_pago"][:4]
            por_ano[a] = por_ano.get(a, 0) + d["monto_clp"]
    if not por_ano:
        return {"dy_pct": None, "anos_usados": 0, "anos_detalle": {}, "promedio_anual": 0,
                "advertencia": "Sin dividendos definitivos/provisorios en anos pasados"}
    anos = sorted(por_ano, reverse=True)[:3]
    prom = sum(por_ano[a] for a in anos) / len(anos)
    return {"dy_pct": round(prom / precio_actual * 100, 2) if precio_actual > 0 else 0,
            "anos_usados": len(anos), "anos_detalle": {a: round(por_ano[a], 2) for a in anos},
            "promedio_anual": round(prom, 2),
            "advertencia": None if len(anos) >= 3 else f"Solo {len(anos)} anos disponibles (ideal: 3)"}


def evaluar_vs_benchmark(dy_pct, benchmark_min, benchmark_max):
    if dy_pct is None:
        return {"status": "Sin datos", "emoji": "⚪", "vs_benchmark_pp": None}
    dy = dy_pct / 100
    diff_pp = round((dy - (benchmark_min + benchmark_max) / 2) * 100, 2)
    if dy >= benchmark_max:
        return {"status": "Sobre benchmark", "emoji": "🟢", "vs_benchmark_pp": diff_pp}
    if dy >= benchmark_min:
        return {"status": "En rango", "emoji": "🟡", "vs_benchmark_pp": diff_pp}
    if dy >= benchmark_min * 0.8:
        return {"status": "Cerca", "emoji": "🟠", "vs_benchmark_pp": diff_pp}
    return {"status": "Bajo benchmark", "emoji": "🔴", "vs_benchmark_pp": diff_pp}


# --- Yahoo ---------------------------------------------------------------
def historia_yahoo(nemo):
    """Cierres diarios (sin ajustar, como la BCS) de los ultimos 10 anos."""
    import yfinance as yf
    tk = yf.Ticker(f"{nemo}.SN")
    h = tk.history(period="10y", auto_adjust=False)
    if h is None or h.empty:
        return None, None
    cierres = [(i.to_pydatetime().replace(tzinfo=None), float(c))
               for i, c in h["Close"].dropna().items() if c > 0]
    try:
        divs = [(i.to_pydatetime().replace(tzinfo=None), float(v)) for i, v in tk.dividends.items()]
    except Exception:
        divs = []
    return cierres, divs


def _precio_en(cierres, fecha):
    previos = [c for f, c in cierres if f <= fecha]
    return previos[-1] if previos else None


def cagr(cierres, anios):
    ultimo_f, ultimo_p = cierres[-1]
    inicial = _precio_en(cierres, ultimo_f - timedelta(days=anios * 365))
    if not inicial or cierres[0][0] > ultimo_f - timedelta(days=anios * 365 - 10):
        return None
    return (ultimo_p / inicial) ** (1 / anios) - 1


def serie_mensual(cierres, anios=5):
    desde = cierres[-1][0] - timedelta(days=anios * 365 + 15)
    por_mes = {}
    for f, c in cierres:
        if f >= desde:
            por_mes[f.strftime("%Y-%m")] = round(c, 2)
    return [{"f": k, "p": v} for k, v in sorted(por_mes.items())]


# --- DY con el respaldo ---------------------------------------------------
def dy_desde_respaldo(r, precio):
    al = r.get("al") or "fecha desconocida"
    if r.get("divs_completos") and r.get("divs"):
        dy = calcular_dy_jared(r["divs"], precio)
    else:
        anos, prom = r.get("anos_detalle") or {}, r.get("promedio_anual") or 0
        if not anos or not prom:
            return None
        dy = {"dy_pct": round(prom / precio * 100, 2), "anos_usados": len(anos),
              "anos_detalle": anos, "promedio_anual": prom, "advertencia": None}
        ultimo = max(int(a) for a in anos)
        if ultimo < datetime.now().year - 1:
            dy["advertencia"] = (f"Promedio {min(anos)}-{ultimo}: falta el ano "
                                 f"{datetime.now().year - 1} (respaldo al {al})")
    if dy.get("dy_pct") is None:
        return None
    dy["advertencia"] = dy.get("advertencia") or f"Dividendos del respaldo al {al}"
    return dy


def _leer(p, defecto):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defecto


def main():
    data = _leer(JSON_PATH, None)
    if not isinstance(data, dict) or not data.get("acciones"):
        log.error("No hay acciones_chilenas.json valido; no se hace nada")
        return 1
    respaldo = _leer(RESPALDO_PATH, {})
    ahora = datetime.now()
    n_precio, n_dy, n_pc = 0, 0, 0

    for a in data["acciones"]:
        tk = a.get("ticker")
        if not tk:
            continue
        precio_prev = a.get("precio_actual_clp") or 0

        # 1. Precio: se respeta el de la BCS si el PC lo publico hace poco
        fecha_pc = None
        try:
            fecha_pc = datetime.fromisoformat(a.get("_fecha_dato") or "")
        except ValueError:
            pass
        cierres, ydivs = None, []
        try:
            cierres, ydivs = historia_yahoo(tk)
        except Exception as e:
            log.warning(f"{tk}: Yahoo fallo ({e})")
        # el cierre de Yahoo gana salvo que el PC tenga un precio de un dia posterior
        pc_reciente = bool(fecha_pc and not a.get("stale") and a.get("precio_fuente") != "yahoo_sn"
                           and ahora - fecha_pc < timedelta(hours=HORAS_PRECIO_PC)
                           and (not cierres or fecha_pc.date() > cierres[-1][0].date()))

        if pc_reciente:
            n_pc += 1
            ref = (f"; Yahoo {cierres[-1][1]:,.2f} al {cierres[-1][0]:%Y-%m-%d}" if cierres else "; Yahoo sin datos")
            log.info(f"{tk}: precio BCS del PC {precio_prev:,.2f} ({a.get('_fecha_dato')}) se mantiene{ref}")
        elif cierres:
            f_ult, p_ult = cierres[-1]
            if precio_prev and abs(p_ult / precio_prev - 1) > SALTO_MAXIMO:
                log.warning(f"{tk}: Yahoo {p_ult:,.0f} difiere mucho de {precio_prev:,.0f}; se descarta")
            else:
                a["precio_actual_clp"] = round(p_ult, 2)
                a["precio_fuente"] = "yahoo_sn"
                a["precio_fecha"] = f_ult.strftime("%Y-%m-%d")
                a["_fecha_dato"] = ahora.isoformat()
                a["stale"] = False
                a.pop("stale_desde", None)
                a.pop("pendiente", None)
                a["cagr_3y"], a["cagr_5y"], a["cagr_10y"] = (cagr(cierres, 3), cagr(cierres, 5),
                                                            cagr(cierres, 10))
                a["serie_precio"] = serie_mensual(cierres, 5) or a.get("serie_precio") or []
                n_precio += 1
                log.info(f"{tk}: precio Yahoo {p_ult:,.2f} al {a['precio_fecha']}")
        else:
            log.warning(f"{tk}: sin precio nuevo; queda el anterior")

        precio = a.get("precio_actual_clp") or 0
        if not precio:
            continue

        # 2. DY: dividendos frescos de la BCS (via PC) o respaldo
        dy = a.get("dy") or {}
        if a.get("dividendos_fuente") == "bcs" and dy.get("promedio_anual"):
            dy["dy_pct"] = round(dy["promedio_anual"] / precio * 100, 2)
        elif tk in respaldo:
            nuevo = dy_desde_respaldo(respaldo[tk], precio)
            if nuevo:
                dy = nuevo
                a["dividendos_fuente"] = "respaldo"
                a["dividendos_al"] = respaldo[tk].get("al")
                if not a.get("dividendos_recientes"):
                    a["dividendos_recientes"] = sorted(
                        respaldo[tk].get("divs") or [],
                        key=lambda x: x.get("fecha_pago") or "", reverse=True)[:10]
        if dy.get("dy_pct") is not None:
            a["dy"] = dy
            n_dy += 1

        # 3. Pagos que Yahoo ve despues del respaldo (sin clasificar: solo aviso)
        desde = (respaldo.get(tk) or {}).get("al") or a.get("dividendos_al")
        if desde and ydivs:
            a["yahoo_divs_nuevos"] = [{"fecha": f.strftime("%Y-%m-%d"), "monto_clp": round(v, 4)}
                                      for f, v in ydivs if f.strftime("%Y-%m-%d") > desde]

        # 4. PER, benchmark y puerta de calidad
        bpa = [r for r in (a.get("bpa_5y") or []) if (r.get("bpa") or 0) > 0]
        if bpa:
            ult = max(bpa, key=lambda r: r["ano"])
            a["per"], a["per_bpa_ano"] = round(precio / ult["bpa"], 1), ult["ano"]
        bmin, bmax = a.get("benchmark_min_pct"), a.get("benchmark_max_pct")
        if bmin is not None and bmax is not None and (a.get("dy") or {}).get("dy_pct") is not None:
            ev = evaluar_vs_benchmark(a["dy"]["dy_pct"], bmin / 100, bmax / 100)
            cal = a.get("calidad") or {}
            if ev["status"] == "Sobre benchmark" and cal and not cal.get("aprobado", True):
                ev.update(status_original="Sobre benchmark", status="Con reparos", emoji="⚠️")
            a["evaluacion"] = ev

        # 5. Lente Buffett: calidad, owner earnings y margen de seguridad
        try:
            a["buffett"] = buffett.lente_chile(a)
        except Exception as e:
            log.warning(f"{tk}: lente Buffett fallo ({e})")

    data["fecha_actualizacion"] = ahora.isoformat()
    data["actualizado_en"] = "nube"
    data["frescas"] = n_precio + n_pc
    data["parcial"] = False
    tmp = JSON_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, JSON_PATH)
    resumen = (f"### Chile en la nube\n- Precio Yahoo nuevo: {n_precio} acciones\n"
               f"- Precio BCS reciente del PC respetado: {n_pc}\n- Con DY: {n_dy} de {len(data['acciones'])}\n")
    print(resumen)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(resumen)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
