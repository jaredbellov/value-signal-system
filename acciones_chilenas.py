"""
ACCIONES CHILENAS - WATCHLIST DIVIDENDERO
==========================================
Sistema de analisis para watchlist de acciones chilenas dividenderas.

Formula Jared:
- DY 3y = promedio de dividendos (definitivos + provisorios) de los ÃšLTIMOS
  3 ANOS COMPLETOS (SIN incluir el ano actual) / precio actual BCS

Datos:
- Precio: Bolsa de Santiago (oficial, via Playwright)
- Dividendos: Bolsa de Santiago (clasificados: DEF / PROV / ADIC / EVENT)
- Datos financieros: CMF Chile (estados financieros oficiales)

Uso:
    python acciones_chilenas.py
    -> genera acciones_chilenas.json con todos los datos del watchlist
"""

import asyncio
import json
import logging
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

# Agregar la carpeta del MCP al sys.path.
# En el PC (Windows) sigue siendo C:\mcp-bolsa. En GitHub Actions el flujo
# update_chile.yml baja el repositorio privado mcp-bolsa dentro de esta misma
# carpeta, o la ruta llega en la variable MCP_BOLSA_PATH.
MCP_PATH = os.environ.get("MCP_BOLSA_PATH") or (
    r"C:\mcp-bolsa" if os.name == "nt"
    else str(Path(__file__).resolve().parent / "mcp-bolsa"))
if MCP_PATH not in sys.path:
    sys.path.insert(0, MCP_PATH)

# Importar funciones del MCP
from server import BCSClient, parsear_dividendos_de_variaciones
from cmf import (
    obtener_estados_financieros,
    extraer_cuentas_clave,
    calcular_indicadores_balance,
)
from precio_historico_bcs import (obtener_cagr_multi, obtener_serie_mensual,
                                   obtener_precio_cierre)

# ============================================================================
# CONFIGURACIÃ“N
# ============================================================================

# Log propio a archivo, ademas de la consola. Sin esto, cuando el wrapper mata
# al proceso por timeout toda la salida se pierde (en Windows TimeoutExpired no
# devuelve lo que el hijo alcanzo a imprimir) y no queda rastro de hasta donde
# llego la corrida. Rotativo para que no crezca sin control.
from logging.handlers import RotatingFileHandler as _RFH

_LOG_DIR = Path(__file__).resolve().parent / "logs"
_LOG_DIR.mkdir(exist_ok=True)
_LOG_FILE = _LOG_DIR / "acciones_chilenas.log"

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)s | %(message)s',
    handlers=[
        _RFH(_LOG_FILE, maxBytes=3_000_000, backupCount=2, encoding="utf-8"),
        logging.StreamHandler(),
    ],
    # force=True es imprescindible: bcs_scraper y precio_historico_bcs llaman a
    # basicConfig al importarse (lineas 36 y 41), y sin force el logger raiz ya
    # tiene handlers y esta llamada se descarta en silencio. Eso dejaba el
    # archivo creado pero vacio.
    force=True,
)
log = logging.getLogger("acciones-chilenas")

# Carpeta del repo (donde se guarda el JSON y se hace git push)
REPO_PATH = (Path(r"C:\value-signal-local\repo") if os.name == "nt"
             else Path(__file__).resolve().parent)
JSON_PATH = REPO_PATH / "acciones_chilenas.json"
FLUJOS_PATH = REPO_PATH / "flujos_historicos.json"
ACCIONES_EMITIDAS_PATH = REPO_PATH / "acciones_emitidas.json"
# Ultimos dividendos buenos por accion. Cuando la BCS cae en captcha el precio
# igual llega (API BCS), pero los dividendos no; antes eso dejaba el DY en
# blanco. Con este respaldo el DY se recalcula con el precio nuevo y los
# ultimos dividendos que si bajaron, marcados con su fecha.
RESPALDO_DIVS_PATH = REPO_PATH / "dividendos_respaldo.json"
try:
    with open(ACCIONES_EMITIDAS_PATH, encoding="utf-8") as _f:
        _ACCIONES_EMITIDAS = json.load(_f)
except Exception:
    _ACCIONES_EMITIDAS = {}
try:
    with open(FLUJOS_PATH, encoding="utf-8") as _f:
        _FLUJOS_CACHE = json.load(_f)
except Exception:
    _FLUJOS_CACHE = {}

# ============================================================================
# WATCHLIST - 11 acciones chilenas dividenderas
# Benchmarks calculados desde G = ROE Ã— (1 - Payout)
# ============================================================================

WATCHLIST = [
    # AFPs
    {
        "ticker": "HABITAT",
        "nombre": "AFP Habitat",
        "sector": "AFP",
        "clasificacion": "DGI",
        "benchmark_min": 0.06,
        "benchmark_max": 0.07,
        "descripcion": "Administradora de Fondos de Pensiones. Top 1 por AUM en Chile. ROE consistentemente alto (~45%), G=20% (tecnicamente Crecimiento pero paga dividendos altos).",
    },
    # Concesion
    {
        "ticker": "ZOFRI",
        "nombre": "Zona Franca de Iquique",
        "sector": "Concesion",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Operadora de la zona franca de Iquique. Negocio estable y predecible. ROE 35%, payout 74%, G=9%.",
    },
    # Electricas
    {
        "ticker": "PEHUENCHE",
        "nombre": "Empresa Electrica Pehuenche",
        "sector": "Electrica",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Generadora hidroelectrica del Maule. Filial de Enel Generacion. ROE 72%, payout >100% (paga mas que lo que gana, usa caja acumulada).",
    },
    {
        "ticker": "TRICAHUE",
        "nombre": "Tricahue",
        "sector": "Electrica",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Electrica regulada chilena. ROE 8%, payout >100%, G negativo.",
    },
    {
        "ticker": "COLBUN",
        "nombre": "Colbun",
        "sector": "Electrica",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Segunda mayor generadora electrica de Chile. Diversificada en hidro, gas, eolica, solar. ROE 4%, payout 79%, G=1%.",
    },
    {
        "ticker": "ENELGXCH",
        "nombre": "Enel Generacion Chile",
        "sector": "Electrica",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Filial chilena de Enel. Principal generadora hidroelectrica del pais. ROE 19%, payout 62%, G=7%.",
    },
    # Gas
    {
        "ticker": "LIPIGAS",
        "nombre": "Lipigas",
        "sector": "Gas",
        "clasificacion": "DGI",
        "benchmark_min": 0.06,
        "benchmark_max": 0.07,
        "descripcion": "Distribuidora de GLP en Chile, Colombia y Peru. Crecimiento moderado por expansion regional. ROE 33%, payout 63%, G=12%.",
    },
    {
        "ticker": "NTGCLGAS",
        "nombre": "Naturgy Chile (ex GASCO)",
        "sector": "Gas",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Distribucion de gas natural por redes en Chile. Negocio regulado, payout alto. ROE 13%, payout 68%, G=4%.",
    },
    # Fertilizantes
    {
        "ticker": "SOQUICOM",
        "nombre": "Soquimich Comercial",
        "sector": "Fertilizantes",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Distribuidora de fertilizantes especiales en Chile. Filial de SQM. Reclasificada de DGI a Vaca Lechera (2026): BPA decreciente 5 anos seguidos (-14%/ano), no corresponde la exigencia de una empresa en crecimiento.",
    },
    # Holding
    {
        "ticker": "QUINENCO",
        "nombre": "Quinenco",
        "sector": "Holding",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Holding del grupo Luksic. Participaciones en CCU, Banco de Chile, Madeco, Enex, Vapores. ROE 10%, payout 73%, G=3%.",
    },
    # Inmobiliario
    {
        "ticker": "CENCOMALLS",
        "nombre": "Cencosud Shopping",
        "sector": "Inmobiliario",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Filial inmobiliaria de Cencosud. Operadora de centros comerciales en Chile, Peru y Colombia. ROE 11%, payout 46%, G=6%.",
    },
    {
        "ticker": "ENELAM",
        "nombre": "Enel Americas",
        "sector": "Electrica",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Mayor electrica privada de Latam. Par regional de Enel Generacion Chile.",
    },
    {
        "ticker": "AGUAS-A",
        "nombre": "Aguas Andinas",
        "sector": "Sanitaria",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Mayor sanitaria de Chile. Negocio regulado y muy estable, dividendos altos y predecibles. Precio via Yahoo (.SN) por bloqueo captcha BCS.",
    },
    {
        "ticker": "PARAUCO",
        "nombre": "Parque Arauco",
        "sector": "Inmobiliario",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Operador de centros comerciales en Chile, Peru y Colombia. Dividendos estables. Precio via Yahoo (.SN) por bloqueo captcha BCS.",
    },
    {
        "ticker": "MALLPLAZA",
        "nombre": "Mall Plaza",
        "sector": "Inmobiliario",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Operador de malls (grupo Falabella). Negocio inmobiliario de renta estable. Precio via Yahoo (.SN) por bloqueo captcha BCS.",
    },
    {
        "ticker": "CCU",
        "nombre": "Compania Cervecerias Unidas",
        "sector": "Embotelladora",
        "clasificacion": "Vaca Lechera",
        "benchmark_min": 0.08,
        "benchmark_max": 0.09,
        "descripcion": "Mayor cervecera y embotelladora de Chile. Marcas lider, expansion regional. Precio via Yahoo (.SN) por bloqueo captcha BCS.",
    },
    # Quimica / Materiales
    {
        "ticker": "OXIQUIM",
        "nombre": "Oxiquim",
        "sector": "Quimica",
        "clasificacion": "DGI",
        "benchmark_min": 0.06,
        "benchmark_max": 0.07,
        "descripcion": "Quimica industrial: resinas para tableros de madera y terminales maritimos de graneles liquidos. ROE 21%, margen neto 11%, endeudamiento 46% (desapalancandose). Dividendos irregulares. Baja liquidez bursatil.",
    },
]

# ============================================================================
# CÃLCULOS
# ============================================================================


def calcular_dy_jared(divs, precio_actual):
    """
    Aplica la formula de Jared para DY:
    - Solo DEFINITIVO + PROVISORIO (excluye ADICIONAL y EVENTUAL)
    - Promedio de ultimos 3 ANOS COMPLETOS (sin ano actual)
    - Dividido por precio actual BCS

    Si no hay 3 anos completos, usa los anos disponibles e indica cuantos.
    """
    ano_actual = datetime.now().year

    # Filtrar solo definitivos y provisorios, EXCLUYENDO ano actual
    divs_validos = [
        d for d in divs
        if d["tipo"] in ("DEFINITIVO", "PROVISORIO")
        and d["fecha_pago"]
        and int(d["fecha_pago"][:4]) < ano_actual  # Sin ano actual
    ]

    # Agrupar por ano
    por_ano = {}
    for d in divs_validos:
        ano = d["fecha_pago"][:4]
        por_ano[ano] = por_ano.get(ano, 0) + d["monto_clp"]

    if not por_ano:
        return {
            "dy_pct": None,
            "anos_usados": 0,
            "anos_detalle": {},
            "promedio_anual": 0,
            "advertencia": "Sin dividendos definitivos/provisorios en anos pasados",
        }

    # Tomar los 3 anos mas recientes disponibles (sin ano actual)
    anos_disponibles = sorted(por_ano.keys(), reverse=True)[:3]
    anos_para_promedio = {a: por_ano[a] for a in anos_disponibles}

    promedio_anual = sum(anos_para_promedio.values()) / len(anos_para_promedio)
    dy_pct = (promedio_anual / precio_actual * 100) if precio_actual > 0 else 0

    advertencia = None
    if len(anos_disponibles) < 3:
        advertencia = f"Solo {len(anos_disponibles)} anos disponibles (ideal: 3)"

    return {
        "dy_pct": round(dy_pct, 2),
        "anos_usados": len(anos_disponibles),
        "anos_detalle": {a: round(anos_para_promedio[a], 2) for a in anos_disponibles},
        "promedio_anual": round(promedio_anual, 2),
        "advertencia": advertencia,
    }


# ---------------------------------------------------------------------------
# PUERTA DE CALIDAD (BPA creciente + deuda sana + FCF que acompana)
# Criterios de empresa dividendera. Una accion solo puede marcar
# "Sobre benchmark" si pasa los tres. Si falla alguno -> "Con reparos".
# ---------------------------------------------------------------------------
CAL_BPA_CAGR_MIN      = 0.02   # +2% anual minimo para llamarlo creciente
CAL_ENDEUD_MAX_X      = 1.5    # pasivo / patrimonio
CAL_ENDEUD_MAX_FIN_X  = 3.0    # AFP / banco / seguro (apalancamiento estructural)
CAL_CORRIENTE_MIN     = 1.0
CAL_FCF_COBERTURA_MIN = 0.7
CAL_SOLVENTE_ENDEUD_MAX = 1.0   # debe poco en total
CAL_SOLVENTE_FCF_MIN    = 1.0   # genera mas caja que utilidad
CAL_MIN_ANOS          = 3


def _cal_num(v, d=2):
    """Numero con coma decimal, como se muestra en la pagina."""
    if v is None:
        return "s/d"
    return ("%.*f" % (d, float(v))).replace(".", ",")


def _cal_es_financiera(sector, nombre):
    txt = ((sector or "") + " " + (nombre or "")).lower()
    return any(k in txt for k in ("afp", "banco", "seguro", "financ"))


def _cal_bpa_tendencia(bpa_5y):
    """Tendencia del BPA sobre los cierres anuales disponibles."""
    pts = sorted(
        [(r.get("ano"), r.get("bpa")) for r in (bpa_5y or [])
         if r.get("ano") and r.get("bpa") is not None],
        key=lambda t: t[0],
    )
    base = {"veredicto": "sin datos", "cagr_pct": None, "anos": len(pts),
            "subidas": None, "variaciones": None}
    if len(pts) < CAL_MIN_ANOS:
        return base
    primero, ultimo = float(pts[0][1]), float(pts[-1][1])
    n = len(pts) - 1
    subidas = sum(1 for i in range(n) if pts[i + 1][1] > pts[i][1])
    base.update({"anos": len(pts), "subidas": subidas, "variaciones": n})
    if ultimo <= 0:
        base["veredicto"] = "perdidas"
        return base
    if primero <= 0:
        # salio de perdidas: lo juzgamos por la mayoria de anos al alza
        base["veredicto"] = "creciente" if subidas > n / 2.0 else "irregular"
        return base
    cagr = (ultimo / primero) ** (1.0 / n) - 1.0
    base["cagr_pct"] = round(cagr * 100, 1)
    if cagr > CAL_BPA_CAGR_MIN and subidas >= n / 2.0:
        base["veredicto"] = "creciente"
    elif cagr > CAL_BPA_CAGR_MIN:
        base["veredicto"] = "irregular"
    elif cagr < -CAL_BPA_CAGR_MIN:
        base["veredicto"] = "decreciente"
    else:
        base["veredicto"] = "plano"
    return base


def _cal_fcf_cobertura(flujos_5y):
    """FCF acumulado / Utilidad acumulada. Acumulado y no ano a ano porque el
    CAPEX es irregular: un ano de inversion fuerte no es una senal contable mala."""
    u = f = 0.0
    n = 0
    for r in (flujos_5y or []):
        ut, fc = r.get("utilidad"), r.get("fcf")
        if ut is None or fc is None:
            continue
        u += float(ut)
        f += float(fc)
        n += 1
    out = {"cobertura": None, "anos": n, "utilidad_acum": None, "fcf_acum": None}
    if n < CAL_MIN_ANOS:
        return out
    out["utilidad_acum"] = u
    out["fcf_acum"] = f
    if u > 0:
        out["cobertura"] = round(f / u, 2)
    return out


def evaluar_calidad(resultado):
    """Veredicto de calidad de la empresa, independiente del precio.

    Cada criterio produce un veredicto unico y completo (estado, detalle y
    nota opcional) en resultado["calidad"]["criterios"]. La pagina muestra
    esos tres veredictos y nada mas: no hay listas repetidas.

    Las listas reparos / faltantes / avisos se conservan porque son las que
    deciden "aprobado" y las que imprime el informe de consola.
    """
    fin = _cal_es_financiera(resultado.get("sector"), resultado.get("nombre"))
    bpa = _cal_bpa_tendencia(resultado.get("bpa_5y"))
    fcf = _cal_fcf_cobertura(resultado.get("flujos_5y"))
    cmf = resultado.get("cmf") or {}

    # razon_endeudamiento_pct de la CMF es pasivo / ACTIVO (%). La regla de
    # calidad es pasivo / PATRIMONIO: como activo = pasivo + patrimonio,
    # pasivo/patrimonio = r / (1 - r). (Antes se dividia r por 100 y se
    # comparaba con 1,5x: el filtro de deuda nunca rechazaba.)
    end_pct = cmf.get("razon_endeudamiento_pct")
    if isinstance(end_pct, (int, float)):
        end_x = round(float(end_pct) / (100.0 - float(end_pct)), 2) if end_pct < 100 else 99.99
    else:
        end_x = None
    corr = cmf.get("razon_corriente")
    end_max = CAL_ENDEUD_MAX_FIN_X if fin else CAL_ENDEUD_MAX_X

    reparos = []    # falla comprobada: bloquea
    faltantes = []  # no se puede verificar por falta de dato: bloquea
    avisos = []     # a la vista, pero no bloquea

    # =====================================================================
    # 1) BPA CRECIENTE
    # =====================================================================
    v = bpa["veredicto"]
    if v == "creciente":
        bpa_estado = "ok"
    elif v == "sin datos":
        bpa_estado = "sin_datos"
        faltantes.append(u"BPA: menos de %d cierres anuales disponibles" % CAL_MIN_ANOS)
    else:
        bpa_estado = "falla"
        if v == "decreciente":
            reparos.append(u"BPA decreciente: %s%% anual en %d a\u00f1os"
                           % (_cal_num(bpa["cagr_pct"], 1), bpa["anos"]))
        elif v == "plano":
            reparos.append(u"BPA plano: %s%% anual, no alcanza a ser creciente"
                           % _cal_num(bpa["cagr_pct"], 1))
        elif v == "perdidas":
            reparos.append(u"BPA negativo en el \u00faltimo cierre anual")
        else:
            reparos.append(u"BPA irregular: solo %s de %s a\u00f1os al alza"
                           % (bpa["subidas"], bpa["variaciones"]))

    if bpa_estado == "sin_datos":
        bpa_det = u"sin datos suficientes: menos de %d cierres anuales" % CAL_MIN_ANOS
    elif v == "perdidas":
        bpa_det = u"BPA negativo en el \u00faltimo cierre anual"
    elif bpa["cagr_pct"] is None:
        bpa_det = u"%s de %s a\u00f1os al alza (parti\u00f3 de p\u00e9rdidas, sin CAGR comparable)" % (
            bpa["subidas"], bpa["variaciones"])
    else:
        _sg = u"+" if bpa["cagr_pct"] > 0 else u""
        bpa_det = u"CAGR %s%s%% anual en %d a\u00f1os \u00b7 %s de %s a\u00f1os al alza" % (
            _sg, _cal_num(bpa["cagr_pct"], 1), bpa["anos"],
            bpa["subidas"], bpa["variaciones"])
        if v == "plano":
            bpa_det += u" \u2014 plano, no alcanza a ser creciente"
        elif v == "irregular":
            bpa_det += u" \u2014 irregular, el alza no es sostenida"

    # =====================================================================
    # 2) DEUDA SANA  (endeudamiento + razon corriente, en un solo veredicto)
    # =====================================================================
    deuda_falla = False
    deuda_sin_dato = False
    deuda_nota = None

    if end_x is None:
        deuda_sin_dato = True
        faltantes.append(u"Endeudamiento: sin dato en la CMF")
    elif end_x > end_max:
        deuda_falla = True
        reparos.append(u"Endeudamiento %sx (pasivo / patrimonio) sobre el m\u00e1ximo de %sx%s"
                       % (_cal_num(end_x), _cal_num(end_max),
                          u" para financieras" if fin else u""))

    if not fin:
        if corr is None:
            deuda_sin_dato = True
            faltantes.append(u"Raz\u00f3n corriente: sin dato en la CMF")
        elif float(corr) < CAL_CORRIENTE_MIN:
            # Solvencia ya demostrada por los otros dos lados: debe poco y
            # genera mas caja que utilidad. Capital de trabajo ajustado a
            # proposito (malls, electricas) no es aprieto de caja.
            _solvente = (end_x is not None and end_x < CAL_SOLVENTE_ENDEUD_MAX
                         and fcf["cobertura"] is not None
                         and fcf["cobertura"] > CAL_SOLVENTE_FCF_MIN)
            if _solvente:
                deuda_nota = (
                    u"Bajo 1,0 no bloquea: debe poco (%sx) y genera m\u00e1s caja "
                    u"que utilidad (%sx)."
                    % (_cal_num(end_x), _cal_num(fcf["cobertura"])))
                avisos.append(
                    u"Raz\u00f3n corriente %s bajo 1,0: no bloquea, debe poco (%sx) "
                    u"y genera m\u00e1s caja que utilidad (%sx)."
                    % (_cal_num(corr), _cal_num(end_x), _cal_num(fcf["cobertura"])))
            else:
                deuda_falla = True
                reparos.append(
                    u"Raz\u00f3n corriente %s bajo 1,0: el pasivo corriente supera al activo corriente"
                    % _cal_num(corr))

    _tope = u"m\u00e1ximo %sx%s" % (_cal_num(end_max), u", financiera" if fin else u"")
    if end_x is None:
        _p_end = u"endeudamiento sin dato en la CMF (%s)" % _tope
    else:
        _p_end = u"endeudamiento %sx pasivo / patrimonio (%s)" % (_cal_num(end_x), _tope)
    if fin:
        _p_corr = u""
    elif corr is None:
        _p_corr = u" \u00b7 raz\u00f3n corriente sin dato"
    else:
        _p_corr = u" \u00b7 raz\u00f3n corriente %s" % _cal_num(corr)
    deuda_det = _p_end + _p_corr
    deuda_estado = "falla" if deuda_falla else ("sin_datos" if deuda_sin_dato else "ok")

    # =====================================================================
    # 3) EL FLUJO DE CAJA ACOMPANA LA UTILIDAD
    # =====================================================================
    if fcf["cobertura"] is None:
        if fcf["anos"] >= CAL_MIN_ANOS and (fcf["utilidad_acum"] or 0) <= 0:
            fcf_estado = "falla"
            fcf_det = u"utilidad acumulada negativa en %d a\u00f1os" % fcf["anos"]
            reparos.append(u"Utilidad acumulada negativa en %d a\u00f1os" % fcf["anos"])
        else:
            fcf_estado = "sin_datos"
            fcf_det = u"sin a\u00f1os suficientes para medirlo (m\u00ednimo %d)" % CAL_MIN_ANOS
            faltantes.append(u"FCF: menos de %d a\u00f1os de flujos disponibles" % CAL_MIN_ANOS)
    else:
        fcf_det = u"FCF acumulado %sx la utilidad acumulada de %d a\u00f1os (m\u00ednimo %sx)" % (
            _cal_num(fcf["cobertura"]), fcf["anos"], _cal_num(CAL_FCF_COBERTURA_MIN))
        if fcf["cobertura"] < CAL_FCF_COBERTURA_MIN:
            fcf_estado = "falla"
            reparos.append(u"El FCF cubre %sx la utilidad de %d a\u00f1os, bajo el m\u00ednimo de %sx"
                           % (_cal_num(fcf["cobertura"]), fcf["anos"],
                              _cal_num(CAL_FCF_COBERTURA_MIN)))
        else:
            fcf_estado = "ok"

    return {
        "aprobado": (not reparos) and (not faltantes),
        "reparos": reparos,
        "faltantes": faltantes,
        "avisos": avisos,
        "criterios": {
            "bpa":   {"titulo": u"BPA creciente",
                      "estado": bpa_estado, "detalle": bpa_det, "nota": None},
            "deuda": {"titulo": u"Deuda sana",
                      "estado": deuda_estado, "detalle": deuda_det, "nota": deuda_nota},
            "fcf":   {"titulo": u"El flujo de caja acompa\u00f1a la utilidad",
                      "estado": fcf_estado, "detalle": fcf_det, "nota": None},
        },
        "bpa_veredicto": bpa["veredicto"],
        "bpa_cagr_pct": bpa["cagr_pct"],
        "bpa_anos": bpa["anos"],
        "bpa_subidas": bpa["subidas"],
        "bpa_variaciones": bpa["variaciones"],
        "endeudamiento_x": end_x,
        "endeudamiento_max_x": end_max,
        "razon_corriente": corr,
        "es_financiera": fin,
        "fcf_cobertura": fcf["cobertura"],
        "fcf_anos": fcf["anos"],
        "ventana_anos": max(bpa["anos"] or 0, fcf["anos"] or 0),
        "umbrales": {
            "bpa_cagr_min_pct": CAL_BPA_CAGR_MIN * 100,
            "endeudamiento_max_x": end_max,
            "corriente_min": CAL_CORRIENTE_MIN,
            "fcf_cobertura_min": CAL_FCF_COBERTURA_MIN,
        },
    }



def evaluar_vs_benchmark(dy_pct, benchmark_min, benchmark_max):
    """
    Compara DY actual vs benchmark del ticker.
    Retorna: status + emoji + tasa_descuento_vs_benchmark
    """
    if dy_pct is None:
        return {
            "status": "Sin datos",
            "emoji": "⚪",
            "vs_benchmark_pp": None,
        }

    dy_decimal = dy_pct / 100
    benchmark_medio = (benchmark_min + benchmark_max) / 2

    diff_pp = (dy_decimal - benchmark_medio) * 100  # diferencia en puntos porcentuales

    if dy_decimal >= benchmark_max:
        return {"status": "Sobre benchmark", "emoji": "🟢", "vs_benchmark_pp": round(diff_pp, 2)}
    elif dy_decimal >= benchmark_min:
        return {"status": "En rango", "emoji": "🟡", "vs_benchmark_pp": round(diff_pp, 2)}
    elif dy_decimal >= benchmark_min * 0.8:
        return {"status": "Cerca", "emoji": "🟠", "vs_benchmark_pp": round(diff_pp, 2)}
    else:
        return {"status": "Bajo benchmark", "emoji": "🔴", "vs_benchmark_pp": round(diff_pp, 2)}


def _valor_mas_reciente(item):
    """Helper para extraer el valor mas reciente del dict de cuentas CMF."""
    if not item or "valores" not in item:
        return None
    valores = item["valores"]
    if not valores:
        return None
    fechas_ord = sorted(valores.keys(), reverse=True)
    return valores[fechas_ord[0]] if fechas_ord else None


# ============================================================================
# ANÃLISIS DE UN TICKER
# ============================================================================


def _escribir_json_atomico(output):
    """Escribe por archivo temporal y despues reemplaza. Si el proceso muere a
    mitad de la escritura, el archivo anterior queda intacto: un JSON truncado
    rompe la pagina entera, que es peor que un dato viejo."""
    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = JSON_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    os.replace(tmp, JSON_PATH)


def _guardar_avance(resultados, previo_por_ticker, inicio, final=False):
    """Guarda lo resuelto hasta ahora, completando con el dato previo de las
    acciones que todavia no se procesaron.

    Antes el scraper escribia una sola vez al final: si lo mataban en la
    accion 15 se perdian las 14 ya resueltas. Ahora cada accion queda a salvo
    apenas se resuelve, y el JSON nunca sale corto porque las pendientes
    conservan su registro anterior marcado como stale.
    """
    ahora = datetime.now()
    ahora_iso = ahora.isoformat()

    # setdefault: cada accion queda sellada con la hora en que se resolvio,
    # no con la del ultimo guardado.
    for r in resultados:
        if (r.get("precio_actual_clp") or 0) and not r.get("stale"):
            r.setdefault("_fecha_dato", ahora_iso)

    vistos = {r.get("ticker") for r in resultados}
    completo = list(resultados)
    for cfg in WATCHLIST:
        tk = cfg["ticker"]
        if tk in vistos:
            continue
        prev = previo_por_ticker.get(tk)
        if prev:
            prev = dict(prev)
            prev["stale"] = True
            prev["pendiente"] = True
            completo.append(prev)

    frescas = sum(1 for r in resultados
                  if (r.get("precio_actual_clp") or 0) and not r.get("stale"))
    _escribir_json_atomico({
        "fecha_actualizacion": ahora_iso,
        "duracion_segundos": (ahora - inicio).total_seconds(),
        "n_acciones": len(completo),
        "acciones": completo,
        "parcial": not final,
        "frescas": frescas,
        "total": len(WATCHLIST),
    })
    return completo


def precio_fallback_yf(ticker):
    """Precio de cierre desde Yahoo Finance (<nemo>.SN) cuando la BCS cae en
    captcha. Devuelve float CLP o None. Yahoo SI publica estos nemos."""
    sym = f"{ticker}.SN"
    try:
        import yfinance as yf
        tk = yf.Ticker(sym)
        try:
            p = tk.fast_info.last_price
            if p and p > 0:
                return float(p)
        except Exception:
            pass
        h = tk.history(period="5d")
        if not h.empty:
            cierre = h["Close"].dropna()
            if len(cierre):
                return float(cierre.iloc[-1])
    except Exception as e:
        log.warning(f"  Fallback yfinance fallo para {sym}: {e}")
    return None


async def analizar_ticker(ticker_config, bcs_client):
    """
    Obtiene todos los datos de un ticker:
    - Precio BCS oficial
    - Dividendos clasificados ultimos 5 anos
    - Datos CMF (ROE, indicadores)
    - Aplica formula DY Jared
    - Evalua vs benchmark
    """
    ticker = ticker_config["ticker"]
    log.info(f"Analizando {ticker}...")

    resultado = {
        "ticker": ticker,
        "nombre": ticker_config["nombre"],
        "sector": ticker_config["sector"],
        "clasificacion": ticker_config["clasificacion"],
        "benchmark_min_pct": round(ticker_config["benchmark_min"] * 100, 2),
        "benchmark_max_pct": round(ticker_config["benchmark_max"] * 100, 2),
        "descripcion": ticker_config["descripcion"],
        "precio_actual_clp": None,
        "razon_social": None,
        "variacion_pct": None,
        "dy": None,
        "cagr_3y": None,
        "cagr_5y": None,
        "cagr_10y": None,
        "evaluacion": None,
        "cmf": None,
        "dividendos_recientes": [],
        "error": None,
    }

    # 1. Obtener datos BCS (precio + dividendos)
    try:
        data = await bcs_client.fetch_data_for_nemo(ticker)
        resumen = data.get("resumen") or {}
        variaciones = data.get("variaciones") or []

        if resumen:
            resultado["precio_actual_clp"] = resumen.get("PRECIO_CIERRE", 0)
            resultado["razon_social"] = resumen.get("RAZON_SOCIAL", "")
            resultado["variacion_pct"] = resumen.get("VAR", 0)

        # Parsear dividendos
        if variaciones:
            divs = parsear_dividendos_de_variaciones(variaciones)
            resultado["_divs_bcs"] = divs  # para el fallback yfinance
            # Guardar los 10 mas recientes
            resultado["dividendos_recientes"] = sorted(
                divs, key=lambda x: x["fecha_pago"], reverse=True
            )[:10]

            # Calcular DY con formula Jared
            precio = resultado["precio_actual_clp"] or 0
            if precio > 0:
                resultado["dy"] = calcular_dy_jared(divs, precio)
                # Evaluar vs benchmark
                resultado["evaluacion"] = evaluar_vs_benchmark(
                    resultado["dy"]["dy_pct"],
                    ticker_config["benchmark_min"],
                    ticker_config["benchmark_max"],
                )
    except Exception as e:
        resultado["error"] = f"BCS: {e}"

    # 1b. Si el navegador no trajo precio (captcha), lo buscamos por otra via.
    #     Orden: API JSON de la BCS (misma fuente oficial, no se bloquea) y,
    #     solo si esa falla, Yahoo (.SN). El DY se recalcula con los dividendos
    #     que si bajaron, o con los preservados del JSON previo.
    if not (resultado.get("precio_actual_clp") or 0):
        # Primero la fuente oficial por la via que NO se bloquea: la API JSON
        # de la BCS. Yahoo queda solo como ultimo recurso.
        p_api = obtener_precio_cierre(ticker)
        if p_api and p_api > 0:
            resultado["precio_actual_clp"] = p_api
            resultado["precio_fuente"] = "bcs_api"
            log.info(f"  Precio de {ticker} via API BCS: ${p_api:,.0f}")
        p_yf = None if (resultado.get("precio_actual_clp") or 0) else precio_fallback_yf(ticker)
        if p_yf and p_yf > 0:
            resultado["precio_actual_clp"] = p_yf
            resultado["precio_fuente"] = "yahoo_sn"
            log.info(f"  Precio de {ticker} via Yahoo (.SN): ${p_yf:,.0f}")
        _px = resultado.get("precio_actual_clp") or 0
        if _px > 0:
            divs_para_dy = (resultado.get("_divs_bcs")
                            or resultado.get("dividendos_recientes") or [])
            if divs_para_dy:
                resultado["dy"] = calcular_dy_jared(divs_para_dy, _px)
                if resultado["dy"].get("dy_pct") is not None:
                    resultado["evaluacion"] = evaluar_vs_benchmark(
                        resultado["dy"]["dy_pct"],
                        ticker_config["benchmark_min"],
                        ticker_config["benchmark_max"],
                    )

# 1.5 CAGR historico desde BCS (precio oficial)
    try:
        cagrs = obtener_cagr_multi(ticker)
        resultado["cagr_3y"] = cagrs["cagr_3y"]
        try:
            resultado["serie_precio"] = obtener_serie_mensual(ticker, 5)
        except Exception as _e_sp:
            log.warning(f"serie precio {ticker}: {_e_sp}")
            resultado["serie_precio"] = []
        resultado["cagr_5y"] = cagrs["cagr_5y"]
        resultado["cagr_10y"] = cagrs["cagr_10y"]
    except Exception as e:
        log.warning(f"CAGR BCS fallo para {ticker}: {e}")
        log.warning(f"  Error BCS para {ticker}: {e}")

    # Flujos historicos (detector La Polar): cache CMF de cierres anuales
    resultado["flujos_5y"] = _FLUJOS_CACHE.get(ticker, [])
    # BPA 5 anos: utilidad anual CMF (miles CLP normalizados) / n acciones
    _ae = _ACCIONES_EMITIDAS.get(ticker) or {}
    _n_acc = _ae.get("n_acciones") if _ae.get("valida") else None
    resultado["n_acciones"] = _n_acc
    resultado["bpa_5y"] = ([
        {"ano": _r["ano"], "bpa": round(_r["utilidad"] * 1000.0 / _n_acc, 2)}
        for _r in resultado["flujos_5y"] if _r.get("utilidad") is not None
    ] if _n_acc else [])
    # PER = precio actual / BPA del ultimo cierre anual disponible.
    # Se recalcula en cada corrida junto con el precio (el BPA solo cambia
    # cuando la empresa reporta su cierre anual).
    _bpa_ult, _bpa_ano = None, None
    if resultado["bpa_5y"]:
        _ult = max(resultado["bpa_5y"], key=lambda r: r["ano"])
        if _ult.get("bpa") and _ult["bpa"] > 0:
            _bpa_ult, _bpa_ano = _ult["bpa"], _ult["ano"]
    _px = resultado.get("precio_actual_clp") or 0
    resultado["per"] = round(_px / _bpa_ult, 1) if (_bpa_ult and _px) else None
    resultado["per_bpa_ano"] = _bpa_ano
    # 2. Obtener datos CMF (indicadores)
    try:
        cmf_ef = obtener_estados_financieros(ticker)
        if cmf_ef:
            cuentas = extraer_cuentas_clave(cmf_ef)
            indicadores = calcular_indicadores_balance(cuentas)

            balance = cuentas.get("balance", {})
            eerr = cuentas.get("eerr", {})

            utilidad = (
                _valor_mas_reciente(eerr.get("ganancia_perdida_atribuible_controladora"))
                or _valor_mas_reciente(eerr.get("ganancia_perdida"))
            )
            patrimonio = _valor_mas_reciente(balance.get("patrimonio_total"))
            ingresos = _valor_mas_reciente(eerr.get("ingresos_ordinarios"))

            roe_pct = None
            margen_neto_pct = None
            if utilidad and patrimonio and patrimonio > 0:
                roe_pct = (utilidad / patrimonio) * 100
            if utilidad and ingresos and ingresos != 0:
                margen_neto_pct = (utilidad / ingresos) * 100
            # --- ROE ANUAL (fix): utilidad de 12 meses / patrimonio ---
            # El roe_pct de arriba usa la utilidad del periodo (ej. Q1 = 3
            # meses) -> subestima ~4x. Aca lo recalculamos con el cierre anual.
            roe_anual_pct = None
            roe_periodo = None
            margen_anual_pct = None
            margen_periodo = None
            try:
                _mm, _aa = cmf_ef.periodo.split("/")
                if _mm == "12":
                    roe_anual_pct = roe_pct
                    roe_periodo = cmf_ef.periodo
                    margen_anual_pct = margen_neto_pct
                    margen_periodo = cmf_ef.periodo
                else:
                    _aa_cierre = int(_aa) - 1
                    cmf_anual = obtener_estados_financieros(ticker, mm=12, aa=_aa_cierre)
                    if cmf_anual:
                        _cta = extraer_cuentas_clave(cmf_anual)
                        _eerr_a = _cta.get("eerr", {})
                        _bal_a = _cta.get("balance", {})
                        _util_a = (
                            _valor_mas_reciente(_eerr_a.get("ganancia_perdida_atribuible_controladora"))
                            or _valor_mas_reciente(_eerr_a.get("ganancia_perdida"))
                        )
                        _patr_a = _valor_mas_reciente(_bal_a.get("patrimonio_total"))
                        if _util_a and _patr_a and _patr_a > 0:
                            roe_anual_pct = (_util_a / _patr_a) * 100
                            roe_periodo = f"12/{_aa_cierre}"
                        _ing_a = _valor_mas_reciente(_eerr_a.get("ingresos_ordinarios"))
                        if _util_a and _ing_a and _ing_a != 0:
                            margen_anual_pct = (_util_a / _ing_a) * 100
                            margen_periodo = f"12/{_aa_cierre}"
                if roe_anual_pct is None and roe_pct is not None:
                    _meses = int(_mm)
                    if 1 <= _meses <= 12:
                        roe_anual_pct = roe_pct * (12 / _meses)
                        roe_periodo = f"{cmf_ef.periodo} anualizado (aprox)"
                if margen_anual_pct is None and margen_neto_pct is not None:
                    margen_anual_pct = margen_neto_pct
                    margen_periodo = cmf_ef.periodo
            except Exception as _e_roe:
                log.warning(f"  ROE anual fallo para {ticker}: {_e_roe}")
                if roe_anual_pct is None:
                    roe_anual_pct = roe_pct
                    roe_periodo = cmf_ef.periodo

            resultado["cmf"] = {
                "periodo": cmf_ef.periodo,
                "tipo_balance": cmf_ef.tipo_balance,
                "moneda": cmf_ef.moneda,
                "unidad": cmf_ef.unidad,
                "roe_pct": round(roe_anual_pct, 2) if roe_anual_pct else None,
                "roe_periodo": roe_periodo,
                "margen_neto_pct": round(margen_anual_pct, 2) if margen_anual_pct is not None else (round(margen_neto_pct, 2) if margen_neto_pct else None),
                "margen_periodo": margen_periodo,
                "razon_endeudamiento_pct": round(indicadores.get("razon_endeudamiento_pct", 0), 2)
                    if "razon_endeudamiento_pct" in indicadores else None,
                "razon_corriente": round(indicadores.get("razon_corriente", 0), 2)
                    if "razon_corriente" in indicadores else None,
                "capital_trabajo": indicadores.get("capital_trabajo"),
                "patrimonio_total": patrimonio,
            }
    except Exception as e:
        log.warning(f"  Error CMF para {ticker}: {e}")
        if not resultado["error"]:
            resultado["error"] = f"CMF: {e}"

    # --- puerta de calidad: primero empresa, despues precio -----------------
    resultado["calidad"] = evaluar_calidad(resultado)
    _ev_cal = resultado.get("evaluacion") or {}
    if _ev_cal.get("status") == "Sobre benchmark" and not resultado["calidad"]["aprobado"]:
        _ev_cal["status_original"] = "Sobre benchmark"
        _ev_cal["status"] = "Con reparos"
        _ev_cal["emoji"] = "⚠️"
    return resultado


def _cargar_respaldo_divs():
    try:
        with open(RESPALDO_DIVS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _guardar_respaldo_divs(respaldo):
    tmp = RESPALDO_DIVS_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(respaldo, f, ensure_ascii=False, indent=1)
    os.replace(tmp, RESPALDO_DIVS_PATH)


def _completar_dividendos(resultado, ticker_config, respaldo):
    """Si la BCS entrego dividendos, los guarda en el respaldo. Si no los
    entrego pero hay precio, recalcula DY y evaluacion con el respaldo."""
    tk = resultado.get("ticker")
    divs = resultado.pop("_divs_bcs", None)
    if divs:
        respaldo[tk] = {"al": datetime.now().strftime("%Y-%m-%d"),
                        "fuente": "bcs", "divs_completos": True, "divs": divs}
        resultado["dividendos_fuente"] = "bcs"
        return False
    if (resultado.get("dy") or {}).get("dy_pct") is not None:
        return False
    precio = resultado.get("precio_actual_clp") or 0
    r = respaldo.get(tk)
    if not r or not precio or precio <= 0:
        return False
    al = r.get("al") or "fecha desconocida"
    if r.get("divs_completos") and r.get("divs"):
        dy = calcular_dy_jared(r["divs"], precio)
    else:
        anos = r.get("anos_detalle") or {}
        prom = r.get("promedio_anual") or 0
        if not anos or not prom:
            return False
        dy = {"dy_pct": round(prom / precio * 100, 2), "anos_usados": len(anos),
              "anos_detalle": anos, "promedio_anual": prom, "advertencia": None}
        ultimo = max(int(a) for a in anos)
        if ultimo < datetime.now().year - 1:
            dy["advertencia"] = (f"Promedio {min(anos)}-{ultimo}: falta el ano "
                                 f"{datetime.now().year - 1} (respaldo al {al})")
    if dy.get("dy_pct") is None:
        return False
    dy["advertencia"] = dy.get("advertencia") or f"Dividendos del respaldo al {al}"
    resultado["dy"] = dy
    resultado["dividendos_fuente"] = "respaldo"
    resultado["dividendos_al"] = al
    if not resultado.get("dividendos_recientes"):
        resultado["dividendos_recientes"] = sorted(
            r.get("divs") or [], key=lambda x: x.get("fecha_pago") or "", reverse=True)[:10]
    ev = evaluar_vs_benchmark(dy["dy_pct"], ticker_config["benchmark_min"],
                              ticker_config["benchmark_max"])
    cal = resultado.get("calidad") or {}
    if ev and ev.get("status") == "Sobre benchmark" and cal and not cal.get("aprobado", True):
        ev["status_original"] = "Sobre benchmark"
        ev["status"] = "Con reparos"
        ev["emoji"] = "⚠️"
    resultado["evaluacion"] = ev
    return True


# ============================================================================
# MAIN
# ============================================================================


def _precio_ok(resultado):
    """True si la accion trae un precio valido (no cayo en captcha)."""
    p = resultado.get("precio_actual_clp") or 0
    try:
        return float(p) > 0
    except (TypeError, ValueError):
        return False


def _limpiar_cache_nemo(bcs, ticker):
    """Borra la cache del nemo para forzar un fetch fresco en el reintento."""
    nm = ticker.upper()
    for attr in ("_cache_variaciones", "_cache_resumen"):
        cache = getattr(bcs, attr, None)
        if isinstance(cache, dict):
            cache.pop(nm, None)


# Tope de reintentos contra el captcha aleatorio de la BCS. Alto para vencer
# casi cualquier captcha, pero finito para no quedar en bucle si la BCS esta
# caida de verdad. Las pausas entre intentos crecen para dar tiempo a que el
# bloqueo temporal se libere.
MAX_INTENTOS_CAPTCHA = 3

# Si varias acciones seguidas caen en captcha, la BCS no esta eligiendo al azar:
# esta bloqueando a todos. Ahi reintentar es tiempo perdido, asi que el resto de
# la corrida va con un solo intento por accion.
CAPTCHA_GLOBAL_TRAS = 3
_captcha_estado = {"fallos_seguidos": 0, "global": False}


async def analizar_con_reintentos(ticker_config, bcs, max_intentos=MAX_INTENTOS_CAPTCHA):
    """Analiza una accion insistiendo en la BCS hasta obtener precio FRESCO.
    El captcha de la BCS es aleatorio: reintentando con pausas crecientes,
    casi siempre termina pasando. El precio es SIEMPRE de la Bolsa de Santiago
    (sin fuentes alternativas que puedan venir desfasadas)."""
    ticker = ticker_config["ticker"]
    if _captcha_estado["global"]:
        max_intentos = 1
    resultado = None
    for intento in range(1, max_intentos + 1):
        if intento > 1:
            _limpiar_cache_nemo(bcs, ticker)
            pausa = min(3 * (intento - 1), 20)  # 3,6,9,...,tope 20s
            log.info(f"  Reintento {intento}/{max_intentos} para {ticker} "
                     f"(BCS en captcha, esperando {pausa}s para precio fresco)...")
            await asyncio.sleep(pausa)
        resultado = await analizar_ticker(ticker_config, bcs)
        if _precio_ok(resultado):
            _captcha_estado["fallos_seguidos"] = 0
            if intento > 1:
                log.info(f"  {ticker}: precio BCS fresco obtenido en intento {intento}.")
            return resultado
    _captcha_estado["fallos_seguidos"] += 1
    if (not _captcha_estado["global"]
            and _captcha_estado["fallos_seguidos"] >= CAPTCHA_GLOBAL_TRAS):
        _captcha_estado["global"] = True
        log.warning(f"La BCS fallo en {CAPTCHA_GLOBAL_TRAS} acciones seguidas: "
                    f"parece bloqueo global, no captcha aleatorio. "
                    f"El resto de la corrida va con 1 solo intento por accion.")
    log.warning(f"  {ticker}: la BCS siguio en captcha tras {max_intentos} intentos. "
                f"Se usara el ultimo precio BCS valido (preservado).")
    return resultado


def _cargar_json_previo():
    """Carga el acciones_chilenas.json anterior como dict {ticker: registro}."""
    try:
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {a["ticker"]: a for a in data.get("acciones", []) if a.get("ticker")}
    except Exception:
        return {}


def _preservar_si_roto(resultado, previo_por_ticker):
    """Si la accion quedo en precio 0 pero habia un dato bueno previo,
    conserva el dato anterior (precio/dy/evaluacion/etc.) marcado como stale.
    Devuelve (registro_final, fue_preservado:bool)."""
    if _precio_ok(resultado):
        return resultado, False
    prev = previo_por_ticker.get(resultado.get("ticker"))
    if not prev:
        return resultado, False
    prev_precio = prev.get("precio_actual_clp") or 0
    try:
        prev_ok = float(prev_precio) > 0
    except (TypeError, ValueError):
        prev_ok = False
    if not prev_ok:
        return resultado, False
    # Conservar campos de mercado del dato previo; mantener CAGR/CMF nuevos si llegaron
    preservado = dict(prev)
    for campo in ("cagr_3y", "cagr_5y", "cagr_10y"):
        if resultado.get(campo) is not None:
            preservado[campo] = resultado[campo]
    if resultado.get("cmf"):
        preservado["cmf"] = resultado["cmf"]
    preservado["stale"] = True
    preservado["stale_desde"] = prev.get("_fecha_dato") or prev.get("stale_desde") or "anterior"
    preservado["error"] = None
    return preservado, True


async def main():
    log.info("=" * 70)
    log.info("ACCIONES CHILENAS - Analisis Watchlist Dividendero")
    log.info("=" * 70)

    inicio = datetime.now()

    # Inicializar cliente BCS (singleton)
    bcs = BCSClient()

    # Warm-up del browser: la primera llamada a Playwright tiende a fallar
    # por race condition del listener de red. Hacemos un fetch dummy del
    # primer ticker para calentar el browser antes del loop principal.
    if WATCHLIST:
        warmup_ticker = WATCHLIST[0]["ticker"]
        log.info(f"Warm-up del browser con {warmup_ticker}...")
        try:
            await bcs.fetch_data_for_nemo(warmup_ticker)
            log.info("Warm-up OK")
        except Exception as e:
            log.warning(f"Warm-up fallo (no critico): {e}")

    # Cargar datos previos para preservar el ultimo dato bueno si una accion
    # cae en el captcha aleatorio de la BCS.
    previo_por_ticker = _cargar_json_previo()
    n_preservadas = 0
    respaldo_divs = _cargar_respaldo_divs()
    n_divs_respaldo = 0

    # Analizar todos los tickers (secuencial porque BCS usa el mismo browser)
    resultados = []
    for ticker_config in WATCHLIST:
        try:
            resultado = await analizar_con_reintentos(ticker_config, bcs)
            if _completar_dividendos(resultado, ticker_config, respaldo_divs):
                n_divs_respaldo += 1
                log.warning(f"  {ticker_config['ticker']}: sin dividendos de la BCS; "
                            f"DY calculado con el respaldo.")
            resultado, fue_preservado = _preservar_si_roto(resultado, previo_por_ticker)
            if fue_preservado:
                n_preservadas += 1
                log.warning(f"  {ticker_config['ticker']}: se conservo el ultimo dato bueno (captcha BCS).")
            resultados.append(resultado)
        except Exception as e:
            log.error(f"Fallo critico con {ticker_config['ticker']}: {e}")
            resultados.append({
                "ticker": ticker_config["ticker"],
                "nombre": ticker_config["nombre"],
                "sector": ticker_config["sector"],
                "error": str(e),
            })
        # Guardar el avance apenas se resuelve cada accion: si la corrida se
        # corta, lo ya obtenido queda publicado igual.
        _guardar_avance(resultados, previo_por_ticker, inicio)

    # Cerrar el browser de Playwright limpiamente
    try:
        await bcs._stop()
    except Exception:
        pass

    try:
        _guardar_respaldo_divs(respaldo_divs)
    except Exception as e:
        log.warning(f"No se pudo guardar el respaldo de dividendos: {e}")
    if n_divs_respaldo:
        log.warning(f"{n_divs_respaldo} accion(es) usaron dividendos del respaldo.")

    if n_preservadas:
        log.warning(f"{n_preservadas} accion(es) conservaron su ultimo dato bueno por captcha BCS.")

    # Guardado final, por el mismo camino atomico que los parciales
    _guardar_avance(resultados, previo_por_ticker, inicio, final=True)
    _dur = (datetime.now() - inicio).total_seconds()

    log.info(f"OK: {len(resultados)} acciones procesadas en {_dur:.1f}s")
    log.info(f"JSON guardado en: {JSON_PATH}")

    # Resumen visual
    log.info("")
    log.info("RESUMEN:")
    log.info(f"{'Ticker':<12} {'Sector':<16} {'Precio CLP':>12} {'DY 3y':>8} {'Status':<20}")
    log.info("-" * 75)
    for r in resultados:
        if r.get("error"):
            log.info(f"{r['ticker']:<12} {r.get('sector', 'N/A'):<16} {'ERROR':>12} {'-':>8} {r['error'][:30]:<20}")
            continue
        precio = r.get("precio_actual_clp") or 0
        dy_str = f"{r['dy']['dy_pct']:.2f}%" if r.get("dy") and r["dy"].get("dy_pct") else "N/A"
        status = r.get("evaluacion", {}).get("status", "N/A") if r.get("evaluacion") else "N/A"
        emoji = r.get("evaluacion", {}).get("emoji", "") if r.get("evaluacion") else ""
        log.info(f"{r['ticker']:<12} {r.get('sector', 'N/A'):<16} ${precio:>10,.0f} {dy_str:>8} {emoji} {status}")

    log.info("")
    log.info(f"Listo. JSON: {JSON_PATH}")


if __name__ == "__main__":
    asyncio.run(main())
