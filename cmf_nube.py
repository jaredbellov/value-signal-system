# -*- coding: utf-8 -*-
"""Lector de estados financieros CMF desde la nube (sin el PC).

Fuente: archivo trimestral publico en TXT que la CMF publica en
https://www.cmfchile.cl/institucional/estadisticas/estadisticas_ifrs.php
(ver_archivo.php?inicio=AAAAMM&termino=AAAAMM). Es una descarga abierta, sin
captcha ni inicio de sesion.

Modo --explorar AAAAMM: baja el archivo y muestra su estructura en el log.
"""
import io, os, sys, zipfile, re
import requests

URL = "https://www.cmfchile.cl/institucional/estadisticas/ver_archivo.php?inicio={p}&termino={p}"
CLAVES = ["HABITAT", "ZONA FRANCA", "PEHUENCHE", "TRICAHUE", "COLBUN", "COLBÚN",
          "GENERACION CHILE", "GENERACIÓN CHILE", "LIPIGAS", "NATURGY", "QUIMICA",
          "QUÍMICA", "QUINENCO", "CENCOSUD SHOPPING", "ENEL AMERICAS", "ENEL AMÉRICAS",
          "AGUAS ANDINAS", "ARAUCO", "MALL PLAZA", "CERVECERIAS", "CERVECERÍAS", "OXIQUIM"]


def bajar(periodo, termino=None):
    import time
    url = URL.format(p=periodo).replace("termino=" + periodo, "termino=" + (termino or periodo))
    ultimo = None
    for intento in range(6):
        try:
            r = requests.get(url, timeout=(30, 300),
                             headers={"User-Agent": "Mozilla/5.0 value-signal-system"})
            r.raise_for_status()
            return r.headers, r.content
        except Exception as e:
            ultimo = e
            print(f"  intento {intento + 1}: {type(e).__name__}", flush=True)
            time.sleep(20 * (intento + 1))
    raise ultimo


def miembros(contenido):
    if contenido[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(contenido))
        for n in z.namelist():
            yield n, z.read(n)
    else:
        yield "(sin zip)", contenido


def texto(b):
    for enc in ("utf-8", "latin-1"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode("latin-1", "replace")


def explorar(periodo):
    h, c = bajar(periodo)
    print("content-type:", h.get("Content-Type"), "disp:", h.get("Content-Disposition"), "bytes:", len(c))
    for nombre, b in miembros(c):
        t = texto(b)
        lineas = t.splitlines()
        print(f"\n=== {nombre}: {len(b)} bytes, {len(lineas)} lineas")
        for l in lineas[:12]:
            print("  |", l[:300])
        vistos = set()
        for l in lineas:
            u = l.upper()
            if any(k in u for k in CLAVES):
                campos = re.split(r"[\t;|]", l)
                firma = tuple(campos[:4])
                if firma not in vistos and len(vistos) < 60:
                    vistos.add(firma)
                    print("  M>", l[:300])
        # codigos de cuenta mas frecuentes, para mapear
        cods = {}
        for l in lineas[1:]:
            campos = re.split(r"[\t;|]", l)
            for x in campos:
                if x.startswith("ifrs") or x.startswith("cl-ci") or ":" in x and len(x) < 120:
                    cods[x] = cods.get(x, 0) + 1
        top = sorted(cods.items(), key=lambda kv: -kv[1])[:40]
        print("  codigos frecuentes:", top)


def explorar2(periodo):
    h, c = bajar(periodo)
    t = texto(c)
    filas = [l.split(";") for l in t.splitlines() if l.strip()]
    print("filas:", len(filas), "periodos:", sorted({f[0] for f in filas})[:20])
    print("reportes:", sorted({f[8] for f in filas if len(f) > 8}))
    print("taxonomias:", sorted({f[7] for f in filas if len(f) > 8}))
    for f in filas:
        pass
    nombres = sorted({(f[1], f[2], f[3], f[4]) for f in filas})
    for n in nombres:
        u = n[1].upper()
        if any(k in u for k in ("QUI", "PLAZA", "HABITAT", "AFP", "OXIQ", "SQM", "QUIMICA")):
            print("  N>", n)
    rut = os.environ.get("RUT_DETALLE", "70285500")
    for f in filas:
        if f[1] == rut:
            print("  D>", ";".join(f[3:]))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--explorar2":
        explorar2(sys.argv[2])
    if len(sys.argv) >= 3 and sys.argv[1] == "--explorar":
        explorar(sys.argv[2])
