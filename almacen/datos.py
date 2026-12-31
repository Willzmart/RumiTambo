"""Lecturas en tablas de pandas."""
import pandas as pd
from sqlalchemy import Float, Integer, select
from .db import almacenes, compras, config, conteos, eventos, items, labores, materiales, movimientos, pedidos, usuarios


def leer(m):
    with m.connect() as c:
        def t(x, *sin):
            cols = [k for k in x.c if k.name not in sin]
            f = pd.DataFrame(c.execute(select(*cols)).mappings().all(), columns=[k.name for k in cols])
            for k in cols:  # una tabla vacía o una columna toda en blanco también conserva su tipo
                if isinstance(k.type, (Integer, Float)):
                    f[k.name] = pd.to_numeric(f[k.name]).astype("int64" if isinstance(k.type, Integer) and not k.nullable else "float64")
            return f
        d = dict(mats=t(materiales), movs=t(movimientos), compras=t(compras), pedidos=t(pedidos), items=t(items), eventos=t(eventos),
                 labores=t(labores), almacenes=t(almacenes), conteos=t(conteos), usuarios=t(usuarios, "pin_hash", "intentos", "bloqueado_hasta"))
        d["config"] = dict(c.execute(select(config.c.clave, config.c.valor)).all())
    for k, cols in dict(movs=["fecha", "vencimiento"], compras=["fecha", "fecha_esperada", "fecha_recepcion"],
                        pedidos=["fecha", "fecha_requerida"], eventos=["fecha"], conteos=["fecha"]).items():
        for x in cols:
            d[k][x] = pd.to_datetime(d[k][x])
    for k in ("mats", "movs", "compras", "pedidos", "eventos", "labores"):  # textos vacíos como None, no como nan
        for x in d[k].select_dtypes(exclude=["number", "datetime", "bool"]):
            d[k][x] = d[k][x].astype(object).where(d[k][x].notna(), None)
    mv = d["movs"]
    l = mv.groupby(["material_id", "lote"], as_index=False).agg(vencimiento=("vencimiento", "first"), stock=("cantidad", "sum"))
    d["lotes"] = l[l.stock > 1e-6].reset_index(drop=True)
    d["mats"] = d["mats"].sort_values("codigo").reset_index(drop=True)
    p = d["pedidos"].merge(d["labores"][["id", "codigo"]].rename(columns=dict(id="labor_id", codigo="labor")), on="labor_id", how="left")
    d["pedidos"] = p.merge(d["usuarios"][["id", "nombre"]].rename(columns=dict(id="solicitante_id", nombre="solicitante")),
                           on="solicitante_id", how="left")
    i = d["items"].merge(d["mats"][["id", "codigo", "nombre", "unidad", "clase"]].rename(columns=dict(id="material_id")), on="material_id")
    d["items"] = i.sort_values("id").reset_index(drop=True)
    ab = d["pedidos"][d["pedidos"].estado.isin(["Aprobado", "Parcial"])].id
    d["items_ap"] = d["items"][d["items"].pedido_id.isin(ab)]
    return d
