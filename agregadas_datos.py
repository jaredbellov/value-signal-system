# -*- coding: utf-8 -*-
"""
AGREGADAS DEL RADAR CON EL MISMO PROCESO QUE LA LISTA BASE
==========================================================
28-12-2026, Jared: las acciones y ETFs que agrega desde el Radar (seleccion.json)
deben tener la misma informacion y analisis que su lista base, mas las lentes
Buffett y Casanegra.

- Acciones USA: la misma funcion procesar() de update_acciones_usa.py (precio,
  historico, valoracion por multiplos, dividendos, fundamentales y Lente Buffett).
- ETFs: la misma funcion analyze_dividend_etf() de dividend_etf_signal.py (score,
  zona, DY contra su historia, drawdown, crecimiento del dividendo, momentum).
- Acciones chilenas: quedan sin datos; su proceso usa la CMF y la Bolsa de
  Santiago por accion y no se repite aqui.

Escribe agregadas_data.json APARTE: no toca acciones_usa_data.json ni
dividend_etfs_data.json, asi que nada de la lista base cambia (mediana USA de los
growth, CAPEX de las grandes, lectura de hoy, aportes configurados).
Solo lee Yahoo y escribe ese archivo. No compra ni envia nada.
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent
OUT = REPO / "agregadas_data.json"
PAUSA = 4  # segundos entre acciones, igual que la lista base (rate limit de Yahoo)
APORTE_ETF_USD = 100  # valor por defecto de analyze_dividend_etf; las agregadas no tienen aporte configurado


def leer(nombre, defecto=None):
    p = REPO / nombre
    if not p.exists():
        return defecto
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return defecto


def main():
    sel = leer("seleccion.json", {}) or {}
    seg = {(x.get("mercado"), x.get("ticker")): x for x in ((leer("seguidas.json", {}) or {}).get("items") or [])}
    ag = [x for x in (sel.get("agregadas") or []) if x.get("ticker")]
    anterior = leer("agregadas_data.json", {}) or {}
    out = {"actualizado": datetime.now(timezone.utc).isoformat(), "usa": [], "etf": {}, "chile": {}, "fallidos": []}
    if not ag:
        OUT.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        print("Sin agregadas")
        return 0

    import update_acciones_usa as uau
    from update_dividend_etfs import ETFS_CONFIG
    import dividend_etf_signal as des
    base_us = set(uau.WATCHLIST)
    base_etf = {t for t, *_ in ETFS_CONFIG} | set((leer("sp_nq_data.json", {}) or {}).get("etfs", {}) or {})
    ant_us = {a.get("ticker"): a for a in (anterior.get("usa") or [])}
    ant_etf = anterior.get("etf") or {}

    primero = True
    for x in ag:
        m, t = x.get("mercado"), x.get("ticker")
        s = seg.get((m, t)) or {}
        desde = x.get("desde") or ""
        if m == "usa" and t not in base_us:
            if not primero:
                time.sleep(PAUSA)
            primero = False
            meta = {"nombre": s.get("nombre") or t, "sector": s.get("sector") or "",
                    "descripcion": "Agregada desde el Radar el %s. Se eval\u00faa con el mismo proceso que tu lista de Acciones USA." % desde}
            try:
                r = uau.procesar(t, meta)
                r["agregada"] = True
                r["agregada_desde"] = desde
                out["usa"].append(r)
                print("OK", t)
            except Exception as e:
                print("FALLO", t, e)
                out["fallidos"].append({"ticker": t, "mercado": m, "error": str(e)[:200]})
                if t in ant_us:
                    out["usa"].append(ant_us[t])   # sin dato nuevo, conserva el anterior
        elif m == "etf" and t not in base_etf:
            if not primero:
                time.sleep(PAUSA)
            primero = False
            des.DIVIDEND_ETFS.setdefault(t, {
                "name": t, "long_name": s.get("nombre") or t,
                "description": "Agregado desde el Radar el %s." % desde,
                "type": s.get("sector") or "", "inception": None, "expense_ratio": None,
                "frequency": None, "yahoo_ticker": t, "min_history_years": 3,
            })
            try:
                r = des.analyze_dividend_etf(t, aporte_base_usd=APORTE_ETF_USD, usd_clp=None)
                if r is None:
                    raise ValueError("sin datos suficientes en Yahoo")
                r = {k: v for k, v in r.items() if k != "componentes_detalle"}
                r["categoria"] = "dividend"
                r.setdefault("nombre", s.get("nombre") or t)
                r.setdefault("long_name", s.get("nombre") or t)
                r["descripcion"] = des.DIVIDEND_ETFS[t]["description"]
                r["agregada"] = True
                r["agregada_desde"] = desde
                r["aporte_configurado"] = False
                out["etf"][t] = r
                print("OK", t)
            except Exception as e:
                print("FALLO", t, e)
                out["fallidos"].append({"ticker": t, "mercado": m, "error": str(e)[:200]})
                if t in ant_etf:
                    out["etf"][t] = ant_etf[t]
        elif m == "chile":
            out["chile"][t] = {"sin_datos": "el proceso de Chile usa la CMF y la Bolsa de Santiago por acci\u00f3n y a\u00fan no incluye agregadas",
                               "agregada_desde": desde}

    OUT.write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
    print("agregadas_data.json: %d USA, %d ETF, %d Chile, %d fallidos" % (len(out["usa"]), len(out["etf"]), len(out["chile"]), len(out["fallidos"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
