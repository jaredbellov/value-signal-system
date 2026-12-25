# -*- coding: utf-8 -*-
"""
RESUMEN DIARIO DEL GRUPO DE TELEGRAM "El CLUB de los DIVIDENDOS"
================================================================
Corre en GitHub Actions (telegram_resumen.yml). Con la llave de sesion de la
cuenta de Jared LEE los mensajes recientes del grupo (sin escribir, sin marcar
como leido, sin unirse a nada ni abrir otros chats) y arma:

  - los temas (foros) con mas interes: mensajes, personas distintas, reacciones
    y respuestas, con sus palabras clave y las acciones que se nombran;
  - los dividendos que se mencionan (accion, monto y fecha si el texto los trae)
    cruzados con el calendario de dividendos del repo y con el ultimo dividendo
    conocido, con el DY de ese pago al precio de hoy;
  - las compras y ventas que se comentan por accion;
  - unos pocos puntos destacados (frases cortas, sin nombres, sin enlaces,
    sin telefonos ni correos).

Todo eso se guarda CIFRADO en telegram_resumen.enc.json (PBKDF2-SHA256 310.000 +
AES-256-GCM, igual que la cartera) con la clave del secreto VS_RESUMEN_CLAVE.
Solo el panel privado lo descifra. telegram_estado.json guarda solo la fecha
y la cantidad de mensajes (para vigilar que corra). El log no muestra texto.

Secretos (si falta alguno, termina sin hacer nada):
  TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_SESION, TELEGRAM_GRUPO_ID, VS_RESUMEN_CLAVE
Opcional: VENTANA_HORAS (por defecto 26).
"""
import base64
import hashlib
import json
import math
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).parent
SALIDA = REPO / "telegram_resumen.enc.json"
ESTADO = REPO / "telegram_estado.json"
CALENDARIO = REPO / "calendario_dividendos.json"
ITERACIONES = 310_000
MAX_MENSAJES = 6000
HISTORIAL_DIAS = 14

# ---------------------------------------------------------------- utilidades


def sin_tildes(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def ahora():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- universo de acciones

# Nemos chilenos frecuentes ademas de los que ya estan en el sistema.
NEMOS_CL = """AGUAS-A ANDINA-A ANDINA-B BCI BSANTANDER CAP CCU CENCOSUD CENCOMALLS CMPC COLBUN
CONCHATORO COPEC ECL ENELAM ENELCHILE ENELGXCH ENTEL FALABELLA HABITAT IAM ILC ITAUCL LTM
MALLPLAZA PARAUCO QUINENCO RIPLEY SMU SONDA SQM-A SQM-B VAPORES PEHUENCHE LIPIGAS SOQUICOM
ZOFRI TRICAHUE OXIQUIM NTGCLGAS PROVIDA CUPRUM PLANVITAL MANQUEHUE SALFACORP SOCOVESA MASISA
BESALCO HITES FORUS EMBONOR-A EMBONOR-B POLPAICO CALICHERAA ORO-BLANCO NUEVAPOLAR CAMANCHACA
BLUMAR MULTI-X AESANDES GASCO INGEVEC PAZ MOLYMET NAVIERA SIPSA CINTAC INVERCAP CEMENTOS
ECL WATTS VSPT SECURITY CHILE MINERA PUCOBRE ANTARCHILE MARINSA ALMENDRAL ESVAL-C AGUAS-B
EISA CRISTALES ENJOY CEM CIC""".split()

# Palabras de la lista que tambien son palabras comunes: solo cuentan en MAYUSCULAS
# y con contexto (o por su alias).
AMBIGUOS = {"CHILE", "SECURITY", "MINERA", "PAZ", "CAP", "CEMENTOS", "NAVIERA", "MULTI-X",
            "WATTS", "EISA", "CEM", "CIC", "ENJOY", "CRISTALES", "IAM", "ILC", "ECL", "SMU",
            "LTM", "BCI", "CCU", "ORO-BLANCO", "AGUAS-B", "ESVAL-C"}
SOLO_ALIAS = {"CHILE", "SECURITY", "MINERA", "PAZ", "CEMENTOS", "NAVIERA", "ENJOY",
              "CRISTALES", "ORO-BLANCO", "WATTS"}

ALIAS = {
    "quinenco": "QUINENCO", "aguas andinas": "AGUAS-A", "enel chile": "ENELCHILE",
    "enel americas": "ENELAM", "enel generacion": "ENELGXCH", "colbun": "COLBUN",
    "parque arauco": "PARAUCO", "mall plaza": "MALLPLAZA", "mallplaza": "MALLPLAZA",
    "cencosud shopping": "CENCOMALLS", "cenco malls": "CENCOMALLS", "cencomalls": "CENCOMALLS",
    "lipigas": "LIPIGAS", "pehuenche": "PEHUENCHE", "afp habitat": "HABITAT",
    "soquimich comercial": "SOQUICOM", "soquicom": "SOQUICOM", "zofri": "ZOFRI",
    "zona franca": "ZOFRI", "oxiquim": "OXIQUIM", "tricahue": "TRICAHUE",
    "cervecerias unidas": "CCU", "ccu": "CCU", "embotelladora andina": "ANDINA-B", "coca cola andina": "ANDINA-B",
    "banco de chile": "CHILE", "banco santander": "BSANTANDER", "santander chile": "BSANTANDER",
    "itau": "ITAUCL", "falabella": "FALABELLA", "cencosud": "CENCOSUD", "copec": "COPEC",
    "cmpc": "CMPC", "sqm": "SQM-B", "entel": "ENTEL", "vapores": "VAPORES", "latam": "LTM",
    "concha y toro": "CONCHATORO", "naturgy": "NTGCLGAS", "gasco": "GASCO",
    "aguas metropolitanas": "IAM", "banco security": "SECURITY", "grupo security": "SECURITY",
    "engie": "ECL", "provida": "PROVIDA", "cuprum": "CUPRUM", "planvital": "PLANVITAL",
    "ripley": "RIPLEY", "sonda": "SONDA", "salfacorp": "SALFACORP", "socovesa": "SOCOVESA",
    "camanchaca": "CAMANCHACA", "blumar": "BLUMAR", "molymet": "MOLYMET", "besalco": "BESALCO",
    "hites": "HITES", "forus": "FORUS", "manquehue": "MANQUEHUE", "antarchile": "ANTARCHILE",
    "almendral": "ALMENDRAL", "pucobre": "PUCOBRE", "esval": "ESVAL-C", "aes andes": "AESANDES",
    "cap s.a": "CAP", "grupo cap": "CAP", "minera valparaiso": "MINERA", "vina san pedro": "VSPT",
    "inversiones la construccion": "ILC", "smu": "SMU", "unimarc": "SMU", "masisa": "MASISA",
    "nueva polar": "NUEVAPOLAR",
    "amazon": "AMZN", "apple": "AAPL", "microsoft": "MSFT", "nvidia": "NVDA", "google": "GOOGL",
    "alphabet": "GOOGL", "tesla": "TSLA", "realty income": "O", "johnson & johnson": "JNJ",
    "procter": "PG", "altria": "MO", "verizon": "VZ", "exxon": "XOM", "chevron": "CVX",
}
# Alias que dependen de mayusculas (se buscan en el texto tal cual)
ALIAS_MAYUS = [(re.compile(r"\bAguas[\s-]?A\b"), "AGUAS-A"), (re.compile(r"\bAguas[\s-]?B\b"), "AGUAS-B"),
               (re.compile(r"\bSQM[\s-]?B\b"), "SQM-B"), (re.compile(r"\bSQM[\s-]?A\b"), "SQM-A"),
               (re.compile(r"\bAndina[\s-]?B\b"), "ANDINA-B"), (re.compile(r"\bAndina[\s-]?A\b"), "ANDINA-A")]

# Tickers USA/ETF: solo cuentan en MAYUSCULAS (o con $ delante). Lista base + lo del sistema.
TICKERS_US = """SCHD JEPQ JEPI DGRO VNQ VNQI VOO VTI SPY QQQ DIVO VYM HDV NOBL SDY DVY SPHD SPYD
O MAIN ARCC KO PEP JNJ PG MO PM T VZ ABBV MRK PFE XOM CVX MMM IBM MSFT AAPL GOOGL GOOG AMZN
META NVDA TSLA BRK.B BRK-B JPM BAC WFC C HD LOW MCD SBUX WMT TGT COST UNH CVS WBA INTC CSCO
TXN AVGO QCOM ORCL ADP PAYX CAT DE UPS FDX LMT RTX GD NEE DUK SO D ED AEP XEL ENB EPD ET
MPLX OKE KMI WPC STAG PLD AMT CCI SPG VICI NNN ADC REALTY GLD IAU SLV BITO IBIT GDX SCHG
SCHB SCHY VIG VXUS VEA VWO EFA IEMG BND AGG TLT SHY SGOV BIL JPST VGT XLK XLE XLU XLV XLP
XLF XLI XLRE ARKK SMH SOXX""".split()

STOP = set("""de la el los las un una unos unas y o u que en a con por para del al lo le les se su sus
es son fue ser esta este esto estos estas eso esa ese hay muy mas pero si no ya me mi mis te tu tus
nos yo el ella ellos como cuando donde porque pues tambien solo sobre entre hasta desde todo toda
todos todas otro otra otros otras alguien algo nada cada ahora hoy ayer manana aqui alla ahi bien
mal tan tanto vez veces asi entonces aunque mientras sin segun cual cuales quien quienes cuanto
gracias saludos hola buenas buenos dias tardes noches ok jaja jajaja jajajaja si sip q xq pq
tiene tienen tengo tenia van va voy vamos puede pueden puedo hace hacer hacen ver veo creo
dice dijo esto eso sea sera han ha he habia hay haber estan estoy estamos era eran fui
uno dos tres mismo misma mejor peor menos poco mucho mucha muchos muchas casi siempre nunca
igual luego antes despues año años mes meses dia semana alguna alguno algun tal cosa cosas""".split())

PALABRAS_DIV = re.compile(r"dividend|reparto|repart|regalit|deposit|provisori|definitiv|adicional|"
                          r"eventual|fecha l[ií]mite|ex.?div|record date|\bpag(o|ó|a|an|ar|ar[aá]|aron|ando|ado)\b", re.I)
PALABRAS_COMPRA = re.compile(r"\bcompr(e|é|o|a|ando|ar|ado|amos)\b|\bcomprando\b|\bagregu|\bsum[eé]\b|"
                             r"\bcargu[eé]\b|\bacumul", re.I)
PALABRAS_VENTA = re.compile(r"\bvend(i|í|o|e|iendo|er|ido|emos)\b|\bvendiendo\b|\bsal[ií] de\b|"
                            r"\bliquid[eé]\b|\btoma de ganancia", re.I)

RE_URL = re.compile(r"https?://\S+|www\.\S+|t\.me/\S+", re.I)
RE_ARROBA = re.compile(r"@\w+")
RE_MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
RE_FONO = re.compile(r"\+?\d[\d\s().-]{7,}\d")
RE_RUT = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}-[\dkK]\b")
RE_MONTO = re.compile(r"(US\$|USD|\$|CLP)\s?(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)", re.I)
RE_FECHA = re.compile(r"\b(\d{1,2})[-/](\d{1,2})(?:[-/](\d{2,4}))?\b")
MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
         "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
RE_FECHA_TXT = re.compile(r"\b(\d{1,2}) de (" + "|".join(MESES) + r")\b", re.I)


def cargar_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def universo():
    """Devuelve (nemos_cl, tickers_us, nombres) a partir de la lista base y de los JSON del repo."""
    cl = set(NEMOS_CL)
    us = set(TICKERS_US)
    nombres = {}
    ch = cargar_json(REPO / "acciones_chilenas.json") or {}
    for a in ch.get("acciones", []):
        cl.add(a["ticker"])
        nombres[a["ticker"]] = a.get("nombre") or a["ticker"]
    for a in (cargar_json(REPO / "acciones_usa_data.json") or {}).get("acciones", []):
        us.add(a["ticker"])
        nombres.setdefault(a["ticker"], a.get("nombre") or a["ticker"])
    for t, e in ((cargar_json(REPO / "dividend_etfs_data.json") or {}).get("etfs") or {}).items():
        us.add(t)
        nombres.setdefault(t, e.get("long_name") or e.get("name") or t)
    for c in (cargar_json(REPO / "radar.json") or {}).get("candidatas", []):
        t = c.get("ticker")
        if not t:
            continue
        (cl if c.get("mercado") == "chile" else us).add(t)
        nombres.setdefault(t, c.get("nombre") or t)
    return cl, us, nombres


class Detector:
    def __init__(self):
        self.cl, self.us, self.nombres = universo()
        self.alias = [(re.compile(r"\b" + re.escape(k) + r"\b"), v) for k, v in ALIAS.items() if v]
        # nemo sin guion tambien vale (AGUASA, SQMB, ANDINAB)
        self.cl_flat = {n.replace("-", ""): n for n in self.cl}

    def tickers(self, texto):
        enc = set()
        plano = sin_tildes(texto).lower()
        for rx, t in self.alias:
            if rx.search(plano):
                enc.add(t)
        for rx, t in ALIAS_MAYUS:
            if rx.search(texto):
                enc.add(t)
        for tok in re.findall(r"\$?[A-Za-zÑñ][A-Za-zÑñ0-9.\-]{0,11}", texto):
            dolar = tok.startswith("$")
            w = tok.lstrip("$").rstrip(".-")
            W = sin_tildes(w).upper()
            mayus = w.isupper() or dolar
            if W.startswith("CFI") and len(W) >= 6 and mayus:
                enc.add(W)  # fondos de inversion CFI*
                continue
            n = W if W in self.cl else self.cl_flat.get(W.replace("-", ""))
            if n and n not in SOLO_ALIAS:
                if n in AMBIGUOS or len(n) <= 4:
                    if mayus:
                        enc.add(n)
                elif len(W) >= 5:
                    enc.add(n)
                continue
            if mayus and W in self.us and (len(W) >= 2 or dolar):
                enc.add(W)
        return enc


def limpiar(texto, largo=170):
    t = RE_URL.sub("[enlace]", texto or "")
    t = RE_MAIL.sub("[correo]", t)
    t = RE_ARROBA.sub("", t)
    t = RE_RUT.sub("[rut]", t)
    t = RE_FONO.sub(lambda m: m.group(0) if len(re.sub(r"\D", "", m.group(0))) < 9 else "[número]", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > largo:
        corte = t[:largo]
        p = max(corte.rfind(". "), corte.rfind("? "), corte.rfind("! "))
        t = (corte[:p + 1] if p > largo * 0.5 else corte.rsplit(" ", 1)[0]) + " …"
    return t


def montos(texto):
    out = []
    for mon, num in RE_MONTO.findall(texto):
        mon = "USD" if mon.upper() in ("US$", "USD") else "CLP"
        s = num
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", s):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", ".")
        try:
            v = float(s)
        except ValueError:
            continue
        if 0 < v < 1e7:
            out.append({"moneda": mon, "valor": v})
    return out[:3]


def fechas(texto, ref):
    out = []
    for d, m, a in RE_FECHA.findall(texto):
        d, m = int(d), int(m)
        if not (1 <= d <= 31 and 1 <= m <= 12):
            continue
        y = int(a) if a else ref.year
        if y < 100:
            y += 2000
        try:
            f = datetime(y, m, d)
        except ValueError:
            continue
        if not a and (f - ref.replace(tzinfo=None)).days < -200:
            f = f.replace(year=y + 1)
        out.append(f.strftime("%Y-%m-%d"))
    for d, mes in RE_FECHA_TXT.findall(sin_tildes(texto).lower()):
        try:
            f = datetime(ref.year, MESES[mes], int(d))
            if (f - ref.replace(tzinfo=None)).days < -200:
                f = f.replace(year=ref.year + 1)
            out.append(f.strftime("%Y-%m-%d"))
        except (ValueError, KeyError):
            pass
    return sorted(set(out))[:3]


def tipo_div(texto):
    t = sin_tildes(texto).lower()
    for k in ("provisorio", "definitivo", "adicional", "eventual"):
        if k in t:
            return k
    return None


def palabras_clave(textos, excluir, n=6):
    c = Counter()
    for t in textos:
        plano = sin_tildes(RE_URL.sub(" ", t)).lower()
        ws = [w for w in re.findall(r"[a-zñ]{4,}", plano) if w not in STOP and w.upper() not in excluir]
        c.update(set(ws))
    return [w for w, k in c.most_common(n * 2) if k >= 2][:n]


# ---------------------------------------------------------------- analisis


def analizar(mensajes, temas_nombre, ref, det=None):
    """mensajes: lista de dicts {id, fecha(datetime), tema(int), texto, autor(int|None),
    reacciones(int), responde_a(int|None)}. No se guarda ningun autor: solo se cuentan."""
    det = det or Detector()
    respuestas = Counter(m["responde_a"] for m in mensajes if m.get("responde_a"))
    por_tema = defaultdict(list)
    for m in mensajes:
        m["tickers"] = det.tickers(m["texto"]) if m["texto"] else set()
        m["respuestas"] = respuestas.get(m["id"], 0)
        m["puntaje"] = (m["reacciones"] * 2 + m["respuestas"] * 1.5 + len(m["tickers"]) * 0.5
                        + min(len(m["texto"]), 400) / 200)
        por_tema[m["tema"]].append(m)

    temas = []
    for tid, ms in por_tema.items():
        autores = {m["autor"] for m in ms if m["autor"] is not None}
        reac = sum(m["reacciones"] for m in ms)
        resp = sum(m["respuestas"] for m in ms)
        tk = Counter(t for m in ms for t in m["tickers"])
        interes = len(ms) + 2 * len(autores) + 1.5 * reac + resp
        destac = sorted([m for m in ms if len(m["texto"]) >= 25], key=lambda m: -m["puntaje"])[:3]
        temas.append({
            "id": tid,
            "nombre": temas_nombre.get(tid) or ("General" if tid == 1 else "Tema %s" % tid),
            "mensajes": len(ms),
            "personas": len(autores),
            "reacciones": reac,
            "respuestas": resp,
            "interes": round(interes, 1),
            "acciones": [{"ticker": t, "menciones": k} for t, k in tk.most_common(8)],
            "palabras": palabras_clave([m["texto"] for m in ms], set(tk)),
            "puntos": [{"texto": limpiar(m["texto"]), "reacciones": m["reacciones"],
                        "respuestas": m["respuestas"], "fecha": m["fecha"].isoformat()} for m in destac],
            "ultimo": max(m["fecha"] for m in ms).isoformat(),
        })
    temas.sort(key=lambda t: -t["interes"])

    # menciones por accion: total, compras/ventas, dividendos
    acc = defaultdict(lambda: {"menciones": 0, "compras": 0, "ventas": 0, "temas": Counter(),
                               "div": {"menciones": 0, "montos": [], "fechas": [], "tipos": Counter(),
                                       "frases": []}})
    for m in mensajes:
        if not m["tickers"]:
            continue
        compra = bool(PALABRAS_COMPRA.search(m["texto"])) or re.match(r"\s*compra\s*:", m["texto"], re.I)
        venta = bool(PALABRAS_VENTA.search(m["texto"])) or re.match(r"\s*venta\s*:", m["texto"], re.I)
        es_div = bool(PALABRAS_DIV.search(m["texto"]))
        for t in m["tickers"]:
            a = acc[t]
            a["menciones"] += 1
            a["temas"][temas_nombre.get(m["tema"]) or ("General" if m["tema"] == 1 else "Tema %s" % m["tema"])] += 1
            if compra:
                a["compras"] += 1
            if venta:
                a["ventas"] += 1
            if es_div:
                d = a["div"]
                d["menciones"] += 1
                if len(m["tickers"]) == 1:  # monto/fecha solo si el mensaje habla de una sola accion
                    for x in montos(m["texto"]):
                        if x not in d["montos"]:
                            d["montos"].append(x)
                    for f in fechas(m["texto"], ref):
                        if f not in d["fechas"]:
                            d["fechas"].append(f)
                tp = tipo_div(m["texto"])
                if tp:
                    d["tipos"][tp] += 1
                if len(d["frases"]) < 2 and len(m["texto"]) >= 15:
                    d["frases"].append(limpiar(m["texto"], 140))

    acciones = []
    for t, a in acc.items():
        d = a["div"]
        acciones.append({
            "ticker": t,
            "nombre": det.nombres.get(t),
            "mercado": "chile" if (t in det.cl or t.startswith("CFI")) else "usa",
            "menciones": a["menciones"],
            "compras": a["compras"],
            "ventas": a["ventas"],
            "temas": [k for k, _ in a["temas"].most_common(3)],
            "dividendo": None if not d["menciones"] else {
                "menciones": d["menciones"],
                "montos": d["montos"][:3],
                "fechas": d["fechas"][:3],
                "tipo": d["tipos"].most_common(1)[0][0] if d["tipos"] else None,
                "frases": d["frases"],
            },
        })
    acciones.sort(key=lambda x: (-(x["dividendo"] or {}).get("menciones", 0) * 2 - x["menciones"]))

    destacados = sorted([m for m in mensajes if len(m["texto"]) >= 40], key=lambda m: -m["puntaje"])[:8]
    return {
        "temas": temas,
        "acciones": acciones,
        "destacados": [{"tema": temas_nombre.get(m["tema"]) or ("General" if m["tema"] == 1 else "Tema %s" % m["tema"]),
                        "texto": limpiar(m["texto"], 200), "reacciones": m["reacciones"],
                        "respuestas": m["respuestas"], "acciones": sorted(m["tickers"]),
                        "fecha": m["fecha"].isoformat()} for m in destacados],
        "mensajes": len(mensajes),
        "personas": len({m["autor"] for m in mensajes if m["autor"] is not None}),
    }


# ---------------------------------------------------------------- verificacion de lo que se dice

RE_OPINION = re.compile(r"\bcreo\b|\bpienso\b|\bme parece\b|\bdeber[ií]a\b|\bva a (subir|bajar|pagar|repartir)\b|"
                        r"\bsubir[aá]\b|\bbajar[aá]\b|\bojal[aá]\b|\bseguro que\b|\bapuesto\b|\bproyect|\bespero\b|"
                        r"\bpodr[ií]a\b|\bprobablemente\b|\bquiz[aá]s?\b|\bimagino\b|\bsupongo\b", re.I)
RE_DY = re.compile(r"(?:\bdy\b|dividend yield|\byield\b|rentabilidad por dividendo|renta(?:bilidad)? de)\D{0,25}?"
                   r"(\d{1,2}(?:[.,]\d{1,2})?)\s?%|(\d{1,2}(?:[.,]\d{1,2})?)\s?%\s?(?:de\s)?(?:dy|dividend|yield|rentabilidad)", re.I)
RE_PAGO = re.compile(r"deposit|pag[oóa]|pagar|pagaron|pagó|lleg[oó]|cay[oó] el divid|regalit", re.I)
RE_ANUNCIO = re.compile(r"anunci|hecho esencial|acord[oó]|aprob[oó]|junta", re.I)


def _d(s):
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def _fechas_ev(e):
    return [x for x in (_d(e.get("fecha_pago")), _d(e.get("fecha_limite")), _d(e.get("fecha_ex"))) if x]


def _fmt_monto(v, mon):
    if v is None:
        return "?"
    v = float(v)
    if mon == "USD":
        return "US$ " + ("%.6f" % v).rstrip("0").rstrip(".").replace(".", ",")
    if v < 100:
        return "$ " + ("%.2f" % v).rstrip("0").rstrip(".").replace(".", ",")
    return "$ " + "{:,.0f}".format(v).replace(",", ".")


def _fmt_f(d):
    return d.strftime("%d-%m-%Y") if d else "?"


def _oficiales(cal):
    """Eventos con fuente oficial: anunciados por hecho esencial CMF o ya pagados (Yahoo/Bolsa).
    Los 'estimados' no cuentan: son solo el patron del año anterior."""
    out = defaultdict(list)
    for e in _lista_calendario(cal):
        if not isinstance(e, dict) or str(e.get("estado") or "").lower() == "estimado":
            continue
        t = str(e.get("ticker") or "").upper()
        if t:
            out[t].append(e)
    return out


def _monto_igual(claim_v, claim_mon, ev, usdclp):
    """Devuelve (nivel, oficial_en_moneda_del_mensaje) con nivel 'igual', 'cerca' o 'distinto'."""
    ov, om = ev.get("monto"), (ev.get("moneda") or "CLP")
    if ov is None:
        return None, None
    ov = float(ov)
    if om != claim_mon:
        if not usdclp:
            return None, None
        ov = ov * usdclp if om == "USD" else ov / usdclp
        tol_igual = 0.05  # al dolar de hoy no calza exacto
    else:
        tol_igual = 0.02
    if ov <= 0:
        return None, None
    dif = abs(claim_v - ov) / ov
    if dif <= tol_igual or abs(claim_v - ov) < 0.006:
        return "igual", ov
    if dif <= 0.10:
        return "cerca", ov
    return "distinto", ov


_USDCLP = [None]


def _desc_ev(e):
    mon = e.get("moneda") or "CLP"
    txt = "%s %s" % (str(e.get("tipo") or "dividendo"), _fmt_monto(e.get("monto"), mon))
    if mon == "USD" and _USDCLP[0] and e.get("monto") is not None:
        txt += " (≈ %s al dólar de hoy)" % _fmt_monto(float(e["monto"]) * _USDCLP[0], "CLP")
    partes = [txt]
    if e.get("fecha_limite"):
        partes.append("fecha límite %s" % _fmt_f(_d(e["fecha_limite"])))
    if e.get("fecha_pago"):
        partes.append("pago %s" % _fmt_f(_d(e["fecha_pago"])))
    return ", ".join(partes)


def verificar(mensajes, ref, nombres_tema):
    cal = cargar_json(CALENDARIO) or {}
    usdclp = cal.get("usdclp") if isinstance(cal, dict) else None
    _USDCLP[0] = usdclp
    ofi = _oficiales(cal)
    ch = {a["ticker"]: a for a in (cargar_json(REPO / "acciones_chilenas.json") or {}).get("acciones", [])}
    todos = defaultdict(list)  # incluye estimados, solo para dar contexto
    for e in _lista_calendario(cal):
        if isinstance(e, dict) and e.get("ticker"):
            todos[str(e["ticker"]).upper()].append(e)

    items, vistos = [], set()
    for m in mensajes:
        tks = m.get("tickers") or set()
        if len(tks) != 1 or not m["texto"]:
            continue
        t = next(iter(tks))
        txt = m["texto"]
        es_div = bool(PALABRAS_DIV.search(txt))
        dys = [float((a or b).replace(",", ".")) for a, b in RE_DY.findall(txt)]
        if not es_div and not dys:
            continue
        ms = montos(txt)
        fs = [_d(f) for f in fechas(txt, m["fecha"])]
        tipo = tipo_div(txt)
        opinion = bool(RE_OPINION.search(txt))
        fmsg = m["fecha"].replace(tzinfo=None)
        tema = nombres_tema.get(m["tema"]) or ("General" if m["tema"] == 1 else "Tema %s" % m["tema"])
        base = {"ticker": t, "tema": tema, "texto": limpiar(txt, 160), "fecha_msg": m["fecha"].isoformat(),
                "afirma": {"montos": ms, "fechas": [_fmt_f(f) for f in fs], "tipo": tipo, "dy_pct": dys[:1] or None},
                "reacciones": m["reacciones"]}
        evs = ofi.get(t, [])

        def nuevo(estado, detalle, ev=None):
            it = dict(base, estado=estado, detalle=detalle)
            if ev:
                it["fuente"] = ev.get("fuente")
                it["fuente_url"] = ev.get("fuente_url")
                it["evento_id"] = ev.get("id")
            clave = (t, estado, detalle)
            if clave not in vistos:
                vistos.add(clave)
                items.append(it)

        # 1) DY afirmado
        if dys:
            c = ch.get(t) or {}
            refs = []
            dy3 = (c.get("dy") or {}).get("dy_pct")
            if dy3 is not None:
                refs.append(("DY promedio 3 años al precio de hoy (Value Signal)", float(dy3)))
            ult = next((e for e in sorted(todos.get(t, []), key=lambda e: e.get("fecha_pago") or "", reverse=True)
                        if e.get("dy_anual_pct") is not None), None)
            if ult:
                refs.append(("DY de los pagos de los últimos 12 meses al precio de hoy (calendario)", float(ult["dy_anual_pct"])))
            if refs:
                d = dys[0]
                mejor = min(refs, key=lambda r: abs(r[1] - d))
                difpp = abs(mejor[1] - d)
                txt_ref = "; ".join("%s: %.2f%%" % (n, v) for n, v in refs).replace(".", ",")
                if difpp <= 0.5:
                    nuevo("verificado", "Dice DY %s%%. %s." % (("%.1f" % d).replace(".", ","), txt_ref))
                elif difpp <= 1.5:
                    nuevo("cerca", "Dice DY %s%%, algo distinto a lo que calcula el sistema. %s. La diferencia suele venir del precio o de los años que se usan." % (("%.1f" % d).replace(".", ","), txt_ref))
                else:
                    nuevo("contradice", "Dice DY %s%%. %s." % (("%.1f" % d).replace(".", ","), txt_ref))
            else:
                nuevo("sin_verificar", "Dice DY %s%%, pero la acción no está en el sistema para compararlo." % ("%.1f" % dys[0]).replace(".", ","))
            if not es_div:
                continue

        # 2) Dividendo con fecha y/o monto
        if not evs:
            fut = [e for e in todos.get(t, []) if str(e.get("estado")) == "estimado"]
            extra = (" El calendario solo tiene una estimación por el pago del año pasado (%s), sin anuncio todavía." % _desc_ev(fut[0])) if fut else ""
            if ms or fs:
                nuevo("sin_verificar", "No hay hecho esencial en la CMF ni pago registrado que lo respalde." + extra)
            elif opinion:
                nuevo("opinion", "Es una opinión o una proyección, no un dato que se pueda comprobar." + extra)
            continue

        if fs:
            cand = [e for e in evs if any(abs((fe - f).days) <= 3 for f in fs if f for fe in _fechas_ev(e))]
            if cand:
                e = cand[0]
                if ms:
                    nivel, ov = _monto_igual(ms[0]["valor"], ms[0]["moneda"], e, usdclp)
                    if nivel == "igual":
                        nuevo("verificado", "Coincide con lo oficial: %s." % _desc_ev(e), e)
                    elif nivel == "cerca":
                        nuevo("cerca", "La fecha calza, el monto es parecido pero no igual. Oficial: %s." % _desc_ev(e), e)
                    elif nivel == "distinto":
                        nuevo("contradice", "La fecha calza pero el monto no. Oficial: %s." % _desc_ev(e), e)
                    else:
                        nuevo("verificado", "La fecha coincide con lo oficial: %s." % _desc_ev(e), e)
                else:
                    nota = ""
                    if tipo and e.get("tipo") and tipo != str(e["tipo"]).lower():
                        nota = " Ojo: el mensaje dice %s y el documento dice %s." % (tipo, e["tipo"])
                        nuevo("cerca", "La fecha calza con lo oficial: %s.%s" % (_desc_ev(e), nota), e)
                    else:
                        nuevo("verificado", "La fecha coincide con lo oficial: %s." % _desc_ev(e), e)
                continue
            if ms:
                por_monto = [e for e in evs if _monto_igual(ms[0]["valor"], ms[0]["moneda"], e, usdclp)[0] == "igual"]
                if por_monto:
                    nuevo("contradice", "El monto calza pero la fecha no. Oficial: %s." % _desc_ev(por_monto[0]), por_monto[0])
                    continue
            cerca_f = sorted(evs, key=lambda e: min([abs((fe - f).days) for fe in _fechas_ev(e) for f in fs if f] or [9999]))
            e = cerca_f[0]
            if min([abs((fe - f).days) for fe in _fechas_ev(e) for f in fs if f] or [9999]) <= 45:
                nuevo("contradice", "No calza con el dato oficial más cercano: %s." % _desc_ev(e), e)
            else:
                nuevo("sin_verificar", "No hay hecho esencial ni pago registrado para esa fecha.")
            continue

        ventana = [e for e in evs if any(abs((fe - fmsg).days) <= 120 for fe in _fechas_ev(e))]
        if ms:
            ok = [e for e in ventana if _monto_igual(ms[0]["valor"], ms[0]["moneda"], e, usdclp)[0] == "igual"]
            if ok:
                nuevo("verificado", "Coincide con lo oficial: %s." % _desc_ev(ok[0]), ok[0])
                continue
            casi = [e for e in ventana if _monto_igual(ms[0]["valor"], ms[0]["moneda"], e, usdclp)[0] == "cerca"]
            if casi:
                nuevo("cerca", "Parecido a lo oficial: %s." % _desc_ev(casi[0]), casi[0])
                continue
            if ventana:
                e = min(ventana, key=lambda e: min(abs((fe - fmsg).days) for fe in _fechas_ev(e)))
                nuevo("contradice", "El monto no calza con el dividendo oficial de esas fechas: %s." % _desc_ev(e), e)
            else:
                nuevo("sin_verificar", "No hay hecho esencial ni pago registrado cerca de la fecha del mensaje.")
            continue

        # 3) Solo dice que pagó / anunció
        if RE_PAGO.search(txt):
            pago = [e for e in evs if _d(e.get("fecha_pago")) and abs((_d(e["fecha_pago"]) - fmsg).days) <= 4]
            if pago:
                nuevo("verificado", "Sí hubo pago en esos días: %s." % _desc_ev(pago[0]), pago[0])
                continue
        if RE_ANUNCIO.search(txt):
            an = [e for e in evs if _d(e.get("fecha_anuncio")) and abs((_d(e["fecha_anuncio"]) - fmsg).days) <= 7]
            if an:
                nuevo("verificado", "Sí hubo anuncio en esos días: %s." % _desc_ev(an[0]), an[0])
                continue
        if opinion:
            nuevo("opinion", "Es una opinión o una proyección, no un dato que se pueda comprobar.")

    orden = {"contradice": 0, "cerca": 1, "verificado": 2, "sin_verificar": 3, "opinion": 4}
    items.sort(key=lambda x: (orden.get(x["estado"], 9), x["ticker"]))
    resumen = Counter(x["estado"] for x in items)
    return {"resumen": {k: resumen.get(k, 0) for k in orden}, "items": items[:40],
            "fuentes": "Hechos esenciales de la CMF y pagos registrados (calendario de dividendos); DY del sistema Value Signal."}


# ---------------------------------------------------------------- cruce con dividendos


def _lista_calendario(cal):
    if isinstance(cal, list):
        return cal
    if isinstance(cal, dict):
        for k in ("eventos", "dividendos", "items", "calendario", "proximos"):
            if isinstance(cal.get(k), list):
                return cal[k]
        # {"chile": [...], "usa": [...]}
        out = []
        for v in cal.values():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                out.extend(v)
        return out
    return []


def _g(d, *ks):
    for k in ks:
        if d.get(k) not in (None, ""):
            return d[k]
    return None


def cruzar(acciones, ref):
    """Agrega a cada accion su proximo dividendo del calendario (si existe el archivo)
    y su ultimo dividendo conocido en acciones_chilenas.json, con el DY de ese pago
    al precio de hoy."""
    cal = _lista_calendario(cargar_json(CALENDARIO))
    por_tk = defaultdict(list)
    for e in cal:
        if isinstance(e, dict):
            t = _g(e, "ticker", "nemo", "simbolo", "symbol")
            if t:
                por_tk[str(t).upper()].append(e)
    ch = {a["ticker"]: a for a in (cargar_json(REPO / "acciones_chilenas.json") or {}).get("acciones", [])}
    hoy = ref.strftime("%Y-%m-%d")
    for a in acciones:
        evs = por_tk.get(a["ticker"]) or por_tk.get(a["ticker"].replace("-", "")) or []
        if evs:
            def clave(e):
                # primero los pagos que vienen; entre ellos, los anunciados antes que los estimados
                f = str(_g(e, "fecha_limite", "fecha_ex", "ex_date", "fecha_pago", "pago", "fecha") or "")
                est = str(e.get("estado") or "").lower()
                pasado = f < hoy or est == "pagado"
                return (pasado, est == "estimado", f if not pasado else "~" + "".join(chr(255 - ord(c)) for c in f))
            e = sorted(evs, key=clave)[0]
            a["calendario"] = {
                "fecha_limite": _g(e, "fecha_limite", "fecha_ex", "ex_date"),
                "fecha_ex": _g(e, "fecha_ex", "ex_date"),
                "fecha_pago": _g(e, "fecha_pago", "pago", "pay_date"),
                "monto": _g(e, "monto", "monto_clp", "monto_usd", "dividendo", "amount"),
                "moneda": _g(e, "moneda", "currency"),
                "tipo": _g(e, "tipo", "type"),
                "dy_pct": _g(e, "dy_pago_pct", "dy_precio_hoy_pct", "dy_hoy_pct", "dy_pct", "dy"),
                "dy_anual_pct": _g(e, "dy_anual_pct"),
                "id": e.get("id"),
                "precio": _g(e, "precio", "precio_hoy", "precio_actual"),
                "estado": _g(e, "estado", "status"),
            }
        c = ch.get(a["ticker"])
        if c:
            precio = c.get("precio_actual_clp")
            divs = sorted(c.get("dividendos_recientes") or [], key=lambda d: d.get("fecha_pago") or "", reverse=True)
            if divs:
                d = divs[0]
                a["ultimo_dividendo"] = {
                    "fecha_limite": d.get("fecha_limite"), "fecha_pago": d.get("fecha_pago"),
                    "monto_clp": d.get("monto_clp"), "tipo": (d.get("tipo") or "").lower() or None,
                    "dy_pago_pct": round(d["monto_clp"] / precio * 100, 2) if precio and d.get("monto_clp") else None,
                }
            dy = (c.get("dy") or {}).get("dy_pct")
            a["sistema"] = {"precio_clp": precio, "dy_anual_pct": dy,
                            "evaluacion": (c.get("evaluacion") or {}).get("status")}
    return acciones


# ---------------------------------------------------------------- cifrado


def _b64(b):
    return base64.b64encode(b).decode("ascii")


def cifrar(datos, clave):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, iv = os.urandom(16), os.urandom(12)
    key = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), salt, ITERACIONES, 32)
    ct = AESGCM(key).encrypt(iv, json.dumps(datos, ensure_ascii=False).encode("utf-8"), None)
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": ITERACIONES, "salt": _b64(salt), "iv": _b64(iv), "ct": _b64(ct)}


def descifrar(sobre, clave):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), base64.b64decode(sobre["salt"]),
                              sobre.get("iter", ITERACIONES), 32)
    return json.loads(AESGCM(key).decrypt(base64.b64decode(sobre["iv"]), base64.b64decode(sobre["ct"]), None))


# ---------------------------------------------------------------- lectura de Telegram


async def leer_grupo(api_id, api_hash, sesion, grupo_id, desde):
    from telethon import TelegramClient, functions
    from telethon.sessions import StringSession

    client = TelegramClient(StringSession(sesion), api_id, api_hash, receive_updates=False,
                            device_model="Value Signal (solo lectura)", app_version="1.0")
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError("La llave de sesion ya no es valida (se cerro en Dispositivos o expiro).")
        ent = None
        gid = abs(int(grupo_id))
        gid_corto = int(str(gid)[3:]) if str(gid).startswith("100") and len(str(gid)) > 12 else gid
        # La sesion nueva no trae el grupo en cache: se busca en la lista de chats (solo nombres).
        async for d in client.iter_dialogs():
            if getattr(d.entity, "id", None) in (gid, gid_corto):
                ent = d.entity
                break
        if ent is None:
            raise RuntimeError("No encontre el grupo con ese TELEGRAM_GRUPO_ID en la cuenta.")
        titulo = getattr(ent, "title", "") or ""

        nombres = {}
        try:
            off_id, off_topic, off_date = 0, 0, None
            for _ in range(10):
                r = await client(functions.messages.GetForumTopicsRequest(
                    peer=ent, offset_date=off_date, offset_id=off_id, offset_topic=off_topic, limit=100))
                ts = [t for t in r.topics if hasattr(t, "title")]
                for t in ts:
                    nombres[t.id] = t.title
                if len(r.topics) < 100 or not ts:
                    break
                off_topic = ts[-1].id
                off_id = getattr(ts[-1], "top_message", 0)
        except Exception as e:  # grupo sin temas o API cambiada: se sigue sin nombres
            print("Aviso: no pude leer los nombres de los temas (%s)" % type(e).__name__)

        mensajes = []
        # iter_messages solo LEE el historial: no marca como leido ni escribe.
        async for m in client.iter_messages(ent, limit=MAX_MENSAJES):
            if m.date < desde:
                break
            texto = m.message or ""
            if not texto.strip() or getattr(m, "action", None):
                continue
            rt = m.reply_to
            tema, responde = 1, None
            if rt is not None:
                if getattr(rt, "forum_topic", False):
                    if rt.reply_to_top_id:
                        tema, responde = rt.reply_to_top_id, rt.reply_to_msg_id
                    else:
                        tema = rt.reply_to_msg_id
                else:
                    responde = rt.reply_to_msg_id
            reac = 0
            if m.reactions and getattr(m.reactions, "results", None):
                reac = sum(getattr(x, "count", 0) or 0 for x in m.reactions.results)
            mensajes.append({"id": m.id, "fecha": m.date, "tema": tema, "texto": texto,
                             "autor": m.sender_id, "reacciones": reac, "responde_a": responde})
        return titulo, nombres, mensajes
    finally:
        await client.disconnect()


# ---------------------------------------------------------------- principal


def main():
    env = os.environ
    faltan = [k for k in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_SESION",
                          "TELEGRAM_GRUPO_ID", "VS_RESUMEN_CLAVE") if not env.get(k, "").strip()]
    if faltan:
        print("Resumen de Telegram aun no activado: faltan los secretos %s. No se hace nada." % ", ".join(faltan))
        return 0
    clave = env["VS_RESUMEN_CLAVE"].strip()
    if len(clave) < 12:
        print("ERROR: VS_RESUMEN_CLAVE debe tener al menos 12 caracteres.")
        return 1

    import asyncio
    ref = ahora()
    horas = float(env.get("VENTANA_HORAS") or 26)
    desde = ref - timedelta(hours=horas)
    try:
        titulo, nombres, mensajes = asyncio.run(leer_grupo(
            int(env["TELEGRAM_API_ID"].strip()), env["TELEGRAM_API_HASH"].strip(),
            env["TELEGRAM_SESION"].strip(), env["TELEGRAM_GRUPO_ID"].strip(), desde))
    except Exception as e:
        motivo = str(e) if isinstance(e, RuntimeError) else type(e).__name__
        print("ERROR leyendo Telegram: %s" % motivo)
        ESTADO.write_text(json.dumps({"actualizado": ref.isoformat(), "ok": False, "error": motivo}),
                          encoding="utf-8")
        return 1

    res = analizar(mensajes, nombres, ref)
    res["acciones"] = cruzar(res["acciones"], ref)
    try:
        res["verificacion"] = verificar(mensajes, ref, nombres)
    except Exception as e:  # la verificacion no debe tumbar el resumen
        print("Aviso: verificacion fallo (%s)" % type(e).__name__)
        res["verificacion"] = None

    # historial corto (lo anterior se descifra con la misma clave)
    hist = []
    if SALIDA.exists():
        try:
            prev = descifrar(json.loads(SALIDA.read_text(encoding="utf-8")), clave)
            hist = prev.get("historial", [])
        except Exception:
            print("Aviso: no pude abrir el resumen anterior (¿cambio la clave?). Empiezo el historial de nuevo.")
    dia = ref.astimezone(timezone(timedelta(hours=-3))).strftime("%Y-%m-%d")
    hist = [h for h in hist if h.get("fecha") != dia]
    hist.insert(0, {"fecha": dia, "mensajes": res["mensajes"],
                    "temas": [t["nombre"] for t in res["temas"][:3]],
                    "acciones": [a["ticker"] for a in res["acciones"][:5]],
                    "dividendos": [a["ticker"] for a in res["acciones"] if a.get("dividendo")][:6]})
    hist = hist[:HISTORIAL_DIAS]

    datos = {
        "grupo": titulo,
        "generado": ref.isoformat(),
        "desde": desde.isoformat(),
        "ventana_horas": horas,
        "temas_con_nombre": len(nombres),
        "calendario_disponible": CALENDARIO.exists(),
        **res,
        "historial": hist,
    }
    SALIDA.write_text(json.dumps(cifrar(datos, clave)), encoding="utf-8")
    ESTADO.write_text(json.dumps({"actualizado": ref.isoformat(), "ok": True, "mensajes": res["mensajes"],
                                  "ventana_horas": horas}), encoding="utf-8")
    # El log solo muestra cantidades: nada de texto del grupo.
    print("OK: %d mensajes en %d temas, %d acciones nombradas, %d con dividendos." % (
        res["mensajes"], len(res["temas"]), len(res["acciones"]),
        sum(1 for a in res["acciones"] if a.get("dividendo"))))
    if res.get("verificacion"):
        print("Verificacion: %s" % json.dumps(res["verificacion"]["resumen"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
