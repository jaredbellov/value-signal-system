# -*- coding: utf-8 -*-
"""
LENTE BUFFETT
=============
Tres ideas de las cartas de Warren Buffett a los accionistas de Berkshire
(1977-2024), aplicadas a las acciones de Value Signal:

1. Filtro de calidad (cartas 1977, 1987, 2007, 2019): retorno alto sobre el
   capital, estable en el tiempo (senal de foso), caja que acompana a la
   utilidad y poca deuda.
2. Owner earnings y margen de seguridad (1986, 1991, 2000, 2012): lo que el
   negocio deja libre para el dueno, un valor intrinseco en rango y la senal
   "con margen" cuando el precio esta en 80% o menos del valor conservador.
3. Valoracion para negocios de poco capital (1983, 1996): cuando el
   patrimonio contable no refleja el negocio (ROE muy alto o distorsionado por
   recompras), el P/B y el numero de Graham enganan; manda el margen sobre
   owner earnings.

Este modulo solo calcula. No compra, no vende y no envia avisos.
"""

R_DESCUENTO = 0.10      # vara minima de Buffett: ~10% antes de impuestos (carta 2002)
G_MAX = 0.05            # crecimiento perpetuo maximo en el valor base
MARGEN_SEGURIDAD = 0.80  # "dollar bills for 80 cents or less" (carta 2012)
RETORNO_MIN_PCT = 15.0  # retorno sobre capital minimo
FCF_COBERTURA_MIN = 0.7  # caja acumulada / utilidad acumulada
MIN_ANOS = 3

NOTA_TOP = "Negocio Buffett"
NOTA_BUENA = "Buena"
NOTA_NO = "No califica"
NOTA_SD = "Sin datos"


def _num(v, d=1):
    if v is None:
        return "s/d"
    return ("%.*f" % (d, float(v))).replace(".", ",")


def _limpio(xs):
    return [float(x) for x in (xs or []) if x is not None]


def calidad(retornos_pct, fcf_cobertura, deuda_ok, deuda_detalle,
            nombre_retorno="ROE", fcf_anos=None):
    """Nota de calidad Buffett sobre 4 criterios.

    retornos_pct: retorno anual sobre capital (ROE o ROIC) en %, por ano.
    fcf_cobertura: FCF acumulado / utilidad acumulada (o None).
    deuda_ok: True / False / None (sin dato), con su texto en deuda_detalle.
    """
    rs = _limpio(retornos_pct)
    crit = {}

    # 1) Retorno alto sobre el capital
    if len(rs) >= MIN_ANOS:
        prom = sum(rs) / len(rs)
        crit["retorno"] = {
            "titulo": "%s promedio alto" % nombre_retorno,
            "estado": "ok" if prom >= RETORNO_MIN_PCT else "falla",
            "detalle": "%s promedio %s%% en %d a\u00f1os (m\u00ednimo %s%%)" % (
                nombre_retorno, _num(prom), len(rs), _num(RETORNO_MIN_PCT, 0)),
            "valor": round(prom, 1),
        }
        # 2) Estable: ningun ano negativo ni bajo la mitad del promedio (foso)
        minimo = min(rs)
        estable = prom > 0 and minimo > 0 and minimo >= 0.5 * prom
        crit["estabilidad"] = {
            "titulo": "Retorno estable (se\u00f1al de foso)",
            "estado": "ok" if estable else "falla",
            "detalle": "peor a\u00f1o %s%% contra promedio %s%% (m\u00ednimo: la mitad del promedio)" % (
                _num(minimo), _num(prom)),
            "valor": round(minimo, 1),
        }
    else:
        for k, t in (("retorno", "%s promedio alto" % nombre_retorno),
                     ("estabilidad", "Retorno estable (se\u00f1al de foso)")):
            crit[k] = {"titulo": t, "estado": "sin_datos",
                       "detalle": "menos de %d a\u00f1os con datos" % MIN_ANOS, "valor": None}

    # 3) La caja acompana a la utilidad
    if fcf_cobertura is None:
        crit["caja"] = {"titulo": "La caja acompa\u00f1a a la utilidad", "estado": "sin_datos",
                        "detalle": "sin datos suficientes de flujo de caja", "valor": None}
    else:
        crit["caja"] = {
            "titulo": "La caja acompa\u00f1a a la utilidad",
            "estado": "ok" if fcf_cobertura >= FCF_COBERTURA_MIN else "falla",
            "detalle": "flujo de caja libre %sx la utilidad%s (m\u00ednimo %sx)" % (
                _num(fcf_cobertura, 2),
                (" de %d a\u00f1os" % fcf_anos) if fcf_anos else "",
                _num(FCF_COBERTURA_MIN, 1)),
            "valor": round(float(fcf_cobertura), 2),
        }

    # 4) Poca deuda
    crit["deuda"] = {"titulo": "Poca deuda",
                     "estado": "sin_datos" if deuda_ok is None else ("ok" if deuda_ok else "falla"),
                     "detalle": deuda_detalle or "sin dato de deuda", "valor": None}

    estados = [c["estado"] for c in crit.values()]
    puntos = estados.count("ok")
    con_dato = len(estados) - estados.count("sin_datos")
    if con_dato < 3:
        nota = NOTA_SD
    elif puntos == 4:
        nota = NOTA_TOP
    elif puntos == 3:
        nota = NOTA_BUENA
    else:
        nota = NOTA_NO
    return {"nota": nota, "puntos": puntos, "de": 4, "criterios": crit}


def owner_earnings(fcf_anuales, utilidades_anuales):
    """Owner earnings anual conservador.

    Buffett (1986): utilidad + depreciacion - inversion de mantencion. Con los
    datos publicos se aproxima con el flujo de caja libre promedio, y se toma
    el MENOR entre ese promedio y la utilidad promedio: asi una venta de
    activos o un ano excepcional no inflan el valor.
    """
    f = _limpio(fcf_anuales)
    u = _limpio(utilidades_anuales)
    if len(f) < MIN_ANOS:
        return None
    fp = sum(f) / len(f)
    if len(u) >= MIN_ANOS:
        up = sum(u) / len(u)
        return min(fp, up)
    return fp


def margen(oe_por_accion, precio, g_hist):
    """Valor intrinseco en rango y senal de margen de seguridad.

    Valor = OE x (1+g) / (r - g), la perpetuidad que Buffett usa de ejemplo en
    la carta de 1991. Conservador: g = 0. Base: g = crecimiento historico,
    entre 0% y 5%. r = 10%.
    """
    if oe_por_accion is None or not precio:
        return None
    g = 0.0 if g_hist is None else max(0.0, min(G_MAX, float(g_hist)))
    out = {
        "oe_por_accion": round(oe_por_accion, 4),
        "oe_yield_pct": round(oe_por_accion / precio * 100, 2),
        "r_pct": R_DESCUENTO * 100,
        "g_base_pct": round(g * 100, 1),
        "valor_conservador": None,
        "valor_base": None,
        "precio_con_margen": None,
        "margen_pct": None,
        "senal": "Sin owner earnings",
    }
    if oe_por_accion <= 0:
        return out
    v_cons = oe_por_accion / R_DESCUENTO
    v_base = oe_por_accion * (1 + g) / (R_DESCUENTO - g)
    out.update({
        "valor_conservador": round(v_cons, 2),
        "valor_base": round(v_base, 2),
        "precio_con_margen": round(v_cons * MARGEN_SEGURIDAD, 2),
        "margen_pct": round((1 - precio / v_cons) * 100, 1),
        "senal": senal(precio, v_cons, v_base),
    })
    return out


def senal(precio, v_cons, v_base):
    if not v_cons or v_cons <= 0:
        return "Sin owner earnings"
    if precio <= v_cons * MARGEN_SEGURIDAD:
        return "Con margen"
    if precio <= v_base:
        return "Razonable"
    return "Sin margen"


def cagr(primero, ultimo, anos):
    try:
        if primero is None or ultimo is None or primero <= 0 or ultimo <= 0 or anos <= 0:
            return None
        return (ultimo / primero) ** (1.0 / anos) - 1.0
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Chile: datos CMF que ya trae acciones_chilenas.json
# ---------------------------------------------------------------------------
def lente_chile(a):
    """Calcula el bloque 'buffett' de una accion chilena (sin red)."""
    flujos = sorted([r for r in (a.get("flujos_5y") or []) if r.get("ano")],
                    key=lambda r: r["ano"])
    roes = [r["utilidad"] / r["patrimonio"] * 100 for r in flujos
            if r.get("utilidad") is not None and r.get("patrimonio")]
    cal = a.get("calidad") or {}
    end_x, end_max = cal.get("endeudamiento_x"), cal.get("endeudamiento_max_x")
    if end_x is None:
        deuda_ok, deuda_det = None, "endeudamiento sin dato en la CMF"
    else:
        deuda_ok = end_x <= (end_max or 1.5)
        deuda_det = "endeudamiento %sx (m\u00e1ximo %sx)" % (_num(end_x, 2), _num(end_max or 1.5, 1))
    q = calidad(roes, cal.get("fcf_cobertura"), deuda_ok, deuda_det, "ROE",
                cal.get("fcf_anos"))

    oe_total = owner_earnings([r.get("fcf") for r in flujos], [r.get("utilidad") for r in flujos])
    n, precio = a.get("n_acciones"), a.get("precio_actual_clp")
    m = None
    if oe_total is not None and n and precio:
        # flujos_5y viene en miles de CLP (normalizado)
        oe_ps = oe_total * 1000.0 / n
        g = cal.get("bpa_cagr_pct")
        m = margen(oe_ps, precio, None if g is None else g / 100.0)
    return {
        "calidad": q,
        "margen": m,
        "fuente": "CMF (flujos de %d a\u00f1os) y precio de cierre" % len(flujos),
        "metodo": ("Owner earnings = el menor entre el flujo de caja libre promedio y la "
                   "utilidad promedio. Valor = OE x (1+g)/(r-g), r 10%; conservador g 0%, "
                   "base g = crecimiento del BPA entre 0% y 5%."),
    }


# ---------------------------------------------------------------------------
# USA: estados anuales de Yahoo (10-K)
# ---------------------------------------------------------------------------
def _fila(df, claves):
    if df is None or getattr(df, "empty", True):
        return None
    for k in claves:
        if k in df.index:
            return df.loc[k]
    return None


def _serie(df, claves):
    """Valores anuales (del mas antiguo al mas nuevo), sin NaN."""
    fila = _fila(df, claves)
    if fila is None:
        return {}
    out = {}
    for col, v in fila.items():
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if fv != fv:  # NaN
            continue
        ano = col.year if hasattr(col, "year") else str(col)[:4]
        out[int(ano)] = fv
    return dict(sorted(out.items()))


def lente_usa(t, precio, acciones_info=None):
    """Bloque 'buffett' de una accion USA a partir de un yfinance.Ticker."""
    inc = getattr(t, "income_stmt", None)
    cf = getattr(t, "cashflow", None)
    bs = getattr(t, "balance_sheet", None)
    ni = _serie(inc, ("Net Income", "Net Income Common Stockholders"))
    fcf = _serie(cf, ("Free Cash Flow",))
    if not fcf:
        ocf = _serie(cf, ("Operating Cash Flow",))
        capex = _serie(cf, ("Capital Expenditure",))
        fcf = {y: ocf[y] + capex.get(y, 0.0) for y in ocf}
    ic = _serie(bs, ("Invested Capital",))
    if not ic:
        eq = _serie(bs, ("Stockholders Equity", "Common Stock Equity"))
        debt = _serie(bs, ("Total Debt",))
        ic = {y: eq[y] + debt.get(y, 0.0) for y in eq}
    debt = _serie(bs, ("Total Debt",))
    shares = _serie(bs, ("Ordinary Shares Number", "Share Issued"))

    anos = sorted(set(ni) & set(ic))
    roics = [ni[y] / ic[y] * 100 for y in anos if ic[y] > 0]

    comunes = sorted(set(ni) & set(fcf))
    cob, n_cob = None, len(comunes)
    if n_cob >= MIN_ANOS:
        u = sum(ni[y] for y in comunes)
        f = sum(fcf[y] for y in comunes)
        if u > 0:
            cob = f / u

    deuda_ok, deuda_det = None, None
    if fcf and debt:
        y = max(debt)
        fcf_prom = sum(fcf.values()) / len(fcf)
        if fcf_prom > 0:
            anos_pago = debt[y] / fcf_prom
            deuda_ok = anos_pago <= 3.0
            deuda_det = "la deuda total se paga con %s a\u00f1os de flujo de caja libre (m\u00e1ximo 3)" % (
                _num(anos_pago, 1))
        else:
            deuda_ok, deuda_det = False, "flujo de caja libre promedio negativo"
    q = calidad(roics, cob, deuda_ok, deuda_det, "ROIC", n_cob)

    n_acc = None
    if shares:
        n_acc = shares[max(shares)]
    if not n_acc and acciones_info:
        n_acc = acciones_info
    oe_total = owner_earnings(list(fcf.values()), list(ni.values()))
    g = None
    if len(ni) >= 2:
        ys = sorted(ni)
        g = cagr(ni[ys[0]], ni[ys[-1]], ys[-1] - ys[0])
    m = None
    if oe_total is not None and n_acc and precio:
        m = margen(oe_total / n_acc, precio, g)

    recompras = None
    if len(shares) >= 2:
        ys = sorted(shares)
        recompras = {
            "desde": ys[0], "hasta": ys[-1],
            "variacion_pct": round((shares[ys[-1]] / shares[ys[0]] - 1) * 100, 1),
        }
    return {
        "calidad": q,
        "margen": m,
        "recompras": recompras,
        "anos": [min(ni), max(ni)] if ni else None,
        "fuente": "10-K anuales v\u00eda Yahoo Finance",
        "metodo": ("ROIC = utilidad / capital invertido (patrimonio + deuda). Owner earnings = "
                   "el menor entre el flujo de caja libre promedio y la utilidad promedio. "
                   "Valor = OE x (1+g)/(r-g), r 10%; conservador g 0%, base g = crecimiento "
                   "de la utilidad entre 0% y 5%."),
    }


def capital_liviano(roe_pct, roe_distorsionado):
    """Negocio de poco capital: el libro no refleja el valor (carta 1983)."""
    return bool(roe_distorsionado) or (roe_pct is not None and roe_pct > 25.0)


def valoracion_capital_liviano(val_multiples, lente):
    """Reemplaza el veredicto por multiplos (PER, P/B, Graham) por el margen
    sobre owner earnings. Conserva los multiplos como referencia."""
    m = (lente or {}).get("margen") or {}
    s = m.get("senal")
    mapa = {"Con margen": "Barata", "Razonable": "Razonable", "Sin margen": "Cara"}
    if s not in mapa:
        return val_multiples
    nuevo = dict(val_multiples)
    nuevo["status_multiplos"] = val_multiples.get("status")
    nuevo["status"] = mapa[s]
    nuevo["metodo"] = "owner_earnings"
    return nuevo
