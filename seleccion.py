# -*- coding: utf-8 -*-
"""
SELECCION DE JARED (fijar / desfijar / agregar desde el Radar)
=============================================================
La pagina es estatica: no puede escribir en el repo. Cuando Jared fija,
desfija o agrega acciones, la pagina guarda el cambio en su equipo y le
ofrece "Guardar en todos tus equipos", que abre un issue de GitHub ya
escrito con el estado completo. Al crear ese issue, seguimiento.yml corre
este script, que valida el contenido y escribe seleccion.json.

seleccion.json:
  pozo:      ["chile:LIPIGAS", "usa:TSLA", "etfs:JEPQ", ...]  (sacadas de su pestana)
  agregadas: [{"mercado": "usa", "ticker": "MO", "pestana": "usa", "desde": "2026-12-21"}, ...]

Uso: ISSUE_BODY="..." python seleccion.py
Solo escribe seleccion.json. No compra, no vende y no envia nada.
"""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent
OUT = REPO / "seleccion.json"
RE_TK = re.compile(r"^[A-Z0-9][A-Z0-9.\- ]{0,14}$")
RE_POZO = re.compile(r"^(chile|usa|etfs):[A-Z0-9][A-Z0-9.\- ]{0,14}$")
MERCADOS = {"chile", "usa", "etf"}
PESTANAS = {"chile", "usa", "etfs"}


def extraer(body):
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", body or "", re.S)
    if not m:
        raise ValueError("no encontre el bloque de datos")
    return json.loads(m.group(1))


def validar(d):
    if not isinstance(d, dict):
        raise ValueError("formato invalido")
    pozo = d.get("pozo") or []
    ags = d.get("agregadas") or []
    if not isinstance(pozo, list) or not isinstance(ags, list) or len(pozo) > 300 or len(ags) > 80:
        raise ValueError("listas invalidas")
    out_p = []
    for k in pozo:
        k = str(k).strip().upper()
        k = k.split(":", 1)[0].lower() + ":" + k.split(":", 1)[1] if ":" in k else k
        if not RE_POZO.match(k):
            raise ValueError(f"clave invalida en pozo: {k[:30]}")
        if k not in out_p:
            out_p.append(k)
    out_a, vistos = [], set()
    for x in ags:
        if not isinstance(x, dict):
            raise ValueError("agregada invalida")
        m, t, p = str(x.get("mercado", "")).lower(), str(x.get("ticker", "")).upper().strip(), str(x.get("pestana", "")).lower()
        if m not in MERCADOS or p not in PESTANAS or not RE_TK.match(t):
            raise ValueError(f"agregada invalida: {m}:{t[:20]}->{p}")
        desde = str(x.get("desde") or "")[:10]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", desde):
            desde = datetime.now(timezone.utc).date().isoformat()
        if (m, t) in vistos:
            continue
        vistos.add((m, t))
        out_a.append({"mercado": m, "ticker": t, "pestana": p, "desde": desde})
    return {"pozo": out_p, "agregadas": out_a}


def main():
    d = validar(extraer(os.environ.get("ISSUE_BODY", "")))
    d["actualizado"] = datetime.now(timezone.utc).isoformat()
    if os.environ.get("ISSUE_NUMBER"):
        d["issue"] = int(os.environ["ISSUE_NUMBER"])
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT)
    print(f"seleccion: {len(d['pozo'])} en el pozo, {len(d['agregadas'])} agregadas")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"ERROR: {e}")
        sys.exit(1)
