"""Reportes en Excel."""
import io
import pandas as pd


def excel(hojas, aviso=None):
    b = io.BytesIO()
    with pd.ExcelWriter(b, engine="xlsxwriter", datetime_format="dd/mm/yyyy hh:mm", date_format="dd/mm/yyyy",
                        engine_kwargs={"options": {"strings_to_formulas": False, "strings_to_urls": False}}) as w:
        cab = w.book.add_format(dict(bold=True, bg_color="#011D0C", font_color="white", border=1, text_wrap=True, valign="vcenter"))
        av = w.book.add_format(dict(italic=True, font_color="#9A3412"))
        for n, df in hojas.items():
            f0 = 2 if aviso else 0
            df.to_excel(w, sheet_name=n[:31], index=False, startrow=f0)
            h = w.sheets[n[:31]]
            if aviso:
                h.write(0, 0, aviso, av)
            for j, col in enumerate(df.columns):
                h.write(f0, j, col, cab)
                an = max([len(str(col))] + [len(str(v)) for v in df[col].head(300)])
                h.set_column(j, j, 17 if pd.api.types.is_datetime64_any_dtype(df[col]) else min(46, an + 2))
            h.freeze_panes(f0 + 1, 0)
    return b.getvalue()


def kardex(d, mid=None, desde=None, hasta=None):
    m = d["movs"] if mid is None else d["movs"][d["movs"].material_id == mid]
    m = m.sort_values(["material_id", "fecha", "id"]).copy()
    m["saldo"] = m.groupby("material_id").cantidad.cumsum()
    m = m.merge(d["mats"][["id", "codigo", "nombre", "unidad"]].rename(columns=dict(id="material_id")), on="material_id")
    m = m.merge(d["labores"][["id", "codigo"]].rename(columns=dict(id="labor_id", codigo="labor")), on="labor_id", how="left")
    m = m.merge(d["usuarios"][["id", "nombre"]].rename(columns=dict(id="usuario_id", nombre="registro")), on="usuario_id", how="left")
    if desde is not None:
        m = m[m.fecha >= pd.Timestamp(desde)]
    if hasta is not None:
        m = m[m.fecha < pd.Timestamp(hasta) + pd.Timedelta(days=1)]
    m["Entrada"], m["Salida"] = m.cantidad.clip(lower=0), -m.cantidad.clip(upper=0)
    m["Valor US$"] = (m.cantidad * m.costo_unit).round(2)
    return m.rename(columns=dict(fecha="Fecha", codigo="Código", nombre="Material", unidad="Unidad", tipo="Movimiento", lote="Lote",
                                 vencimiento="Vence", saldo="Saldo", costo_unit="Costo unitario US$", labor="Labor", documento="Vale o guía",
                                 receptor="Recibe", registro="Registró", nota="Nota"))[
        ["Fecha", "Código", "Material", "Movimiento", "Lote", "Vence", "Entrada", "Salida", "Saldo", "Unidad", "Costo unitario US$", "Valor US$",
         "Labor", "Vale o guía", "Recibe", "Registró", "Nota"]].reset_index(drop=True)


def registro_polvorines(d, anio, mes):
    """Ingresos y egresos diarios por polvorín y material controlado, con saldo inicial y final."""
    a = pd.Timestamp(anio, mes, 1)
    b = a + pd.offsets.MonthBegin(1)
    mats = d["mats"][d["mats"].clase.isin(["Explosivo", "Accesorio"])].merge(
        d["almacenes"][["id", "nombre"]].rename(columns=dict(id="almacen_id", nombre="polvorin")), on="almacen_id")
    filas = []
    for x in mats.itertuples():
        mv = d["movs"][(d["movs"].material_id == x.id) & (d["movs"].fecha < b)]
        saldo = mv[mv.fecha < a].cantidad.sum()
        t = mv[mv.fecha >= a]
        if t.empty and abs(saldo) > 1e-6:
            filas.append([x.polvorin, a, x.codigo, x.nombre, x.unidad, saldo, 0, 0, 0, 0, saldo])
        for dia, g in t.groupby(t.fecha.dt.normalize()):
            s = g.groupby("tipo").cantidad.sum()
            fin = saldo + g.cantidad.sum()
            filas.append([x.polvorin, dia, x.codigo, x.nombre, x.unidad, saldo, s.get("INGRESO", 0), -s.get("SALIDA", 0),
                          s.get("DEVOLUCION", 0), s.get("AJUSTE", 0), fin])
            saldo = fin
    r = pd.DataFrame(filas, columns=["Polvorín", "Fecha", "Código", "Material", "Unidad", "Saldo inicial", "Ingresos", "Egresos",
                                     "Devoluciones", "Ajustes", "Saldo final"])
    num = r.columns[5:]
    r[num] = r[num].astype(float).round(3)
    return r.sort_values(["Polvorín", "Código", "Fecha"]).reset_index(drop=True)
