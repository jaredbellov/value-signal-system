# -*- coding: utf-8 -*-
"""
RADAR DE OPORTUNIDADES
======================
Revisa un universo mucho mas amplio que las listas de Value Signal y deja en
radar.json solo las acciones y ETFs que NO estan en tus listas y que cumplen
los mismos umbrales que ya usa el sistema. No agrega nada a tus listas: tu
decides cuales incorporar.

Universos (fuentes gratuitas que funcionan desde GitHub Actions):
  - Chile: todas las acciones de la Bolsa de Santiago que Yahoo lista (.SN),
    con liquidez minima. Estados financieros: archivo abierto de la CMF
    (el mismo que usa cmf_nube.py), cruzando la razon social.
  - EE. UU.: S&P 500 + S&P MidCap 400 (listas de Wikipedia), precios y
    dividendos de Yahoo, estados anuales (10-K) de Yahoo.
  - ETFs: ~45 ETFs de dividendos que cotizan en EE. UU. (lista fija abajo).

Umbrales (los del sistema; donde un universo no tenia uno, el mas cercano):
  - Chile: DY (promedio 3 anos / precio) vs benchmark por clasificacion
    (DGI 6-7%, Vaca Lechera 8-9%, igual que acciones_chilenas.py) y la puerta
    de calidad de acciones_chilenas.evaluar_calidad (BPA creciente >=2%/ano,
    deuda, razon corriente, FCF >= 0,7x utilidad).
  - EE. UU.: Value Signal no tenia DY minimo para acciones USA. Se usa el DY
    de 12 meses de SCHD (tu ETF de dividendos crecientes) como vara: la accion
    debe rendir al menos eso, sin recortes de dividendo en 5 anos y con nota
    "Negocio Buffett" o "Buena" en la Lente Buffett.
  - ETFs: el mismo score 0-100 de dividend_etf_signal.py; candidata si queda
    en zona ATRACTIVO u OPORTUNIDAD y su dividendo no viene cayendo.

Uso: python radar.py   (lo llama .github/workflows/radar.yml cada semana)
Este modulo solo calcula. No compra, no vende y no envia avisos.
"""
import difflib
import json
import logging
import math
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

import buffett
import cmf_nube
import dividend_etf_signal as etfsig
from update_acciones_usa import clasificar, valorar

REPO = Path(__file__).resolve().parent
OUT = REPO / "radar.json"
OUT_NUEVAS = REPO / "radar_nuevas.json"

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("radar")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

AHORA = datetime.now(timezone.utc)
ANO = AHORA.year
UA = {"User-Agent": "value-signal-system radar (GitHub Actions; contacto via repo)"}

# --- umbrales -------------------------------------------------------------
BENCH = {  # acciones_chilenas.py: DGI 6-7%, Vaca Lechera 8-9%
    "DGI": (6.0, 7.0),
    "VACA LECHERA": (8.0, 9.0),
    "CRECIMIENTO": (6.0, 7.0),  # sin benchmark propio: se usa el de DGI (el mas cercano)
}
CLASIF_TXT = {"DGI": "DGI", "VACA LECHERA": "Vaca Lechera", "CRECIMIENTO": "Crecimiento"}
CERCA = 0.8                      # evaluar_vs_benchmark: "Cerca" = DY >= 80% del minimo
LIQ_MIN_CLP = 30_000_000         # monto transado promedio diario minimo (Chile)
USA_RACHA_MIN = 5                # anos sin recortar el dividendo
USA_DY_RESPALDO = 3.5            # si no se puede leer el DY de SCHD
TOL_RECORTE = 0.95               # un ano con 5% menos que el anterior cuenta como recorte
PAUSA = 1.5
# Modo "seguidas": evalua solo las acciones/ETFs que Jared agrego desde el Radar
# (seleccion.json), sin filtros previos, y marca "No cumple" en vez de descartarlas.
SOLO = None   # {"etf": set(), "usa": set(), "chile": set()} o None

# --- ETFs de dividendos (EE. UU.) -----------------------------------------
ETFS = {
    # dividendos crecientes / calidad
    "VIG": "Vanguard Dividend Appreciation", "VIGI": "Vanguard Intl Dividend Appreciation",
    "DGRW": "WisdomTree US Quality Dividend Growth", "NOBL": "ProShares S&P 500 Dividend Aristocrats",
    "REGL": "ProShares S&P MidCap 400 Dividend Aristocrats", "SDY": "SPDR S&P Dividend",
    "FDVV": "Fidelity High Dividend", "DLN": "WisdomTree US LargeCap Dividend",
    "TDVG": "T. Rowe Price Dividend Growth", "CGDV": "Capital Group Dividend Value",
    # alto dividendo
    "VYM": "Vanguard High Dividend Yield", "HDV": "iShares Core High Dividend",
    "DVY": "iShares Select Dividend", "SPYD": "SPDR S&P 500 High Dividend",
    "SPHD": "Invesco S&P 500 High Dividend Low Volatility", "FVD": "First Trust Value Line Dividend",
    "CDC": "VictoryShares US EQ Income Enhanced Volatility Wtd", "RDVY": "First Trust Rising Dividend Achievers",
    "DHS": "WisdomTree US High Dividend", "DES": "WisdomTree US SmallCap Dividend",
    "DIV": "Global X SuperDividend US", "SDOG": "ALPS Sector Dividend Dogs",
    "PEY": "Invesco High Yield Equity Dividend Achievers", "DTD": "WisdomTree US Total Dividend",
    # renta con opciones
    "JEPI": "JPMorgan Equity Premium Income", "DIVO": "Amplify CWP Enhanced Dividend Income",
    "SPYI": "NEOS S&P 500 High Income", "QQQI": "NEOS Nasdaq-100 High Income",
    "GPIX": "Goldman Sachs S&P 500 Core Premium Income", "XYLD": "Global X S&P 500 Covered Call",
    "QYLD": "Global X Nasdaq 100 Covered Call",
    # inmobiliario
    "SCHH": "Schwab US REIT", "XLRE": "Real Estate Select Sector SPDR", "USRT": "iShares Core US REIT",
    "REET": "iShares Global REIT", "IYR": "iShares US Real Estate",
    # internacional
    "IDV": "iShares International Select Dividend", "VYMI": "Vanguard Intl High Dividend Yield",
    "SCHY": "Schwab International Dividend Equity", "FGD": "First Trust Dow Jones Global Select Dividend",
    "DWX": "SPDR S&P International Dividend", "PID": "Invesco International Dividend Achievers",
    "DEM": "WisdomTree Emerging Markets High Dividend", "DVYE": "iShares Emerging Markets Dividend",
    "EDIV": "SPDR S&P Emerging Markets Dividend",
    # servicios basicos
    "XLU": "Utilities Select Sector SPDR", "VPU": "Vanguard Utilities",
}
ETF_TIPO = {}
for _t in ("VIG", "VIGI", "DGRW", "NOBL", "REGL", "SDY", "FDVV", "DLN", "TDVG", "CGDV"):
    ETF_TIPO[_t] = "Dividendos crecientes"
for _t in ("VYM", "HDV", "DVY", "SPYD", "SPHD", "FVD", "CDC", "RDVY", "DHS", "DES", "DIV", "SDOG", "PEY", "DTD"):
    ETF_TIPO[_t] = "Alto dividendo"
for _t in ("JEPI", "DIVO", "SPYI", "QQQI", "GPIX", "XYLD", "QYLD"):
    ETF_TIPO[_t] = "Renta con opciones"
for _t in ("SCHH", "XLRE", "USRT", "REET", "IYR"):
    ETF_TIPO[_t] = "Inmobiliario (REIT)"
for _t in ("IDV", "VYMI", "SCHY", "FGD", "DWX", "PID", "DEM", "DVYE", "EDIV"):
    ETF_TIPO[_t] = "Internacional"
for _t in ("XLU", "VPU"):
    ETF_TIPO[_t] = "Servicios básicos"

# Acciones chilenas: respaldo por si el listado de Yahoo falla (nemos .SN)
CHILE_SEMILLA = [
    "AGUAS-A", "ANDINA-A", "ANDINA-B", "BCI", "BESALCO", "BSANTANDER", "CAMANCHACA", "CAP",
    "CCU", "CENCOMALLS", "CENCOSUD", "CHILE", "CMPC", "COLBUN", "CONCHATORO", "COPEC",
    "ECL", "EMBONOR-B", "ENELAM", "ENELCHILE", "ENELGXCH", "ENTEL", "FALABELLA", "FORUS",
    "HABITAT", "HITES", "IAM", "ILC", "INGEVEC", "INVERCAP", "ITAUCL", "LIPIGAS", "LTM",
    "MALLPLAZA", "MASISA", "MULTI X", "NTGCLGAS", "ORO BLANCO", "PARAUCO", "PASUR", "PEHUENCHE",
    "PLANVITAL", "PROVIDA", "QUINENCO", "RIPLEY", "SALFACORP", "SECURITY", "SMU", "SOCOVESA",
    "SONDA", "SQM-A", "SQM-B", "TRICAHUE", "VAPORES", "ZOFRI", "SOQUICOM", "OXIQUIM", "BLUMAR",
    "MANQUEHUE", "PAZ", "CRISTALES", "EISA", "CALICHERAA", "NORTEGRAN", "SM-CHILE B", "VENTANAS",
    "WATTS", "ESVAL-C", "AESANDES", "EDELMAG", "ELECMETAL", "SIPSA", "CINTAC", "INVEXANS",
    "MOLYMET", "PUCOBRE", "CAROZZI", "FOSFOROS", "COLO COLO", "TRICOT", "SALMOCAM", "AAISA",
]


# =========================================================================
# utilidades
# =========================================================================
def safe(v):
    try:
        f = float(v)
        return None if math.isnan(f) or math.isinf(f) else f
    except (TypeError, ValueError):
        return None


def r2(v, d=2):
    v = safe(v)
    return None if v is None else round(v, d)


def leer(p, defecto):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defecto


def _sin_nan(o):
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, dict):
        return {k: _sin_nan(v) for k, v in o.items()}
    if isinstance(o, list):
        return [_sin_nan(v) for v in o]
    return o


def escribir(path, obj):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(_sin_nan(obj), ensure_ascii=False, indent=1, allow_nan=False),
                   encoding="utf-8")
    json.loads(tmp.read_text(encoding="utf-8"))
    os.replace(tmp, path)


def descargar(tickers, anos=11, lote=60):
    """Precio de cierre, volumen y dividendos (sin ajustar) de muchos tickers.
    Devuelve {ticker: DataFrame(Close, Volume, Dividends)}."""
    out = {}
    tickers = list(dict.fromkeys(tickers))
    for i in range(0, len(tickers), lote):
        grupo = tickers[i:i + lote]
        for intento in range(3):
            try:
                df = yf.download(grupo, period=f"{anos}y", actions=True, auto_adjust=False,
                                 group_by="ticker", threads=True, progress=False)
                break
            except Exception as e:
                log.warning(f"descarga lote {i}: {type(e).__name__} {e}")
                df = None
                time.sleep(10 * (intento + 1))
        if df is None or df.empty:
            continue
        for tk in grupo:
            try:
                sub = df[tk] if isinstance(df.columns, pd.MultiIndex) else df
                sub = sub[[c for c in ("Close", "Volume", "Dividends") if c in sub.columns]]
                sub = sub.dropna(subset=["Close"])
                if len(sub) >= 60:
                    out[tk] = sub
            except Exception:
                continue
        time.sleep(3)
    return out


def dividendos_por_ano(df):
    d = df["Dividends"] if "Dividends" in df.columns else None
    if d is None:
        return {}
    d = d[d > 0]
    if d.empty:
        return {}
    s = d.groupby(d.index.year).sum()
    return {int(y): float(v) for y, v in s.items()}


def historia_dividendos(df):
    """DY a la manera de Value Signal y la historia del dividendo."""
    precio = safe(df["Close"].iloc[-1])
    pa = dividendos_por_ano(df)
    completos = {y: v for y, v in pa.items() if y < ANO}
    primer_ano = int(df.index[0].year)
    # anos seguidos pagando (hasta el ultimo ano completo)
    anos_pagando = 0
    y = ANO - 1
    while completos.get(y, 0) > 0:
        anos_pagando += 1
        y -= 1
    # racha sin recortes: compara cada ano con el anterior; si un ano baja pero
    # el promedio con el siguiente compensa, es un pago corrido de fecha.
    racha = 0
    y = ANO - 1
    while completos.get(y, 0) > 0 and completos.get(y - 1, 0) > 0:
        a, b = completos[y], completos[y - 1]
        if a < b * TOL_RECORTE:
            sig = completos.get(y + 1) if (y + 1) < ANO else None
            if not (sig and (a + sig) / 2 >= b * TOL_RECORTE):
                break
        racha += 1
        y -= 1
    ult3 = [completos[y] for y in sorted(completos)[-3:]]
    prom = sum(ult3) / len(ult3) if ult3 else None
    dy = prom / precio * 100 if prom and precio else None
    # recorte en curso: lo pagado en 12 meses contra el ultimo ano completo
    ttm = df["Dividends"][df.index > df.index[-1] - pd.Timedelta(days=365)].sum() \
        if "Dividends" in df.columns else 0
    ult = completos.get(ANO - 1)
    recorte_reciente = bool(ult and ttm < ult * 0.75)
    hist_corta = (ANO - 1 - primer_ano) < 10  # la descarga cubre ~10 anos completos
    return {
        "precio": precio,
        "dy_pct": r2(dy),
        "promedio_anual": r2(prom, 4),
        "anos_detalle": {str(y): round(completos[y], 4) for y in sorted(completos)[-3:]},
        "anos_pagando": anos_pagando,
        "racha_sin_recorte": racha,
        "racha_maxima_medible": not hist_corta and racha >= (ANO - 1 - primer_ano - 1),
        "dividendo_12m": r2(ttm, 4),
        "recorte_reciente": recorte_reciente,
    }


def liquidez(df, n=60):
    if "Volume" not in df.columns:
        return None
    t = (df["Close"] * df["Volume"]).tail(n)
    return safe(t.mean())


def puntaje_accion(dy, umbral, puntos_buffett, racha, senal):
    ratio = (dy or 0) / umbral if umbral else 0
    p_dy = max(0.0, min(40.0, (ratio - CERCA) / 0.8 * 40))
    p_cal = 30.0 * (puntos_buffett or 0) / 4.0
    p_racha = 15.0 * min(racha or 0, 15) / 15.0
    p_mar = {"Con margen": 15.0, "Razonable": 8.0, "Sin margen": 0.0}.get(senal, 4.0)
    return round(p_dy + p_cal + p_racha + p_mar, 1)


def resumen_buffett(lente):
    lente = lente or {}
    q = lente.get("calidad") or {}
    m = lente.get("margen") or {}
    return {
        "nota": q.get("nota"), "puntos": q.get("puntos"),
        "criterios": {k: {"estado": v.get("estado"), "detalle": v.get("detalle")}
                      for k, v in (q.get("criterios") or {}).items()},
        "senal": m.get("senal"), "margen_pct": m.get("margen_pct"),
        "valor_conservador": m.get("valor_conservador"), "valor_base": m.get("valor_base"),
        "oe_yield_pct": m.get("oe_yield_pct"),
    }


def texto_owner(b):
    t = f"Owner earnings: {b['senal'].lower()}"
    m = b.get("margen_pct")
    if m is not None:
        t += (f" (precio {_fmt(-m, 0)}% sobre el valor conservador)" if m < 0
              else f" (precio {_fmt(m, 0)}% bajo el valor conservador)")
    return t


def _fmt(v, d=1):
    if v is None:
        return "s/d"
    return ("%.*f" % (d, v)).replace(".", ",")


# =========================================================================
# exclusiones: lo que ya esta en Value Signal
# =========================================================================
def ya_en_value_signal():
    ch = {a["ticker"] for a in (leer(REPO / "acciones_chilenas.json", {}).get("acciones") or [])}
    us = {a["ticker"] for a in (leer(REPO / "acciones_usa_data.json", {}).get("acciones") or [])}
    et = set((leer(REPO / "dividend_etfs_data.json", {}).get("etfs") or {}).keys())
    et |= {"SCHD", "JEPQ", "DGRO", "VNQ", "VNQI", "GLD", "VOO", "QQQ", "MTUM"}
    return ch, us, et


# =========================================================================
# ETFs
# =========================================================================
def radar_etfs(excluir):
    log.info("== ETFs ==")
    umbral, _ = umbral_usa()
    filas, errores = [], []
    lista = {t: ETFS.get(t, t) for t in SOLO["etf"]} if SOLO is not None else ETFS
    for tk, nombre in lista.items():
        if tk in excluir and SOLO is None:
            continue
        try:
            df = etfsig.fetch_etf_data(tk, years=5)
            if df is None or df.empty:
                errores.append(tk)
                continue
            df = df.dropna(subset=["Close"])
            if len(df) < 250:
                errores.append(tk)
                continue
            dy_act = etfsig.calcular_dy_actual(df)
            dy_hist = etfsig.calcular_dy_historico(df, years=3)
            dd = etfsig.calcular_drawdown(df, days=252)
            c3 = etfsig.calcular_cagr_precio(df, years=3)
            dgr, dgr_ok = etfsig.calcular_dividend_growth_rate(df, years=3)
            mom = etfsig.calcular_momentum(df)
            comp = {
                "dy_vs_historico": etfsig.score_dy_vs_historico(dy_act, dy_hist),
                "drawdown": etfsig.score_drawdown(dd),
                "balance_cagr": etfsig.score_balance_cagr(c3, dy_act),
                "momentum": etfsig.score_momentum(mom),
                "dgr": etfsig.score_dgr(dgr if dgr_ok else None),
            }
            score = etfsig.calcular_score_total(comp, excluir=[] if dgr_ok else ["dgr"])
            zona, mult, emoji = etfsig.determinar_zona(score)
            anos_hist = (df.index[-1] - df.index[0]).days / 365.25
            filas.append({
                "mercado": "etf", "ticker": tk, "nombre": nombre, "sector": ETF_TIPO.get(tk, "ETF"),
                "moneda": "USD", "precio": r2(df["Close"].iloc[-1]),
                "dy_pct": r2((dy_act or 0) * 100), "dy_hist_3y_pct": r2((dy_hist or 0) * 100),
                "drawdown_pct": r2((dd or 0) * 100), "cagr_3y_pct": r2((c3 or 0) * 100) if c3 is not None else None,
                "dgr_3y_pct": r2(dgr * 100) if dgr is not None else None, "dgr_confiable": bool(dgr_ok),
                "momentum_pct": r2((mom or 0) * 100) if mom is not None else None,
                "score": score, "zona": zona, "componentes": {k: round(v, 1) for k, v in comp.items()},
                "anos_historia": round(anos_hist, 1),
            })
            log.info(f"  {tk}: score {score} {zona} DY {_fmt((dy_act or 0)*100)}%")
        except Exception as e:
            log.warning(f"  {tk}: {type(e).__name__} {e}")
            errores.append(tk)
        time.sleep(PAUSA)

    cands = []
    for f in filas:
        dgr_cae = f["dgr_confiable"] and (f["dgr_3y_pct"] or 0) < 0
        motivos, alertas = [], []
        motivos.append(f"Score {_fmt(f['score'])} de 100, zona {f['zona']} (misma fórmula que tus ETFs)")
        motivos.append(f"DY 12 meses {_fmt(f['dy_pct'], 2)}% contra {_fmt(f['dy_hist_3y_pct'], 2)}% de su promedio de 3 años")
        if f["dgr_3y_pct"] is not None:
            motivos.append(f"Dividendo {'+' if f['dgr_3y_pct'] >= 0 else ''}{_fmt(f['dgr_3y_pct'])}% anual en 3 años"
                           + ("" if f["dgr_confiable"] else " (irregular, no cuenta en el score)"))
        if f["anos_historia"] < 3:
            alertas.append(f"ETF nuevo: {_fmt(f['anos_historia'])} años de historia, el score usa menos datos")
        if f["sector"] == "Renta con opciones":
            alertas.append("Renta con opciones: dividendo alto a cambio de limitar la subida")
        if dgr_cae:
            alertas.append("El dividendo viene cayendo")
        dy_ok = (f["dy_pct"] or 0) >= umbral
        if not dy_ok:
            alertas.append(f"DY bajo el mínimo de {_fmt(umbral, 2)}% (el de SCHD)")
        if f["score"] >= 50 and not dgr_cae and dy_ok:
            nivel = "Candidata"
        elif f["score"] >= 50 or (f["score"] >= 42 and dy_ok):
            nivel = "En observación"
        elif SOLO is not None:
            nivel = "No cumple"
        else:
            continue
        f.update(nivel=nivel, puntaje=f["score"], motivos=motivos, alertas=alertas)
        cands.append(f)
    return cands, {"revisados": len(filas), "sin_datos": errores, "lista": len(ETFS),
                   "umbral_dy_pct": umbral}


# =========================================================================
# EE. UU.
# =========================================================================
def lista_wikipedia(url, col="Symbol"):
    r = requests.get(url, headers=UA, timeout=60)
    r.raise_for_status()
    from io import StringIO
    for t in pd.read_html(StringIO(r.text)):
        cols = [str(c) for c in t.columns]
        c = next((x for x in cols if x.lower() in (col.lower(), "ticker", "ticker symbol")), None)
        if c and len(t) > 300:
            sec = next((x for x in cols if "sector" in x.lower()), None)
            nom = next((x for x in cols if x.lower() in ("security", "company")), None)
            out = {}
            for _, row in t.iterrows():
                tk = str(row[c]).strip().replace(".", "-")
                if tk and tk != "nan":
                    out[tk] = {"nombre": str(row[nom]) if nom else tk,
                               "sector": str(row[sec]) if sec else None}
            return out
    raise RuntimeError("tabla no encontrada")


def universo_usa():
    uni, fuentes = {}, []
    for nombre, url in (("S&P 500", "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"),
                        ("S&P MidCap 400", "https://en.wikipedia.org/wiki/List_of_S%26P_400_companies")):
        try:
            l = lista_wikipedia(url)
            for k, v in l.items():
                v["indice"] = nombre
                uni.setdefault(k, v)
            fuentes.append(f"{nombre} ({len(l)})")
            log.info(f"  {nombre}: {len(l)} empresas")
        except Exception as e:
            log.warning(f"  {nombre}: no se pudo leer Wikipedia ({type(e).__name__} {e})")
    return uni, fuentes


def umbral_usa():
    e = (leer(REPO / "dividend_etfs_data.json", {}).get("etfs") or {}).get("SCHD") or {}
    v = safe(e.get("dy_actual_pct"))
    if v and v > 0:
        return round(v, 2), f"DY de 12 meses de SCHD al {(e.get('ultima_fecha_dato') or '')[:10]}"
    return USA_DY_RESPALDO, "respaldo fijo (no se pudo leer el DY de SCHD)"


def radar_usa(excluir):
    log.info("== EE. UU. ==")
    if SOLO is not None:
        uni, fuentes = {t: {"nombre": t, "sector": None, "indice": None} for t in SOLO["usa"]}, ["agregadas desde el Radar"]
    else:
        uni, fuentes = universo_usa()
    for tk in list(uni):
        if tk in excluir and SOLO is None:
            uni.pop(tk)
    umbral, umbral_fuente = umbral_usa()
    log.info(f"  universo {len(uni)}; DY minimo {umbral}% ({umbral_fuente})")
    if not uni:
        return None, {"error": "sin universo"}
    datos = descargar(list(uni))
    log.info(f"  con precios: {len(datos)}")

    pre = []
    for tk, df in datos.items():
        h = historia_dividendos(df)
        if h["precio"] is None:
            continue
        if h["dy_pct"] is None:
            if SOLO is None:
                continue
            h["dy_pct"] = 0.0
        if SOLO is not None or (h["dy_pct"] >= umbral * CERCA and h["racha_sin_recorte"] >= USA_RACHA_MIN):
            pre.append((tk, h))
    pre.sort(key=lambda x: -(x[1]["dy_pct"] or 0))
    log.info(f"  pasan DY y racha: {len(pre)}")

    cands, errores = [], []
    for tk, h in pre[:160]:
        try:
            t = yf.Ticker(tk)
            info = {}
            try:
                info = t.info or {}
            except Exception:
                pass
            precio = h["precio"]
            lente = buffett.lente_usa(t, precio, safe(info.get("sharesOutstanding")))
            roe = safe(info.get("returnOnEquity"))
            roe_pct = roe * 100 if roe is not None else None
            payout = safe(info.get("payoutRatio"))
            payout_pct = payout * 100 if payout is not None else None
            clasif, g = clasificar(roe_pct, payout_pct)
            per, pb = safe(info.get("trailingPE")), safe(info.get("priceToBook"))
            val = valorar(per, pb, roe_pct, clasif)
            if buffett.capital_liviano(roe_pct, (safe(info.get("bookValue")) or 1) <= 0):
                val = buffett.valoracion_capital_liviano(val, lente)
            b = resumen_buffett(lente)
            nota = b["nota"]
            dy_ok = h["dy_pct"] >= umbral
            cal_ok = nota in (buffett.NOTA_TOP, buffett.NOTA_BUENA)
            if dy_ok and cal_ok and not h["recorte_reciente"]:
                nivel = "Candidata"
            elif cal_ok or (dy_ok and nota == buffett.NOTA_SD):
                nivel = "En observación"
            elif SOLO is not None:
                nivel = "No cumple"
            else:
                time.sleep(PAUSA)
                continue
            motivos = [
                f"DY {_fmt(h['dy_pct'], 2)}% (promedio 3 años) contra {_fmt(umbral, 2)}% de SCHD",
                (f"{h['racha_sin_recorte']}+ años" if h["racha_maxima_medible"] else f"{h['racha_sin_recorte']} años")
                + " sin recortar el dividendo",
                f"Lente Buffett: {nota} ({b['puntos']} de 4)",
            ]
            if b["senal"]:
                motivos.append(texto_owner(b))
            alertas = []
            if not dy_ok:
                alertas.append(f"DY bajo el mínimo: le faltan {_fmt(umbral - h['dy_pct'], 2)} puntos")
            if not cal_ok:
                alertas.append(f"Calidad Buffett: {nota}")
            if h["recorte_reciente"]:
                alertas.append("Lo pagado en 12 meses es 25% menor que el año pasado: posible recorte")
            if payout_pct and payout_pct > 90:
                alertas.append(f"Payout {_fmt(payout_pct, 0)}%: reparte casi toda la utilidad")
            cands.append({
                "mercado": "usa", "ticker": tk, "nombre": info.get("longName") or uni[tk]["nombre"],
                "sector": info.get("sector") or uni[tk].get("sector"), "indice": uni[tk].get("indice"),
                "moneda": "USD", "precio": r2(precio), "dy_pct": h["dy_pct"], "dy_umbral_pct": umbral,
                "dy_detalle": h["anos_detalle"], "dividendo_12m": h["dividendo_12m"],
                "racha_sin_recorte": h["racha_sin_recorte"], "anos_pagando": h["anos_pagando"],
                "clasificacion": clasif, "g_pct": r2(g), "payout_pct": r2(payout_pct, 1),
                "per": r2(per, 1), "pb": r2(pb), "valoracion": val.get("status"),
                "buffett": b, "nivel": nivel,
                "puntaje": puntaje_accion(h["dy_pct"], umbral, b["puntos"], h["racha_sin_recorte"], b["senal"]),
                "motivos": motivos, "alertas": alertas,
            })
            log.info(f"  {tk}: {nivel} DY {h['dy_pct']} nota {nota}")
        except Exception as e:
            log.warning(f"  {tk}: {type(e).__name__} {e}")
            errores.append(tk)
        time.sleep(PAUSA)
    meta = {"fuentes": fuentes, "universo": len(uni), "con_precios": len(datos),
            "pasan_dy_y_racha": len(pre), "sin_datos": errores,
            "umbral_dy_pct": umbral, "umbral_fuente": umbral_fuente}
    return cands, meta


# =========================================================================
# Chile
# =========================================================================
LISTADO_CL = {}


def universo_chile():
    simbolos, fuente = {}, []
    try:
        from yfinance import EquityQuery
        q = EquityQuery("and", [EquityQuery("eq", ["region", "cl"]),
                                EquityQuery("gt", ["intradaymarketcap", 20_000_000_000])])
        for off in (0, 250):
            r = yf.screen(q, size=250, offset=off, sortField="intradaymarketcap", sortAsc=False)
            qs = (r or {}).get("quotes") or []
            for x in qs:
                s = x.get("symbol") or ""
                if s.endswith(".SN"):
                    simbolos[s[:-3]] = x.get("longName") or x.get("shortName")
                    LISTADO_CL[s[:-3]] = x
            if len(qs) < 250:
                break
        fuente.append(f"listado de Yahoo, Bolsa de Santiago ({len(simbolos)})")
    except Exception as e:
        log.warning(f"  listado Yahoo Chile fallo: {type(e).__name__} {e}")
    n0 = len(simbolos)
    for s in CHILE_SEMILLA:
        simbolos.setdefault(s, None)
    if len(simbolos) > n0:
        fuente.append(f"lista de respaldo ({len(simbolos) - n0} más)")
    return simbolos, fuente


_STOP = {"sa", "s", "a", "de", "y", "la", "el", "del", "los", "las", "and", "the", "inc", "corp",
         "sociedad", "anonima", "compania", "cia", "empresas", "empresa", "grupo"}


def _norm_nombre(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return " ".join(w for w in s.split() if w not in _STOP)


class CMF:
    """Estados del archivo abierto de la CMF, agrupados por RUT."""

    def __init__(self):
        self.periodo = cmf_nube.ultimo_trimestre()
        ult_anual = int(self.periodo[:4]) if self.periodo[4:] == "12" else int(self.periodo[:4]) - 1
        self.anos = list(range(ult_anual - 4, ult_anual + 1))
        self.tc = cmf_nube.tc_diciembre(self.anos)
        self.por_periodo = {}
        for p in [self.periodo] + [f"{a}12" for a in self.anos]:
            if p in self.por_periodo:
                continue
            g = {}
            for f in cmf_nube.filas_periodo(p):
                g.setdefault(f[1], []).append(f)
            self.por_periodo[p] = g
        self.nombres = {}
        for g in self.por_periodo.values():
            for rut, filas in g.items():
                self.nombres.setdefault(rut, filas[0][2])
        self.idx = {rut: _norm_nombre(n) for rut, n in self.nombres.items()}
        log.info(f"  CMF: periodo {self.periodo}, {len(self.nombres)} empresas")

    def buscar(self, nombre):
        n = _norm_nombre(nombre)
        if not n:
            return None, 0
        ranking = sorted(((difflib.SequenceMatcher(None, n, v).ratio(), rut)
                          for rut, v in self.idx.items() if v), reverse=True)[:2]
        if not ranking:
            return None, 0
        best, rut = ranking[0]
        segundo = ranking[1][0] if len(ranking) > 1 else 0
        if best >= 0.86 and best - segundo >= 0.04:
            return rut, best
        # todas las palabras del nombre de Yahoo estan en una sola razon social de la CMF
        # (p. ej. "Camanchaca" -> "Compania Pesquera Camanchaca")
        toks = set(n.split())
        cont = [r for r, v in self.idx.items() if v and toks <= set(v.split())]
        if len(cont) == 1 and len(n) >= 6:
            return cont[0], max(best, 0.85)
        return None, best

    def _raw(self, periodo, rut):
        filas = self.por_periodo.get(periodo, {}).get(rut) or []
        c, meta = {}, None
        for f in filas:
            meta = meta or {"tipo": f[3], "moneda": f[4]}
            try:
                v = float(f[6])
            except ValueError:
                continue
            c.setdefault((f[8].strip(), cmf_nube._norm(f[5])), v)
        return c, meta

    def _cuentas(self, periodo, rut):
        c, meta = self._raw(periodo, rut)
        if not meta:
            return None, None
        k = cmf_nube.cuentas(c)
        # dividendos pagados (estado de flujos, actividades de financiacion)
        div = None
        cands = [(n, v) for (r, n), v in c.items() if r in cmf_nube.EF and "dividendos pagados" in n
                 and "recibid" not in n and "no controladora" not in n]
        cands.sort(key=lambda x: (0 if "financiacion" in x[0] else 1, len(x[0])))
        if cands:
            div = abs(cands[0][1])
        k["dividendos_pagados"] = div
        k["ganancia_total"] = cmf_nube._v(c, cmf_nube.ER, "Ganancia (pérdida)")
        return k, meta

    def ficha(self, rut):
        """flujos_5y (miles CLP) y bloque cmf como los de acciones_chilenas.json."""
        flujos = []
        for a in self.anos:
            k, meta = self._cuentas(f"{a}12", rut)
            if not k:
                continue
            usd = meta["moneda"] == "USD"
            f = ((self.tc.get(a) or 1.0) if usd else 1.0) / 1000.0
            cv = lambda x: None if x is None else x * f
            op, inv = cv(k["flujo_op"]), cv(k["flujo_inv"])
            flujos.append({"ano": a, "utilidad": cv(k["utilidad"]), "flujo_op": op, "flujo_inv": inv,
                           "fcf": (op + inv) if op is not None and inv is not None else None,
                           "patrimonio": cv(k["patrimonio"]), "moneda_origen": meta["moneda"],
                           "dividendos_pagados": cv(k["dividendos_pagados"]),
                           "ganancia_total": cv(k["ganancia_total"])})
        k, meta = self._cuentas(self.periodo, rut)
        cmf = None
        if k:
            ac, pc = k["activos_corrientes"], k["pasivos_corrientes"]
            pas, pat, act = k["pasivos"], k["patrimonio"], k["activos"]
            cmf = {
                "periodo": f"{self.periodo[4:]}/{self.periodo[:4]}",
                # misma convencion que cmf_nube: pasivo / activo en %; evaluar_calidad
                # la convierte a pasivo / patrimonio
                "razon_endeudamiento_pct": round(pas / act * 100, 2) if pas is not None and act else None,
                "pasivo_patrimonio_x": round(pas / pat, 2) if pas is not None and pat and pat > 0 else None,
                "razon_corriente": round(ac / pc, 2) if ac is not None and pc else None,
                "moneda": meta["moneda"],
            }
        return flujos, cmf


def radar_chile(excluir):
    log.info("== Chile ==")
    if SOLO is not None:
        simbolos, fuentes = {t: None for t in SOLO["chile"]}, ["agregadas desde el Radar"]
    else:
        simbolos, fuentes = universo_chile()
    for t in list(simbolos):
        if t in excluir and SOLO is None:
            simbolos.pop(t)
    datos = descargar([f"{s}.SN" for s in simbolos])
    log.info(f"  universo {len(simbolos)}, con precios {len(datos)}")
    liquidas = []
    for sym, df in datos.items():
        liq = liquidez(df)
        if SOLO is not None or (liq and liq >= LIQ_MIN_CLP):
            h = historia_dividendos(df)
            h["liquidez_clp"] = liq or 0
            liquidas.append((sym[:-3], h))
    log.info(f"  con liquidez: {len(liquidas)}")
    base = {"fuentes": fuentes, "universo": len(simbolos), "con_precios": len(datos),
            "con_liquidez": len(liquidas), "liquidez_min_clp": LIQ_MIN_CLP}
    if not liquidas:
        return [], dict(base, pasan_dy=0)
    try:
        cmf = CMF()
    except Exception as e:
        log.warning(f"  CMF no disponible: {type(e).__name__} {e}")
        cmf = None
    evaluar_calidad = cmf_nube._cargar_calidad()
    min_bench = min(v[0] for v in BENCH.values())

    # 1) DY de cada accion liquida. Yahoo tiene huecos en dividendos chilenos (p. ej.
    #    bancos con un solo ano), asi que manda el estado de flujos de la CMF:
    #    dividendos pagados en el ano / capitalizacion bursatil.
    pre, descartes = [], []
    for tk, h in liquidas:
        q = LISTADO_CL.get(tk) or {}
        info = {}
        try:
            info = yf.Ticker(f"{tk}.SN").info or {}
        except Exception:
            pass
        time.sleep(0.8)
        nombre = info.get("longName") or q.get("longName") or simbolos.get(tk) or info.get("shortName") or tk
        mcap = safe(info.get("marketCap")) or safe(q.get("marketCap"))
        n_acc = (safe(info.get("sharesOutstanding")) or safe(q.get("sharesOutstanding"))
                 or safe(info.get("impliedSharesOutstanding")))
        n_fuente = "Yahoo"
        if not n_acc and mcap and h["precio"]:
            n_acc, n_fuente = mcap / h["precio"], "capitalización / precio (Yahoo)"
        if not mcap and n_acc and h["precio"]:
            mcap = n_acc * h["precio"]
        rut, sim = (cmf.buscar(nombre) if cmf else (None, 0))
        flujos, bloque = (cmf.ficha(rut) if rut else ([], None))
        # En estados consolidados, "dividendos pagados" incluye lo que las filiales pagan a
        # sus otros accionistas (minoritarios). Se ajusta por la parte de la utilidad que
        # es de la controladora (estimado; importa en holdings como IAM o AntarChile).
        divs = {}
        for r in flujos:
            d = r.get("dividendos_pagados")
            if d is None:
                continue
            u, gt = r.get("utilidad"), r.get("ganancia_total")
            fac = (u / gt) if (u and gt and u > 0 and gt > 0) else 1.0
            divs[r["ano"]] = d * min(1.0, max(0.0, fac))
        dy_cmf, anos_cmf = None, None
        con_div = [divs[a] for a in sorted(divs)[-3:]]
        if mcap and len(con_div) >= 2:
            dy_cmf = round(sum(con_div) / len(con_div) * 1000.0 / mcap * 100, 2)
            anos_cmf = 0
            for a in sorted(divs, reverse=True):
                if (divs.get(a) or 0) > 0:
                    anos_cmf += 1
                else:
                    break
        # conservador: si Yahoo tiene 3 anos completos de pagos, se usa el menor de los dos
        if dy_cmf is not None and h["dy_pct"] is not None and h["anos_pagando"] >= 3:
            dy, fuente_dy = min(dy_cmf, h["dy_pct"]), ("cmf" if dy_cmf <= h["dy_pct"] else "yahoo")
        elif dy_cmf is not None:
            dy, fuente_dy = dy_cmf, "cmf"
        else:
            dy, fuente_dy = h["dy_pct"], "yahoo"
        pagando = anos_cmf if anos_cmf is not None else h["anos_pagando"]
        log.info(f"  {tk}: DY cmf {dy_cmf} yahoo {h['dy_pct']} pagando {pagando} cmf={rut} ({sim:.2f}) {nombre}")
        if SOLO is None and (dy is None or dy < min_bench * CERCA or pagando < 3):
            continue
        dy = dy or 0.0
        pre.append((tk, h, dict(info=info, nombre=nombre, mcap=mcap, n_acc=n_acc, n_fuente=n_fuente,
                                rut=rut, sim=sim, flujos=flujos, bloque=bloque, dy=dy, fuente_dy=fuente_dy,
                                dy_yahoo=h["dy_pct"], dy_cmf=dy_cmf, pagando=pagando, divs=divs)))
    log.info(f"  DY >= {min_bench * CERCA:.1f}% y 3 años pagando: {len(pre)}")

    cands = []
    for tk, h, x in pre:
        try:
            info, nombre, n_acc, flujos, bloque = x["info"], x["nombre"], x["n_acc"], x["flujos"], x["bloque"]
            rut, sim, dy = x["rut"], x["sim"], x["dy"]
            a = {"ticker": tk, "nombre": nombre, "sector": info.get("sector") or "",
                 "precio_actual_clp": h["precio"], "n_acciones": n_acc,
                 "flujos_5y": flujos, "cmf": bloque or {}}
            if n_acc and flujos:
                a["bpa_5y"] = [{"ano": r["ano"], "bpa": round(r["utilidad"] * 1000.0 / n_acc, 2)}
                               for r in flujos if r.get("utilidad") is not None]
            cal = evaluar_calidad(a) if flujos else {}
            a["calidad"] = cal
            lente = buffett.lente_chile(a) if flujos and n_acc else None
            b = resumen_buffett(lente)
            # clasificacion por G = ROE x (1 - payout), igual que acciones USA
            ult = flujos[-1] if flujos else {}
            roe_pct = (ult["utilidad"] / ult["patrimonio"] * 100) if ult.get("utilidad") and ult.get("patrimonio") else None
            payout_pct = None
            u3 = [r for r in flujos[-3:] if r.get("utilidad") and r.get("dividendos_pagados") is not None]
            if u3 and sum(r["utilidad"] for r in u3) > 0:
                payout_pct = sum(r["dividendos_pagados"] for r in u3) / sum(r["utilidad"] for r in u3) * 100
            elif safe(info.get("payoutRatio")) is not None:
                payout_pct = safe(info.get("payoutRatio")) * 100
            clasif, g = clasificar(roe_pct, payout_pct)
            bmin, bmax = BENCH[clasif]
            if dy >= bmax:
                status = "Sobre benchmark"
            elif dy >= bmin:
                status = "En rango"
            elif dy >= bmin * CERCA:
                status = "Cerca"
            else:
                status = "Bajo benchmark"
            # Las que no pasan se guardan completas (mismo formato que las candidatas),
            # para mostrarlas en el Radar como tarjeta de la pestaña Chile.
            motivo_descarte = None
            if status == "Bajo benchmark" and SOLO is None:
                motivo_descarte = (f"DY {_fmt(dy, 2)}% bajo el benchmark de {CLASIF_TXT.get(clasif, clasif)} "
                                   f"({_fmt(bmin, 0)}-{_fmt(bmax, 0)}%)")
                log.info(f"  {tk}: descartada, DY {dy} bajo {clasif} {bmin}")
            aprobado = bool(cal.get("aprobado"))
            reparos, faltantes = cal.get("reparos") or [], cal.get("faltantes") or []
            if motivo_descarte:
                nivel = "No pasa"
            elif status == "Bajo benchmark":
                nivel = "No cumple"
            elif status in ("Sobre benchmark", "En rango") and aprobado:
                nivel = "Candidata"
            elif aprobado or not flujos or (not reparos and faltantes):
                nivel = "En observación"
            elif b["nota"] in (buffett.NOTA_TOP, buffett.NOTA_BUENA) and status != "Cerca":
                nivel = "En observación"
            elif SOLO is not None:
                nivel = "No cumple"
            else:
                motivo_descarte = "; ".join((reparos or faltantes)[:2]) or "puerta de calidad con reparos"
                nivel = "No pasa"
                log.info(f"  {tk}: descartada por calidad ({motivo_descarte}) DY {dy} {status} cmf={rut}")
            if x["fuente_dy"] == "cmf":
                dy_txt = f"DY {_fmt(dy, 2)}% (dividendos pagados de 3 años según la CMF / capitalización, estimado)"
            else:
                dy_txt = f"DY {_fmt(dy, 2)}% (promedio 3 años, Yahoo)"
            motivos = [
                f"{dy_txt} contra {_fmt(bmin, 0)}-{_fmt(bmax, 0)}% de {CLASIF_TXT.get(clasif, clasif)}: {status.lower()}",
                f"{x['pagando']} años seguidos pagando dividendo",
            ]
            if flujos:
                motivos.append("Puerta de calidad de Value Signal: " + ("aprobada" if aprobado else "con reparos"))
                if b["nota"]:
                    motivos.append(f"Lente Buffett: {b['nota']} ({b['puntos']} de 4)")
            if b["senal"]:
                motivos.append(texto_owner(b))
            alertas = ["El DY incluye dividendos adicionales y eventuales (Value Signal usa solo definitivos y provisorios)"]
            if x["dy_cmf"] is not None and x["dy_yahoo"] is not None and abs(x["dy_cmf"] - x["dy_yahoo"]) > 1.5:
                alertas.append(f"Las fuentes no coinciden (CMF {_fmt(x['dy_cmf'], 2)}%, Yahoo {_fmt(x['dy_yahoo'], 2)}%): "
                               "se usa el menor; revisar con la Bolsa antes de decidir")
            if not flujos:
                alertas.append("Sin estados en el archivo de la CMF: calidad sin revisar")
            for r in reparos[:3]:
                alertas.append(r)
            for r in faltantes[:2]:
                alertas.append("Sin verificar: " + r)
            if n_acc and x["n_fuente"] != "Yahoo":
                alertas.append("Número de acciones estimado como capitalización / precio")
            if h["recorte_reciente"] and x["fuente_dy"] == "yahoo":
                alertas.append("Lo pagado en 12 meses es 25% menor que el año pasado")
            if rut and sim < 0.95:
                alertas.append(f"Cruce con la CMF por nombre ({_fmt(sim * 100, 0)}% de parecido): revisar que sea la misma empresa")
            item = {
                "mercado": "chile", "ticker": tk, "nombre": nombre, "sector": info.get("sector") or info.get("industry"),
                "moneda": "CLP", "precio": r2(h["precio"]), "dy_pct": dy, "dy_fuente": x["fuente_dy"],
                "dy_cmf_pct": x["dy_cmf"], "dy_yahoo_pct": x["dy_yahoo"], "dy_umbral_pct": bmin,
                "benchmark": [bmin, bmax], "evaluacion": status, "dy_detalle": h["anos_detalle"],
                "dividendos_pagados_cmf_miles_clp": {str(k): r2(v, 0) for k, v in x["divs"].items()},
                "anos_pagando": x["pagando"], "racha_sin_recorte": h["racha_sin_recorte"],
                "liquidez_diaria_clp": round(h["liquidez_clp"]), "capitalizacion_clp": r2(x["mcap"], 0),
                "clasificacion": clasif, "g_pct": r2(g), "payout_pct": r2(payout_pct, 1),
                "roe_pct": r2(roe_pct, 1),
                "calidad": {"aprobado": aprobado,
                            "criterios": {k: {"estado": v.get("estado"), "detalle": v.get("detalle")}
                                          for k, v in (cal.get("criterios") or {}).items()}},
                "cmf": {"rut": rut, "razon_social": cmf.nombres.get(rut) if (cmf and rut) else None,
                        "parecido_pct": round(sim * 100) if rut else None,
                        "periodo": (bloque or {}).get("periodo"),
                        "pasivo_patrimonio_x": (bloque or {}).get("pasivo_patrimonio_x"),
                        "pasivo_activo_pct": (bloque or {}).get("razon_endeudamiento_pct")},
                "buffett": b, "nivel": nivel,
                "puntaje": puntaje_accion(dy, bmin, b["puntos"] if b["puntos"] is not None else (3 if aprobado else 0),
                                          x["pagando"], b["senal"]),
                "motivos": motivos, "alertas": alertas,
            }
            if motivo_descarte:
                item["motivo"] = motivo_descarte
                descartes.append(item)
                continue
            if nivel == "No cumple":
                # agregadas que hoy no cumplen: el motivo se ve en su tarjeta
                item["motivo"] = (f"DY {_fmt(dy, 2)}% bajo el benchmark de {CLASIF_TXT.get(clasif, clasif)} "
                                  f"({_fmt(bmin, 0)}-{_fmt(bmax, 0)}%)" if status == "Bajo benchmark"
                                  else "; ".join((reparos or faltantes)[:2]) or "puerta de calidad con reparos")
            cands.append(item)
            log.info(f"  {tk}: {nivel} DY {dy} {status} calidad={aprobado} rep={reparos} falt={faltantes} buffett={b['nota']}")
        except Exception as e:
            log.warning(f"  {tk}: {type(e).__name__} {e}")
            descartes.append({"mercado": "chile", "ticker": tk, "dy_pct": x.get("dy"), "nivel": "No pasa",
                              "motivo": f"error al revisar ({type(e).__name__})"})
        time.sleep(PAUSA)
    meta = dict(base, pasan_dy=len(pre), descartes=descartes,
                cmf_periodo=cmf.periodo if cmf else None)
    return cands, meta


# =========================================================================
# principal
# =========================================================================
SELECCION = REPO / "seleccion.json"
OUT_SEGUIDAS = REPO / "seguidas.json"
PESTANAS = {"chile": "Chile", "usa": "Acciones USA", "etfs": "ETFs USA"}


def agregadas():
    """Acciones y ETFs que Jared agrego desde el Radar (seleccion.json)."""
    sel = leer(SELECCION, {})
    out = []
    for x in sel.get("agregadas") or []:
        m, t, p = x.get("mercado"), x.get("ticker"), x.get("pestana")
        if m in ("chile", "usa", "etf") and t and p in PESTANAS:
            out.append(x)
    return out


def main_seguidas():
    """Evalua cada dia las agregadas con los mismos umbrales del Radar."""
    global SOLO
    ags = agregadas()
    SOLO = {"etf": set(), "usa": set(), "chile": set()}
    for x in ags:
        SOLO[x["mercado"]].add(x["ticker"])
    previo = {(x.get("mercado"), x.get("ticker")): x for x in (leer(OUT_SEGUIDAS, {}).get("items") or [])}
    items, errores = [], []
    for clave, fn in (("etf", radar_etfs), ("usa", radar_usa), ("chile", radar_chile)):
        if not SOLO[clave]:
            continue
        try:
            c, _ = fn(set())
        except Exception as e:
            log.error(f"seguidas {clave}: {type(e).__name__} {e}")
            c = None
        vistos = set()
        for r in (c or []):
            vistos.add(r["ticker"])
            items.append(r)
        for t in SOLO[clave] - vistos:
            # sin datos hoy: se conserva lo de ayer, marcado
            v = previo.get((clave, t))
            if v:
                v["sin_actualizar"] = True
                items.append(v)
            else:
                errores.append(f"{clave}:{t}")
    dest = {(x["mercado"], x["ticker"]): x for x in ags}
    for r in items:
        a = dest.get((r["mercado"], r["ticker"])) or {}
        r["pestana"] = a.get("pestana")
        r["agregada_desde"] = a.get("desde")
    escribir(OUT_SEGUIDAS, {"fecha": AHORA.isoformat(), "items": items, "sin_datos": errores})
    log.info(f"seguidas: {len(items)} evaluadas, sin datos {errores}")
    return 0


def main():
    if "--seguidas" in sys.argv:
        return main_seguidas()
    previo = leer(OUT, {})
    ex_ch, ex_us, ex_et = ya_en_value_signal()
    # las que ya agregaste desde el Radar no vuelven a aparecer como candidatas
    for x in agregadas():
        {"chile": ex_ch, "usa": ex_us, "etf": ex_et}[x["mercado"]].add(x["ticker"])
    secciones = {}
    resultados = {}
    solo = os.environ.get("RADAR_SOLO", "").strip()
    for clave, fn, ex in (("etf", radar_etfs, ex_et), ("usa", radar_usa, ex_us), ("chile", radar_chile, ex_ch)):
        if solo and clave != solo:
            resultados[clave] = [x for x in (previo.get("candidatas") or []) if x.get("mercado") == clave]
            secciones[clave] = (previo.get("secciones") or {}).get(clave) or {}
            continue
        try:
            c, meta = fn(ex)
        except Exception as e:
            log.error(f"{clave}: fallo completo ({type(e).__name__} {e})")
            c, meta = None, {"error": f"{type(e).__name__}: {e}"}
        if c is None or (not c and (meta or {}).get("error")):
            # no se pisa una seccion buena con una vacia por falla de la fuente
            viejas = [x for x in (previo.get("candidatas") or []) if x.get("mercado") == clave]
            for x in viejas:
                x["sin_actualizar"] = True
            c = viejas
            meta = dict(meta or {}, conserva_revision_anterior=bool(viejas))
        resultados[clave] = c
        secciones[clave] = meta

    todas = resultados["chile"] + resultados["usa"] + resultados["etf"]
    # memoria: cuando aparecio cada una por primera vez como candidata
    antes = {(x["mercado"], x["ticker"]): x for x in (previo.get("candidatas") or [])}
    previas_cand = {k for k, x in antes.items() if x.get("nivel") == "Candidata"}
    hoy = AHORA.date().isoformat()
    nuevas = []
    for x in todas:
        k = (x["mercado"], x["ticker"])
        prev = antes.get(k) or {}
        prev_nueva = bool(prev.get("nueva"))   # leer antes de escribir: puede ser el mismo objeto
        x["primera_vez"] = prev.get("primera_vez") or hoy
        x["nueva"] = x["nivel"] == "Candidata" and k not in previas_cand
        if solo:
            # repaso de una sola seccion: no cambia que es nuevo ni el aviso semanal
            x["nueva"] = prev_nueva and x["nivel"] == "Candidata"
            continue
        if x["nueva"]:
            nuevas.append({"mercado": x["mercado"], "ticker": x["ticker"], "nombre": x["nombre"],
                           "puntaje": x["puntaje"], "dy_pct": x.get("dy_pct"),
                           "motivo": "; ".join(x["motivos"][:3])})
    salieron = sorted(f"{m}:{t}" for (m, t) in previas_cand
                      if not any(x["mercado"] == m and x["ticker"] == t and x["nivel"] == "Candidata" for x in todas))
    orden = {"Candidata": 0, "En observación": 1}
    todas.sort(key=lambda x: (orden.get(x["nivel"], 2), -(x.get("puntaje") or 0)))

    n_cand = sum(1 for x in todas if x["nivel"] == "Candidata")
    data = {
        "fecha": AHORA.isoformat(),
        "revision_anterior": previo.get("revision_anterior") if solo else previo.get("fecha"),
        "n_candidatas": n_cand,
        "n_observacion": len(todas) - n_cand,
        "secciones": secciones,
        "metodo": {
            "chile": ("DY = el menor entre (a) dividendos pagados en los últimos 3 cierres anuales según el estado de "
                      "flujos de la CMF, ajustados por la parte de la controladora, sobre la capitalización bursátil, y "
                      "(b) el promedio de 3 años de dividendos de Yahoo sobre el precio. Bancos: la CMF no los trae en "
                      "ese archivo y Yahoo tiene huecos en sus dividendos, así que el radar no los evalúa bien. Benchmark por clasificación "
                      "G = ROE x (1 - payout): DGI 6-7%, Vaca Lechera 8-9%; Crecimiento usa el de DGI. "
                      "Calidad con la misma puerta de Value Signal sobre los estados de la CMF y la Lente Buffett. "
                      "Liquidez mínima: " + f"{LIQ_MIN_CLP:,.0f}".replace(",", ".")
                      + " CLP transados al día (promedio 60 días)."),
            "usa": (f"DY = promedio 3 años completos / precio. Mínimo: el DY de 12 meses de SCHD. "
                    f"Sin recortes del dividendo en {USA_RACHA_MIN} años y Lente Buffett 'Negocio Buffett' o 'Buena'."),
            "etf": ("Mismo score 0-100 de tus ETFs de dividendos. Candidata: zona Atractivo u Oportunidad, "
                    "dividendo que no cae y DY de 12 meses al menos igual al de SCHD."),
            "puntaje_acciones": ("Orden del radar (0-100): DY sobre el mínimo hasta 40, calidad Buffett hasta 30, "
                                 "años de dividendo hasta 15, margen de seguridad hasta 15."),
        },
        "candidatas": todas,
    }
    if solo:
        data["repaso_solo"] = solo
    escribir(OUT, data)
    if not solo:
        escribir(OUT_NUEVAS, {
          "revision": AHORA.isoformat(),
          "revision_anterior": previo.get("fecha"),
          "primera_revision": not previo,
          "hay_nuevas": bool(nuevas),
          "nuevas": sorted(nuevas, key=lambda x: -(x["puntaje"] or 0)),
          "salieron": salieron,
        })
    resumen = (f"### Radar de oportunidades\n- Candidatas: {n_cand} (nuevas: {len(nuevas)})\n"
               f"- En observación: {len(todas) - n_cand}\n"
               + "".join(f"- {k}: {json.dumps(v, ensure_ascii=False)[:400]}\n" for k, v in secciones.items())
               + "".join(f"- {x['nivel']}: {x['mercado']} {x['ticker']} {x['puntaje']} | {'; '.join(x['motivos'][:2])}\n"
                         for x in todas[:40]))
    print(resumen)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(resumen)
    return 0


if __name__ == "__main__":
    sys.exit(main())
