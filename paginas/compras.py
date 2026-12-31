from datetime import timedelta
import math
import streamlit as st
from almacen import servicios as sv
from paginas import comun as c

d = c.leer()
r, s, hoy = c.rol(), d["sit"], d["hoy"].date()
st.title("Compras")
if s.empty:
    st.info("Todavía no hay materiales.")
    st.stop()
info = d["mats"].set_index("id")


def orden(mid, sug, k):
    x, y = info.loc[mid], s[s.material_id == mid].iloc[0]
    a, b, e = st.columns(3)
    q = a.number_input(f"Cantidad ({x.unidad})", min_value=0.0, value=float(sug), step=float(x.multiplo), format="%g", key=k + "q")
    co = b.number_input("Costo unitario (US$)", min_value=0.0, value=float(x.costo), format="%.2f", key=k + "c")
    f = e.date_input("Llega el", hoy + timedelta(days=math.ceil(y.plazo)), min_value=hoy, format="DD/MM/YYYY", key=k + "f")
    if q and st.button(f"Registrar compra · US$ {c.n(q * co, 2)}", type="primary", key=k + "b"):
        c.hacer(sv.crear_compra, mid, q, f, x.proveedor, co, ok="Compra {} registrada")


def sugeridas():
    t = s[s.sugerido > 0]
    st.write(f"Materiales que ya llegaron a su punto de pedido. La cantidad repone el punto de pedido y {d['par']['revision']} días más de consumo.")
    if t.empty:
        st.success("No hace falta comprar nada ahora.")
    for x in t.itertuples():
        with st.container(border=True):
            c.badge(x.estado)
            st.markdown(f"**{x.nombre}** · {x.codigo} · {x.proveedor or 'sin proveedor'}  \nStock {c.n(x.stock)} · alcanza {c.dias(x.cobertura)} · punto de pedido {c.n(x.punto_pedido, 0)} · "
                        f"comprar **{c.u(x.sugerido, x.unidad)}** (US$ {c.n(x.sugerido * x.costo, 0)})")
            if sv.puede(r, "comprar"):
                with st.expander("Registrar la compra"):
                    orden(x.material_id, x.sugerido, f"s{x.material_id}")
    if len(t):
        st.markdown(f"**Total sugerido: US$ {c.n((t.sugerido * t.costo).sum(), 0)}**")
    if sv.puede(r, "comprar"):
        st.divider()
        nom = {x.material_id: f"{x.nombre} ({x.codigo})" for x in s.sort_values("codigo").itertuples()}
        mid = st.selectbox("Comprar otro material", list(nom), format_func=nom.get, index=None, placeholder="Busca por nombre o código")
        if mid:
            orden(mid, info.multiplo[mid], f"o{mid}")
    st.caption("Registrar una compra aquí solo la anota para el control de stock. No envía nada al proveedor.")


def camino():
    k = d["compras"][d["compras"].estado == "En camino"].sort_values("fecha_esperada")
    if k.empty:
        st.info("No hay compras en camino.")
    for x in k.itertuples():
        y, falta = info.loc[x.material_id], x.cantidad - x.recibida
        ctl = y.clase in sv.CONTROLADOS
        with st.container(border=True):
            at = (d["hoy"] - x.fecha_esperada).days
            st.markdown(f"**{x.codigo}** · {y.nombre}  \n{c.u(falta, y.unidad)} · {x.proveedor or 'sin proveedor'} · " + (f":red[**{at} días de atraso**]" if at > 0 else f"llega el {x.fecha_esperada:%d/%m}"))
            if sv.puede(r, "ingresar"):
                with st.expander("Recibir"):
                    a, b = st.columns(2)
                    q = a.number_input(f"Cantidad recibida ({y.unidad})", 0.0, float(falta), float(falta), format="%g", key=f"q{x.id}-{x.recibida:g}")
                    do = b.text_input("Guía o documento" + ("" if ctl else " (opcional)"), key=f"g{x.id}")
                    lo = a.text_input("Lote" + ("" if ctl else " (opcional)"), key=f"l{x.id}")
                    ve = b.date_input("Vencimiento" + ("" if ctl else " (opcional)"), None, format="DD/MM/YYYY", max_value=hoy + timedelta(days=3650), key=f"v{x.id}")
                    ce = st.checkbox("El resto no llegará: cerrar la compra", key=f"c{x.id}") if q < falta else False
                    if st.button("Registrar recepción", type="primary", key=f"r{x.id}"):
                        c.hacer(sv.recibir_compra, x.id, q, lo, ve, do, ce, ok="Recepción registrada")
                    if sv.puede(r, "comprar") and st.button("Anular lo que falta", key=f"a{x.id}"):
                        c.hacer(sv.anular_compra, x.id, ok=f"{x.codigo} anulada")


a, b = st.tabs(["Sugeridas", "En camino"])
with a:
    sugeridas()
with b:
    camino()
