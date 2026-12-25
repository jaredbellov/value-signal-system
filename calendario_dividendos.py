"""
CALENDARIO DE DIVIDENDOS - Value Signal
=======================================
Arma calendario_dividendos.json con los dividendos anunciados, pagados y
probables de los activos que sigue la plataforma, y el DY de cada pago y el DY
anual si se comprara hoy.

Fuentes (todas publicas y gratuitas, sin captcha):
- Chile, anuncios: hechos esenciales de la CMF con materia "Reparto de
  utilidades (pago de dividendos)". Se leen por empresa (RUT) en la ficha de
  la CMF (formulario abierto, sin captcha) y en la portada de los ultimos 7
  dias. Cada documento (PDF) se lee para sacar tipo, monto por accion, fecha
  de pago y fecha de registro.
- Chile, pagos anteriores y precio: Yahoo Finance (.SN).
- EE. UU. (acciones y ETFs): Yahoo Finance (historial de dividendos,
  calendario de la empresa y tasa anual vigente).
La Bolsa de Santiago pide captcha a GitHub, por eso no se usa.

Fecha limite en Chile: si el documento no la dice, es la medianoche del
quinto dia habil anterior al pago (Ley 18.046). Para este calculo el sabado
es habil y los domingos y feriados no; asi coincide con las fechas limite que
publica la Bolsa (por ejemplo pago 21-10-2026 -> limite 15-10-2026).

Telegram: cada evento trae un "id" estable y una lista "menciones" vacia para
que el resumen del grupo pueda vincular lo que se diga de ese pago.

Uso: python calendario_dividendos.py
"""

import io
import json
import logging
import re
import sys
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
log = logging.getLogger("calendario")

REPO = Path(__file__).resolve().parent
SALIDA = REPO / "calendario_dividendos.json"
HOY = datetime.now(timezone(timedelta(hours=-3))).date()   # Santiago (aprox.)
AHORA = datetime.now(timezone.utc).isoformat(timespec="seconds")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124 Safari/537.36 value-signal-system"}
CMF = "https://www.cmfchile.cl"
PORTADA = CMF + "/institucional/hechos/hechos_portada.php"
FICHA = (CMF + "/institucional/mercados/entidad.php?mercado=V&rut={rut}&grupo=&tipoentidad=RVEMI"
         "&row=&vig=VI&control=svs&pestania=25")
LECTOR_V = 2           # sube si cambia leer_anuncio: los documentos se vuelven a leer
DIAS_CMF = 200          # ventana de hechos esenciales por empresa
DIAS_PAGADOS = 75       # pagados que se muestran
DIAS_ESTIMADOS = 150    # horizonte de los probables

RUTS = {   # mismos de cmf_nube.py + HABITAT (AFP)
    "HABITAT": "98000100",
    "ZOFRI": "70285500", "PEHUENCHE": "96504980", "TRICAHUE": "96542300",
    "COLBUN": "96505760", "ENELGXCH": "91081000", "LIPIGAS": "96928510",
    "NTGCLGAS": "76609803", "SOQUICOM": "79768170", "QUINENCO": "91705000",
    "CENCOMALLS": "76433310", "ENELAM": "94271000", "AGUAS-A": "61808000",
    "PARAUCO": "94627000", "MALLPLAZA": "76017019", "CCU": "90413000",
    "OXIQUIM": "80326500",
}

# Feriados de Chile (para contar dias habiles hacia atras desde el pago)
FERIADOS = {
    "2026-01-01", "2026-04-03", "2026-04-04", "2026-05-01", "2026-05-21", "2026-06-21",
    "2026-06-29", "2026-07-16", "2026-08-15", "2026-09-18", "2026-09-19", "2026-10-12",
    "2026-10-31", "2026-11-01", "2026-12-08", "2026-12-25",
    "2027-01-01", "2027-03-26", "2027-03-27", "2027-05-01", "2027-05-21", "2027-06-21",
    "2027-06-28", "2027-07-16", "2027-08-15", "2027-09-17", "2027-09-18", "2027-09-19",
    "2027-10-11", "2027-10-31", "2027-11-01", "2027-12-08", "2027-12-25",
    "2028-01-01", "2028-04-14", "2028-04-15", "2028-05-01", "2028-05-21", "2028-06-20",
    "2028-06-26", "2028-07-16", "2028-08-15", "2028-09-18", "2028-09-19", "2028-10-09",
    "2028-10-31", "2028-11-01", "2028-12-08", "2028-12-25",
}

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
         "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11,
         "diciembre": 12}


# ------------------------------------------------------------------ utilidades
def cargar(nombre, defecto=None):
    try:
        with open(REPO / nombre, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return defecto


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip()


def iso(d):
    return d.isoformat() if d else None


def a_fecha(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def habil_cl(d):
    return d.weekday() != 6 and d.isoformat() not in FERIADOS     # lunes a sabado


def ultimo_dia_bolsa(d):
    """Ultimo dia de rueda (lunes a viernes, sin feriados) igual o anterior a d."""
    while d.weekday() >= 5 or d.isoformat() in FERIADOS:
        d -= timedelta(days=1)
    return d


def fecha_limite_cl(pago):
    """Medianoche del quinto dia habil anterior al pago."""
    d, n = pago, 0
    while n < 5:
        d -= timedelta(days=1)
        if habil_cl(d):
            n += 1
    return d


def numero_cl(txt):
    """'1.234,56' -> 1234.56 ; '20.-' -> 20 ; '0,0078' -> 0.0078"""
    t = txt.strip().rstrip(".-").strip()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", t) or ("," in t and "." in t):
        t = t.replace(".", "").replace(",", ".")
    elif "," in t:
        t = t.replace(",", ".")
    elif re.fullmatch(r"\d+\.\d{3}", t):          # 6.750 -> miles
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def get(url, **kw):
    for i in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60, **kw)
            if r.status_code == 200:
                return r
        except Exception as e:
            log.warning(f"  {url[:80]}: {e}")
        time.sleep(3 * (i + 1))
    return None


# ------------------------------------------------------------------ CMF
FILA = re.compile(r"<tr>\s*<td>\s*(\d{2}/\d{2}/\d{4}[^<]*)</td>\s*<td>\s*<a href=\"([^\"]*ver_sgd[^\"]*)\"[^>]*>\s*(\d+)\s*</a>"
                  r"\s*</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>", re.S)


def _filas(html):
    out = []
    for f, href, num, ent, mat in FILA.findall(html):
        mat = re.sub(r"<[^>]+>", " ", mat)
        if "dividend" not in mat.lower():
            continue
        dd, mm, aa = f.strip()[:10].split("/")
        href = href.replace("&amp;", "&")
        out.append({"doc": num.strip(), "fecha_anuncio": f"{aa}-{mm}-{dd}",
                    "entidad": norm(re.sub(r"<[^>]+>", "", ent)).upper(),
                    "url": href if href.startswith("http") else CMF + href})
    return out


def hechos_portada():
    r = get(PORTADA)
    if not r:
        log.warning("CMF portada no respondio")
        return []
    return _filas(r.text)


def hechos_empresa(rut, sesion):
    url = FICHA.format(rut=rut)
    try:
        r = sesion.get(url, headers=UA, timeout=60)
        m = re.search(r'name=\s*"entidad"\s+value="([^"]*)"', r.text)
        entidad = m.group(1) if m else ""
        data = {"dd": "###", "mm": "###", "aa": "###", "dd2": "###", "mm2": "###", "aa2": "###",
                "dias": str(DIAS_CMF), "entidad": entidad, "rut": rut + " ", "formulario": "1"}
        r = sesion.post(url, data=data, headers=UA, timeout=60)
        return _filas(r.text), norm(entidad).upper()
    except Exception as e:
        log.warning(f"  ficha CMF {rut}: {e}")
        return None, ""


def texto_pdf(contenido):
    from pypdf import PdfReader
    try:
        lector = PdfReader(io.BytesIO(contenido))
        if lector.is_encrypted:
            try:
                lector.decrypt("")
            except Exception:
                pass
        return "\n".join((p.extract_text() or "") for p in lector.pages)
    except Exception as e:
        log.warning(f"  PDF ilegible: {e}")
        return ""


def ocr_pdf(contenido):
    """PDF escaneado (imagen): OCR con tesseract si esta instalado."""
    import shutil
    import subprocess
    import tempfile
    if not shutil.which("pdftoppm") or not shutil.which("tesseract"):
        return ""
    with tempfile.TemporaryDirectory() as d:
        pdf = Path(d) / "doc.pdf"
        pdf.write_bytes(contenido)
        try:
            subprocess.run(["pdftoppm", "-r", "220", "-l", "4", "-png", str(pdf), str(Path(d) / "p")],
                           check=True, timeout=120, capture_output=True)
            partes = []
            for img in sorted(Path(d).glob("p*.png")):
                out = subprocess.run(["tesseract", str(img), "-", "-l", "spa"], timeout=120,
                                     capture_output=True, text=True)
                partes.append(out.stdout)
            return "\n".join(partes)
        except Exception as e:
            log.warning(f"  OCR fallo: {e}")
            return ""


FECHA_TXT = re.compile(r"(\d{1,2})\s*(?:°|º)?\s+de\s+(" + "|".join(MESES) + r")\s+(?:de|del)?\s*(?:a[ñn]o\s+)?(\d{4})", re.I)
MONTO = re.compile(r"(US\s?\$|USD|\$)\s?([\d][\d\.]*(?:,\d+)?)\s*\.?-?\s*(?:\([^)]{0,120}\)\s*)?"
                   r"(?:pesos\s+|d[oó]lares\s+)?(?:brutos?\s+)?(?:por\s+(?:cada\s+)?acci[oó]n|por\s+acc)", re.I)
TIPOS = [("provisorio", "provisorio"), ("definitivo", "definitivo"), ("adicional", "adicional"),
         ("eventual", "eventual"), ("minimo obligatorio", "definitivo")]


def _tipo_cerca(txt, pos):
    ventana = norm(txt[max(0, pos - 260):pos]).lower()
    mejor, idx = None, -1
    for k, v in TIPOS:
        i = ventana.rfind(k)
        if i > idx:
            mejor, idx = v, i
    if mejor:
        return mejor
    t = norm(txt[:1500]).lower()
    for k, v in TIPOS:
        if k in t:
            return v
    return None


def leer_anuncio(txt):
    """Saca de un hecho esencial de dividendos: [(tipo, monto, moneda, serie)], pago, limite."""
    plano = re.sub(r"\s+", " ", txt)
    sin_tilde = norm(plano)
    # fecha de pago
    pago = None
    m = re.search(r"[Ff]echa de pago\s*:?\s*(\d{2})(\d{2})(\d{2})\b", plano)
    if m:
        pago = date(2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)))
    limite_txt = None
    for fm in FECHA_TXT.finditer(plano):
        try:
            d = date(int(fm.group(3)), MESES[fm.group(2).lower()], int(fm.group(1)))
        except ValueError:
            continue
        antes = norm(plano[max(0, fm.start() - 170):fm.start()]).lower()
        if re.search(r"medianoche|inscrit", antes[-120:]) and "habil" not in antes[-60:]:
            limite_txt = limite_txt or d
            continue
        if not pago and re.search(r"pag(a|o|ara|ar|ado|adero|ue|uen|uera)\b|a contar|a partir", antes[-140:]) \
                and not re.search(r"sesion|celebrad|junta .{0,30}fecha", antes[-60:]):
            pago = d
    if not pago:
        for fm in re.finditer(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](20\d{2})\b", plano):
            antes = norm(plano[max(0, fm.start() - 140):fm.start()]).lower()
            if re.search(r"pag(a|o|ara|ar|ado|adero|ue|uen|uera)\b|a contar|a partir", antes) and \
                    not re.search(r"sesion|celebrad|fecha de acuerdo", antes[-60:]):
                try:
                    pago = date(int(fm.group(3)), int(fm.group(2)), int(fm.group(1)))
                    break
                except ValueError:
                    pass
    montos = []
    for mm in MONTO.finditer(plano):
        v = numero_cl(mm.group(2))
        if v is None or v <= 0:
            continue
        despues = plano[mm.end():mm.end() + 40]
        sm = re.match(r"\s*(?:de\s+la\s+)?serie\s+([A-Z])\b", despues, re.I)
        moneda = "USD" if "US" in mm.group(1).upper() else "CLP"
        montos.append({"tipo": _tipo_cerca(plano, mm.start()), "monto": v, "moneda": moneda,
                       "serie": sm.group(1).upper() if sm else None})
    # sin duplicados
    vistos, unicos = set(), []
    for x in montos:
        k = (x["monto"], x["serie"], x["moneda"])
        if k not in vistos:
            vistos.add(k)
            unicos.append(x)
    tipo_doc = None
    t0 = sin_tilde.lower()[:1800]
    for k, v in TIPOS:
        if k in t0:
            tipo_doc = v
            break
    return unicos, pago, limite_txt, tipo_doc


def anuncios_chile(watch, cache_docs):
    """watch: {ticker: {"rut", "nombre", "serie"}} -> lista de eventos CMF."""
    sesion = requests.Session()
    filas_por_tk = {}
    nombres = {}
    fallas = 0
    for tk, w in watch.items():
        if not w.get("rut"):
            continue
        filas, entidad = hechos_empresa(w["rut"], sesion)
        if filas is None:
            fallas += 1
            continue
        filas_por_tk[tk] = filas
        nombres[tk] = entidad
        time.sleep(1.0)
    # portada: lo de los ultimos dias y las empresas sin RUT (agregadas del Radar)
    for f in hechos_portada():
        for tk, w in watch.items():
            claves = [nombres.get(tk)] + w.get("claves", [])
            if any(c and c in f["entidad"] for c in claves):
                lst = filas_por_tk.setdefault(tk, [])
                if not any(x["doc"] == f["doc"] for x in lst):
                    lst.append(f)
    eventos = []
    for tk, filas in filas_por_tk.items():
        for f in filas:
            info = cache_docs.get(f["doc"])
            if info and info.get("v") != LECTOR_V:
                info = None
            if not info:
                r = get(f["url"])
                if not r:
                    continue
                es_pdf = r.content[:4] == b"%PDF"
                txt = texto_pdf(r.content) if es_pdf else ""
                ocr = False
                if es_pdf and len(txt.strip()) < 80:
                    t2 = ocr_pdf(r.content)
                    if t2.strip():
                        txt, ocr = t2, True
                elif not es_pdf and "html" in (r.headers.get("content-type") or ""):
                    txt = norm(re.sub(r"<[^>]+>", " ", r.text))
                montos, pago, limite, tipo_doc = leer_anuncio(txt)
                info = {"montos": montos, "pago": iso(pago), "limite": iso(limite), "tipo_doc": tipo_doc,
                        "leido": AHORA, "v": LECTOR_V, "entidad": f["entidad"], "fecha_anuncio": f["fecha_anuncio"],
                        "url": f["url"], "legible": bool(txt.strip()), "ocr": ocr,
                        "formato": (r.headers.get("content-type") or "")[:40], "bytes": len(r.content)}
                cache_docs[f["doc"]] = info
                time.sleep(0.5)
            eventos.extend(eventos_de_doc(tk, watch[tk], f["doc"], info))
    log.info(f"CMF: {len(eventos)} eventos de {sum(len(v) for v in filas_por_tk.values())} documentos; "
             f"{fallas} fichas sin respuesta")
    return eventos, fallas


def eventos_de_doc(tk, w, doc, info):
    montos = info.get("montos") or []
    serie = w.get("serie")
    if serie and any(m.get("serie") for m in montos):
        montos = [m for m in montos if m.get("serie") in (serie, None)] or montos
    pago = a_fecha(info.get("pago"))
    limite = a_fecha(info.get("limite"))
    lim_calc = False
    if pago and not limite:
        limite, lim_calc = fecha_limite_cl(pago), True
    base = {"ticker": tk, "mercado": "chile", "nombre": w.get("nombre"),
            "fecha_anuncio": info.get("fecha_anuncio"), "fecha_pago": iso(pago),
            "fecha_limite": iso(limite), "fecha_limite_calculada": lim_calc, "fecha_ex": None,
            "fuente": f"CMF, hecho esencial N° {doc} del {fmt_dmy(info.get('fecha_anuncio'))}",
            "fuente_url": info.get("url"), "fecha_dato": info.get("leido"), "doc_cmf": doc}
    if not montos:
        return [{**base, "tipo": info.get("tipo_doc"), "monto": None, "moneda": "CLP",
                 "revisar": "No se pudo leer el monto: abre el documento de la CMF"}]
    out = []
    for m in montos:
        out.append({**base, "tipo": m.get("tipo") or info.get("tipo_doc"), "monto": m["monto"],
                    "moneda": m["moneda"], "serie": m.get("serie"),
                    "revisar": None if pago else "No se pudo leer la fecha de pago: abre el documento"})
    return out


def fmt_dmy(s):
    d = a_fecha(s)
    return d.strftime("%d-%m-%Y") if d else "—"


# ------------------------------------------------------------------ Yahoo
def yahoo(simbolos):
    """{simbolo: {"precio", "precio_fecha", "divs": [(date, monto)], "cal": {...}, "info": {...}}}"""
    import yfinance as yf
    out = {}
    for s in simbolos:
        d = {"divs": [], "precio": None, "precio_fecha": None, "cal": {}, "info": {}}
        for intento in range(3):
            try:
                tk = yf.Ticker(s)
                h = tk.history(period="5d", auto_adjust=False)
                if len(h):
                    d["precio"] = float(h["Close"].dropna().iloc[-1])
                    d["precio_fecha"] = h["Close"].dropna().index[-1].date().isoformat()
                dv = tk.dividends
                d["divs"] = [(i.date(), float(v)) for i, v in dv.items() if v and v > 0]
                if not s.endswith(".SN"):
                    try:
                        d["cal"] = tk.calendar or {}
                    except Exception:
                        d["cal"] = {}
                    try:
                        inf = tk.info or {}
                        d["info"] = {k: inf.get(k) for k in ("dividendRate", "lastDividendValue",
                                                             "lastDividendDate", "exDividendDate",
                                                             "longName", "shortName", "quoteType")}
                    except Exception:
                        pass
                break
            except Exception as e:
                log.warning(f"  Yahoo {s}: {e}")
                time.sleep(4 * (intento + 1))
        out[s] = d
        time.sleep(0.4)
    return out


def frecuencia(divs):
    fechas = sorted(f for f, _ in divs if f >= HOY - timedelta(days=800))
    if len(fechas) < 3:
        return None
    gaps = sorted((b - a).days for a, b in zip(fechas, fechas[1:]))
    g = gaps[len(gaps) // 2]
    for n, lo, hi in ((12, 20, 45), (4, 70, 110), (2, 150, 220), (1, 300, 430)):
        if lo <= g <= hi:
            return n
    return None


def suma_12m(divs):
    return sum(v for f, v in divs if HOY - timedelta(days=365) < f <= HOY)


# ------------------------------------------------------------------ armado
def universo():
    ch = (cargar("acciones_chilenas.json", {}) or {}).get("acciones", [])
    usa = (cargar("acciones_usa_data.json", {}) or {}).get("acciones", [])
    etfs = (cargar("dividend_etfs_data.json", {}) or {}).get("etfs", {})
    sp = (cargar("sp_nq_data.json", {}) or {}).get("etfs", {})
    sel = cargar("seleccion.json", {}) or {}
    radar = {(x.get("mercado"), x.get("ticker")): x for x in (cargar("radar.json", {}) or {}).get("candidatas", [])}
    cl = {}
    for a in ch:
        tk = a["ticker"]
        cl[tk] = {"rut": RUTS.get(tk), "nombre": a.get("nombre"), "precio_json": a.get("precio_actual_clp"),
                  "dy3": (a.get("dy") or {}).get("dy_pct"), "serie": tk.split("-")[1] if "-" in tk else None,
                  "claves": [], "origen": "lista"}
    us = {}
    for a in usa:
        us[a["ticker"]] = {"mercado": "usa", "nombre": a.get("nombre") or a.get("name"), "origen": "lista"}
    for k in (etfs if isinstance(etfs, dict) else {}):
        us[k] = {"mercado": "etf", "nombre": (etfs[k] or {}).get("nombre") or (etfs[k] or {}).get("name"), "origen": "lista"}
    for k in (sp if isinstance(sp, dict) else {}):
        if not k.startswith("CFI"):       # CFISPETF / CFINASDAQ son fondos chilenos sin dividendo
            us[k] = {"mercado": "etf", "nombre": None, "origen": "lista"}
    for a in sel.get("agregadas", []) or []:
        m, tk = a.get("mercado"), a.get("ticker")
        if not tk:
            continue
        rx = radar.get((m, tk), {})
        if m == "chile" and tk not in cl:
            cl[tk] = {"rut": rx.get("rut") or RUTS.get(tk), "nombre": rx.get("nombre") or a.get("nombre"),
                      "precio_json": rx.get("precio"), "dy3": None,
                      "serie": tk.split("-")[1] if "-" in tk else None,
                      "claves": [norm(rx.get("nombre") or "").upper()] if rx.get("nombre") else [],
                      "origen": "radar"}
        elif m in ("usa", "etf") and tk not in us:
            us[tk] = {"mercado": m, "nombre": rx.get("nombre") or a.get("nombre"), "origen": "radar"}
    return cl, us


def evento_id(e):
    pref = {"chile": "CL", "usa": "US", "etf": "ETF"}.get(e["mercado"], "X")
    f = e.get("fecha_pago") or e.get("fecha_ex") or e.get("fecha_limite") or "sin-fecha"
    m = e.get("monto")
    return f"{pref}:{e['ticker']}:{f}:{'' if m is None else ('%g' % m)}{':' + e['serie'] if e.get('serie') else ''}"


def completar_dy(e, precio, precio_fecha, usdclp, dy_anual, dy_nota):
    e["precio"] = precio
    e["precio_fecha"] = precio_fecha
    monto = e.get("monto")
    m_local = monto
    if monto is not None and e["mercado"] == "chile" and e.get("moneda") == "USD":
        m_local = monto * usdclp if usdclp else None
        e["monto_clp_aprox"] = round(m_local, 4) if m_local else None
    e["dy_pago_pct"] = round(m_local / precio * 100, 3) if (m_local and precio) else None
    e["dy_anual_pct"] = dy_anual
    e["dy_anual_nota"] = dy_nota
    e.setdefault("menciones", [])
    e["id"] = evento_id(e)
    lim = a_fecha(e.get("fecha_limite")) or a_fecha(e.get("fecha_ex"))
    if e["mercado"] != "chile" and a_fecha(e.get("fecha_ex")):
        # en EE. UU. hay que comprar antes de la fecha ex
        e["comprar_a_mas_tardar"] = iso(_habil_us_antes(a_fecha(e["fecha_ex"])))
    elif lim:
        # la fecha limite puede caer sabado: se compra el ultimo dia de rueda
        e["comprar_a_mas_tardar"] = iso(ultimo_dia_bolsa(lim))
    tope = a_fecha(e.get("comprar_a_mas_tardar"))
    e["alcanza_si_compras_hoy"] = (tope >= HOY) if tope else None
    return e


def _habil_us_antes(d):
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def main():
    previo = cargar("calendario_dividendos.json", {}) or {}
    cache_docs = previo.get("_cmf_docs", {}) or {}
    cl, us = universo()
    log.info(f"Universo: {len(cl)} Chile, {len(us)} EE. UU./ETF")

    # ---- Chile: anuncios CMF
    eventos_cmf, fallas_cmf = anuncios_chile(cl, cache_docs)
    if fallas_cmf > len([w for w in cl.values() if w.get('rut')]) // 2:
        # la CMF no respondio: se conservan los anuncios del JSON anterior
        previos = [e for e in previo.get("eventos", []) if e.get("mercado") == "chile" and e.get("doc_cmf")]
        ya = {(e["doc_cmf"], e.get("monto"), e.get("serie")) for e in eventos_cmf}
        eventos_cmf += [e for e in previos if (e["doc_cmf"], e.get("monto"), e.get("serie")) not in ya]
        log.warning("CMF con muchas fallas: se reusan anuncios anteriores")

    # ---- Yahoo
    simbolos = [f"{tk}.SN" for tk in cl] + list(us) + ["CLP=X"]
    yq = yahoo(simbolos)
    usdclp = (yq.get("CLP=X") or {}).get("precio")

    eventos = []
    # Chile
    ch_json = {a["ticker"]: a for a in (cargar("acciones_chilenas.json", {}) or {}).get("acciones", [])}
    vistos_cmf = set()
    for tk, w in cl.items():
        y = yq.get(f"{tk}.SN") or {}
        precio = y.get("precio") or w.get("precio_json")
        pfecha = y.get("precio_fecha")
        divs = y.get("divs") or []
        propios = []
        for e in eventos_cmf:
            if e["ticker"] != tk:
                continue
            k = (tk, e.get("monto"), e.get("fecha_pago"), e.get("serie"), e.get("monto") is None and e.get("doc_cmf"))
            if k in vistos_cmf:
                continue
            vistos_cmf.add(k)
            propios.append(e)
        hist = historial_cl(tk, divs, propios, ch_json.get(tk), usdclp)
        # documentos que no se pudieron leer: monto y fecha desde el pago registrado (Yahoo / Bolsa)
        for e in propios:
            sin_monto = e.get("monto") is None
            sin_fecha = not e.get("fecha_pago") and not e.get("fecha_limite")
            if (sin_monto or sin_fecha) and e.get("fecha_anuncio"):
                fa = a_fecha(e["fecha_anuncio"])
                g = next((g for g in hist if fa <= g["fecha"] <= fa + timedelta(days=45) and g["fuente"] != "CMF"
                          and (sin_monto or abs(g["monto"] - (calc_clp(e, usdclp) or 0)) <= 0.12 * g["monto"])), None)
                if g and not sin_monto:
                    e.update({"fecha_limite": iso(g["fecha"]), "fecha_limite_calculada": g.get("fuente") == "Yahoo",
                              "fecha_ex": iso(g["ex"]) if g.get("ex") else None, "fecha_pago": iso(g.get("pago")),
                              "revisar": f"Fecha según {g['fuente']}: no se pudo leer en el documento de la CMF"})
                elif g:
                    e.update({"monto": round(g["monto"], 4), "moneda": "CLP", "fecha_limite": iso(g["fecha"]),
                              "fecha_limite_calculada": g.get("fuente") == "Yahoo",
                              "fecha_ex": iso(g["ex"]) if g.get("ex") else None,
                              "revisar": f"Monto y fecha según {g['fuente']}: el documento de la CMF no se pudo leer"})
        s12 = sum(g["monto"] for g in hist if HOY - timedelta(days=365) < g["fecha"] <= HOY)
        dy12 = round(s12 / precio * 100, 2) if (precio and s12) else None
        nota = "pagos de los últimos 12 meses sobre el precio de hoy"
        # pagos recientes que la CMF no cubre
        for g in hist:
            if g["fecha"] < HOY - timedelta(days=DIAS_PAGADOS) or g["fecha"] > HOY:
                continue
            cerca = [e for e in propios if (a_fecha(e.get("fecha_limite")) and abs((a_fecha(e["fecha_limite"]) - g["fecha"]).days) <= 8)]
            if cerca:
                for e in cerca:
                    if g.get("ex") and not e.get("fecha_ex"):
                        e["fecha_ex"] = iso(g["ex"])
                continue
            propios.append({"ticker": tk, "mercado": "chile", "nombre": w.get("nombre"), "tipo": g.get("tipo"),
                            "monto": round(g["monto"], 4), "moneda": "CLP", "fecha_anuncio": None,
                            "fecha_limite": iso(g["fecha"]), "fecha_limite_calculada": g["fuente"] == "Yahoo",
                            "fecha_ex": iso(g["ex"]) if g.get("ex") else None, "fecha_pago": iso(g.get("pago")),
                            "fuente": f"{g['fuente']} (dividendo ya pagado)",
                            "fuente_url": f"https://finance.yahoo.com/quote/{tk}.SN/history?filter=div" if g["fuente"] == "Yahoo" else None,
                            "fecha_dato": AHORA})
        for e in propios:
            e["estado"] = estado(e)
            e["dy3_pct"] = w.get("dy3")
            eventos.append(completar_dy(e, precio, pfecha, usdclp, dy12, nota))
        hist_ex = [(g["ex"] or g["fecha"] + timedelta(days=1), g["monto"]) for g in hist]
        eventos.extend(estimados(tk, "chile", w.get("nombre"), hist_ex, propios, precio, pfecha, usdclp, dy12, nota))


    # EE. UU. y ETFs
    for tk, w in us.items():
        y = yq.get(tk) or {}
        precio, pfecha = y.get("precio"), y.get("precio_fecha")
        divs = y.get("divs") or []
        info, cal = y.get("info") or {}, y.get("cal") or {}
        nombre = w.get("nombre") or info.get("longName") or info.get("shortName")
        rate = info.get("dividendRate")
        if rate and precio:
            dya, nota = round(rate / precio * 100, 2), "tasa anual vigente de la empresa (Yahoo) sobre el precio de hoy"
        else:
            s12 = suma_12m(divs)
            dya = round(s12 / precio * 100, 2) if (precio and s12) else None
            nota = "últimos 12 meses (Yahoo) sobre el precio de hoy"
        freq = frecuencia(divs)
        propios = []
        ex_cal = cal.get("Ex-Dividend Date") if isinstance(cal, dict) else None
        pay_cal = cal.get("Dividend Date") if isinstance(cal, dict) else None
        ex_cal = ex_cal if isinstance(ex_cal, date) else None
        pay_cal = pay_cal if isinstance(pay_cal, date) else None
        for f_ex, v in divs:
            if f_ex < HOY - timedelta(days=DIAS_PAGADOS):
                continue
            pago = pay_cal if (ex_cal and f_ex == ex_cal and pay_cal) else None
            propios.append({"ticker": tk, "mercado": w["mercado"], "nombre": nombre, "tipo": "regular",
                            "monto": round(v, 4), "moneda": "USD", "fecha_anuncio": None, "fecha_limite": None,
                            "fecha_ex": iso(f_ex), "fecha_pago": iso(pago),
                            "fuente": "Yahoo Finance (historial de dividendos)",
                            "fuente_url": f"https://finance.yahoo.com/quote/{tk}/history?filter=div",
                            "fecha_dato": AHORA})
        if ex_cal and ex_cal > HOY - timedelta(days=DIAS_PAGADOS) and not any(e["fecha_ex"] == iso(ex_cal) for e in propios):
            monto = None
            if info.get("lastDividendValue") and info.get("lastDividendDate") and \
                    datetime.fromtimestamp(info["lastDividendDate"], timezone.utc).date() == ex_cal:
                monto = info["lastDividendValue"]
            elif rate and freq:
                monto = round(rate / freq, 4)
            propios.append({"ticker": tk, "mercado": w["mercado"], "nombre": nombre, "tipo": "regular",
                            "monto": monto, "moneda": "USD", "fecha_anuncio": None, "fecha_limite": None,
                            "fecha_ex": iso(ex_cal), "fecha_pago": iso(pay_cal),
                            "monto_nota": "monto = tasa anual vigente / pagos al año" if monto and not info.get("lastDividendValue") == monto else None,
                            "fuente": "Yahoo Finance (calendario de la empresa)",
                            "fuente_url": f"https://finance.yahoo.com/quote/{tk}/",
                            "fecha_dato": AHORA})
        for e in propios:
            e["estado"] = estado(e)
            eventos.append(completar_dy(e, precio, pfecha, None, dya, nota))
        eventos.extend(estimados(tk, w["mercado"], nombre, divs, propios, precio, pfecha, None, dya, nota, freq))

    eventos.sort(key=lambda e: (e.get("fecha_limite") or e.get("fecha_ex") or e.get("fecha_pago") or "9999"))
    # menciones de Telegram que ya existian: se conservan por id
    prev_m = {e.get("id"): e.get("menciones") for e in previo.get("eventos", []) if e.get("menciones")}
    for e in eventos:
        if prev_m.get(e["id"]):
            e["menciones"] = prev_m[e["id"]]

    # cache de documentos: solo los de la ventana
    corte = iso(HOY - timedelta(days=DIAS_CMF + 30))
    cache_docs = {k: v for k, v in cache_docs.items() if (v.get("fecha_anuncio") or "9999") >= corte}

    salida = {
        "actualizado": AHORA,
        "hoy": iso(HOY),
        "usdclp": usdclp,
        "fuentes": {
            "chile_anuncios": "CMF, hechos esenciales de reparto de dividendos (ficha de cada empresa y portada de los últimos 7 días)",
            "chile_pagados_y_precio": "Yahoo Finance (.SN)",
            "usa_etf": "Yahoo Finance (historial, calendario de la empresa y tasa anual vigente)",
            "nota_fecha_limite": "En Chile, si el documento no la dice, la fecha límite es el quinto día hábil antes del pago (sábado cuenta como hábil). Comprar a más tardar ese día.",
            "nota_estimados": "Estimado = la empresa pagó en esa fecha el año pasado; aún no hay anuncio.",
        },
        "resumen": resumen(eventos),
        "eventos": eventos,
        "_cmf_docs": cache_docs,
    }
    tmp = SALIDA.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(salida, f, ensure_ascii=False, indent=1, default=str)
    tmp.replace(SALIDA)
    log.info(f"Listo: {len(eventos)} eventos ({salida['resumen']})")


def calc_clp(e, usdclp):
    m = e.get("monto")
    if m is None:
        return None
    return m * usdclp if (e.get("moneda") == "USD" and usdclp) else m


def historial_cl(tk, divs_yahoo, eventos_cmf, accion, usdclp):
    """Pagos de una accion chilena juntando la Bolsa (respaldo de la plataforma),
    la CMF y Yahoo. Los que caen a 6 dias o menos se juntan en un solo pago y se
    toma el total de la fuente mas completa (Yahoo a veces suma definitivo y
    adicional y a veces se salta uno)."""
    items = []
    for d in (accion or {}).get("dividendos_recientes") or []:
        f = a_fecha(d.get("fecha_limite")) or a_fecha(d.get("fecha_pago"))
        if f and d.get("monto_clp"):
            items.append({"fecha": f, "monto": float(d["monto_clp"]), "fuente": "Bolsa de Santiago",
                          "tipo": (d.get("tipo") or "").lower() or None, "pago": a_fecha(d.get("fecha_pago"))})
    for e in eventos_cmf:
        f = a_fecha(e.get("fecha_limite"))
        m = e.get("monto")
        if not f or m is None:
            continue
        if e.get("moneda") == "USD":
            if not usdclp:
                continue
            m = m * usdclp
        items.append({"fecha": f, "monto": m, "fuente": "CMF", "tipo": e.get("tipo"), "pago": a_fecha(e.get("fecha_pago"))})
    for f_ex, v in divs_yahoo:
        items.append({"fecha": f_ex - timedelta(days=1), "monto": v, "fuente": "Yahoo", "ex": f_ex})
    items.sort(key=lambda x: x["fecha"])
    grupos = []
    for it in items:
        if grupos and (it["fecha"] - grupos[-1][-1]["fecha"]).days <= 6:
            grupos[-1].append(it)
        else:
            grupos.append([it])
    out = []
    pref = {"CMF": 0, "Bolsa de Santiago": 1, "Yahoo": 2}
    for g in grupos:
        por_fuente = {}
        for it in g:
            por_fuente.setdefault(it["fuente"], []).append(it)
        mejor = max(por_fuente, key=lambda k: (round(sum(x["monto"] for x in por_fuente[k]), 2), -pref[k]))
        base = sorted(por_fuente[mejor], key=lambda x: x["fecha"])[0]
        ex = next((x["ex"] for x in g if x.get("ex")), None)
        out.append({"fecha": base["fecha"], "monto": sum(x["monto"] for x in por_fuente[mejor]), "fuente": mejor,
                    "tipo": base.get("tipo"), "pago": base.get("pago"), "ex": ex})
    return out


def estado(e):
    pago = a_fecha(e.get("fecha_pago"))
    ex = a_fecha(e.get("fecha_ex")) or a_fecha(e.get("fecha_limite"))
    if pago:
        return "anunciado" if pago >= HOY else "pagado"
    if ex:
        return "anunciado" if ex >= HOY else "pagado"
    return "anunciado"


def estimados(tk, mercado, nombre, divs, reales, precio, pfecha, usdclp, dya, nota, freq=None):
    """Pagos que el año pasado cayeron en los proximos DIAS_ESTIMADOS dias y aun no se anuncian."""
    out = []
    fechas_reales = [a_fecha(e.get("fecha_ex")) or a_fecha(e.get("fecha_limite")) or a_fecha(e.get("fecha_pago"))
                     for e in reales]
    fechas_reales = [f for f in fechas_reales if f]
    vistos = set()
    for f_ex, v in sorted(divs):
        esperado = f_ex + timedelta(days=364)
        while esperado.weekday() >= 5:
            esperado += timedelta(days=1)
        if not (HOY < esperado <= HOY + timedelta(days=DIAS_ESTIMADOS)):
            continue
        ventana = 12 if (freq or 0) >= 12 else 25
        if any(abs((esperado - f).days) <= ventana for f in fechas_reales + list(vistos)):
            continue
        vistos.add(esperado)
        e = {"ticker": tk, "mercado": mercado, "nombre": nombre, "tipo": "estimado",
             "monto": round(v, 4), "moneda": "CLP" if mercado == "chile" else "USD",
             "fecha_anuncio": None, "fecha_limite": iso(ultimo_dia_bolsa(esperado - timedelta(days=1))) if mercado == "chile" else None,
             "fecha_ex": iso(esperado), "fecha_pago": None, "estado": "estimado",
             "fuente": f"Estimado: pagó {round(v, 4):g} con fecha ex {f_ex.strftime('%d-%m-%Y')} (Yahoo Finance)",
             "fuente_url": f"https://finance.yahoo.com/quote/{tk + ('.SN' if mercado == 'chile' else '')}/history?filter=div",
             "fecha_dato": AHORA}
        out.append(completar_dy(e, precio, pfecha, usdclp, dya, nota))
        if len(out) >= 3:
            break
    return out


def resumen(eventos):
    anun = [e for e in eventos if e["estado"] == "anunciado"]
    alc = [e for e in anun if e.get("alcanza_si_compras_hoy")]
    return {"anunciados": len(anun), "alcanzan_hoy": len(alc),
            "estimados": sum(1 for e in eventos if e["estado"] == "estimado"),
            "pagados_recientes": sum(1 for e in eventos if e["estado"] == "pagado"),
            "por_revisar": sum(1 for e in eventos if e.get("revisar"))}


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log.exception("Fallo el calendario")
        sys.exit(1)
