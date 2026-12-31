from datetime import timedelta
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from almacen import reportes, servicios as sv
from paginas import comun as c

d = c.leer()
r, s = c.rol(), d["sit"]
st.title("Inventario")
if s.empty:
    st.info("Todavía no hay materiales.")
    st.stop()
nom = {x.material_id: f"{x.nombre} ({x.codigo})" for x in s.sort_values("codigo").itertuples()}


def lista():
    a, b = st.columns(2)
    cat = a.multiselect("Categoría", sv.CATEGORIAS, placeholder="Todas")
    est = b.multiselect("Estado", list(dict.fromkeys(s.estado)), placeholder="Todos")
    t = s[(s.categoria.isin(cat) | (not cat)) & (s.estado.isin(est) | (not est))]
    v = pd.DataFrame({"Estado": t.estado.map(c.con_icono), "Material": t.nombre, "Código": t.codigo, "Stock": t.stock, "Unidad": t.unidad,
                      "Alcanza (días)": t.cobertura.replace(np.inf, np.nan).round(1), "Punto de pedido": t.punto_pedido.round(0), "En camino": t.en_camino,
                      "Comprometido": t.comprometido, "Vencido": t.vencido, "Consumo diario": t.consumo_dia.round(1)})
    st.dataframe(c.pintar(v), hide_index=True, width="stretch", height=min(38 + 35 * len(v), 640),
                 column_config={k: st.column_config.NumberColumn(format="localized") for k in v.select_dtypes("number")})
    st.caption("«Stock» solo cuenta lotes vigentes. «Alcanza» descuenta lo comprometido en pedidos aprobados.")


def detalle():
    mid = st.selectbox("Material", list(nom), format_func=nom.get, key="mdet", index=list(nom).index(s.material_id.iloc[0]))
    x = s[s.material_id == mid].iloc[0]
    c.badge(x.estado)
    with st.container(key="kpis"):
        a, b, e, f = st.columns(4)
        a.metric(f"Stock ({x.unidad})", c.n(x.stock))
        b.metric("Alcanza para", c.dias(x.cobertura))
        e.metric("Punto de pedido", c.n(x.punto_pedido, 0))
        f.metric("Consumo diario", c.n(x.consumo_dia, 1))
    mv = d["movs"][d["movs"].material_id == mid].sort_values(["fecha", "id"])
    if mv.empty:
        return st.info("Sin movimientos todavía.")
    hoy = d["hoy"]
    sal = mv.set_index("fecha").cantidad.cumsum().groupby(lambda q: q.normalize()).last()
    sal = sal.reindex(pd.date_range(sal.index[0], hoy), method="ffill").iloc[-120:]
    st.markdown(f"**Stock al cierre de cada día y proyección** ({x.unidad})")
    fg = go.Figure(go.Scatter(x=sal.index, y=sal, mode="lines", line=dict(color=c.AZUL, width=2, shape="hv"), name="Stock", hovertemplate="%{x|%d/%m/%Y}: %{y:,.0f}<extra></extra>"))
    if x.consumo_dia > 0:
        h = int(min(45, np.ceil(max(x.stock - x.comprometido, 0) / x.consumo_dia))) + 1
        fx = pd.date_range(hoy, periods=h + 1)
        fy = np.maximum(max(x.stock - x.comprometido, 0) - x.consumo_dia * np.arange(h + 1), 0)
        fg.add_scatter(x=fx, y=fy, mode="lines", line=dict(color=c.AZUL, width=2, dash="dot"), name="Proyección sin nuevas compras", hovertemplate="%{x|%d/%m/%Y}: %{y:,.0f} (proyectado)<extra></extra>")
    if x.punto_pedido:
        fg.add_scatter(x=[sal.index[0], fg.data[-1].x[-1]], y=[x.punto_pedido] * 2, mode="lines", line=dict(color=c.TINTA2, width=1.5, dash="dash"), name="Punto de pedido", hoverinfo="skip")
    fg.update_yaxes(rangemode="tozero")
    fg.update_xaxes(tickformat="%d/%m", hoverformat="%d/%m/%Y")
    fg.update_layout(hovermode="x")
    c.grafico(c.fig_base(fg, 330, True), "stock")
    with st.expander("¿De dónde sale el punto de pedido?"):
        pl = f"{x.plazo:.1f} ± {x.plazo_desv:.1f} días" + (" (medido en tus compras recibidas)" if x.plazo_real else " (dato del catálogo)")
        st.markdown(f"- Consumo promedio: **{c.n(x.consumo_dia, 2)} {x.unidad}/día**, en los últimos {d['par']['ventana']} días\n- Plazo de reposición: **{pl}**\n"
                    f"- Stock de seguridad: **{c.n(x.seguridad, 0)}**, para un nivel de servicio de {x.servicio:.0%} (material {x.criticidad.lower()})\n- Método: **{x.metodo.lower()}**")
        if x.metodo == "Regular":
            st.latex(r"PP = d\,L + z\sqrt{L\,\sigma_d^2 + d^2\,\sigma_L^2}")
        elif x.metodo == "Esporádico":
            st.write("Se pide pocas veces, así que la fórmula normal no le va bien. Se simulan 4,000 plazos con el método de Willemain y otros (2004): qué días hay consumo depende del día anterior, y las cantidades salen del historial. Se toma el percentil del nivel de servicio.")
    st.markdown("**Lotes con stock**")
    l = d["lotes"][d["lotes"].material_id == mid].sort_values("vencimiento")
    st.dataframe(pd.DataFrame({"Lote": l.lote, "Vence": l.vencimiento.dt.strftime("%d/%m/%Y").fillna("No vence"), "Stock": l.stock.map(c.n),
                               "Situación": np.where(l.vencimiento < hoy, "⛔ Vencido", "Vigente")}), hide_index=True, width="stretch")
    st.markdown("**Kardex: últimos 100 movimientos**")
    k = reportes.kardex(d, mid).iloc[::-1].head(100)
    st.dataframe(k.drop(columns=["Código", "Material", "Unidad", "Valor US$"]), hide_index=True, width="stretch", height=340,
                 column_config={"Fecha": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm"), "Vence": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                "Costo unitario US$": st.column_config.NumberColumn(format="%.2f")})


def ingreso():
    st.write("Para ingresos sin orden de compra: stock inicial, donaciones o transferencias. Lo comprado se recibe en **Compras**.")
    mid = st.selectbox("Material", list(nom), format_func=nom.get, key="ming", index=None, placeholder="Busca por nombre o código")
    if not mid:
        return
    x = d["mats"][d["mats"].id == mid].iloc[0]
    ctl = x.clase in sv.CONTROLADOS
    a, b = st.columns(2)
    q = a.number_input(f"Cantidad ({x.unidad})", min_value=0.0, step=c.paso(x), format="%g")
    co = b.number_input("Costo unitario (US$)", min_value=0.0, value=float(x.costo), format="%.2f", key=f"co{mid}")
    pv = d["polv"][d["polv"].id == x.almacen_id]
    if q and len(pv) and x.kg_por_unidad == x.kg_por_unidad and pv.kg.iloc[0] + q * x.kg_por_unidad > pv.capacidad.iloc[0]:
        st.warning(f"Con este ingreso el polvorín llegaría a {c.n(pv.kg.iloc[0] + q * x.kg_por_unidad, 0)} kg y su capacidad es de {c.n(pv.capacidad.iloc[0], 0)} kg.")
    lo = a.text_input("Lote" + ("" if ctl else " (opcional)"))
    ve = b.date_input("Vencimiento" + ("" if ctl else " (opcional)"), None, format="DD/MM/YYYY", max_value=d["hoy"].date() + timedelta(days=3650))
    do = a.text_input("Guía o documento" + ("" if ctl else " (opcional)"))
    no = b.text_input("Nota (opcional)")
    if st.button("Registrar ingreso", type="primary", disabled=not q):
        c.hacer(sv.registrar_ingreso, mid, lo, ve, q, co, do, no, ok="Ingreso registrado")


def conteo():
    k = d["conteo"]
    toca = k[k.atraso >= 0].merge(d["mats"][["id", "codigo", "nombre", "unidad"]].rename(columns=dict(id="material_id")), on="material_id")
    ct = d["conteos"]
    a, b = st.columns(2)
    a.metric("Lotes por contar", len(toca))
    b.metric("Conteos que coincidieron", c.pct(((ct.sistema - ct.contado).abs() < 1e-6).mean()) if len(ct) else "–")
    if len(toca):
        with st.expander("Ver qué toca contar"):
            st.dataframe(pd.DataFrame({"Material": toca.nombre, "Lote": toca.lote, "Clase": toca.clase, "Último conteo": toca.ultimo.dt.strftime("%d/%m/%Y").fillna("Nunca"),
                                       "Días de atraso": toca.atraso}), hide_index=True, width="stretch")
            st.caption("Explosivos, accesorios y clase A: cada 30 días. Clase B: cada 90. Clase C: cada 180.")
    st.write("Escribe lo que contaste, aunque coincida. Si hay diferencia, la app agrega un ajuste; nada se borra. Para dar de baja un lote vencido, cuenta 0.")
    l = d["lotes"]
    et = {i: f"{nom[x.material_id]} · lote {x.lote}" for i, x in l.iterrows() if x.material_id in nom}
    i = st.selectbox("Material y lote", list(et), format_func=et.get, index=None, placeholder="Busca por nombre o lote")
    if i is None:
        return
    x = l.loc[i]
    a, b = st.columns(2)
    q = a.number_input(f"Contado (el sistema dice {c.n(x.stock)})", min_value=0.0, value=float(x.stock), format="%g", key=f"ct{i}")
    mo = b.text_input("Motivo", placeholder="Conteo mensual, rotura, baja por vencimiento…")
    if q != x.stock:
        v = (q - x.stock) * d["mats"].set_index("id").costo[x.material_id]
        st.markdown(f"Diferencia: **{q - x.stock:+,.6g}** (aprox. US$ {v:+,.2f})")
        if not sv.puede(r, "ajustar"):
            st.info("Hay diferencia: vuelve a contar. Si se confirma, el jefe de logística debe registrar el ajuste.")
    if st.button("Registrar conteo", type="primary", disabled=q != x.stock and not sv.puede(r, "ajustar")):
        c.hacer(sv.ajustar, int(x.material_id), x.lote, q, mo, ok="Conteo registrado")


tabs = {"Stock actual": lista, "Detalle y kardex": detalle}
if sv.puede(r, "ingresar"):
    tabs["Ingreso"] = ingreso
    tabs["Conteo físico"] = conteo
for t, fn in zip(st.tabs(list(tabs)), tabs.values()):
    with t:
        fn()
