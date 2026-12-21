# -*- coding: utf-8 -*-
"""Lector de estados financieros CMF desde la nube (sin el PC).

Fuente: el archivo publico en TXT de estados financieros IFRS que la CMF
publica para todas las empresas en
https://www.cmfchile.cl/institucional/estadisticas/estadisticas_ifrs.php
(ver_archivo.php?inicio=AAAAMM&termino=AAAAMM). Es una descarga abierta, sin
captcha ni inicio de sesion. Formato por linea:
  periodo;rut;razon social;I|C;moneda;cuenta;valor (pesos o dolares);TAX;reporte

Actualiza en acciones_chilenas.json los mismos datos que antes armaba el PC con
mcp-bolsa: bloque "cmf" (ultimo trimestre), flujos_5y / bpa_5y (cierres
anuales) y la puerta de calidad. Tambien mantiene flujos_historicos.json.

HABITAT es una AFP: reporta a la Superintendencia de Pensiones, no esta en el
archivo de la CMF. Sus datos quedan tal como los publico el PC.

Uso:
  python cmf_nube.py --comparar     calcula y compara con lo publicado, sin escribir
  python cmf_nube.py --actualizar   escribe acciones_chilenas.json y flujos_historicos.json
"""
import ast, io, json, os, re, sys, time, unicodedata, zipfile
from datetime import date
from pathlib import Path

import requests

REPO = Path(__file__).resolve().parent
JSON_PATH = REPO / "acciones_chilenas.json"
FLUJOS_PATH = REPO / "flujos_historicos.json"
EMITIDAS_PATH = REPO / "acciones_emitidas.json"
URL = "https://www.cmfchile.cl/institucional/estadisticas/ver_archivo.php?inicio={i}&termino={t}"

RUTS = {
    "ZOFRI": "70285500", "PEHUENCHE": "96504980", "TRICAHUE": "96542300",
    "COLBUN": "96505760", "ENELGXCH": "91081000", "LIPIGAS": "96928510",
    "NTGCLGAS": "76609803", "SOQUICOM": "79768170", "QUINENCO": "91705000",
    "CENCOMALLS": "76433310", "ENELAM": "94271000", "AGUAS-A": "61808000",
    "PARAUCO": "94627000", "MALLPLAZA": "76017019", "CCU": "90413000",
    "OXIQUIM": "80326500",
}
TC_RESPALDO = {2021: 850.8, 2022: 861.2, 2023: 879.4, 2024: 996.0, 2025: 945.0}


# ---------------------------------------------------------------- descarga
_cache = {}


def bajar(inicio, termino=None):
    termino = termino or inicio
    clave = (inicio, termino)
    if clave in _cache:
        return _cache[clave]
    url = URL.format(i=inicio, t=termino)
    ultimo = None
    for intento in range(6):
        try:
            r = requests.get(url, timeout=(30, 300),
                             headers={"User-Agent": "Mozilla/5.0 value-signal-system"})
            r.raise_for_status()
            b = r.content
            if b[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(b))
                b = b"".join(z.read(n) for n in z.namelist())
            try:
                t = b.decode("utf-8")
            except UnicodeDecodeError:
                t = b.decode("latin-1")
            filas = [l.split(";") for l in t.splitlines() if l.count(";") >= 8]
            print(f"  CMF {inicio}-{termino}: {len(filas)} filas", flush=True)
            _cache[clave] = filas
            return filas
        except Exception as e:
            ultimo = e
            print(f"  CMF {inicio}-{termino} intento {intento + 1}: {type(e).__name__}", flush=True)
            time.sleep(20 * (intento + 1))
    raise ultimo


def filas_periodo(aaaamm):
    """Filas de un periodo. Desde 2025 la CMF publica un archivo por
    trimestre; los anos anteriores vienen en un archivo anual (03 a 12)."""
    aa = int(aaaamm[:4])
    if aa >= 2025:
        f = bajar(aaaamm)
    else:
        f = bajar(f"{aa}03", f"{aa}12")
    return [x for x in f if x[0] == aaaamm]


def ultimo_trimestre():
    hoy = date.today()
    cand = []
    for aa in range(hoy.year, hoy.year - 2, -1):
        for mm in (12, 9, 6, 3):
            if (aa, mm) < (hoy.year, hoy.month):
                cand.append(f"{aa}{mm:02d}")
    for p in cand:
        try:
            if len(filas_periodo(p)) > 1000:
                return p
        except Exception as e:
            print(f"  {p}: {type(e).__name__}")
    raise RuntimeError("No encontre ningun trimestre publicado en la CMF")


# ---------------------------------------------------------------- cuentas
def _norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def empresa(filas, rut):
    """Cuentas de una empresa: {(reporte, cuenta_normalizada): valor} (primera aparicion)."""
    out, meta = {}, None
    for f in filas:
        if f[1] != rut:
            continue
        meta = meta or {"tipo": f[3], "moneda": f[4], "nombre": f[2]}
        try:
            v = float(f[6])
        except ValueError:
            continue
        k = (f[8].strip(), _norm(f[5]))
        out.setdefault(k, v)
    return out, meta


def _v(c, reportes, *nombres):
    for n in nombres:
        n = _norm(n)
        for r in reportes:
            if (r, n) in c:
                return c[(r, n)]
    return None


ESF = ("ESF C/NC", "ESF OL")
ER = ("ERFG", "ERNG")
EF = ("EFMD", "EFMI")


def cuentas(c):
    return {
        "activos_corrientes": _v(c, ESF, "Activos corrientes totales"),
        "pasivos_corrientes": _v(c, ESF, "Pasivos corrientes totales"),
        "activos": _v(c, ESF, "Total de activos"),
        "pasivos": _v(c, ESF, "Total de pasivos"),
        "patrimonio": _v(c, ESF, "Patrimonio total"),
        "utilidad": _v(c, ER, "Ganancia (pérdida), atribuible a los propietarios de la controladora",
                       "Ganancia (pérdida)"),
        "ingresos": _v(c, ER, "Ingresos de actividades ordinarias"),
        # Igual que el PC (mcp-bolsa): flujo de la operacion ANTES de intereses,
        # impuestos y dividendos recibidos. Si la empresa no lo informa, se usa
        # el total de actividades de operacion.
        "flujo_op": _v(c, EF, "Flujos de efectivo netos procedentes de (utilizados en) operaciones",
                       "Flujos de efectivo netos procedentes de (utilizados en) actividades de operación"),
        "flujo_inv": _v(c, EF, "Flujos de efectivo netos procedentes de (utilizados en) actividades de inversión"),
        "flujo_fin": _v(c, EF, "Flujos de efectivo netos procedentes de (utilizados en) actividades de financiación"),
    }


def miles(x):
    return None if x is None else x / 1000.0


# ---------------------------------------------------------------- bloque cmf
def bloque_cmf(ticker, periodo):
    rut = RUTS[ticker]
    c, meta = empresa(filas_periodo(periodo), rut)
    if not meta:
        return None
    k = cuentas(c)
    mm, aa = periodo[4:], periodo[:4]
    ac, pc = k["activos_corrientes"], k["pasivos_corrientes"]
    roe = margen = None
    roe_p = margen_p = None
    if mm == "12":
        base, base_p = k, f"12/{aa}"
    else:
        ca, _ = empresa(filas_periodo(f"{int(aa) - 1}12"), rut)
        base, base_p = cuentas(ca), f"12/{int(aa) - 1}"
    if base["utilidad"] and base["patrimonio"] and base["patrimonio"] > 0:
        roe, roe_p = base["utilidad"] / base["patrimonio"] * 100, base_p
    if base["utilidad"] and base["ingresos"]:
        margen, margen_p = base["utilidad"] / base["ingresos"] * 100, base_p
    return {
        "periodo": f"{mm}/{aa}",
        "tipo_balance": "CONSOLIDADO" if meta["tipo"] == "C" else "INDIVIDUAL",
        "moneda": meta["moneda"],
        "unidad": "Miles",
        "roe_pct": round(roe, 2) if roe else None,
        "roe_periodo": roe_p,
        "margen_neto_pct": round(margen, 2) if margen is not None else None,
        "margen_periodo": margen_p,
        "razon_endeudamiento_pct": round(k["pasivos"] / k["activos"] * 100, 2)
            if k["pasivos"] is not None and k["activos"] else None,
        "razon_corriente": round(ac / pc, 2) if ac is not None and pc else None,
        "capital_trabajo": miles(ac - pc) if ac is not None and pc is not None else None,
        "patrimonio_total": miles(k["patrimonio"]),
        "fuente": "cmf_nube",
    }


# ---------------------------------------------------------------- cierres anuales
def tc_diciembre(anos):
    tc = {}
    try:
        import yfinance as yf
        h = yf.Ticker("USDCLP=X").history(period="8y")
        for a in anos:
            sub = h[(h.index.year == a) & (h.index.month == 12)]
            if not sub.empty:
                tc[a] = float(sub["Close"].iloc[-1])
    except Exception as e:
        print(f"  USDCLP Yahoo fallo: {type(e).__name__}")
    for a in anos:
        if not tc.get(a):
            tc[a] = TC_RESPALDO.get(a)
    return tc


def cierre_anual(ticker, ano, tc):
    c, meta = empresa(filas_periodo(f"{ano}12"), RUTS[ticker])
    if not meta:
        return None
    k = cuentas(c)
    usd = meta["moneda"] == "USD"
    f = (tc[ano] if usd else 1.0) / 1000.0
    cv = lambda x: None if x is None else x * f
    op, inv = cv(k["flujo_op"]), cv(k["flujo_inv"])
    return {
        "ano": ano, "utilidad": cv(k["utilidad"]), "flujo_op": op, "flujo_inv": inv,
        "flujo_fin": cv(k["flujo_fin"]),
        "fcf": (op + inv) if op is not None and inv is not None else None,
        "patrimonio": cv(k["patrimonio"]),
        "moneda_origen": "USD" if usd else "CLP",
        "tc": round(tc[ano], 2) if usd else None,
        "periodo": f"12/{ano}", "unidad": "Miles CLP (normalizado)",
    }


# ---------------------------------------------------------------- calidad
def _cargar_calidad():
    """Toma evaluar_calidad y sus ayudas de acciones_chilenas.py sin importarlo
    (ese modulo necesita mcp-bolsa, que solo esta en el PC)."""
    src = (REPO / "acciones_chilenas.py").read_text(encoding="utf-8", errors="replace")
    arbol = ast.parse(src)
    partes = []
    for n in arbol.body:
        if isinstance(n, ast.FunctionDef) and (n.name.startswith("_cal_") or n.name == "evaluar_calidad"):
            partes.append(n)
        elif isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) and t.id.startswith("CAL_") for t in n.targets):
            partes.append(n)
    ns = {}
    exec(compile(ast.Module(body=partes, type_ignores=[]), "calidad", "exec"), ns)
    return ns["evaluar_calidad"]


# ---------------------------------------------------------------- principal
def calcular():
    datos = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    flujos = json.loads(FLUJOS_PATH.read_text(encoding="utf-8"))
    emitidas = json.loads(EMITIDAS_PATH.read_text(encoding="utf-8")) if EMITIDAS_PATH.exists() else {}
    periodo = ultimo_trimestre()
    print(f"Ultimo trimestre publicado en la CMF: {periodo}")
    ult_anual = int(periodo[:4]) if periodo[4:] == "12" else int(periodo[:4]) - 1
    anos = list(range(ult_anual - 4, ult_anual + 1))
    tc = tc_diciembre(anos)
    nuevos_cmf, nuevos_flujos = {}, {}
    for t in RUTS:
        try:
            nuevos_cmf[t] = bloque_cmf(t, periodo)
        except Exception as e:
            print(f"  {t}: bloque cmf fallo ({type(e).__name__}: {e})")
        filas_t = []
        for a in anos:
            try:
                r = cierre_anual(t, a, tc)
            except Exception as e:
                print(f"  {t} {a}: cierre fallo ({type(e).__name__})")
                r = None
            viejo = next((x for x in flujos.get(t, []) if x.get("ano") == a), None)
            if r is None:
                r = viejo
            elif viejo:
                # una cuenta que no viene en el archivo conserva lo que tenia el PC
                for k in ("utilidad", "flujo_op", "flujo_inv", "flujo_fin", "patrimonio"):
                    if r.get(k) is None and viejo.get(k) is not None:
                        r[k] = viejo[k]
                if r.get("fcf") is None and r.get("flujo_op") is not None and r.get("flujo_inv") is not None:
                    r["fcf"] = r["flujo_op"] + r["flujo_inv"]
            if r:
                filas_t.append(r)
        if filas_t:
            nuevos_flujos[t] = filas_t
    return datos, flujos, emitidas, nuevos_cmf, nuevos_flujos


def _pct(a, b):
    if a is None or b is None:
        return "  -  "
    if b == 0:
        return "b=0"
    return f"{(a - b) / abs(b) * 100:+.1f}%"


def comparar(datos, flujos, nuevos_cmf, nuevos_flujos):
    previo = {a["ticker"]: a for a in datos["acciones"]}
    print("\n== Bloque CMF: nuevo vs publicado ==")
    for t, n in nuevos_cmf.items():
        p = (previo.get(t) or {}).get("cmf") or {}
        if not n:
            print(f"{t:11s} SIN DATOS en el archivo CMF")
            continue
        print(f"{t:11s} {n['periodo']}/{p.get('periodo')} {n['tipo_balance'][:4]}/{str(p.get('tipo_balance'))[:4]} "
              f"{n['moneda']}/{p.get('moneda')} | ROE {n['roe_pct']}/{p.get('roe_pct')} "
              f"marg {n['margen_neto_pct']}/{p.get('margen_neto_pct')} "
              f"end {n['razon_endeudamiento_pct']}/{p.get('razon_endeudamiento_pct')} "
              f"corr {n['razon_corriente']}/{p.get('razon_corriente')} "
              f"patr {_pct(n['patrimonio_total'], p.get('patrimonio_total'))} "
              f"ctrab {_pct(n['capital_trabajo'], p.get('capital_trabajo'))}")
    print("\n== Flujos anuales: diferencia vs publicado (utilidad, flujo_op, fcf, patrimonio) ==")
    for t, filas in nuevos_flujos.items():
        viejo = {x["ano"]: x for x in flujos.get(t, [])}
        partes = []
        for r in filas:
            v = viejo.get(r["ano"])
            if not v:
                partes.append(f"{r['ano']}:nuevo")
                continue
            partes.append(f"{r['ano']}:" + ",".join(_pct(r[k], v.get(k)) for k in ("utilidad", "flujo_op", "fcf", "patrimonio")))
        print(f"{t:11s} " + " | ".join(partes))


def aplicar(datos, emitidas, nuevos_cmf, nuevos_flujos):
    evaluar_calidad = _cargar_calidad()
    cambios = 0
    for a in datos["acciones"]:
        t = a["ticker"]
        n = nuevos_cmf.get(t)
        if n:
            a["cmf"] = n
            cambios += 1
        if t in nuevos_flujos:
            a["flujos_5y"] = nuevos_flujos[t]
            ae = emitidas.get(t) or {}
            n_acc = ae.get("n_acciones") if ae.get("valida") else None
            if n_acc:
                a["bpa_5y"] = [{"ano": r["ano"], "bpa": round(r["utilidad"] * 1000.0 / n_acc, 2)}
                               for r in a["flujos_5y"] if r.get("utilidad") is not None]
                ult = max([r for r in a["bpa_5y"] if r["bpa"] > 0] or [None], key=lambda r: r["ano"] if r else 0)
                px = a.get("precio_actual_clp")
                if ult and px:
                    a["per"], a["per_bpa_ano"] = round(px / ult["bpa"], 1), ult["ano"]
        if n or t in nuevos_flujos:
            try:
                # evaluar_calidad DEVUELVE el veredicto: hay que guardarlo
                # (antes se llamaba sin guardar y la calidad no se renovaba)
                q = evaluar_calidad(a)
                a["calidad"] = q
                ev = a.get("evaluacion") or {}
                if ev.get("status_original"):
                    ev["status"] = ev.pop("status_original")
                    ev["emoji"] = "\U0001f7e2"
                if ev.get("status") == "Sobre benchmark" and not q.get("aprobado", True):
                    ev.update(status_original="Sobre benchmark", status="Con reparos", emoji="\u26a0\ufe0f")
                if ev:
                    a["evaluacion"] = ev
                try:
                    import buffett
                    a["buffett"] = buffett.lente_chile(a)
                except Exception as e:
                    print(f"  {t}: lente Buffett fallo ({type(e).__name__}: {e})")
            except Exception as e:
                print(f"  {t}: calidad fallo ({type(e).__name__}: {e})")
    return cambios


def _escribir(path, obj, indent=2):
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent, allow_nan=False), encoding="utf-8")
    json.loads(tmp.read_text(encoding="utf-8"))
    os.replace(tmp, path)


def diagnostico_flujos(ano=2025):
    flujos = json.loads(FLUJOS_PATH.read_text(encoding="utf-8"))
    tc = tc_diciembre([ano])
    filas = filas_periodo(f"{ano}12")
    for t, rut in RUTS.items():
        c, meta = empresa(filas, rut)
        usd = meta["moneda"] == "USD"
        f = (tc[ano] if usd else 1.0) / 1000.0
        pc = next((x for x in flujos.get(t, []) if x["ano"] == ano), {})
        ef = [(k[1], v * f) for k, v in c.items() if k[0] in EF]
        print(f"\n{t} PC op={pc.get('flujo_op')} inv={pc.get('flujo_inv')} fin={pc.get('flujo_fin')}")
        for n, v in ef:
            for campo in ("flujo_op", "flujo_inv", "flujo_fin"):
                x = pc.get(campo)
                if x and abs(v - x) <= abs(x) * 0.002:
                    print(f"   = {campo}: {n} ({v:.0f})")
        for n, v in ef:
            if n.startswith("flujos de efectivo netos"):
                print(f"   . {n}: {v:.0f}")


def main():
    modo = sys.argv[1] if len(sys.argv) > 1 else "--comparar"
    if modo == "--diagnostico":
        diagnostico_flujos(int(sys.argv[2]) if len(sys.argv) > 2 else 2025)
        return
    datos, flujos, emitidas, nuevos_cmf, nuevos_flujos = calcular()
    comparar(datos, flujos, nuevos_cmf, nuevos_flujos)
    if modo == "--actualizar":
        ok = sum(1 for v in nuevos_cmf.values() if v)
        if ok < len(RUTS) // 2:
            print(f"Solo {ok} empresas con datos: no escribo nada.")
            sys.exit(1)
        for t, filas in nuevos_flujos.items():
            flujos[t] = filas
        n = aplicar(datos, emitidas, nuevos_cmf, nuevos_flujos)
        datos.setdefault("cmf_nube", {})["actualizado"] = date.today().isoformat()
        _escribir(FLUJOS_PATH, flujos, indent=1)  # mismo formato que el PC
        _escribir(JSON_PATH, datos)
        print(f"Escrito: {n} empresas con bloque CMF nuevo.")


if __name__ == "__main__":
    main()
