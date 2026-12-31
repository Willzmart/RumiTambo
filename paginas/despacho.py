import streamlit as st
from almacen import servicios as sv
from paginas import comun as c

d = c.leer()
st.title("Despacho")
t1, t2 = st.tabs(["Por despachar", "Devoluciones"])
with t1:
    p = d["pedidos"][d["pedidos"].estado.isin(["Aprobado", "Parcial"])]
    p = p.assign(u=p.prioridad != "Urgente").sort_values(["u", "fecha_requerida", "id"])
    if p.empty:
        st.info("No hay pedidos aprobados por despachar.")
    vig = d["lotes"][d["lotes"].vencimiento.isna() | (d["lotes"].vencimiento >= d["hoy"])]
    for x in p.itertuples():
        its = d["items"][(d["items"].pedido_id == x.id) & (d["items"].aprobada > d["items"].despachada + 1e-6)]
        with st.container(border=True):
            a, b = st.columns([3, 1])
            a.markdown(f"**{x.codigo}** · {x.labor} · guardia {x.guardia}" + (" · :red[**Urgente**]" if x.prioridad == "Urgente" else ""))
            a.caption(f"Pide {x.solicitante} · para el {x.fecha_requerida:%d/%m}")
            with b:
                c.badge(x.estado, c.PEDIDO)
            q = {}
            for i in its.itertuples():
                pend = i.aprobada - i.despachada
                l = vig[vig.material_id == i.material_id].sort_values("vencimiento")
                hay = float(l.stock.sum())
                a, b = st.columns([3, 1], vertical_alignment="center")
                q[i.id] = b.number_input(f"Entregar ({i.unidad})", 0.0, float(pend), float(min(pend, hay)), c.paso(i), "%g", key=f"d{i.id}-{i.despachada:g}")
                a.markdown(i.nombre)
                if hay:
                    f = l.iloc[0]
                    a.caption(f"Pendiente {c.n(pend)} · hay {c.n(hay)} · sacar primero del lote **{f.lote}**" + (f" (vence {f.vencimiento:%d/%m/%Y})" if f.vencimiento == f.vencimiento else ""))
                else:
                    a.caption(f":red[Pendiente {c.n(pend)} · sin stock vigente]")
            ctl = its.clase.isin(sv.CONTROLADOS).any()
            a, b = st.columns(2)
            rec = a.text_input("Recibe (nombre)", key=f"re{x.id}")
            vale = b.text_input("N.º de vale" + (" (obligatorio: lleva explosivos o accesorios)" if ctl else " (opcional)"), key=f"va{x.id}")
            a, b = st.columns(2)
            if a.button("Despachar", type="primary", key=f"de{x.id}", width="stretch"):
                c.hacer(sv.despachar, x.id, q, rec, vale, ok=f"{x.codigo}: {{}}")
            if x.estado == "Parcial" and b.button("Cerrar sin entregar el saldo", key=f"ce{x.id}", width="stretch"):
                c.hacer(sv.cerrar_saldo, x.id, ok=f"{x.codigo} cerrado")
with t2:
    st.write("El sobrante vuelve al mismo lote del que salió y se descuenta del consumo de la labor.")
    it = d["items"][d["items"].despachada - d["items"].devuelta > 1e-6]
    p = d["pedidos"][d["pedidos"].id.isin(it.pedido_id)].sort_values("id", ascending=False).head(200)
    et = {x.id: f"{x.codigo} · {x.labor} · {x.fecha:%d/%m/%Y}" for x in p.itertuples()}
    pid = st.selectbox("Pedido", list(et), format_func=et.get, index=None, placeholder="Busca por código o labor")
    if pid:
        z = it[it.pedido_id == pid].set_index("id")
        iid = st.selectbox("Material", list(z.index), format_func=lambda k: f"{z.nombre[k]} (entregado {c.n(z.despachada[k] - z.devuelta[k])} {z.unidad[k]})")
        a, b = st.columns(2)
        cant = a.number_input("Cantidad devuelta", 0.0, float(z.despachada[iid] - z.devuelta[iid]), 0.0, c.paso(z.loc[iid]), "%g", key=f"dv{iid}")
        nota = b.text_input("Nota (opcional)")
        if st.button("Registrar devolución", type="primary", disabled=not cant):
            c.hacer(sv.devolver, iid, cant, nota, ok="Devolución registrada")
