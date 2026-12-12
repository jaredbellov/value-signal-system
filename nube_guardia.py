# -*- coding: utf-8 -*-
"""
NUBE GUARDIA - red de seguridad para los calculos que corren en GitHub Actions.

Yahoo y las APIs de noticias fallan de a ratos desde la nube. Una corrida mala
no debe pisar un JSON bueno: antes de correr los scripts se guarda una copia de
cada JSON, y despues se revisa cada uno. Si el nuevo salio roto o con menos
contenido que el anterior, se restaura el anterior y no se publica.

Uso (lo llaman los workflows, no hace falta correrlo a mano):
  python nube_guardia.py guardar  calculos|noticias|chile
  python nube_guardia.py revisar  calculos|noticias|chile
Solo usa la libreria estandar.
"""
import json
import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
COPIAS = REPO / ".nube_prev"


def _n(d, *ruta):
    for k in ruta:
        d = (d or {}).get(k) if isinstance(d, dict) else None
    return len(d) if isinstance(d, (list, dict)) else 0


def _num(d, k):
    return isinstance(d.get(k), (int, float))


def _noticias(d):
    total = 0
    for clave in ("noticias_por_categoria", "noticias_por_ticker"):
        bloque = d.get(clave)
        if isinstance(bloque, dict):
            for v in bloque.values():
                total += len(v) if isinstance(v, (list, dict)) else 0
    return total


def _chile_con_dy(d):
    """Acciones chilenas con precio y DY: lo que la pagina necesita para dar senal."""
    n = 0
    for a in d.get("acciones") or []:
        if (a.get("precio_actual_clp") or 0) and (a.get("dy") or {}).get("dy_pct") is not None:
            n += 1
    return n


def _flujos(d):
    return sum(len(v) for v in d.values() if isinstance(v, list))


# archivo -> (medida de contenido, exige score numerico)
GRUPOS = {
    "calculos": {
        "gld_data.json":           (lambda d: _n(d, "historico_gld"), "score_final"),
        "btc_data.json":           (lambda d: _n(d, "historico_btc"), "score_final"),
        "dividend_etfs_data.json": (lambda d: _n(d, "etfs"), None),
        "sp_nq_data.json":         (lambda d: _n(d, "etfs"), None),
        "acciones_usa_data.json":  (lambda d: _n(d, "acciones"), None),
    },
    "noticias": {
        "noticias_etfs.json":      (_noticias, None),
        "noticias_usa.json":       (_noticias, None),
        "noticias_btc.json":       (_noticias, None),
        "noticias_gld.json":       (_noticias, None),
        "noticias_chile.json":     (_noticias, None),
        "noticias_watchlist.json": (_noticias, None),
    },
    "chile": {
        "acciones_chilenas.json":    (_chile_con_dy, None),
        "dividendos_respaldo.json":  (lambda d: len(d), None),
        "flujos_historicos.json":    (_flujos, None),
    },
}

# Cuanto contenido minimo se exige respecto de la version anterior.
# Calculos: no se acepta perder ni un ETF/accion ni acortar el historico mas de 10%.
# Noticias: varian solas dia a dia; solo se rechaza una caida fuerte.
# Chile: se acepta perder como mucho 1 de 17 acciones con DY en una corrida.
MINIMO = {"calculos": 0.9, "noticias": 0.3, "chile": 0.9}


def _leer(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def guardar(grupo):
    COPIAS.mkdir(exist_ok=True)
    for nombre in GRUPOS[grupo]:
        src = REPO / nombre
        if src.exists():
            shutil.copy2(src, COPIAS / nombre)


def revisar(grupo):
    publicables, lineas = [], []
    for nombre, (medida, campo_score) in GRUPOS[grupo].items():
        nuevo_p, prev_p = REPO / nombre, COPIAS / nombre
        nuevo, prev = _leer(nuevo_p), _leer(prev_p)
        motivo = None
        if not isinstance(nuevo, dict):
            motivo = "JSON roto o ausente"
        elif campo_score and not _num(nuevo, campo_score):
            motivo = f"sin {campo_score}"
        else:
            m_new = medida(nuevo)
            m_prev = medida(prev) if isinstance(prev, dict) else 0
            if m_new == 0:
                motivo = "vino vacio"
            elif grupo == "calculos" and _n(nuevo, "fallidos") > _n(prev or {}, "fallidos"):
                motivo = f"mas fallidos ({nuevo.get('fallidos')})"
            elif m_prev and m_new < MINIMO[grupo] * m_prev:
                motivo = f"menos contenido ({m_new} vs {m_prev})"
        if motivo:
            if prev_p.exists():
                shutil.copy2(prev_p, nuevo_p)
            lineas.append(f"- {nombre}: NO se publica ({motivo}); queda la version anterior")
        elif prev_p.exists() and prev_p.read_bytes() == nuevo_p.read_bytes():
            lineas.append(f"- {nombre}: sin cambios")
        else:
            publicables.append(nombre)
            lineas.append(f"- {nombre}: OK, se publica")
    resumen = f"### Guardia nube ({grupo})\n" + "\n".join(lineas) + "\n"
    print(resumen)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(resumen)
    with open(REPO / ".nube_publicar.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(publicables))
    shutil.rmtree(COPIAS, ignore_errors=True)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("guardar", "revisar") or sys.argv[2] not in GRUPOS:
        print(__doc__)
        sys.exit(2)
    sys.exit(guardar(sys.argv[2]) if sys.argv[1] == "guardar" else revisar(sys.argv[2]))
