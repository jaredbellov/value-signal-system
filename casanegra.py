# -*- coding: utf-8 -*-
"""
LENTE CASANEGRA
===============
Lo que Tomas Casanegra dice que mira antes de invertir en una accion, aplicado
a las listas de Value Signal, mas un termometro del mercado chileno con su
lectura de fin de 2026. Fuentes: 7 entrevistas y webinars de Casanegra que Jared
entrego el 24-12-2026 (las otras 2 del paquete no son de el: una es de Gregorio
Hernandez y otra un modulo de curso sobre Lipigas).

Ideas que se calculan (con la transcripcion de origen):
  1. Grafico amigo: utilidad acumulada contra flujo de caja libre acumulado. En
     la vida de un negocio deben converger; si la brecha crece ano a ano es el
     patron La Polar. ("Que mira...", "QUE VER...", "Estrategia...")
  2. Dividendo pagado con caja libre y no con deuda. ("Que mira...",
     "Estrategia...")
  3. Negocio liviano: poco CAPEX para seguir andando. ("Estrategia...", "QUE VER")
  4. Activos de papel: plusvalia + impuestos diferidos contra el patrimonio.
     ("Estrategia...": "ando buscando razones para decir que no")
  5. Capital de trabajo: cuentas por cobrar e inventario no deben crecer mas
     que las ventas. ("QUE VER...")
  6. Retorno que compras = ROE / (bolsa/libro). ("Peras y Finanzas")
  7. Retorno esperado sin vender = DY + crecimiento (R = D/P + G). El
     crecimiento sostenible es ROE x (1 - payout), con tope. ("Que mira...",
     "QUE VER...", "Lecciones 2026")
  Ademas: PER con utilidad promedio de 5 anos (nunca la de un ano), dilucion
  (el "denominador"), tipo de negocio y el termometro del mercado.

Solo calcula y escribe casanegra.json. No toca acciones_chilenas.json ni
acciones_usa_data.json, no compra ni envia avisos.

Uso:
  python casanegra.py            # con red: CMF (Chile), Yahoo (USA y mercado)
  python casanegra.py --sin-red  # solo con los JSON del repo
"""
import json
import math
import os
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent
SALIDA = REPO / "casanegra.json"

R_EXIGIDO = 10.0      # % nominal: vara de retorno (equivale a ~7% real que cita Casanegra)
G_TOPE = 6.0          # % crecimiento perpetuo maximo: nadie crece mas que la economia para siempre
CAJA_OK, CAJA_MID = 0.7, 0.4
DIV_OK, DIV_MID = 1.0, 0.8
CAPEX_OK, CAPEX_MID = 40.0, 70.0
PAPEL_OK, PAPEL_MID = 30.0, 60.0
CT_OK, CT_MID = 10.0, 25.0
RC_OK, RC_MID = 10.0, 7.0
RE_OK, RE_MID = 10.0, 8.0

# Holdings: su caja llega como dividendos de filiales, que la linea "operaciones"
# de la CMF deja fuera (hallazgo del 12-12-2026, ver memoria del canal).
HOLDINGS = {"QUINENCO", "TRICAHUE"}

PASA, REPAROS, DESCARTADA, SD = "Pasa el filtro", "Con reparos", "Descartada", "Sin datos"

FUENTES = {
    "mira": "\u00bfQu\u00e9 mira Tom\u00e1s Casanegra antes de invertir en una acci\u00f3n? (webinar Patrimore)",
    "estrategia": "La estrategia para construir patrimonio que pocos tienen paciencia de seguir (entrevista)",
    "peras": "EP 33 \u00b7 As\u00ed invierte un experto (Peras y Finanzas)",
    "quever": "\u00bfQu\u00e9 ver para evaluar una acci\u00f3n? (webinar Patrimore)",
    "pausa": "Tom\u00e1s Casanegra y 2027: las empresas est\u00e1n haciendo la pega (dic 2026)",
    "lecciones": "Lecciones 2026: \u00bfqu\u00e9 esperar de los mercados en 2027? (webinar Patrimore, dic 2026)",
    "mente": "Value investing con Tom\u00e1s Casanegra (Mente de Inversionista)",
}

# Lo que Casanegra dijo de fin de 2026. Son SUS dichos, citados, no datos medidos.
LECTURA = [
    {"tema": "Chile 2026", "dice": "El IPSA termina 2026 casi donde empez\u00f3, pero las utilidades de las empresas a septiembre van casi 20% arriba del a\u00f1o anterior: las empresas hicieron la pega y el mercado se tom\u00f3 una pausa.", "fuente": "pausa"},
    {"tema": "Valorizaci\u00f3n", "dice": "Hace 20 a\u00f1os el IPSA transaba a 2 a 2,5 veces libro con ROE de 5% a 7%; hoy transa a 1,2 a 1,3 veces con ROE cerca de 10%.", "fuente": "pausa"},
    {"tema": "Recesi\u00f3n de actividad", "dice": "La miner\u00eda produce 7% menos pero vende el cobre 35% m\u00e1s caro: el PIB mide actividad, no plata. Chile pasa por primera vez los 400 mil millones de d\u00f3lares.", "fuente": "lecciones"},
    {"tema": "Inteligencia artificial", "dice": "Lo pone en el canasto de \u201cmuy complicado\u201d. Toda innovaci\u00f3n se pasa de rosca, el que invierte el CAPEX suele perder, y la IA no es ventaja competitiva si todos la usan.", "fuente": "pausa"},
    {"tema": "D\u00f3nde mirar", "dice": "La empresa buena de la industria fome, no la empresa mala de la industria caliente. En Chile solo ve crecimiento confiable en la industria financiera (bancos, seguros).", "fuente": "pausa"},
    {"tema": "AFP", "dice": "Negocio de crecimiento vegetativo; la reforma libera encaje (entiende que 20% por a\u00f1o desde 2027), lo que deja el mismo negocio con menos capital. Habr\u00e1 m\u00e1s competencia.", "fuente": "lecciones"},
    {"tema": "Retail y malls", "dice": "Mirar Per\u00fa y Colombia: Ripley gana m\u00e1s en Per\u00fa que en Chile y Falabella al menos un tercio. Los malls se sienten caros por m\u00faltiplos.", "fuente": "lecciones"},
    {"tema": "Bancos", "dice": "El spread mejora con tasas m\u00e1s altas; la banca es donde en Chile se puede apostar al crecimiento con confianza.", "fuente": "lecciones"},
    {"tema": "Dividendos", "dice": "El mejor detector del dividendo es el ROE, porque trae el crecimiento. M\u00e1s que el yield de hoy, importa cu\u00e1nto crece.", "fuente": "lecciones"},
    {"tema": "Concentraci\u00f3n", "dice": "Seg\u00fan el informe S\u00edntesis de la Bolsa de Santiago, las 10 acciones m\u00e1s transadas mueven el 99% de los montos y son el 50% del valor bursátil.", "fuente": "lecciones"},
]

# Tipo de negocio segun lo que Casanegra dice que le gusta y no le gusta.
# Es una lectura del sector (inferida), no un dato de la empresa.
TIPO_SECTOR = {
    "AFP": ("Buen negocio para el m\u00e9todo", "Ingresos recurrentes y poco capital; crecimiento vegetativo. La reforma de pensiones libera encaje desde 2027. Su utilidad supera al FCF por la rentabilidad del encaje, que no pasa por caja."),
    "BANCO": ("Buen negocio para el m\u00e9todo", "Gana con sus pasivos; en Chile el peor banco no pierde plata. La industria con el crecimiento m\u00e1s confiable para el m\u00e9todo."),
    "SEGUROS": ("Buen negocio para el m\u00e9todo", "Cobra por adelantado y presta el servicio despu\u00e9s: el float es un buen negocio."),
    "ELECTRICA": ("Regulado e intensivo en capital", "Ingresos estables, pero revisa cu\u00e1nto CAPEX necesita para seguir andando."),
    "SANITARIA": ("Regulado e intensivo en capital", "Ingresos estables, pero revisa cu\u00e1nto CAPEX necesita para seguir andando."),
    "GAS": ("Recurrente", "Industria consolidada; mira qu\u00e9 hace frente a la transici\u00f3n energ\u00e9tica y sus compras en Per\u00fa y Colombia."),
    "CONCESION": ("Recurrente", "Ingresos de concesi\u00f3n: mira el plazo y la renovaci\u00f3n."),
    "INMOBILIARIO": ("Activos reales, m\u00faltiplos exigentes", "Para malls el margen EBITDA enga\u00f1a: lo que pesa son la inversi\u00f3n y los intereses. Mira la exposici\u00f3n a Per\u00fa y Colombia."),
    "FERTILIZANTES": ("C\u00edclico", "El m\u00e9todo evita las c\u00edclicas de commodities: el momento del ciclo es dif\u00edcil y en los a\u00f1os malos llegan los aumentos de capital."),
    "QUIMICA": ("Industrial", "Revisa si la utilidad depende del ciclo y si el capital de trabajo acompa\u00f1a a las ventas."),
    "HOLDING": ("Descuento holding", "El m\u00e9todo no lo compra como arbitraje: los aumentos de capital en las filiales suelen comerse el descuento."),
    "EMBOTELLADORA": ("Consumo masivo", "Negocio estable; revisa CAPEX y capital de trabajo."),
}


# ---------------------------------------------------------------- utilidades
def _num(v, d=1):
    if v is None:
        return "s/d"
    return ("%.*f" % (d, float(v))).replace(".", ",")


def _ok(v):
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v)


def _crit(titulo, estado, detalle, valor=None, nota=None, critico=False):
    return {"titulo": titulo, "estado": estado, "detalle": detalle,
            "valor": None if valor is None else round(float(valor), 4),
            "nota": nota, "critico": critico}


def _sd(titulo, detalle, critico=False):
    return _crit(titulo, "sin_datos", detalle, critico=critico)


def _nivel(v, ok, mid, mayor_mejor=True):
    if mayor_mejor:
        return "ok" if v >= ok else ("mid" if v >= mid else "falla")
    return "ok" if v <= ok else ("mid" if v <= mid else "falla")


def veredicto(criterios):
    est = [c["estado"] for c in criterios.values()]
    con_dato = [e for e in est if e != "sin_datos"]
    if len(con_dato) < 3:
        return SD
    if any(c["critico"] and c["estado"] == "falla" for c in criterios.values()):
        return DESCARTADA
    fallas = con_dato.count("falla")
    oks = con_dato.count("ok")
    if fallas == 0 and oks >= len(con_dato) - 1:
        return PASA
    return REPAROS


def _media(xs):
    xs = [x for x in xs if _ok(x)]
    return sum(xs) / len(xs) if xs else None


# ---------------------------------------------------------------- criterios comunes
def c_grafico_amigo(anos, util, fcf, es_afp=False, inmob=False, ocf=None):
    """util/fcf/ocf: listas alineadas por ano (misma unidad). Si la caja libre
    queda bajo la utilidad pero el flujo operacional si la acompana, la brecha
    es CAPEX (eso lo mide otro criterio) y no utilidades que no se cobran."""
    pares = [(a, u, f) for a, u, f in zip(anos, util, fcf) if _ok(u) and _ok(f)]
    t = "Gr\u00e1fico amigo: la caja acompa\u00f1a a la utilidad"
    if len(pares) < 3:
        return _sd(t, "menos de 3 a\u00f1os con utilidad y flujo", critico=True), None
    cu = cf = 0.0
    serie = []
    for a, u, f in pares:
        cu += u
        cf += f
        serie.append({"ano": a, "utilidad_acum": cu, "fcf_acum": cf})
    if cu <= 0:
        c = _crit(t, "mid", "utilidad acumulada no positiva en %d a\u00f1os: el negocio no gan\u00f3 plata en el per\u00edodo" % len(pares),
                  None, critico=True)
        return c, serie
    ratio = cf / cu
    brechas = [s["utilidad_acum"] - s["fcf_acum"] for s in serie]
    crece = len(brechas) >= 3 and all(brechas[i] > brechas[i - 1] > 0 for i in range(len(brechas) - 2, len(brechas)))
    estado = _nivel(ratio, CAJA_OK, CAJA_MID)
    ocf_ratio = None
    if ocf:
        po = [o for (a_, u_, f_), o in zip([(a, u, f) for a, u, f in zip(anos, util, fcf)], ocf)
              if _ok(u_) and _ok(f_) and _ok(o)]
        if len(po) == len(pares):
            ocf_ratio = sum(po) / cu
    det = "FCF acumulado %sx la utilidad acumulada de %d a\u00f1os (%s a %s)" % (
        _num(ratio, 2), len(pares), pares[0][0], pares[-1][0])
    nota = None
    if ocf_ratio is not None and ocf_ratio >= 1.0 and estado != "ok":
        estado = "mid"
        nota = ("El flujo operacional s\u00ed acompa\u00f1a a la utilidad (%sx): la brecha la abre el CAPEX, "
                "no utilidades que no se cobran." % _num(ocf_ratio, 2))
    elif crece and ratio < CAJA_OK:
        estado = "falla"
        nota = "La brecha entre utilidad y caja crece a\u00f1o a a\u00f1o: es el patr\u00f3n La Polar que Casanegra ense\u00f1a a detectar."
    elif crece:
        nota = "La brecha entre utilidad y caja creci\u00f3 los \u00faltimos a\u00f1os: vigilar."
    if inmob and estado != "ok":
        nota = (nota + " " if nota else "") + "En inmobiliarias parte de la utilidad es revalorizaci\u00f3n de propiedades, que no es caja: Casanegra dir\u00eda que esa utilidad es una opini\u00f3n."
    if es_afp and estado != "ok":
        estado = "mid"
        nota = "En una AFP la utilidad incluye la rentabilidad del encaje, que no pasa por caja (Casanegra lo explica con Habitat)."
    return _crit(t, estado, det, ratio, nota, critico=True), serie


def c_dividendo(div_total, fcf_total, anos_txt):
    t = "Dividendo pagado con caja libre, no con deuda"
    if not _ok(div_total) or div_total <= 0:
        return _sd(t, "sin dividendos registrados en los a\u00f1os con flujo", critico=True)
    if not _ok(fcf_total):
        return _sd(t, "sin flujo de caja libre en esos a\u00f1os", critico=True)
    cob = fcf_total / div_total
    if fcf_total <= 0:
        return _crit(t, "falla", "pag\u00f3 dividendos con flujo de caja libre negativo (%s)" % anos_txt, cob, critico=True)
    return _crit(t, _nivel(cob, DIV_OK, DIV_MID),
                 "el FCF cubre %sx los dividendos pagados (%s)" % (_num(cob, 2), anos_txt), cob,
                 None if cob >= DIV_OK else "Parte del dividendo sali\u00f3 de deuda o de la caja acumulada.",
                 critico=True)


def c_capex(capex_total, flujo_op_total, proxy=False):
    t = "Negocio liviano: poco CAPEX"
    if not _ok(capex_total) or not _ok(flujo_op_total) or flujo_op_total <= 0:
        return _sd(t, "flujo operacional acumulado no positivo o sin dato")
    pct = max(0.0, capex_total) / flujo_op_total * 100
    det = "%s el %s%% del flujo operacional" % ("la inversi\u00f3n neta se lleva" if proxy else "el CAPEX se lleva", _num(pct, 0))
    nota = "Aproximado con todo el flujo de inversi\u00f3n (incluye compras de empresas e inversiones financieras)." if proxy else None
    return _crit(t, _nivel(pct, CAPEX_OK, CAPEX_MID, False), det, pct, nota)


def c_papel(plusvalia, imp_dif, patrimonio, periodo):
    t = "Activos de papel bajo control"
    if not _ok(patrimonio) or patrimonio <= 0:
        return _sd(t, "sin patrimonio positivo", critico=True)
    if plusvalia is None and imp_dif is None:
        return _crit(t, "ok", "no informa plusval\u00eda ni activos por impuestos diferidos (%s)" % periodo, 0.0, critico=True)
    papel = (plusvalia or 0.0) + (imp_dif or 0.0)
    pct = papel / patrimonio * 100
    return _crit(t, _nivel(pct, PAPEL_OK, PAPEL_MID, False),
                 "plusval\u00eda + impuestos diferidos = %s%% del patrimonio (%s)" % (_num(pct, 0), periodo), pct,
                 "Casanegra descarta cuando los activos que no se pueden cobrar se comen el patrimonio." if pct > PAPEL_OK else None,
                 critico=True)


def c_capital_trabajo(ct0, ct1, v0, v1, periodo):
    t = "Cuentas por cobrar e inventario acompa\u00f1an a las ventas"
    if not all(_ok(x) for x in (ct0, ct1, v0, v1)) or ct0 <= 0 or v0 <= 0:
        return _sd(t, "sin cuentas por cobrar, inventario o ventas comparables")
    g_ct = (ct1 / ct0 - 1) * 100
    g_v = (v1 / v0 - 1) * 100
    exceso = g_ct - g_v
    return _crit(t, _nivel(exceso, CT_OK, CT_MID, False),
                 "cobrar + inventario %s%% contra ventas %s%% (%s)" % (_fsign(g_ct), _fsign(g_v), periodo), exceso,
                 "Si lo que falta cobrar crece mucho m\u00e1s que lo que se vende, parte de la utilidad puede no llegar a caja." if exceso > CT_OK else None)


def _fsign(v):
    return ("+" if v >= 0 else "") + _num(v, 0)


def c_retorno_compras(roe_pct, pb, nota=None):
    t = "Retorno que compras (ROE \u00f7 bolsa/libro)"
    if not _ok(roe_pct) or not _ok(pb) or pb <= 0:
        return _sd(t, "sin ROE o sin bolsa/libro")
    rc = roe_pct / pb
    return _crit(t, _nivel(rc, RC_OK, RC_MID),
                 "ROE %s%% a %sx libro = %s%% sobre lo que pagas" % (_num(roe_pct), _num(pb, 2), _num(rc)), rc, nota)


def c_retorno_esperado(dy_pct, g_pct, detalle_g):
    t = "Retorno esperado sin vender (dividendo + crecimiento)"
    if not _ok(dy_pct) or not _ok(g_pct):
        return _sd(t, "sin dividend yield o sin crecimiento estimable")
    r = dy_pct + g_pct
    return _crit(t, _nivel(r, RE_OK, RE_MID),
                 "DY %s%% + crecimiento %s%% = %s%% al a\u00f1o (vara %s%%)" % (
                     _num(dy_pct, 2), _num(g_pct), _num(r), _num(R_EXIGIDO, 0)),
                 r, detalle_g)


def g_sostenible(roe_pct, payout):
    if not _ok(roe_pct) or not _ok(payout):
        return None, None
    p = max(0.0, min(1.0, payout))
    g = roe_pct * (1 - p)
    return max(0.0, min(G_TOPE, g)), g


def cagr_bpa(serie):
    """Crecimiento anual compuesto del BPA (%) entre el primer y el ultimo ano con dato.
    serie: lista de (ano, bpa). Devuelve dict o None si no hay dos anos."""
    pts = sorted((int(y), float(b)) for y, b in serie if _ok(b))
    if len(pts) < 2:
        return None
    (y0, b0), (y1, b1) = pts[0], pts[-1]
    n = y1 - y0
    if n <= 0:
        return None
    if b0 > 0 and b1 > 0:
        c = ((b1 / b0) ** (1.0 / n) - 1) * 100
    elif b1 <= 0:
        c = -100.0   # termina con perdida: no hay crecimiento que proyectar
    else:
        c = None     # parte de perdida y termina con utilidad: la tasa no es comparable
    return {"cagr": c, "desde": y0, "hasta": y1, "bpa_desde": b0, "bpa_hasta": b1}


def g_con_bpa(g_sost, g_bruto, cb):
    """g usado = el menor entre el crecimiento sostenible (ya con tope) y el CAGR real del BPA (piso 0%)."""
    if g_sost is None:
        return None, None, None
    if not cb or cb.get("cagr") is None:
        return g_sost, None, "sostenible"
    g_bpa = max(0.0, cb["cagr"])
    if g_bpa < g_sost:
        return g_bpa, g_bpa, "bpa"
    return g_sost, g_bpa, "sostenible"


def texto_g(g, g_sost, g_bruto, cb, usado):
    if g is None:
        return ""
    base = "sostenible %s%%" % _num(g_sost)
    if g_bruto is not None and g_bruto > G_TOPE:
        base += " (%s%% con tope %s%%)" % (_num(g_bruto), _num(G_TOPE, 0))
    if not cb or cb.get("cagr") is None:
        return " Se usa el sostenible: el BPA no tiene dos a\u00f1os comparables."
    real = "BPA real %s%% al a\u00f1o (%s a %s)" % (_num(cb["cagr"]) if cb["cagr"] > -100 else "con p\u00e9rdida", cb["desde"], cb["hasta"])
    if usado == "bpa":
        return " Se usa el menor entre %s y %s: %s%%, porque la utilidad por acci\u00f3n no ha crecido a ese ritmo." % (base, real, _num(g))
    return " Se usa el sostenible (%s), porque el BPA real (%s) creci\u00f3 igual o m\u00e1s." % (base, real)


def tipo_negocio(sector):
    s = (sector or "").upper()
    for k, (cat, txt) in TIPO_SECTOR.items():
        if k in s:
            return {"categoria": cat, "texto": txt, "inferido": True}
    return None


# ---------------------------------------------------------------- Chile
def lente_chile(a, cmf_extra=None, ajustado=False):
    flujos = sorted([r for r in (a.get("flujos_5y") or []) if r.get("ano")], key=lambda r: r["ano"])
    anos = [r["ano"] for r in flujos]
    util = [r.get("utilidad") for r in flujos]
    fcf = [r.get("fcf") for r in flujos]
    sector = (a.get("sector") or "").upper()
    es_afp = "AFP" in sector
    es_fin = es_afp or "BANCO" in sector or "SEGURO" in sector
    crit = {}

    crit["caja"], serie = c_grafico_amigo(anos, util, fcf, es_afp, "INMOBILIARIO" in sector,
                                         [r.get("flujo_op") for r in flujos])
    es_holding = a.get("ticker") in HOLDINGS or "HOLDING" in sector
    nota_hold = ("Es un holding: su caja llega como dividendos de las filiales y el flujo que usa Value Signal "
                 "(l\u00ednea \u201coperaciones\u201d de la CMF) los deja fuera. No se usa para descartar.")

    # dividendos (CLP por accion, del calculo de DY) x acciones -> miles de CLP
    n = a.get("n_acciones")
    det = ((a.get("dy") or {}).get("anos_detalle") or {})
    por_ano = {r["ano"]: r for r in flujos}
    anos_div = sorted(int(y) for y in det if int(y) in por_ano and _ok(por_ano[int(y)].get("fcf")))
    div_tot = fcf_tot = None
    if n and anos_div:
        div_tot = sum(float(det[str(y)]) for y in anos_div) * n / 1000.0
        fcf_tot = sum(por_ano[y]["fcf"] for y in anos_div)
        crit["dividendo"] = c_dividendo(div_tot, fcf_tot, "%s a %s, aprox." % (anos_div[0], anos_div[-1]))
    else:
        crit["dividendo"] = c_dividendo(None, None, "")
    if es_holding and ajustado:
        nota_h2 = ("Holding: se usa el flujo total de operaci\u00f3n, que incluye los dividendos que recibe "
                   "de sus filiales, menos intereses.")
        for k in ("caja", "dividendo"):
            crit[k]["nota"] = nota_h2
    elif es_holding:
        for k in ("caja", "dividendo"):
            c = crit[k]
            c["critico"] = False
            if c["estado"] == "falla":
                c["estado"] = "mid"
            c["nota"] = nota_hold

    op_tot = sum(r["flujo_op"] for r in flujos if _ok(r.get("flujo_op")) and _ok(r.get("flujo_inv")))
    inv_tot = sum(-r["flujo_inv"] for r in flujos if _ok(r.get("flujo_op")) and _ok(r.get("flujo_inv")))
    crit["capex"] = c_capex(inv_tot, op_tot, proxy=True) if not es_fin else _sd(
        "Negocio liviano: poco CAPEX", "en financieras el flujo de inversi\u00f3n mezcla las inversiones del giro")

    ce = cmf_extra or {}
    crit["papel"] = c_papel(ce.get("plusvalia"), ce.get("imp_diferidos"), ce.get("patrimonio"),
                            ce.get("periodo") or "") if ce else _sd(
        "Activos de papel bajo control", "sin el balance detallado de la CMF" + (" (AFP: no est\u00e1 en el archivo CMF)" if es_afp else ""),
        critico=True)
    if es_fin:
        crit["capital_trabajo"] = _sd("Cuentas por cobrar e inventario acompa\u00f1an a las ventas",
                                      "no aplica a financieras")
    else:
        crit["capital_trabajo"] = c_capital_trabajo(ce.get("ct_ant"), ce.get("ct"), ce.get("ventas_ant"),
                                                    ce.get("ventas"), ce.get("periodo_ct") or "")

    # rentabilidad y precio
    roes = [r["utilidad"] / r["patrimonio"] * 100 for r in flujos
            if _ok(r.get("utilidad")) and _ok(r.get("patrimonio")) and r["patrimonio"] > 0]
    roe_prom = _media(roes)
    precio = a.get("precio_actual_clp")
    pat = next((r["patrimonio"] for r in reversed(flujos) if _ok(r.get("patrimonio")) and r["patrimonio"] > 0), None)
    cap = precio * n if (precio and n) else None
    pb = cap / (pat * 1000.0) if (cap and pat) else None
    nota_rc = "En un holding el libro mezcla filiales a costo: Casanegra mira el valor de lo que hay debajo." if "HOLDING" in sector else None
    crit["retorno_compras"] = c_retorno_compras(roe_prom, pb, nota_rc)

    bpas = [b.get("bpa") for b in (a.get("bpa_5y") or [])]
    bpa_prom = _media(bpas)
    dps = (a.get("dy") or {}).get("promedio_anual")
    payout = (dps / bpa_prom) if (_ok(dps) and _ok(bpa_prom) and bpa_prom > 0) else None
    g_sost, g_bruto = g_sostenible(roe_prom, payout)
    cb = cagr_bpa([(b.get("ano"), b.get("bpa")) for b in (a.get("bpa_5y") or [])])
    g, g_bpa, g_usado = g_con_bpa(g_sost, g_bruto, cb)
    det_g = None
    if g is not None:
        det_g = "Crecimiento sostenible = ROE promedio %s%% x (1 - payout %s%%) = %s%%%s." % (
            _num(roe_prom), _num(payout * 100, 0), _num(g_bruto),
            (", con tope %s%%" % _num(G_TOPE, 0)) if g_bruto > G_TOPE else "") + texto_g(g, g_sost, g_bruto, cb, g_usado)
        if es_afp:
            det_g += " Casanegra ve a las AFP con crecimiento vegetativo (cercano a 0%): con g = 0 el retorno ser\u00eda el puro dividendo."
    crit["retorno_esperado"] = c_retorno_esperado((a.get("dy") or {}).get("dy_pct"), g, det_g)

    per_norm = (precio / bpa_prom) if (precio and _ok(bpa_prom) and bpa_prom > 0) else None
    out = {
        "veredicto": veredicto(crit),
        "criterios": crit,
        "datos": {
            "roe_prom_pct": _r(roe_prom), "pb": _r(pb, 2), "payout_pct": _r(payout * 100 if payout is not None else None),
            "g_pct": _r(g), "per_1_ano": a.get("per"), "per_bpa_ano": a.get("per_bpa_ano"),
            "per_normalizado": _r(per_norm), "bpa_prom": _r(bpa_prom, 2), "capitalizacion_clp": cap,
            "intereses_pagados_pct_fcf": ce.get("intereses_pct_fcf"),
            "flujo": "tras intereses" if ajustado else "antes de intereses (sin ajuste disponible)",
        },
        "grafico_amigo": [{"ano": s["ano"], "u": _r(s["utilidad_acum"] / 1e6, 2), "f": _r(s["fcf_acum"] / 1e6, 2)}
                          for s in (serie or [])],
        "grafico_unidad": "miles de millones de CLP, acumulado",
        # valores con que se calculan los indicadores (para "Como se calcula")
        "tabla": [{"ano": r["ano"], "utilidad": r.get("utilidad"), "flujo_op": r.get("flujo_op"), "flujo_inv": r.get("flujo_inv"),
                   "fcf_antes": r.get("fcf_antes_intereses", r.get("fcf")), "fcf": r.get("fcf"), "patrimonio": r.get("patrimonio"),
                   "roe": _r(r["utilidad"] / r["patrimonio"] * 100) if (_ok(r.get("utilidad")) and _ok(r.get("patrimonio")) and r["patrimonio"] > 0) else None,
                   "bpa": next((b.get("bpa") for b in (a.get("bpa_5y") or []) if b.get("ano") == r["ano"]), None),
                   "dps": (float(det[str(r["ano"])]) if str(r["ano"]) in det else None),
                   "moneda_origen": r.get("moneda_origen"), "tc": r.get("tc")} for r in flujos],
        "tabla_unidad": "miles de CLP (empresas que reportan en d\u00f3lares, convertidas al d\u00f3lar de diciembre de cada a\u00f1o)",
        "calc": {"div_tot": div_tot, "fcf_tot_div": fcf_tot, "anos_div": anos_div, "op_tot": op_tot, "inv_tot": inv_tot,
                 "roe_prom": _r(roe_prom, 2), "pb": _r(pb, 3), "capitalizacion": cap, "patrimonio": pat, "precio": precio,
                 "n_acciones": n, "dy": (a.get("dy") or {}).get("dy_pct"), "dps_prom": dps, "bpa_prom": _r(bpa_prom, 2),
                 "payout": _r(payout, 4) if payout is not None else None, "g_bruto": _r(g_bruto, 2), "g": _r(g, 2),
                 "g_sost": _r(g_sost, 2), "g_bpa": _r(g_bpa, 2), "g_usado": g_usado, "cagr_bpa": cb},
        "tipo": tipo_negocio(a.get("sector")),
        "fuente": "CMF (flujos %s) y precio de cierre%s" % (
            ("%s-%s" % (anos[0], anos[-1])) if anos else "s/d",
            ("; balance CMF %s" % ce["periodo"]) if ce.get("periodo") else ""),
    }
    return out


def _r(v, d=1):
    return round(float(v), d) if _ok(v) else None


# ---------------------------------------------------------------- CMF (balance detallado)
def cmf_detalle(tickers):
    """Plusvalia, impuestos diferidos, capital de trabajo, ventas e intereses
    pagados desde la descarga abierta de la CMF (misma fuente que cmf_nube)."""
    import cmf_nube as cn
    out, utilidades_9m = {}, {}
    try:
        periodo = cn.ultimo_trimestre()
    except Exception as e:
        print("CMF: sin trimestre (%s)" % type(e).__name__)
        return out, None
    aa, mm = int(periodo[:4]), periodo[4:]
    ant = "%d%s" % (aa - 1, mm)
    dic = "%d12" % (aa if mm == "12" else aa - 1)
    print("CMF detalle: periodo %s, comparado con %s; anual %s" % (periodo, ant, dic))

    def cuentas_x(c):
        v = cn._v
        ESF, ER, EF = cn.ESF, cn.ER, cn.EF
        cxc = v(c, ESF, "Deudores comerciales y otras cuentas por cobrar corrientes")
        inv = v(c, ESF, "Inventarios corrientes", "Inventarios")
        return {
            "plusvalia": v(c, ESF, "Plusval\u00eda"),
            "imp_diferidos": v(c, ESF, "Activos por impuestos diferidos"),
            "patrimonio": v(c, ESF, "Patrimonio total"),
            "ct": (cxc or 0.0) + (inv or 0.0) if (cxc is not None or inv is not None) else None,
            "ventas": v(c, ER, "Ingresos de actividades ordinarias"),
            "utilidad": v(c, ER, "Ganancia (p\u00e9rdida), atribuible a los propietarios de la controladora", "Ganancia (p\u00e9rdida)"),
            "intereses": _intereses(c, EF),
            "pasivos": v(c, ESF, "Total de pasivos"), "activos": v(c, ESF, "Total de activos"),
            "act_corr": v(c, ESF, "Activos corrientes totales"), "pas_corr": v(c, ESF, "Pasivos corrientes totales"),
            "flujo_op": v(c, EF, "Flujos de efectivo netos procedentes de (utilizados en) operaciones",
                          "Flujos de efectivo netos procedentes de (utilizados en) actividades de operaci\u00f3n"),
            "flujo_inv": v(c, EF, "Flujos de efectivo netos procedentes de (utilizados en) actividades de inversi\u00f3n"),
        }

    filas_p = cn.filas_periodo(periodo)
    filas_a = cn.filas_periodo(ant)
    filas_d = filas_p if dic == periodo else cn.filas_periodo(dic)
    for t in tickers:
        rut = cn.RUTS.get(t)
        if not rut:
            continue
        try:
            c1, m1 = cn.empresa(filas_p, rut)
            c0, _ = cn.empresa(filas_a, rut)
            cd, _ = cn.empresa(filas_d, rut) if filas_d is not filas_p else (c1, m1)
            if not m1:
                continue
            k1, k0, kd = cuentas_x(c1), cuentas_x(c0), cuentas_x(cd)
            r = {
                "periodo": "%s/%s" % (mm, aa), "moneda": m1["moneda"],
                "plusvalia": k1["plusvalia"], "imp_diferidos": k1["imp_diferidos"], "patrimonio": k1["patrimonio"],
                "ct": k1["ct"], "ct_ant": k0["ct"], "ventas": k1["ventas"], "ventas_ant": k0["ventas"],
                "periodo_ct": "%s/%s contra %s/%s" % (mm, aa, mm, aa - 1),
                "pasivos": k1["pasivos"], "activos": k1["activos"], "act_corr": k1["act_corr"], "pas_corr": k1["pas_corr"],
                # utilidad 12 meses = acumulado del periodo + ano anterior completo - acumulado del ano anterior
                "util_per": k1["utilidad"], "util_per_ant": k0["utilidad"], "util_anual": kd["utilidad"],
                "periodo_anual": dic,
            }
            if _ok(kd["intereses"]) and _ok(kd["flujo_op"]) and _ok(kd["flujo_inv"]):
                fcf = kd["flujo_op"] + kd["flujo_inv"]
                if fcf > 0:
                    r["intereses_pct_fcf"] = round(abs(kd["intereses"]) / fcf * 100, 1)
            out[t] = r
            utilidades_9m[t] = {"u1": k1["utilidad"], "u0": k0["utilidad"], "moneda": m1["moneda"]}
        except Exception as e:
            print("  %s: detalle CMF fallo (%s: %s)" % (t, type(e).__name__, e))
    return out, {"periodo": "%s/%s" % (mm, aa), "comparado": "%s/%d" % (mm, aa - 1), "empresas": utilidades_9m}


def _intereses(c, reportes):
    """Suma 'Intereses pagados' en cualquier seccion del estado de flujo."""
    import cmf_nube as cn
    tot, hay = 0.0, False
    for (rep, cuenta), v in c.items():
        if rep in reportes and cuenta.startswith(cn._norm("Intereses pagados")):
            tot += abs(v)
            hay = True
    return tot if hay else None



# ---------------------------------------------------------------- flujo tras intereses (Casanegra)
def _secciones_ef(filas, rut):
    """Recorre el estado de flujo de una empresa en el orden del archivo CMF y
    separa los intereses pagados y dividendos recibidos por seccion
    (operacion, inversion, financiacion). La seccion se lee del nombre de la
    cuenta si lo dice; si no, del total de seccion que ya paso."""
    import cmf_nube as cn
    N = cn._norm
    T_OPS = N("Flujos de efectivo netos procedentes de (utilizados en) operaciones")
    T_OP = N("Flujos de efectivo netos procedentes de (utilizados en) actividades de operaci\u00f3n")
    T_INV = N("Flujos de efectivo netos procedentes de (utilizados en) actividades de inversi\u00f3n")
    T_FIN = N("Flujos de efectivo netos procedentes de (utilizados en) actividades de financiaci\u00f3n")
    tipo = rep_ef = None
    sec = "op"
    r = {"op_ops": None, "op_total": None, "inv": None, "int": {"op": 0.0, "inv": 0.0, "fin": 0.0},
         "div_rec": {"op": 0.0, "inv": 0.0, "fin": 0.0}, "hay_int": False, "orden_ok": True}
    vistos = []
    for f in filas:
        if f[1] != rut:
            continue
        rep = f[8].strip()
        if rep not in cn.EF:
            continue
        tipo = tipo or f[3]
        rep_ef = rep_ef or rep
        if f[3] != tipo or rep != rep_ef:
            continue
        try:
            v = float(f[6])
        except ValueError:
            continue
        cta = N(f[5])
        if cta == T_OPS and r["op_ops"] is None:
            r["op_ops"] = v; vistos.append("ops")
        elif cta == T_OP and r["op_total"] is None:
            r["op_total"] = v; sec = "inv"; vistos.append("op")
        elif cta == T_INV and r["inv"] is None:
            r["inv"] = v; sec = "fin"; vistos.append("inv")
        elif cta == T_FIN:
            vistos.append("fin")
        elif cta.startswith(N("Intereses pagados")) or cta.startswith(N("Dividendos recibidos")):
            s_ = "op" if "operacion" in cta else "inv" if "inversion" in cta else "fin" if "financiacion" in cta else sec
            k = "int" if cta.startswith(N("Intereses pagados")) else "div_rec"
            r[k][s_] += abs(v)
            if k == "int":
                r["hay_int"] = True
    orden = [x for x in vistos if x in ("op", "inv", "fin")]
    r["orden_ok"] = orden == sorted(orden, key=["op", "inv", "fin"].index)
    r["tipo"], r["reporte"] = tipo, rep_ef
    return r


def flujos_tras_intereses(tickers_anos):
    """{ticker: {ano: {...}}} con el flujo de caja libre que pide Casanegra:
    - empresas: flujo de la operacion (antes de intereses) - TODOS los intereses
      pagados + flujo de inversion;
    - holdings: flujo total de actividades de operacion (incluye dividendos de
      filiales) - intereses pagados fuera de operacion + flujo de inversion.
    Montos en la moneda de origen (pesos o dolares, sin dividir por mil)."""
    import cmf_nube as cn
    out = {}
    anos = sorted({a for v in tickers_anos.values() for a in v})
    for ano in anos:
        try:
            filas = cn.filas_periodo("%d12" % ano)
        except Exception as e:
            print("  CMF %d12 (flujo tras intereses) fallo: %s" % (ano, type(e).__name__))
            continue
        for t, anos_t in tickers_anos.items():
            rut = cn.RUTS.get(t)
            if not rut or ano not in anos_t:
                continue
            try:
                s = _secciones_ef(filas, rut)
            except Exception as e:
                print("  %s %d: secciones fallo (%s)" % (t, ano, type(e).__name__))
                continue
            inv = s["inv"]
            if inv is None:
                continue
            holding = t in HOLDINGS
            fcf = metodo = None
            if holding and s["op_total"] is not None and s["orden_ok"]:
                fcf = s["op_total"] + inv - s["int"]["fin"]
                metodo = "holding: flujo total de operaci\u00f3n - intereses de financiamiento + inversi\u00f3n"
            elif s["op_ops"] is not None:
                fcf = s["op_ops"] - (s["int"]["op"] + s["int"]["inv"] + s["int"]["fin"]) + inv
                metodo = "operaci\u00f3n antes de intereses - intereses pagados + inversi\u00f3n"
            elif s["op_total"] is not None and s["orden_ok"]:
                fcf = s["op_total"] + inv - s["int"]["fin"] - s["int"]["inv"]
                metodo = "flujo total de operaci\u00f3n - intereses fuera de operaci\u00f3n + inversi\u00f3n"
            if fcf is None:
                continue
            base = (s["op_ops"] if s["op_ops"] is not None else s["op_total"])
            out.setdefault(t, {})[ano] = {
                "fcf": fcf, "fcf_base": (base + inv) if base is not None else None,
                "intereses": s["int"], "dividendos_recibidos": s["div_rec"], "metodo": metodo,
                "orden_ok": s["orden_ok"],
            }
            print("  %s %d: base %s -> tras intereses %s | int op/inv/fin %s/%s/%s | div rec op/inv %s/%s | orden %s | %s" % (
                t, ano, _m(out[t][ano]["fcf_base"]), _m(fcf), _m(s["int"]["op"]), _m(s["int"]["inv"]),
                _m(s["int"]["fin"]), _m(s["div_rec"]["op"]), _m(s["div_rec"]["inv"]), s["orden_ok"], metodo), flush=True)
    return out


def _m(v):
    return "s/d" if v is None else "%.0f" % (v / 1e6)


def ajustar_flujos(a, ajuste):
    """Copia de la accion con flujos_5y.fcf tras intereses (miles de CLP
    normalizados, como cmf_nube) y la cobertura de caja recalculada."""
    import copy
    a2 = copy.deepcopy(a)
    if not ajuste:
        return a2, False
    cambio = False
    for r in a2.get("flujos_5y") or []:
        aj = ajuste.get(r.get("ano"))
        if not aj:
            continue
        usd = r.get("moneda_origen") == "USD"
        if usd and not r.get("tc"):
            continue
        f = (r["tc"] if usd else 1.0) / 1000.0
        r["fcf_antes_intereses"] = r.get("fcf")
        r["fcf"] = aj["fcf"] * f
        cambio = True
    if cambio:
        u = fc = 0.0
        n = 0
        for r in a2["flujos_5y"]:
            if _ok(r.get("utilidad")) and _ok(r.get("fcf")):
                u += r["utilidad"]; fc += r["fcf"]; n += 1
        cal = a2.setdefault("calidad", {})
        cal["fcf_cobertura"] = round(fc / u, 2) if (n >= 3 and u > 0) else None
        cal["fcf_anos"] = n
    return a2, cambio


# ---------------------------------------------------------------- lectura de hoy
def _n(v, d=1):
    """Numero con coma decimal."""
    if v is None:
        return "s/d"
    t = ("%." + str(d) + "f") % v
    return t.replace(".", ",")


def _s(v, d=0):
    return ("+" if v is not None and v >= 0 else "") + _n(v, d)


def _mediana(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def lectura_hoy(res_cl, res_us, mercado, usa=None, agregadas=None):
    """Conclusiones de hoy aplicando los patrones de Casanegra a los datos de esta
    corrida. Es la lectura de Value Signal con su metodo, no frases de el.
    28-12-2026 (Jared, "Si, pasala"): usa la lista actual de cada pestana (sin el Pozo,
    con las agregadas) y mide cada accion USA con el indicador de su tipo: dividenderas
    con el retorno esperado Casanegra, growth con sus utilidades (1/PER) contra el bono."""
    t = mercado.get("termometro") or {}
    puntos = []
    sel = _leer("seleccion.json") or {}
    pozo = {tuple(x.split(":", 1)) for x in (sel.get("pozo") or []) if isinstance(x, str) and ":" in x}
    res_cl = {k: l for k, l in res_cl.items() if ("chile", k) not in pozo}
    ag = agregadas or {}
    regs = ag.get("registros") or {}
    tasa0 = (mercado.get("tasa_usa") or {}).get("valor")
    us_items = [(a["ticker"], a, res_us.get(a["ticker"])) for a in (usa or [])]
    us_act = [x for x in us_items if ("usa", x[0]) not in pozo]
    us_act += [(k, dict(regs.get(k) or {}, ticker=k), l) for k, l in (ag.get("usa") or {}).items() if ("usa", k) not in pozo]
    div_us = [_cr(l or {}, "retorno_esperado").get("valor") for k, a, l in us_act if tipo_usa(a) != "growth"]
    div_us = [v for v in div_us if v is not None]
    gro_act = [lente_growth(a, l, tasa0).get("rend_utilidades") for k, a, l in us_act if tipo_usa(a) == "growth"]
    gro_ref = [lente_growth(a, l, tasa0).get("rend_utilidades") for k, a, l in us_items if tipo_usa(a) == "growth"]
    gro_es_ref = not [v for v in gro_act if v is not None]
    gro_vals = [v for v in (gro_ref if gro_es_ref else gro_act) if v is not None]
    med_div_us, med_gro = _mediana(div_us), _mediana(gro_vals)

    def punto(tema, tono, conclusion, datos, metodo):
        puntos.append({"tema": tema, "tono": tono, "conclusion": conclusion, "datos": datos, "metodo": metodo})

    def val(l, k):
        return ((l.get("criterios") or {}).get(k) or {}).get("valor")

    # 1. las empresas hacen la pega?
    ut = t.get("utilidad_trimestre") or t.get("utilidad_anual") or {}
    p12 = t.get("precio_12m_pct")
    m = ut.get("mediana_pct")
    if m is not None and p12 is not None:
        br = m - p12
        per = ut.get("periodo") or ut.get("ano")
        cmp_ = ut.get("comparado") or ((ut.get("ano") or 0) - 1)
        datos = ("Utilidades %s contra %s: mediana %s%%, %s de %s empresas crecieron. Precio en 12 meses: %s%%." % (
            per, cmp_, _s(m), ut.get("crecieron"), ut.get("de"), _s(p12)))
        if br >= 5:
            punto("Empresas contra precio", "pos",
                  "Las empresas ganan m\u00e1s r\u00e1pido de lo que sube su precio: el mercado todav\u00eda no paga el avance.",
                  datos, "La utilidad, no el precio, debe explicar la subida.")
        elif br <= -5:
            punto("Empresas contra precio", "neg",
                  "El precio sube m\u00e1s r\u00e1pido que las utilidades: parte de la subida es expectativa, no resultados.",
                  datos, "La utilidad, no el precio, debe explicar la subida.")
        else:
            punto("Empresas contra precio", "neu",
                  "Precio y utilidades avanzan juntos: el mercado paga lo que las empresas ganan, sin descuento ni euforia.",
                  datos, "La utilidad, no el precio, debe explicar la subida.")

    # 2. valorizacion: retorno que compras
    roe, pb, pn = t.get("roe_pct"), t.get("bolsa_libro"), t.get("per_normalizado")
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    if roe and pb:
        rc = roe / pb
        ey = 100.0 / pn if pn else None
        extra = (" Eso es %s puntos sobre el bono del Tesoro a 10 a\u00f1os (%s%%)." % (_n(rc - tasa), _n(tasa, 2))) if tasa else ""
        datos = "Bolsa/libro %sx, ROE %s%%, PER con utilidad promedio de 5 a\u00f1os %s (rinde %s%% sobre el precio).%s" % (
            _n(pb, 2), _n(roe), _n(pn), _n(ey), extra)
        if rc >= 10:
            punto("Valorizaci\u00f3n Chile", "pos",
                  "Comprar tu lista chilena hoy rinde cerca de %s%% al a\u00f1o sobre lo que pagas: precio razonable tirando a barato." % _n(rc),
                  datos, "ROE dividido por bolsa/libro es el retorno que realmente compras; el PER se mide con 5 a\u00f1os, nunca con uno.")
        elif rc >= 7:
            punto("Valorizaci\u00f3n Chile", "neu",
                  "Comprar tu lista chilena hoy rinde cerca de %s%% al a\u00f1o sobre lo que pagas: precio justo, sin gran margen." % _n(rc),
                  datos, "ROE dividido por bolsa/libro es el retorno que realmente compras; el PER se mide con 5 a\u00f1os, nunca con uno.")
        else:
            punto("Valorizaci\u00f3n Chile", "neg",
                  "Comprar tu lista chilena hoy rinde solo %s%% al a\u00f1o sobre lo que pagas: el precio ya se adelant\u00f3." % _n(rc),
                  datos, "ROE dividido por bolsa/libro es el retorno que realmente compras; el PER se mide con 5 a\u00f1os, nunca con uno.")

    # 3. retorno esperado accion por accion y mejores candidatas
    re_cl = {k: val(l, "retorno_esperado") for k, l in res_cl.items() if val(l, "retorno_esperado") is not None}
    if re_cl:
        n10 = sum(1 for v in re_cl.values() if v >= R_EXIGIDO)
        med = sorted(re_cl.values())[len(re_cl) // 2]
        top = sorted([(k, re_cl[k]) for k, l in res_cl.items() if l.get("veredicto") == "Pasa el filtro" and k in re_cl],
                     key=lambda x: -x[1])[:3]
        datos = "Mediana %s%%." % _n(med) + (
            " Las que pasan el filtro y m\u00e1s ofrecen: %s." % ", ".join("%s (%s%%)" % (k, _n(v)) for k, v in top) if top else "")
        punto("D\u00f3nde est\u00e1 el valor", "pos" if n10 * 2 >= len(re_cl) else "neu",
              "%s de %s acciones de tu lista chilena ofrecen %s%% o m\u00e1s al a\u00f1o entre dividendo y crecimiento." % (
                  n10, len(re_cl), _n(R_EXIGIDO, 0)),
              datos, "Retorno esperado = dividendo de hoy + crecimiento que la empresa financia con lo que retiene.")

    # 4. calidad de las utilidades
    desc = sorted(k for k, l in res_cl.items() if l.get("veredicto") == "Descartada")
    cajas = sorted(v for v in (val(l, "caja") for l in res_cl.values()) if v is not None)
    datos = ("Caja libre tras intereses contra utilidad de 5 a\u00f1os: mediana %sx." % _n(cajas[len(cajas) // 2], 2)) if cajas else ""
    MOTIVO = {"caja": "la caja no acompa\u00f1a a la utilidad", "dividendo": "paga m\u00e1s dividendos que su caja libre",
              "papel": "demasiados activos de papel"}
    if desc:
        det = []
        for k in desc:
            cr = res_cl[k].get("criterios") or {}
            mot = [MOTIVO[x] for x in ("caja", "dividendo", "papel") if (cr.get(x) or {}).get("estado") == "falla" and (cr.get(x) or {}).get("critico")]
            det.append("%s (%s)" % (k, " y ".join(mot) if mot else "falla cr\u00edtica"))
        punto("Calidad de las utilidades", "neg",
              "%s de tu lista chilena no pasa%s la prueba de caja: su utilidad contable vale menos de lo que parece." % (
                  "Una empresa" if len(desc) == 1 else "%d empresas" % len(desc), "" if len(desc) == 1 else "n"),
              "; ".join(det) + ". " + datos,
              "Gr\u00e1fico amigo: la caja debe acompa\u00f1ar a la utilidad, y el dividendo salir de esa caja y no de deuda.")
    elif cajas:
        punto("Calidad de las utilidades", "pos", "Todas tus acciones chilenas convierten su utilidad en caja.",
              datos, "Gr\u00e1fico amigo: la caja debe acompa\u00f1ar a la utilidad.")

    # 5. tasas: acciones contra bono, cada una con el indicador de su tipo
    if tasa:
        med_cl = _mediana(re_cl.values()) if re_cl else None
        ch = (mercado.get("tasa_usa") or {}).get("var_12m_pp")
        ref = " (las de tu Pozo, como referencia)" if gro_es_ref else ""
        datos = "Bono del Tesoro a 10 a\u00f1os: %s%% (%s puntos en 12 meses). Retorno esperado mediano: Chile %s%%, dividenderas de EE. UU. %s%% (%s acciones). Growth de EE. UU.%s: sus utilidades rinden %s%% sobre el precio (1/PER)." % (
            _n(tasa, 2), _s(ch, 2) if ch is not None else "s/d", _n(med_cl), _n(med_div_us), len(div_us), ref, _n(med_gro))
        partes_c = []
        tono = "neu"
        if med_div_us is not None:
            if med_div_us - tasa < 3:
                partes_c.append("Tus dividenderas de EE. UU. ofrecen apenas %s puntos m\u00e1s que un bono sin riesgo: no compensan el riesgo de la acci\u00f3n." % _n(med_div_us - tasa))
                tono = "neg"
            else:
                partes_c.append("Tus dividenderas de EE. UU. pagan %s puntos sobre el bono." % _n(med_div_us - tasa))
        if med_gro is not None:
            partes_c.append("Tus growth%s rinden %s puntos %s el bono en utilidades." % (
                ref, _n(abs(med_gro - tasa)), "bajo" if med_gro < tasa else "sobre"))
            if med_gro < tasa:
                tono = "neg"
        if med_cl is not None:
            partes_c.append("Tu lista chilena ofrece %s puntos m\u00e1s." % _n(med_cl - tasa))
        punto("Tasas", tono, " ".join(partes_c), datos,
              "Comparar lo que rinde la acci\u00f3n con lo que paga una alternativa sin riesgo: las dividenderas con su retorno esperado y las growth con sus utilidades.")

    # 6. IA y CAPEX
    mg = mercado.get("megacaps_usa") or {}
    if mg.get("capex_var_pct") is not None:
        tono = "neg" if mg["capex_var_pct"] > 20 else "neu"
        punto("Inteligencia artificial", tono,
              "Las %s grandes de EE. UU. que sigues gastan %s%% de su flujo operacional en inversi\u00f3n, %s%% %s que el a\u00f1o anterior: esa caja no vuelve al accionista." % (
                  mg.get("empresas"), _n(mg.get("capex_sobre_flujo_op_pct"), 0), _n(abs(mg["capex_var_pct"]), 0),
                  "m\u00e1s" if mg["capex_var_pct"] >= 0 else "menos"),
              ("Como son growth, se miden por sus utilidades: rinden %s%% mediano sobre su precio (1/PER), %s el bono de %s%%." % (
                  _n(_mediana(gro_ref)), "bajo" if (_mediana(gro_ref) or 0) < (tasa or 0) else "sobre", _n(tasa, 2))) if gro_ref and tasa else "",
              "Cuando todos invierten a la vez para no quedarse atr\u00e1s, el retorno de ese capital tiende a bajar.")

    # 7. dolar
    d, ech = mercado.get("dolar") or {}, mercado.get("ipsa") or {}
    if d.get("var_12m_pct") is not None:
        dv = d["var_12m_pct"]
        datos = "D\u00f3lar %s pesos (%s%% en 12 meses). %s: %s%%. Tu lista en pesos: %s%%." % (
            _n(d.get("valor"), 0), _s(dv), ech.get("nombre", "Chile en d\u00f3lares"), _s(ech.get("var_12m_pct")), _s(p12))
        if dv >= 5:
            punto("Peso y d\u00f3lar", "neu",
                  "El peso se debilit\u00f3 %s%% en un a\u00f1o: lo que ganaste en tus inversiones en d\u00f3lares vino en parte del tipo de cambio, no de las empresas." % _n(dv, 0),
                  datos, "Separar lo que gana la empresa de lo que mueve la moneda.")
        elif dv <= -5:
            punto("Peso y d\u00f3lar", "neu",
                  "El peso se fortaleci\u00f3 %s%% en un a\u00f1o: tus inversiones en d\u00f3lares valen menos en pesos aunque las empresas no hayan cambiado." % _n(-dv, 0),
                  datos, "Separar lo que gana la empresa de lo que mueve la moneda.")
        else:
            punto("Peso y d\u00f3lar", "neu", "El tipo de cambio est\u00e1 estable: no explica la rentabilidad de este a\u00f1o.",
                  datos, "Separar lo que gana la empresa de lo que mueve la moneda.")

    # 8. cobre
    c = mercado.get("cobre") or {}
    if c.get("var_12m_pct") is not None:
        cv = c["var_12m_pct"]
        datos = "Cobre %s USD/lb (%s%% en 12 meses)." % (_n(c.get("valor"), 2), _s(cv))
        met = "No pagar por un precio de materia prima que la empresa no controla: los c\u00edclicos se compran en el fondo, no en el auge."
        if cv >= 15:
            punto("Cobre", "neu", "El cobre subi\u00f3 fuerte: ayuda a la econom\u00eda chilena, pero no conviene proyectar ese precio en las utilidades.", datos, met)
        elif cv <= -15:
            punto("Cobre", "neg", "El cobre cay\u00f3 fuerte: presiona a la econom\u00eda chilena y a las empresas ligadas a miner\u00eda.", datos, met)
        else:
            punto("Cobre", "neu", "El cobre est\u00e1 plano en el a\u00f1o: no empuja ni frena a las empresas chilenas.", datos, met)

    # titular
    partes = []
    if roe and pb:
        rc = roe / pb
        partes.append("En Chile, tu lista se compra a cerca de %s%% de retorno anual%s" % (
            _n(rc), " con utilidades que acompa\u00f1an al precio" if (m is not None and p12 is not None and abs(m - p12) < 5) else ""))
    if med_div_us is not None:
        partes.append("en EE. UU. tus dividenderas ofrecen %s%% esperado, %s" % (
            _n(med_div_us), "caras para el m\u00e9todo" if med_div_us < R_EXIGIDO else "en precio razonable"))
    if med_gro is not None and tasa:
        partes.append("tus growth%s rinden %s%% en utilidades, %s el bono" % (
            " del Pozo" if gro_es_ref else "", _n(med_gro), "bajo" if med_gro < tasa else "sobre"))
    titular = (("; ".join(partes)) + ".") if partes else ""
    if titular:
        titular = titular[0].upper() + titular[1:]
    return {"titular": titular, "puntos": puntos,
            "nota": "Lectura de Value Signal con el m\u00e9todo de Tom\u00e1s Casanegra aplicado a los datos de esta corrida. No son palabras suyas."}


# ---------------------------------------------------------------- analisis por activo
# Como se conecta cada sector con las variables de mercado que mide esta corrida.
# Son relaciones del negocio (inferidas), no datos medidos; los datos van aparte.
SECTOR_CONEXION = {
    "ELECTRICA": "Generar electricidad exige mucha inversi\u00f3n financiada con deuda, as\u00ed que las tasas pesan en su caja (inferido).",
    "SANITARIA": "Su tarifa es regulada y su inversi\u00f3n es permanente y con deuda: las tasas pesan m\u00e1s que el ciclo econ\u00f3mico (inferido).",
    "GAS": "Vende un combustible que se compra en d\u00f3lares: un d\u00f3lar alto sube sus costos si no logra traspasarlo al precio (inferido).",
    "INMOBILIARIO": "Los malls dependen del consumo y de la deuda: con tasas altas, la revalorizaci\u00f3n de sus propiedades no se transforma en caja (inferido).",
    "FERTILIZANTES": "Su utilidad sigue el precio de los fertilizantes y del ciclo agr\u00edcola, que la empresa no controla (inferido).",
    "HOLDING": "Su valor depende de las filiales y de los dividendos que suben al holding; la bolsa suele cobrarle un descuento (inferido).",
    "AFP": "Sus ingresos son comisiones sobre sueldos, pero su utilidad incluye la rentabilidad del encaje, que sube y baja con las bolsas (inferido).",
    "EMBOTELLADORA": "Consumo masivo estable, con insumos que se pagan en d\u00f3lares como envases y az\u00facar (inferido).",
    "QUIMICA": "Vende insumos industriales y mineros: su volumen sigue a la industria y a la miner\u00eda (inferido).",
    "CONCESION": "Vive del comercio de importaci\u00f3n de la zona franca: un d\u00f3lar alto encarece lo que se importa (inferido).",
}


def _sector_key(sector):
    s = (sector or "").upper()
    for k in SECTOR_CONEXION:
        if k in s:
            return k
    return None


def _cr(l, k):
    return ((l or {}).get("criterios") or {}).get(k) or {}


def _peor(l, claves):
    orden = {"falla": 0, "mid": 1}
    malos = [(orden[_cr(l, k).get("estado")], k) for k in claves if _cr(l, k).get("estado") in orden]
    return sorted(malos)[0][1] if malos else None


CORTO = {"caja": "caja contra utilidad", "dividendo": "dividendo pagado con caja", "papel": "activos de papel",
         "capital_trabajo": "capital de trabajo que crece m\u00e1s que las ventas", "capex": "mucha inversi\u00f3n",
         "retorno_compras": "precio alto para su rentabilidad", "retorno_esperado": "retorno esperado bajo el 10%"}


def _conclusion_accion(t, l):
    v = l.get("veredicto")
    r = _cr(l, "retorno_esperado").get("valor")
    peor = _peor(l, ("caja", "dividendo", "papel", "capital_trabajo", "capex", "retorno_compras", "retorno_esperado"))
    motivo = CORTO.get(peor, "") if peor else ""
    if v == "Descartada":
        crit_m = [CORTO[k] for k in ("caja", "dividendo", "papel") if _cr(l, k).get("estado") == "falla" and _cr(l, k).get("critico")]
        return "neg", "%s queda fuera para el m\u00e9todo: no pasa la prueba de %s." % (t, " ni ".join(crit_m) or motivo or "caja")
    if v == "Pasa el filtro":
        if r is not None and r >= R_EXIGIDO:
            return "pos", "%s pasa las pruebas de caja del m\u00e9todo y al precio de hoy rinde %s%% esperado al a\u00f1o: buena relaci\u00f3n entre lo que genera y lo que cuesta." % (t, _n(r))
        return "neu", "%s es buena empresa para el m\u00e9todo, pero al precio de hoy rinde %s%% esperado: conviene esperar mejor precio." % (t, _n(r))
    if v == "Con reparos":
        return "neu", "%s tiene reparos (%s) y rinde %s%% esperado al precio de hoy." % (t, motivo or "datos parciales", _n(r))
    return "neu", "%s no tiene datos suficientes para el m\u00e9todo." % t


def _fund_comunes(l, tasa, per_actual=None, per_actual_base=None, moneda="CLP"):
    f = []
    C = lambda k: _cr(l, k)
    d = l.get("datos") or {}
    caja, div = C("caja"), C("dividendo")
    if caja.get("valor") is not None:
        x = caja["valor"]
        f.append("Caja: %s. %s" % (caja.get("detalle", ""),
                 "La utilidad est\u00e1 respaldada por caja." if x >= CAJA_OK else
                 "Parte de la utilidad no llega a caja." if x >= CAJA_MID else
                 "La utilidad contable no se est\u00e1 transformando en caja."))
    if div.get("valor") is not None:
        x = div["valor"]
        f.append("Dividendo: %s. %s" % (div.get("detalle", ""),
                 "Se paga con caja que la empresa genera." if x >= DIV_OK else
                 "Paga m\u00e1s de lo que genera: lo financia con deuda o caja acumulada."))
    rc = C("retorno_compras")
    if rc.get("valor") is not None:
        f.append("Precio: %s." % rc.get("detalle", ""))
    pn = d.get("per_normalizado")
    if per_actual and pn:
        if per_actual < pn * 0.85:
            f.append("PER actual %s contra %s con la utilidad promedio de 5 a\u00f1os: la utilidad de hoy est\u00e1 sobre su promedio (por crecimiento o por un buen a\u00f1o); medida con la utilidad promedio, la acci\u00f3n se ve m\u00e1s cara." % (_n(per_actual), _n(pn)))
        elif per_actual > pn * 1.15:
            f.append("PER actual %s contra %s con la utilidad promedio de 5 a\u00f1os: la utilidad de hoy est\u00e1 bajo su promedio; si se recupera, la acci\u00f3n est\u00e1 m\u00e1s barata de lo que parece, y si no, el PER alto es el real." % (_n(per_actual), _n(pn)))
        else:
            f.append("PER actual %s y PER con utilidad de 5 a\u00f1os %s: la utilidad de hoy est\u00e1 en l\u00ednea con su historia." % (_n(per_actual), _n(pn)))
    re_ = C("retorno_esperado")
    if re_.get("valor") is not None:
        extra = (" Contra el bono del Tesoro a 10 a\u00f1os (%s%%) son %s puntos de premio." % (_n(tasa, 2), _n(re_["valor"] - tasa))) if tasa else ""
        f.append("Retorno esperado: %s.%s" % (re_.get("detalle", ""), extra))
    for k in ("papel", "capital_trabajo", "capex"):
        c = C(k)
        if c.get("estado") in ("falla", "mid"):
            f.append("%s (%s): %s." % (c.get("titulo", k), "no cumple" if c["estado"] == "falla" else "a medias", c.get("detalle", "")))
    return f


def _vigilar(l):
    peor = _peor(l, ("caja", "dividendo", "papel", "capital_trabajo", "capex", "retorno_compras", "retorno_esperado"))
    if not peor:
        return "Que la caja siga acompa\u00f1ando a la utilidad en el pr\u00f3ximo estado financiero."
    c = _cr(l, peor)
    return "%s: %s." % (c.get("titulo", peor), c.get("detalle", ""))


def analisis_chile(a, l, mercado):
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    d = l.get("datos") or {}
    ce = l.get("_cmf") or {}
    tono, concl = _conclusion_accion(a["ticker"], l)
    fund = _fund_comunes(l, tasa, d.get("per_actual"), d.get("per_actual_base"))
    con = []
    sk = _sector_key(a.get("sector"))
    if sk:
        con.append(SECTOR_CONEXION[sk])
    ip = d.get("intereses_pagados_pct_fcf")
    if ip is not None and sk != "HOLDING":
        con.append("Los intereses pagados equivalen a %s%% de su caja libre antes de intereses: %s" % (
            _n(ip, 0), "con tasas altas, refinanciar le cuesta caro." if ip >= 25 else "la deuda no le pesa mucho."))
    if ce.get("moneda") == "USD":
        dol = mercado.get("dolar") or {}
        con.append("Reporta en d\u00f3lares: con el d\u00f3lar a %s pesos (%s%% en 12 meses), la misma utilidad vale m\u00e1s en pesos y el PER en pesos baja." % (
            _n(dol.get("valor"), 0), _s(dol.get("var_12m_pct"))))
    if sk == "AFP":
        sp, ch = mercado.get("sp500") or {}, (mercado.get("termometro") or {}).get("precio_12m_pct")
        con.append("Bolsas en 12 meses: S&P 500 %s%%, tu lista chilena %s%%; eso mueve la rentabilidad del encaje." % (_s(sp.get("var_12m_pct")), _s(ch)))
    if sk == "HOLDING" and a["ticker"] == "QUINENCO":
        con.append("Consolida filiales grandes, entre ellas un banco: su flujo de caja total mezcla movimientos de esas filiales, as\u00ed que la prueba de caja es menos precisa que en una empresa simple (inferido).")
    if sk == "HOLDING" and (d.get("pb") or 9) < 1:
        con.append("Se transa a %sx su libro: el mercado le cobra descuento; el m\u00e9todo no compra holdings solo por ese descuento." % _n(d.get("pb"), 2))
    return {"tono": tono, "conclusion": concl, "fundamentos": fund, "conexiones": con, "vigilar": _vigilar(l),
            "etiqueta": "%s \u00b7 %s%% esperado" % (l.get("veredicto"), _n(_cr(l, "retorno_esperado").get("valor"))),
            "retorno": _cr(l, "retorno_esperado").get("valor")}


def analisis_usa(a, l, mercado):
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    d = l.get("datos") or {}
    tono, concl = _conclusion_accion(a["ticker"], l)
    fund = _fund_comunes(l, tasa, a.get("per"), None)
    con = []
    mg = mercado.get("megacaps_usa") or {}
    cx = _cr(l, "capex")
    if cx.get("valor") is not None and mg.get("capex_var_pct") is not None:
        con.append("Inversi\u00f3n: %s. Las %s grandes que sigues aumentaron su inversi\u00f3n %s%% este a\u00f1o, sobre todo en IA: cuando todas invierten a la vez para no quedarse atr\u00e1s, el retorno de ese capital tiende a bajar." % (
            cx.get("detalle", ""), mg.get("empresas"), _n(mg["capex_var_pct"], 0)))
    dd = d.get("dilucion") or {}
    if dd.get("variacion_pct") is not None:
        dl = dd["variacion_pct"]
        con.append("Acciones en circulaci\u00f3n %s-%s: %s%% %s; %s" % (
            dd.get("desde"), dd.get("hasta"), _n(abs(dl)), "m\u00e1s" if dl > 0 else "menos",
            "diluye al accionista." if dl > 1 else "la empresa recompra y aumenta tu parte." if dl < -1 else "sin cambio relevante."))
    if tasa:
        con.append("Con el bono del Tesoro en %s%%, una acci\u00f3n que rinde %s%% esperado entrega poco premio por su riesgo." % (
            _n(tasa, 2), _n(_cr(l, "retorno_esperado").get("valor"))) if (_cr(l, "retorno_esperado").get("valor") or 0) - tasa < 3 else
            "Con el bono del Tesoro en %s%%, el retorno esperado deja un premio razonable por el riesgo." % _n(tasa, 2))
    return {"tono": tono, "conclusion": concl, "fundamentos": fund, "conexiones": con, "vigilar": _vigilar(l),
            "etiqueta": "%s \u00b7 %s%% esperado" % (l.get("veredicto"), _n(_cr(l, "retorno_esperado").get("valor"))),
            "retorno": _cr(l, "retorno_esperado").get("valor")}


def analisis_etf(e, mercado):
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    t = e.get("ticker")
    dy, dyh, g = e.get("dy_actual_pct"), e.get("dy_historico_3y_pct"), e.get("dgr_3y_pct")
    opciones = t in ("JEPQ", "JEPI") or "covered" in (e.get("type") or "").lower() or "opcion" in (e.get("type") or "").lower()
    gr = 0.0 if opciones else (max(0.0, min(G_TOPE, g)) if g is not None else None)
    r = (dy + gr) if (dy is not None and gr is not None) else None
    fund, con = [], []
    if r is not None and opciones:
        fund.append("Retorno esperado: el dividendo de %s%%, sin sumar crecimiento, porque gran parte de lo que paga es prima por vender opciones y no utilidad que crece." % _n(dy, 2))
    elif r is not None:
        fund.append("Retorno esperado: dividendo %s%% + crecimiento del dividendo %s%% (3 a\u00f1os%s) = %s%% al a\u00f1o, contra 10%% que exige el m\u00e9todo." % (
            _n(dy, 2), _n(g), ", con tope %s%%" % _n(G_TOPE, 0) if g is not None and g > G_TOPE else "", _n(r)))
    if dy is not None and dyh:
        fund.append("Dividendo de hoy %s%% contra su promedio de 3 a\u00f1os %s%%: %s" % (
            _n(dy, 2), _n(dyh, 2),
            "rinde m\u00e1s que lo normal, o sea, est\u00e1 m\u00e1s barato que su historia." if dy > dyh * 1.05 else
            "rinde menos que lo normal, o sea, est\u00e1 m\u00e1s caro que su historia." if dy < dyh * 0.95 else
            "en l\u00ednea con su historia."))
    if e.get("expense_ratio") is not None:
        fund.append("Costo anual %s%%: %s" % (_n(e["expense_ratio"] * 100, 2),
                    "bajo, adecuado para un inversionista pasivo." if e["expense_ratio"] <= 0.002 else "alto para un fondo pasivo; resta directo al retorno."))
    if e.get("categoria") == "reit":
        con.append("Es un fondo de bienes ra\u00edces: con tasas altas su deuda cuesta m\u00e1s y sus propiedades valen menos, por eso el dividendo no crece (inferido).")
    if t == "JEPQ":
        con.append("Gran parte de su dividendo viene de vender opciones sobre el Nasdaq: es renta que cambia con la volatilidad, no utilidades de empresas que crecen (inferido).")
    if tasa and r is not None:
        con.append("Contra el bono del Tesoro a 10 a\u00f1os (%s%%) el premio es %s puntos." % (_n(tasa, 2), _n(r - tasa)))
    if e.get("zona"):
        con.append("La se\u00f1al de compra de Value Signal hoy: %s (puntaje %s)." % (e["zona"].capitalize(), _n(e.get("score"), 0)))
    if r is None:
        tono, concl = "neu", "%s: sin datos suficientes para calcular el retorno esperado." % t
    elif tasa and r < tasa:
        tono, concl = "neg", "%s rinde %s%% esperado, menos que un bono sin riesgo (%s%%): hoy no compensa ser renta variable." % (t, _n(r), _n(tasa, 2))
    elif tasa and r - tasa < 2:
        tono, concl = "neg", "%s rinde %s%% esperado: apenas sobre un bono sin riesgo, no compensa ser renta variable." % (t, _n(r))
    elif opciones:
        tono, concl = "neu", "%s paga %s%% al a\u00f1o, pero es renta de opciones que no crece con las empresas: sirve para flujo, no para que el capital crezca." % (t, _n(r))
    elif r >= R_EXIGIDO:
        tono, concl = "pos", "%s rinde %s%% esperado entre dividendo y crecimiento: cumple la vara del m\u00e9todo para un inversionista pasivo." % (t, _n(r))
    else:
        tono, concl = "neu", "%s rinde %s%% esperado: razonable para ahorro pasivo, bajo el 10%% que exige el m\u00e9todo." % (t, _n(r))
    etiq = ("Renta de opciones, %s%% sin crecimiento" % _n(r) if opciones else
            ("Retorno esperado %s%%" % _n(r)) if r is not None else "Sin datos")
    return {"tono": tono, "conclusion": concl, "fundamentos": fund, "conexiones": con, "retorno": _r(r), "etiqueta": etiq,
            "dy_pct": _r(dy, 2), "g_pct": _r(gr, 2),
            "opciones": opciones,
            "vigilar": "Que el dividendo siga creciendo; si se estanca, el retorno esperado baja al puro dividendo."}



def analisis_growth(e, mercado, med_us=None):
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    t, idx = e.get("ticker"), e.get("indice") or ""
    cape = e.get("cape") if e.get("cape_oficial") else None
    fund, con = [], []
    ey = (100.0 / cape) if cape else None
    if cape:
        fund.append("PER con utilidad promedio de 10 a\u00f1os (Shiller) del %s: %s%s. Sus utilidades rinden %s%% sobre el precio." % (
            idx, _n(cape), "" if e.get("cape_oficial") else " (aproximado)", _n(ey)))
    fund.append("Es un fondo indexado: compras todo el \u00edndice, sin elegir empresas. Para el inversionista pasivo es una buena forma de estar en la bolsa.")
    if tasa and ey is not None:
        con.append("El bono del Tesoro a 10 a\u00f1os paga %s%%: %s" % (_n(tasa, 2),
                   "m\u00e1s de lo que rinden hoy las utilidades del \u00edndice; para que convenga, esas utilidades tienen que crecer bastante." if ey < tasa
                   else "menos de lo que rinden las utilidades del \u00edndice."))
    mg = mercado.get("megacaps_usa") or {}
    if "S&P" in idx or "NASDAQ" in idx.upper():
        con.append("Las 7 grandes tecnol\u00f3gicas pesan mucho en este \u00edndice y aumentaron su inversi\u00f3n %s%% este a\u00f1o, sobre todo en IA (inferido el peso)." % _n(mg.get("capex_var_pct"), 0))
    if e.get("drawdown_pct") is not None:
        con.append("Est\u00e1 %s%% bajo su m\u00e1ximo." % _n(abs(e["drawdown_pct"]), 0))
    if e.get("zona"):
        con.append("La se\u00f1al de compra de Value Signal hoy: %s (puntaje %s)." % (e["zona"].capitalize(), _n(e.get("score"), 0)))
    if ey is None and "MOMENTUM" in idx.upper():
        tono, concl = "neu", ("%s compra las acciones que m\u00e1s subieron: el m\u00e9todo no compra por impulso de precio sino por caja y retorno esperado, "
                              "as\u00ed que aqu\u00ed no tiene una lectura de valor." % t)
        fund.append("Una estrategia de impulso cambia de empresas seg\u00fan el precio: no hay utilidades estables que medir para el fondo completo (inferido).")
    elif ey is None and "NASDAQ" in idx.upper() and med_us is not None and tasa:
        mv = med_us["valor"]
        tono = "neg" if mv < tasa else "neu"
        concl = ("%s depende sobre todo de las grandes tecnol\u00f3gicas: las utilidades de las %s growth que sigues%s rinden %s%% mediano sobre su precio (1/PER), %s el bono de %s%% (inferido para el \u00edndice completo)." % (
            t, med_us["n"], " (hoy en tu Pozo, como referencia)" if med_us.get("referencia") else "", _n(mv), "bajo" if mv < tasa else "sobre", _n(tasa, 2)))
    elif ey is None:
        tono, concl = "neu", "%s: sin PER de Shiller para medir su precio con el m\u00e9todo." % t
    elif tasa and ey < tasa:
        tono, concl = "neg", "%s est\u00e1 caro para el m\u00e9todo: con PER de Shiller %s, sus utilidades rinden %s%%, menos que un bono sin riesgo (%s%%)." % (t, _n(cape, 0), _n(ey), _n(tasa, 2))
    elif cape > 25:
        tono, concl = "neu", "%s est\u00e1 en precio exigente: PER de Shiller %s; el retorno depende de que las utilidades sigan creciendo." % (t, _n(cape, 0))
    else:
        tono, concl = "pos", "%s est\u00e1 en precio razonable: PER de Shiller %s, sus utilidades rinden %s%% sobre el precio." % (t, _n(cape, 0), _n(ey))
    etiq = ("Utilidades rinden %s%% (PER Shiller %s)" % (_n(ey), _n(cape, 0))) if ey is not None else (
        "Sin lectura de valor" if "MOMENTUM" in idx.upper() else "Depende de las tecnol\u00f3gicas")
    return {"tono": tono, "conclusion": concl, "fundamentos": fund, "conexiones": con, "retorno": _r(ey), "etiqueta": etiq,
            "vigilar": "El PER de Shiller: si baja hacia 20, el \u00edndice vuelve a precio razonable."}


def analisis_oro(g, mercado):
    det = g.get("sub_detalles") or {}
    ry = (det.get("real_yield") or {}).get("real_yield_pct")
    dd = (det.get("drawdown") or {}).get("drawdown_pct")
    dxy = (det.get("dxy") or {}).get("dxy_actual")
    fund = ["El oro no genera utilidades ni dividendos: no tiene retorno esperado que calcular, as\u00ed que el m\u00e9todo lo trata como seguro, no como inversi\u00f3n.",
            "Ha sobrevivido milenios como reserva de valor: es el activo con m\u00e1s historia, y por eso se le tiene confianza como refugio."]
    con = []
    if ry is not None:
        con.append("Tasa real de EE. UU. %s%%: es lo que dejas de ganar cada a\u00f1o por tener oro en vez de un bono protegido de inflaci\u00f3n." % _n(ry, 2))
    if dd is not None:
        con.append("Est\u00e1 %s%% bajo su m\u00e1ximo de 52 semanas: el seguro est\u00e1 m\u00e1s barato que hace un a\u00f1o." % _n(abs(dd), 0))
    if dxy is not None:
        con.append("\u00cdndice del d\u00f3lar %s: un d\u00f3lar fuerte suele presionar al oro (inferido)." % _n(dxy, 1))
    con.append("La se\u00f1al de compra de Value Signal hoy: %s (puntaje %s)." % ((g.get("zona") or "").capitalize(), _n(g.get("score_final"), 0)))
    return {"tono": "neu", "etiqueta": "Seguro, no inversi\u00f3n de valor",
            "conclusion": "Para el m\u00e9todo el oro es un seguro, no una inversi\u00f3n: %s" % (
                "con tasa real de %s%%, tenerlo cuesta caro en oportunidad, as\u00ed que el m\u00e9todo lo deja como una porci\u00f3n chica de la cartera." % _n(ry, 1) if (ry or 0) >= 2 else
                "con tasa real baja, tenerlo cuesta poco y una porci\u00f3n chica protege la cartera."),
            "fundamentos": fund, "conexiones": con,
            "vigilar": "La tasa real: si baja, el costo de tener oro baja y suele subir su precio (inferido)."}


def analisis_btc(b, mercado):
    det = b.get("sub_detalles") or {}
    dd = (det.get("drawdown") or {}).get("drawdown_pct")
    fg = det.get("fear_greed") or {}
    fund = ["Bitcoin no tiene utilidades, dividendos ni flujo de caja: no hay retorno esperado que calcular, as\u00ed que para el m\u00e9todo no es ahorro sino especulaci\u00f3n.",
            "Su precio depende solo de lo que el pr\u00f3ximo comprador est\u00e9 dispuesto a pagar."]
    con = []
    if dd is not None:
        con.append("Est\u00e1 %s%% bajo su m\u00e1ximo hist\u00f3rico." % _n(abs(dd), 0))
    if fg.get("fg_value") is not None:
        con.append("\u00cdndice de miedo y codicia: %s (%s)." % (fg["fg_value"], fg.get("classification", "")))
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    if tasa:
        con.append("Con el bono del Tesoro en %s%%, el dinero sin riesgo rinde bien: eso le quita atractivo a los activos que no pagan nada (inferido)." % _n(tasa, 2))
    con.append("La se\u00f1al de compra de Value Signal hoy: %s (puntaje %s). Ese puntaje mide ciclo y sentimiento, no valor." % ((b.get("zona") or "").capitalize(), _n(b.get("score_final"), 0)))
    return {"tono": "neu", "etiqueta": "Especulaci\u00f3n, sin flujos que valorar",
            "conclusion": "Para el m\u00e9todo bitcoin no es inversi\u00f3n de ahorro: su precio puede estar bajo, pero sin flujos no hay forma de saber si est\u00e1 barato. Para el m\u00e9todo, a lo m\u00e1s una parte chica de la cartera.",
            "fundamentos": fund, "conexiones": con,
            "vigilar": "Que su peso en tu cartera no crezca por encima de lo que aceptar\u00edas perder."}


def analisis_todos(chile, usa, res_cl, res_us, mercado):
    out = {"chile": {}, "usa": {}, "etf": {}, "oro": None, "bitcoin": None}
    for a in chile:
        l = res_cl.get(a["ticker"])
        if l:
            try:
                out["chile"][a["ticker"]] = analisis_chile(a, l, mercado)
            except Exception as e:
                print("  analisis %s fallo (%s: %s)" % (a["ticker"], type(e).__name__, e))
    for a in usa:
        l = res_us.get(a["ticker"])
        if l:
            try:
                out["usa"][a["ticker"]] = analisis_usa(a, l, mercado)
            except Exception as e:
                print("  analisis %s fallo (%s: %s)" % (a["ticker"], type(e).__name__, e))
    etfs = ((_leer("dividend_etfs_data.json") or {}).get("etfs") or {})
    for k, e in (etfs.items() if isinstance(etfs, dict) else []):
        try:
            out["etf"][k] = analisis_etf(e, mercado)
        except Exception as ex:
            print("  analisis %s fallo (%s)" % (k, type(ex).__name__))
    # Nasdaq inferido (28-12): mediana del rendimiento de utilidades (1/PER) de las growth
    # USA de tus pestanas; si todas estan en el Pozo, las growth de la lista como referencia.
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    pozo = {tuple(x.split(":", 1)) for x in ((_leer("seleccion.json") or {}).get("pozo") or []) if isinstance(x, str) and ":" in x}
    gro_us = [a for a in usa if tipo_usa(a) == "growth"]
    gro_act = [a for a in gro_us if ("usa", a["ticker"]) not in pozo]
    base_g = gro_act or gro_us
    eys = sorted(v for v in (lente_growth(a, res_us.get(a["ticker"]), tasa).get("rend_utilidades") for a in base_g) if v is not None)
    med_us = None
    if eys:
        n = len(eys)
        med_us = {"valor": _r(eys[n // 2] if n % 2 else (eys[n // 2 - 1] + eys[n // 2]) / 2, 2), "n": n,
                  "referencia": not gro_act}
    gro = ((_leer("sp_nq_data.json") or {}).get("etfs") or {})
    for k, e in (gro.items() if isinstance(gro, dict) else []):
        try:
            out["etf"][k] = analisis_growth(e, mercado, med_us)
        except Exception as ex:
            print("  analisis %s fallo (%s)" % (k, type(ex).__name__))
    g, b = _leer("gld_data.json"), _leer("btc_data.json")
    try:
        out["oro"] = analisis_oro(g, mercado) if g else None
        out["bitcoin"] = analisis_btc(b, mercado) if b else None
    except Exception as ex:
        print("  analisis oro/btc fallo (%s)" % type(ex).__name__)
    return out


# ---------------------------------------------------------------- lente por tipo de activo
# 28-12-2026, Jared: "Evalua cada tipo de accion segun el comportamiento que tenga" y
# "los indicadores [...] se mantienen; lo importante es saber cual aplicar a cada accion".
# Accion USA con dividendo bajo 1% = growth: se le aplica el indicador de los indices
# growth del sistema (rendimiento de utilidades 1/PER contra el bono de EE. UU. a 10 anos;
# atractivo con 3 puntos o mas sobre el bono, neutro entre 0 y 3). Con dividendo de 1% o
# mas sigue con la Lente Casanegra. El PEG (Peter Lynch) va solo como dato informativo
# ("Asi, PEG informativo"): no cambia veredictos ni Oportunidades.
DY_GROWTH = 1.0
GROWTH_PRIMA = (3.0, 0.0)


def tipo_usa(a):
    dy = ((a or {}).get("dy") or {}).get("dy_pct")
    return "growth" if dy is not None and dy < DY_GROWTH else "dividendera"


def lente_growth(a, l, tasa):
    per = (a or {}).get("per")
    ey = (100.0 / per) if per and per > 0 else None
    cb = ((l or {}).get("calc") or {}).get("cagr_bpa") or {}
    g = cb.get("cagr") if isinstance(cb, dict) else None
    peg = (per / g) if (per and per > 0 and g and g > 0) else None
    prima = (ey - tasa) if (ey is not None and tasa) else None
    if prima is not None:
        v = "Atractivo" if prima >= GROWTH_PRIMA[0] else "Neutro" if prima >= GROWTH_PRIMA[1] else "Caro"
    elif per is not None and per <= 0:
        v = "Caro"
    else:
        v = None
    return {"tipo": "growth", "per": per, "rend_utilidades": _r(ey, 2), "bono": tasa,
            "prima": _r(prima, 2), "veredicto": v,
            "peg": _r(peg, 2), "peg_crecimiento_bpa": _r(g, 1),
            "peg_desde": cb.get("desde") if isinstance(cb, dict) else None,
            "peg_hasta": cb.get("hasta") if isinstance(cb, dict) else None}


def _opp_growth(a, l, tasa, mer, extra=None):
    lg = lente_growth(a, l, tasa)
    if lg.get("veredicto") != "Atractivo":
        return None
    o = {"mercado": mer, "ticker": a.get("ticker"), "nombre": a.get("nombre"), "retorno": lg["rend_utilidades"],
         "dy_pct": _r(((a.get("dy") or {}).get("dy_pct")), 2), "g_pct": None, "g_usado": "growth: utilidades contra el bono",
         "tipo": "growth",
         "razones": ["Growth: sus utilidades rinden %s%% (1/PER), %s puntos sobre el bono de EE. UU. (%s%%)" % (
             _n(lg["rend_utilidades"]), _n(lg["prima"]), _n(tasa, 2))]}
    o.update(extra or {})
    return o


def oportunidades_valor(chile, usa, res_cl, res_us, analisis, mercado):
    """Nivel 1 de Oportunidades (decision de Jared, 24-dic-2026): pasa la Lente
    Casanegra con retorno esperado >= 10% (ETFs: >= bono 10 anos + 3 puntos),
    la Lente Buffett no dice "No califica" y tiene margen de seguridad.
    Ordenadas por retorno esperado."""
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    out = []
    for lista, res, mer in ((chile, res_cl, "chile"), (usa, res_us, "usa")):
        for a in lista:
            t = a["ticker"]
            l = res.get(t)
            if mer == "usa" and tipo_usa(a) == "growth":
                o = _opp_growth(a, l, tasa, mer)
                if o:
                    out.append(o)
                continue
            if not l or l.get("veredicto") != "Pasa el filtro":
                continue
            r = _cr(l, "retorno_esperado").get("valor")
            b = (l.get("buffett_respaldo") if mer == "chile" else None) or a.get("buffett") or {}
            nota = (b.get("calidad") or {}).get("nota")
            senal = (b.get("margen") or {}).get("senal")
            if r is None or r < R_EXIGIDO or not nota or nota == "No califica" or not senal or senal in ("Sin margen", "Sin owner earnings"):
                continue
            k = l.get("calc") or {}
            out.append({"mercado": mer, "ticker": t, "nombre": a.get("nombre"), "retorno": _r(r),
                        "dy_pct": _r(k.get("dy"), 2), "g_pct": _r(k.get("g"), 2), "g_usado": k.get("g_usado"),
                        "razones": ["Lente Casanegra: pasa el filtro, %s%% esperado al a\u00f1o" % _n(r),
                                    "Lente Buffett: %s, precio %s" % (nota, senal.lower()),
                                    "Retorno que compras: %s" % (_cr(l, "retorno_compras").get("detalle") or "s/d")]})
    if tasa:
        for t, x in (analisis.get("etf") or {}).items():
            r = x.get("retorno")
            if r is None or x.get("opciones") or x.get("tono") == "neg" or r < tasa + 3:
                continue
            out.append({"mercado": "etf", "ticker": t, "nombre": None, "retorno": r,
                        "dy_pct": x.get("dy_pct"), "g_pct": x.get("g_pct"), "g_usado": "dividendo" if x.get("opciones") else "crecimiento del dividendo 3 a\u00f1os",
                        "razones": ["Retorno esperado %s%%, %s puntos sobre el bono de EE. UU. (%s%%)" % (_n(r), _n(r - tasa), _n(tasa, 2)),
                                    x.get("conclusion", "")]})
    out.sort(key=lambda x: -(x["retorno"] or 0))
    return out


# ---------------------------------------------------------------- agregadas del Radar
# 28-12-2026, Jared: "Sí, evalúalas". Las acciones y ETFs que agrega desde el Radar
# (seleccion.json) pasan por las mismas lentes y cortes que la lista base. Se calculan
# aparte para no mover nada de la lista base (mediana USA de los growth, lectura de hoy,
# CAPEX de las grandes). Precio, dividendo, P/B, payout y Lente Buffett vienen de la
# evaluacion diaria del Radar (seguidas.json); los estados anuales, de Yahoo, igual que
# la lista base. Chile queda sin datos: su lente usa los estados de la CMF que se bajan
# solo para la lista base.
def _seg_buffett(s):
    b = (s or {}).get("buffett") or {}
    if not b:
        return {}
    return {"calidad": {"nota": b.get("nota")}, "margen": {"senal": b.get("senal"), "margen_pct": b.get("margen_pct")}}


def _roe_agregada(tk, est):
    """Igual que roe_robusto de la lista base: returnOnEquity de Yahoo y, si no viene,
    utilidad / patrimonio del ultimo balance (patrimonio <= 0: ROE distorsionado)."""
    try:
        import yfinance as yf
        r = (yf.Ticker(tk).info or {}).get("returnOnEquity")
        if r is not None and r == r:
            return round(float(r) * 100, 2), False
    except Exception as e:
        print("  %s info fallo (%s)" % (tk, type(e).__name__))
    ni = _f((est or {}).get("inc", {}), "Net Income", "Net Income Common Stockholders")
    eq = _f((est or {}).get("bs", {}), "Stockholders Equity", "Common Stock Equity")
    if not ni or not eq:
        return None, False
    v_ni, v_eq = ni[max(ni)], eq[max(eq)]
    if v_eq <= 0:
        return None, True
    return round(v_ni / v_eq * 100, 2), False


def agregadas_radar(chile, usa, mercado, anterior, sin_red):
    sel = _leer("seleccion.json") or {}
    seg = {(x.get("mercado"), x.get("ticker")): x for x in ((_leer("seguidas.json") or {}).get("items") or [])}
    base_us = {a["ticker"] for a in usa}
    base_cl = {a["ticker"] for a in chile}
    etf_base = set(((_leer("dividend_etfs_data.json") or {}).get("etfs") or {}).keys()) | set(
        ((_leer("sp_nq_data.json") or {}).get("etfs") or {}).keys())
    out = {"usa": {}, "etf": {}, "chile": {}, "analisis": {}, "registros": {}}
    ant_us = (anterior or {}).get("usa") or {}
    # registros completos de agregadas_datos.py (mismo proceso que la lista base); si faltan, la evaluacion del Radar
    datos = _leer("agregadas_data.json") or {}
    reg_us = {a.get("ticker"): a for a in (datos.get("usa") or []) if a.get("ticker")}
    reg_etf = datos.get("etf") or {}
    ag_us = []
    for x in sel.get("agregadas") or []:
        m, t = x.get("mercado"), x.get("ticker")
        if not t:
            continue
        s = seg.get((m, t)) or {}
        if m == "usa" and t not in base_us:
            ag_us.append((t, s))
        elif m == "etf" and t not in etf_base and t in reg_etf:
            e = dict(reg_etf[t]); e.setdefault("ticker", t)
            out["etf"][t] = analisis_etf(e, mercado)
            out["etf"][t]["agregada"] = True
        elif m == "etf" and t not in etf_base:
            if s.get("dy_pct") is None:
                out["etf"][t] = {"sin_datos": "la evaluaci\u00f3n diaria del Radar a\u00fan no trae su dividendo"}
                continue
            e = {"ticker": t, "dy_actual_pct": s.get("dy_pct"), "dy_historico_3y_pct": s.get("dy_hist_3y_pct"),
                 "dgr_3y_pct": s.get("dgr_3y_pct"), "type": s.get("sector") or "", "zona": s.get("zona"),
                 "score": s.get("score")}
            out["etf"][t] = analisis_etf(e, mercado)
            out["etf"][t]["agregada"] = True
        elif m == "chile" and t not in base_cl:
            out["chile"][t] = {"sin_datos": "la Lente Casanegra de Chile usa los estados de la CMF, que se bajan solo para tu lista base"}
    est = {}
    if ag_us and not sin_red:
        try:
            est = estados_usa([t for t, _ in ag_us])
        except Exception as e:
            print("Yahoo agregadas fallo: %s" % type(e).__name__)
    for t, s in ag_us:
        completo = t in reg_us
        if completo:
            a = reg_us[t]
        else:
            a = {"ticker": t, "nombre": s.get("nombre"), "precio_actual_usd": s.get("precio"),
                 "dy": {"dy_pct": s.get("dy_pct")}, "pb": s.get("pb"), "payout_pct": s.get("payout_pct"),
                 "per": s.get("per"), "buffett": _seg_buffett(s), "fund": {}}
        out["registros"][t] = {"nombre": a.get("nombre"), "buffett": a.get("buffett") or {}, "per": a.get("per"), "dy": a.get("dy") or {}}
        if not s and not completo:
            out["usa"][t] = {"veredicto": "Sin datos", "agregada": True, "criterios": {},
                             "sin_datos": "a\u00fan no tiene evaluaci\u00f3n diaria del Radar (se suma en la pr\u00f3xima)"}
            continue
        e = est.get(t)
        if e and (e.get("inc") or e.get("cf")):
            if not completo:
                roe, dist = _roe_agregada(t, e)
                a["fund"] = {"roe_pct": roe, "roe_distorsionado": dist}
            try:
                l = lente_usa(a, e)
                l["agregada"] = True
                out["usa"][t] = l
                out["analisis"][t] = analisis_usa(a, l, mercado)
                continue
            except Exception as ex:
                print("  %s: lente agregada fallo (%s: %s)" % (t, type(ex).__name__, ex))
        if t in ant_us and ant_us[t].get("criterios"):
            out["usa"][t] = ant_us[t]
            try:
                out["analisis"][t] = analisis_usa(a, ant_us[t], mercado)
            except Exception:
                pass
        else:
            out["usa"][t] = {"veredicto": "Sin datos", "agregada": True, "criterios": {},
                             "sin_datos": "no se pudieron bajar sus estados anuales de Yahoo"}
    return out


def oportunidades_agregadas(ag, mercado):
    """Mismos cortes que oportunidades_valor, aplicados a las agregadas del Radar."""
    tasa = (mercado.get("tasa_usa") or {}).get("valor")
    regs = ag.get("registros") or {}
    out = []
    for t, l in (ag.get("usa") or {}).items():
        rg = regs.get(t) or {}
        if tipo_usa(rg) == "growth":
            o = _opp_growth(dict(rg, ticker=t), l, tasa, "usa", {"agregada": True})
            if o:
                out.append(o)
            continue
        if not l or l.get("veredicto") != "Pasa el filtro":
            continue
        r = _cr(l, "retorno_esperado").get("valor")
        b = (regs.get(t) or {}).get("buffett") or {}
        nota = (b.get("calidad") or {}).get("nota")
        senal = (b.get("margen") or {}).get("senal")
        if r is None or r < R_EXIGIDO or not nota or nota == "No califica" or not senal or senal in ("Sin margen", "Sin owner earnings"):
            continue
        k = l.get("calc") or {}
        out.append({"mercado": "usa", "ticker": t, "nombre": (regs.get(t) or {}).get("nombre"), "retorno": _r(r),
                    "dy_pct": _r(k.get("dy"), 2), "g_pct": _r(k.get("g"), 2), "g_usado": k.get("g_usado"), "agregada": True,
                    "razones": ["Lente Casanegra: pasa el filtro, %s%% esperado al a\u00f1o" % _n(r),
                                "Lente Buffett: %s, precio %s" % (nota, senal.lower()),
                                "Retorno que compras: %s" % (_cr(l, "retorno_compras").get("detalle") or "s/d")]})
    if tasa:
        for t, x in (ag.get("etf") or {}).items():
            r = x.get("retorno")
            if r is None or x.get("opciones") or x.get("tono") == "neg" or r < tasa + 3:
                continue
            out.append({"mercado": "etf", "ticker": t, "nombre": None, "retorno": r, "agregada": True,
                        "dy_pct": x.get("dy_pct"), "g_pct": x.get("g_pct"), "g_usado": "crecimiento del dividendo 3 a\u00f1os",
                        "razones": ["Retorno esperado %s%%, %s puntos sobre el bono de EE. UU. (%s%%)" % (_n(r), _n(r - tasa), _n(tasa, 2)),
                                    x.get("conclusion", "")]})
    return out

# ---------------------------------------------------------------- USA
def estados_usa(tickers):
    import yfinance as yf
    out = {}
    for tk in tickers:
        for intento in range(3):
            try:
                t = yf.Ticker(tk)
                out[tk] = {
                    "inc": _serie_df(t.income_stmt), "cf": _serie_df(t.cashflow), "bs": _serie_df(t.balance_sheet),
                }
                break
            except Exception as e:
                print("  %s intento %d: %s" % (tk, intento + 1, type(e).__name__))
                time.sleep(10 * (intento + 1))
    return out


def _serie_df(df):
    res = {}
    if df is None or getattr(df, "empty", True):
        return res
    for fila in df.index:
        d = {}
        for col, v in df.loc[fila].items():
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if fv != fv:
                continue
            d[int(col.year if hasattr(col, "year") else str(col)[:4])] = fv
        if d:
            res[str(fila)] = dict(sorted(d.items()))
    return res


def _f(d, *claves):
    for k in claves:
        if k in d:
            return d[k]
    return {}


def lente_usa(a, est):
    crit = {}
    inc, cf, bs = (est or {}).get("inc", {}), (est or {}).get("cf", {}), (est or {}).get("bs", {})
    ni = _f(inc, "Net Income", "Net Income Common Stockholders")
    ocf = _f(cf, "Operating Cash Flow")
    capex = _f(cf, "Capital Expenditure")
    fcf = _f(cf, "Free Cash Flow") or {y: ocf[y] + capex.get(y, 0.0) for y in ocf}
    divs = _f(cf, "Cash Dividends Paid", "Common Stock Dividend Paid")
    anos = sorted(set(ni) & set(fcf))
    crit["caja"], serie = c_grafico_amigo(anos, [ni[y] for y in anos], [fcf[y] for y in anos],
                                         ocf=[ocf.get(y) for y in anos] if all(y in ocf for y in anos) else None)

    anos_d = [y for y in anos if abs(divs.get(y, 0.0)) > 0]
    if anos_d:
        crit["dividendo"] = c_dividendo(sum(abs(divs[y]) for y in anos_d), sum(fcf[y] for y in anos_d),
                                        "%s a %s" % (anos_d[0], anos_d[-1]))
    else:
        crit["dividendo"] = _sd("Dividendo pagado con caja libre, no con deuda", "no paga dividendos", critico=True)

    ya = sorted(set(ocf) & set(capex))
    crit["capex"] = c_capex(sum(-capex[y] for y in ya), sum(ocf[y] for y in ya)) if ya else _sd(
        "Negocio liviano: poco CAPEX", "sin CAPEX en los estados")

    gw = _f(bs, "Goodwill")
    dta = _f(bs, "Non Current Deferred Taxes Assets", "Deferred Tax Assets")
    eq = _f(bs, "Stockholders Equity", "Common Stock Equity")
    if eq:
        y = max(eq)
        crit["papel"] = c_papel(gw.get(y), dta.get(y), eq[y], "12/%s" % y) if (gw or dta) else _crit(
            "Activos de papel bajo control", "ok", "sin plusval\u00eda ni impuestos diferidos relevantes informados (%s)" % y, 0.0,
            critico=True)
    else:
        crit["papel"] = _sd("Activos de papel bajo control", "sin patrimonio en el balance", critico=True)

    rec = _f(bs, "Accounts Receivable", "Receivables")
    invt = _f(bs, "Inventory")
    ven = _f(inc, "Total Revenue", "Operating Revenue")
    ys = sorted(set(ven) & (set(rec) | set(invt)))
    if len(ys) >= 2:
        y0, y1 = ys[-2], ys[-1]
        crit["capital_trabajo"] = c_capital_trabajo(rec.get(y0, 0) + invt.get(y0, 0), rec.get(y1, 0) + invt.get(y1, 0),
                                                    ven[y0], ven[y1], "%s contra %s" % (y1, y0))
    else:
        crit["capital_trabajo"] = _sd("Cuentas por cobrar e inventario acompa\u00f1an a las ventas", "sin dos a\u00f1os comparables")

    fund = a.get("fund") or {}
    roe = fund.get("roe_pct")
    nota = None
    if fund.get("roe_distorsionado") or (_ok(roe) and roe > 60):
        nota = "ROE inflado por recompras (patrimonio chico): el libro no refleja el negocio, como dice la Lente Buffett."
    crit["retorno_compras"] = c_retorno_compras(roe, a.get("pb"), nota)

    payout = (a.get("payout_pct") or 0.0) / 100.0
    g_sost, g_bruto = g_sostenible(roe, payout)
    _sh = _f(bs, "Ordinary Shares Number", "Share Issued")
    cb = cagr_bpa([(y, ni[y] / _sh[y]) for y in ni if _sh.get(y)])
    g, g_bpa, g_usado = g_con_bpa(g_sost, g_bruto, cb)
    det_g = None
    if g is not None:
        det_g = "Crecimiento sostenible = ROE %s%% x (1 - payout %s%%) = %s%%%s." % (
            _num(roe), _num(payout * 100, 0), _num(g_bruto),
            (", con tope %s%%" % _num(G_TOPE, 0)) if g_bruto > G_TOPE else "") + texto_g(g, g_sost, g_bruto, cb, g_usado)
    crit["retorno_esperado"] = c_retorno_esperado((a.get("dy") or {}).get("dy_pct") or 0.0, g, det_g)

    sh = _f(bs, "Ordinary Shares Number", "Share Issued")
    dil = None
    if len(sh) >= 2:
        y0, y1 = min(sh), max(sh)
        dil = {"desde": y0, "hasta": y1, "variacion_pct": round((sh[y1] / sh[y0] - 1) * 100, 1)}
    precio = a.get("precio_actual_usd")
    ni_prom = _media(list(ni.values()))
    n_acc = sh[max(sh)] if sh else None
    per_norm = precio / (ni_prom / n_acc) if (precio and ni_prom and n_acc and ni_prom > 0) else None
    capex_ult = None
    if len(ya) >= 2:
        capex_ult = {"ano": ya[-1], "capex": -capex[ya[-1]], "capex_ant": -capex[ya[-2]],
                     "var_pct": _r((capex[ya[-1]] / capex[ya[-2]] - 1) * 100) if capex[ya[-2]] else None,
                     "sobre_ocf_pct": _r(-capex[ya[-1]] / ocf[ya[-1]] * 100) if ocf.get(ya[-1]) else None}
    return {
        "veredicto": veredicto(crit),
        "criterios": crit,
        "datos": {"roe_pct": roe, "pb": a.get("pb"), "payout_pct": a.get("payout_pct"), "g_pct": _r(g),
                  "per_1_ano": a.get("per"), "per_normalizado": _r(per_norm), "dilucion": dil, "capex_ultimo": capex_ult},
        "grafico_amigo": [{"ano": s["ano"], "u": _r(s["utilidad_acum"] / 1e9, 2), "f": _r(s["fcf_acum"] / 1e9, 2)}
                          for s in (serie or [])],
        "grafico_unidad": "miles de millones de USD, acumulado",
        "tabla": [{"ano": y, "utilidad": ni.get(y), "flujo_op": ocf.get(y), "capex": capex.get(y), "fcf": fcf.get(y),
                   "dividendos": divs.get(y), "acciones": sh.get(y), "patrimonio": eq.get(y), "ventas": ven.get(y)} for y in anos],
        "tabla_unidad": "USD",
        "calc": {"plusvalia": gw.get(max(eq)) if eq else None, "imp_diferidos": dta.get(max(eq)) if eq else None,
                 "patrimonio": eq.get(max(eq)) if eq else None, "ano_balance": max(eq) if eq else None,
                 "cxc_inv": {str(y): rec.get(y, 0) + invt.get(y, 0) for y in ys[-2:]} if len(ys) >= 2 else None,
                 "ventas": {str(y): ven.get(y) for y in ys[-2:]} if len(ys) >= 2 else None,
                 "roe": roe, "pb": a.get("pb"), "payout": payout, "g_bruto": _r(g_bruto, 2), "g": _r(g, 2),
                 "g_sost": _r(g_sost, 2), "g_bpa": _r(g_bpa, 2), "g_usado": g_usado, "cagr_bpa": cb,
                 "dy": (a.get("dy") or {}).get("dy_pct"), "precio": precio, "ni_prom": ni_prom, "n_acciones": n_acc},
        "tipo": None,
        "fuente": "10-K anuales v\u00eda Yahoo Finance (%s)" % ("%s-%s" % (anos[0], anos[-1]) if anos else "s/d"),
    }


# ---------------------------------------------------------------- mercado
def yahoo_mercado():
    import yfinance as yf
    out = {}
    candidatos = (("ipsa", ("^IPSA", "^SPIPSA", "SPIPSA.SN", "^IPSA.SN"), "IPSA"),
                  ("ipsa", ("ECH",), "ETF de Chile en d\u00f3lares (ECH)"),
                  ("cobre", ("HG=F",), "Cobre (USD/lb)"),
                  ("dolar", ("CLP=X", "USDCLP=X"), "D\u00f3lar en pesos"),
                  ("tasa_usa", ("^TNX",), "Bono del Tesoro de EE. UU. a 10 a\u00f1os (%)"),
                  ("sp500", ("^GSPC",), "S&P 500"))
    for clave, tks, nombre in candidatos:
        if clave in out:
            continue
        try:
            h = None
            for tk in tks:
                try:
                    h = yf.Ticker(tk).history(period="2y")["Close"].dropna()
                except Exception:
                    h = None
                if h is not None and len(h) > 200:
                    break
                h = None
            if h is None:
                continue
            ult = float(h.iloc[-1])
            fecha = h.index[-1]
            hace = h[h.index <= fecha - __import__("pandas").Timedelta(days=365)]
            ini = h[h.index.year == fecha.year]
            if clave == "tasa_usa":
                out[clave] = {
                    "nombre": nombre, "valor": round(ult, 2), "fecha": str(fecha.date()),
                    "var_12m_pp": _r(ult - float(hace.iloc[-1]), 2) if not hace.empty else None,
                }
                continue
            out[clave] = {
                "nombre": nombre, "valor": round(ult, 2), "fecha": str(fecha.date()),
                "var_12m_pct": _r((ult / float(hace.iloc[-1]) - 1) * 100) if not hace.empty else None,
                "var_ano_pct": _r((ult / float(ini.iloc[0]) - 1) * 100) if not ini.empty else None,
            }
        except Exception as e:
            print("  Yahoo %s: %s" % (clave, type(e).__name__))
    return out


def termometro_chile(acciones, utilidades_9m, tc):
    """Las empresas de la lista de Jared: utilidades contra precio."""
    res = {"empresas": len(acciones)}
    # precio 12 meses, ponderado por capitalizacion
    pesos = var = 0.0
    for a in acciones:
        s = a.get("serie_precio") or []
        n, p = a.get("n_acciones"), a.get("precio_actual_clp")
        if len(s) >= 13 and n and p and s[-13].get("p"):
            cap = n * p
            var += cap * (p / s[-13]["p"] - 1)
            pesos += cap
    if pesos:
        res["precio_12m_pct"] = _r(var / pesos * 100)
    # utilidades: ultimo cierre anual contra el anterior (CMF, miles CLP normalizado)
    u1 = u0 = 0.0
    n_ok = 0
    ano = None
    crec = []
    for a in acciones:
        f = {r["ano"]: r for r in (a.get("flujos_5y") or []) if r.get("ano")}
        if not f:
            continue
        y = max(f)
        if _ok(f[y].get("utilidad")) and (y - 1) in f and _ok(f[y - 1].get("utilidad")):
            u1 += f[y]["utilidad"]
            u0 += f[y - 1]["utilidad"]
            n_ok += 1
            ano = y
            if f[y - 1]["utilidad"] > 0:
                crec.append(f[y]["utilidad"] / f[y - 1]["utilidad"] - 1)
    if u0 > 0:
        crec.sort()
        med = crec[len(crec) // 2] if len(crec) % 2 else (crec[len(crec) // 2 - 1] + crec[len(crec) // 2]) / 2 if crec else None
        res["utilidad_anual"] = {"ano": ano, "var_pct": _r((u1 / u0 - 1) * 100), "empresas": n_ok,
                                 "mediana_pct": _r(med * 100) if med is not None else None,
                                 "crecieron": sum(1 for x in crec if x > 0), "de": len(crec)}
    # utilidades a la fecha del ultimo trimestre (CMF), en CLP con un mismo dolar
    if utilidades_9m and utilidades_9m.get("empresas"):
        x1 = x0 = 0.0
        k = 0
        cr = []
        for t, u in utilidades_9m["empresas"].items():
            if _ok(u.get("u1")) and _ok(u.get("u0")):
                f = tc if u.get("moneda") == "USD" else 1.0
                x1 += u["u1"] * f
                x0 += u["u0"] * f
                k += 1
                if u["u0"] > 0:
                    cr.append(u["u1"] / u["u0"] - 1)
        if x0 > 0 and k:
            cr.sort()
            med = (cr[len(cr) // 2] if len(cr) % 2 else (cr[len(cr) // 2 - 1] + cr[len(cr) // 2]) / 2) if cr else None
            res["utilidad_trimestre"] = {"periodo": utilidades_9m["periodo"], "comparado": utilidades_9m["comparado"],
                                         "var_pct": _r((x1 / x0 - 1) * 100), "empresas": k,
                                         "mediana_pct": _r(med * 100) if med is not None else None,
                                         "crecieron": sum(1 for x in cr if x > 0), "de": len(cr)}
    # agregados de valorizacion
    cap = pat = ut = ut_prom = 0.0
    for a in acciones:
        f = sorted([r for r in (a.get("flujos_5y") or []) if r.get("ano")], key=lambda r: r["ano"])
        n, p = a.get("n_acciones"), a.get("precio_actual_clp")
        if not f or not n or not p or not _ok(f[-1].get("patrimonio")) or not _ok(f[-1].get("utilidad")):
            continue
        us = [r["utilidad"] for r in f if _ok(r.get("utilidad"))]
        cap += n * p
        pat += f[-1]["patrimonio"] * 1000.0
        ut += f[-1]["utilidad"] * 1000.0
        ut_prom += sum(us) / len(us) * 1000.0
    if pat > 0:
        res["bolsa_libro"] = _r(cap / pat, 2)
        res["roe_pct"] = _r(ut / pat * 100)
    if ut_prom > 0:
        res["per_normalizado"] = _r(cap / ut_prom)
    # lectura
    base = res.get("utilidad_trimestre") or res.get("utilidad_anual") or {}
    u = base.get("mediana_pct") if base.get("mediana_pct") is not None else base.get("var_pct")
    pr = res.get("precio_12m_pct")
    if _ok(u) and _ok(pr):
        brecha = u - pr
        res["brecha_pp"] = _r(brecha)
        res["brecha_base"] = "mediana de las utilidades contra precio ponderado de 12 meses"
        if brecha >= 10:
            res["lectura"] = "Las empresas ganan m\u00e1s y el precio no las sigui\u00f3: como dice Casanegra, hicieron la pega y el mercado se tom\u00f3 una pausa."
        elif brecha <= -10:
            res["lectura"] = "El precio subi\u00f3 m\u00e1s que las utilidades: el mercado se adelant\u00f3 a los resultados."
        else:
            res["lectura"] = "Precio y utilidades se mueven parecido."
    return res


def megacaps(est_usa):
    """CAPEX agregado de las acciones USA de la lista (la duda de Casanegra con la IA)."""
    c1 = c0 = o1 = 0.0
    k = 0
    ano = None
    for tk, est in (est_usa or {}).items():
        cf = est.get("cf", {})
        capex, ocf = _f(cf, "Capital Expenditure"), _f(cf, "Operating Cash Flow")
        ys = sorted(set(capex) & set(ocf))
        if len(ys) < 2:
            continue
        c1 += -capex[ys[-1]]
        c0 += -capex[ys[-2]]
        o1 += ocf[ys[-1]]
        k += 1
        ano = ys[-1]
    if not k or c0 <= 0 or o1 <= 0:
        return None
    return {"empresas": k, "ano": ano, "capex_musd": round(c1 / 1e6), "capex_var_pct": _r((c1 / c0 - 1) * 100),
            "capex_sobre_flujo_op_pct": _r(c1 / o1 * 100)}


# ---------------------------------------------------------------- principal
def _leer(nombre, defecto=None):
    p = REPO / nombre
    if not p.exists():
        return defecto
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return defecto


def main():
    sin_red = "--sin-red" in sys.argv
    chile = (_leer("acciones_chilenas.json") or {}).get("acciones") or []
    usa = (_leer("acciones_usa_data.json") or {}).get("acciones") or []
    anterior = _leer("casanegra.json") or {}

    cmf, u9m = {}, None
    est_usa, merc = {}, {}
    if not sin_red:
        try:
            cmf, u9m = cmf_detalle([a["ticker"] for a in chile])
        except Exception as e:
            print("CMF detalle fallo: %s %s" % (type(e).__name__, e))
        try:
            est_usa = estados_usa([a["ticker"] for a in usa])
        except Exception as e:
            print("Yahoo USA fallo: %s" % type(e).__name__)
        try:
            merc = yahoo_mercado()
        except Exception as e:
            print("Yahoo mercado fallo: %s" % type(e).__name__)
    # sin dato nuevo, conserva lo anterior (no borra lo que ya se habia medido)
    ant_cl = {k: v for k, v in ((anterior.get("chile") or {}).items())}
    ant_us = {k: v for k, v in ((anterior.get("usa") or {}).items())}

    import buffett
    ajustes = {}
    if not sin_red:
        try:
            ajustes = flujos_tras_intereses({a["ticker"]: [r["ano"] for r in (a.get("flujos_5y") or []) if r.get("ano")]
                                              for a in chile})
        except Exception as e:
            print("Flujo tras intereses fallo: %s %s" % (type(e).__name__, e))
    res_cl = {}
    for a in chile:
        t = a["ticker"]
        extra = cmf.get(t) or (ant_cl.get(t) or {}).get("_cmf")
        aj = ajustes.get(t)
        if aj is None and (ant_cl.get(t) or {}).get("_ajuste"):
            aj = {int(k): v for k, v in ant_cl[t]["_ajuste"].items()}
        try:
            a2, ajustado = ajustar_flujos(a, aj)
            l = lente_chile(a2, extra, ajustado)
            l["_cmf"] = extra
            l["_ajuste"] = {str(k): v for k, v in (aj or {}).items()}
            # Lente Buffett con el flujo tras intereses (decision de Jared, 24-dic-2026).
            # Se calcula siempre: la publicacion del PC usa el flujo antes de intereses.
            b = buffett.lente_chile(a2)
            if ajustado:
                b["fuente"] = b.get("fuente", "") + "; flujo de caja libre tras intereses" + (
                    " (holding: flujo total de operaci\u00f3n)" if t in HOLDINGS else "")
            l["buffett_respaldo"] = b
            res_cl[t] = l
        except Exception as e:
            print("  %s: lente fallo (%s: %s)" % (t, type(e).__name__, e))
            if t in ant_cl:
                res_cl[t] = ant_cl[t]

    res_us = {}
    for a in usa:
        t = a["ticker"]
        if t in est_usa:
            try:
                res_us[t] = lente_usa(a, est_usa[t])
                continue
            except Exception as e:
                print("  %s: lente USA fallo (%s: %s)" % (t, type(e).__name__, e))
        if t in ant_us:
            res_us[t] = ant_us[t]

    tc = (merc.get("dolar") or {}).get("valor") or ((anterior.get("mercado") or {}).get("dolar") or {}).get("valor") or 945.0
    # PER actual: precio de hoy / utilidad por accion de los ultimos 12 meses (ultimo estado CMF)
    for a in chile:
        t = a["ticker"]
        l = res_cl.get(t)
        ce = (l or {}).get("_cmf") or {}
        try:
            u1, u0, ud = ce.get("util_per"), ce.get("util_per_ant"), ce.get("util_anual")
            n, px = a.get("n_acciones"), a.get("precio_actual_clp")
            if not (l and n and px and _ok(u1) and _ok(ud)):
                continue
            mm = (ce.get("periodo") or "")[:2]
            if mm == "12":
                u12 = ud
            elif _ok(u0):
                u12 = u1 + ud - u0
            else:
                continue
            if ce.get("moneda") == "USD":
                u12 = u12 * tc
            bpa = u12 / n
            d = l.setdefault("datos", {})
            d["bpa_12m"] = round(bpa, 2)
            d["per_actual"] = round(px / bpa, 1) if bpa > 0 else None
            d["per_actual_base"] = "12 meses a %s" % ce.get("periodo")
        except Exception as e:
            print("  %s: PER actual fallo (%s)" % (t, type(e).__name__))
    term = termometro_chile(chile, u9m, tc)
    ant_m = anterior.get("mercado") or {}
    if not term.get("utilidad_trimestre") and (ant_m.get("termometro") or {}).get("utilidad_trimestre"):
        term["utilidad_trimestre"] = ant_m["termometro"]["utilidad_trimestre"]
    mega = megacaps(est_usa) or ant_m.get("megacaps_usa")
    mercado = {
        "termometro": term,
        "ipsa": merc.get("ipsa") or ant_m.get("ipsa"),
        "cobre": merc.get("cobre") or ant_m.get("cobre"),
        "dolar": merc.get("dolar") or ant_m.get("dolar"),
        "megacaps_usa": mega,
        "tasa_usa": merc.get("tasa_usa") or ant_m.get("tasa_usa"),
        "sp500": merc.get("sp500") or ant_m.get("sp500"),
    }

    analisis = analisis_todos(chile, usa, res_cl, res_us, mercado)
    try:
        agregadas = agregadas_radar(chile, usa, mercado, anterior.get("agregadas") or {}, sin_red)
    except Exception as e:
        print("Agregadas del Radar fallo: %s %s" % (type(e).__name__, e))
        agregadas = anterior.get("agregadas") or {}
    oport = oportunidades_valor(chile, usa, res_cl, res_us, analisis, mercado)
    try:
        oport = sorted(oport + oportunidades_agregadas(agregadas, mercado), key=lambda x: -(x["retorno"] or 0))
    except Exception as e:
        print("Oportunidades agregadas fallo: %s" % type(e).__name__)
    salida = {
        "actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "version": 1,
        "parametros": {"r_exigido_pct": R_EXIGIDO, "g_tope_pct": G_TOPE,
                       "umbrales": {"caja": [CAJA_OK, CAJA_MID], "dividendo": [DIV_OK, DIV_MID],
                                    "capex_pct": [CAPEX_OK, CAPEX_MID], "papel_pct": [PAPEL_OK, PAPEL_MID],
                                    "capital_trabajo_pp": [CT_OK, CT_MID], "retorno_compras_pct": [RC_OK, RC_MID],
                                    "retorno_esperado_pct": [RE_OK, RE_MID]}},
        "chile": res_cl,
        "usa": res_us,
        "mercado": mercado,
        "lectura_hoy": lectura_hoy(res_cl, res_us, mercado, usa=usa, agregadas=agregadas),
        "analisis": analisis,
        "oportunidades_valor": oport,
        "agregadas": agregadas,
    }
    tmp = SALIDA.with_suffix(".tmp")
    tmp.write_text(json.dumps(salida, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    os.replace(tmp, SALIDA)
    print("casanegra.json: %d Chile, %d USA" % (len(res_cl), len(res_us)))
    for t, l in res_cl.items():
        print("  %-11s %-15s %s" % (t, l["veredicto"], " ".join("%s=%s" % (k, c["estado"]) for k, c in l["criterios"].items())))
    for t, l in res_us.items():
        print("  %-11s %-15s %s" % (t, l["veredicto"], " ".join("%s=%s" % (k, c["estado"]) for k, c in l["criterios"].items())))
    for t, l in (agregadas.get("usa") or {}).items():
        print("  agregada %-8s %-15s %s" % (t, l.get("veredicto"), l.get("sin_datos") or " ".join("%s=%s" % (k, c["estado"]) for k, c in (l.get("criterios") or {}).items())))
    print(json.dumps(mercado, ensure_ascii=False)[:1500])
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("## Lente Casanegra\n\n| Acci\u00f3n | Veredicto |\n|---|---|\n")
            for t, l in list(res_cl.items()) + list(res_us.items()):
                f.write("| %s | %s |\n" % (t, l["veredicto"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
