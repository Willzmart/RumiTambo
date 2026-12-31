"""Puente RumiRurak → RumiTambo.

Copia este archivo en la carpeta de RumiRurak y, donde muestres la lista de materiales de la malla, agrega:

    from puente_rumirurak import lista_json
    st.download_button("Enviar a almacén", lista_json("GAL-450-E", "D-0123", [
        {"codigo": "EXP-001", "nombre": "Emulsión 1000", "cantidad": 96, "unidad": "cartucho"},
        {"codigo": "", "nombre": "ANFO", "cantidad": 40, "unidad": "kg"},
    ]), file_name="pedido.json")
"""
import json
import math
import unicodedata

FORMATO = "rumi-materiales/1"


class ErrorArchivo(Exception):
    pass


def lista_json(labor, disparo, materiales):
    return json.dumps(dict(formato=FORMATO, labor=labor, disparo=disparo, materiales=materiales), ensure_ascii=False, indent=2).encode("utf-8")


def _norm(t):
    t = unicodedata.normalize("NFKD", str(t or "")).encode("ascii", "ignore").decode().lower().strip()
    return " ".join(t.split())


def _uni(u):
    u = _norm(u)
    alias = {"pza": "pieza", "pzas": "pieza", "und": "pieza", "unidad": "pieza", "unidades": "pieza", "metro": "m", "kgs": "kg",
             "metros": "m", "m2": "m²", "cart": "cartucho", "cartuchos": "cartucho", "gal": "galon", "galones": "galon"}
    u = alias.get(u, u[:-1] if u.endswith("s") and len(u) > 3 else u)
    return alias.get(u, u)


def leer_json(crudo):
    try:
        d = json.loads(crudo.decode("utf-8-sig") if isinstance(crudo, bytes) else crudo)
    except (ValueError, UnicodeDecodeError):
        raise ErrorArchivo("El archivo no es un JSON válido.")
    if not isinstance(d, dict) or d.get("formato") != FORMATO:
        raise ErrorArchivo(f"El archivo no tiene el formato «{FORMATO}».")
    ms = d.get("materiales")
    if not isinstance(ms, list) or not ms:
        raise ErrorArchivo("La lista de materiales está vacía.")
    out = []
    for x in ms:
        try:
            q = float(x["cantidad"])
        except (TypeError, KeyError, ValueError):
            raise ErrorArchivo("Hay un material sin una cantidad numérica.")
        if not math.isfinite(q) or q < 0:
            raise ErrorArchivo("Hay una cantidad negativa o no válida.")
        if q > 0:
            out.append(dict(codigo=str(x.get("codigo") or ""), nombre=str(x.get("nombre") or ""), cantidad=q, unidad=str(x.get("unidad") or "")))
    return dict(labor=str(d.get("labor") or ""), disparo=str(d.get("disparo") or ""), materiales=out)


def emparejar(linea, mats):
    """Busca el material por código y luego por nombre exacto. Devuelve la fila del catálogo o None."""
    act = mats[mats.activo.astype(bool)]
    for col in ("codigo", "nombre"):
        k = _norm(linea[col])
        r = act[act[col].map(_norm) == k] if k else act.iloc[0:0]
        if len(r) == 1:
            return r.iloc[0]
    return None


def convertir(cant, unidad, mat):
    """Pasa a la unidad del almacén. Devuelve (cantidad, nota) o (None, motivo)."""
    a, b = _uni(unidad), _uni(mat.unidad)
    if a == b:
        q, nota = cant, ""
    elif a == "kg" and mat.kg_por_unidad and mat.kg_por_unidad == mat.kg_por_unidad:
        q, nota = cant / mat.kg_por_unidad, f"{cant:g} kg ÷ {mat.kg_por_unidad:g} kg por {mat.unidad}"
    else:
        return None, f"El diseño viene en «{unidad or 'sin unidad'}» y el almacén usa «{mat.unidad}»"
    # las piezas y cartuchos no se parten: se redondea hacia arriba
    return (float(math.ceil(round(q, 6))) if b in ("pieza", "cartucho", "par", "kit") else round(q, 2)), nota
