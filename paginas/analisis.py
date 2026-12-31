import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from almacen import calculo, servicios as sv
from paginas import comun as c

d = c.leer()
st.title("Análisis")
mv = d["movs"][d["movs"].tipo.isin(["SALIDA", "DEVOLUCION"])]
if mv.empty:
    st.info("Los gráficos aparecen cuando haya despachos.")
    st.stop()
OPC = {"30 días": 30, "90 días": 90, "180 días": 180, "Todo": None}
a, b = st.columns(2)
per = a.segmented_control("Periodo", list(OPC), default="90 días") or "90 días"
labs = b.multiselect("Labor", sorted(d["labores"].codigo), placeholder="Todas")
hoy = d["hoy"]
ini = hoy - pd.Timedelta(days=OPC[per]) if OPC[per] else mv.fecha.min().normalize()
# la devolución se cuenta en la fecha en que salió el material
f0 = d["movs"].set_index("id").fecha
x = mv.assign(dia=mv.ref_id.map(f0).fillna(mv.fecha), gasto=-mv.cantidad * mv.costo_unit, uso=-mv.cantidad)
x = x.merge(d["mats"][["id", "codigo", "nombre", "categoria", "unidad"]].rename(columns=dict(id="material_id")), on="material_id")
x = x.merge(d["labores"][["id", "codigo"]].rename(columns=dict(id="labor_id", codigo="labor")), on="labor_id")
x = x[(x.dia >= ini) & (x.labor.isin(labs) | (not labs))]
if x.empty:
    st.info("No hay consumo con ese filtro.")
    st.stop()
nd = max((hoy - max(ini, mv.fecha.min().normalize())).days, 1)
with st.container(key="kpis"):
    a, b, e, f = st.columns(4)
    a.metric("Gasto en materiales", f"US$ {c.n(x.gasto.sum(), 0)}")
    b.metric("Gasto por día", f"US$ {c.n(x.gasto.sum() / nd, 0)}")
    sal, dev = -x[x.tipo == "SALIDA"].cantidad * x.costo_unit, x[x.tipo == "DEVOLUCION"].gasto.sum()
    e.metric("Devuelto", f"{-dev / sal.sum():.1%}" if sal.sum() > 0 else "–", help="Valor devuelto sobre valor entregado.")
    valor = (d["movs"].cantidad * d["movs"].costo_unit).sum()
    f.metric("Rotación anual", f"{x.gasto.sum() / nd * 365 / valor:.1f}" if valor > 0 and not labs else "–", help="Gasto anualizado entre el valor actual del inventario. Solo sin filtro de labor.")

if x.gasto.sum() <= 0:
    st.info("El consumo de este periodo no tiene costo: completa los costos en Configuración para ver los gráficos.")
    st.stop()
st.subheader("Gasto semanal por categoría")
sem = x.assign(s=x.dia.dt.normalize() - pd.to_timedelta(x.dia.dt.weekday, unit="D")).pivot_table(index="s", columns="categoria", values="gasto", aggfunc="sum", fill_value=0)
g = go.Figure()
for cat in sv.CATEGORIAS:
    if cat in sem:
        g.add_bar(x=sem.index, y=sem[cat], name=cat, marker=dict(color=c.COLOR_CAT[cat], line=dict(color="white", width=1)), hovertemplate="%{y:$,.0f}")
g.update_layout(barmode="stack", hovermode="x unified", bargap=.25)
g.update_yaxes(title="US$")
g.update_xaxes(tickvals=list(sem.index[::max(1, round(len(sem) / 7))]), tickformat="%d/%m", hoverformat="Semana del %d/%m/%Y")
c.grafico(c.fig_base(g, 360, True), "sem")
st.caption("La primera y la última semana pueden estar incompletas.")


def barras(serie, txt, hover, key, titulo="US$"):
    serie = serie.iloc[::-1]
    g = go.Figure(go.Bar(x=serie.values, y=serie.index, orientation="h", marker=dict(color=c.AZUL, cornerradius=4), text=[txt(k, v) for k, v in serie.items()],
                         textposition="outside", cliponaxis=False, hovertemplate=hover))
    g.update_xaxes(title=titulo, range=[0, serie.max() * 1.45])
    g.update_yaxes(showgrid=False, automargin=True, tickfont_color=c.TINTA)
    c.grafico(c.fig_base(g, 70 + 34 * len(serie)), key)


i, j = st.columns(2, gap="large")
with i:
    st.subheader("Gasto por labor")
    t = x.groupby("labor").gasto.sum().sort_values(ascending=False).head(12)
    barras(t, lambda k, v: f"${v:,.0f}", "%{y}: $%{x:,.0f}<extra></extra>", "lab")
with j:
    st.subheader("Clasificación ABC")
    ab = calculo.abc(x.groupby("material_id").gasto.sum())
    ab["nombre"] = ab.index.map(d["mats"].set_index("id").nombre)
    ab["codigo"] = ab.index.map(d["mats"].set_index("id").codigo)
    top = ab.head(8).set_index("codigo")
    barras(top.gasto, lambda k, v: f"{top.clase[k]} · {top.acumulado[k]:.0%} acum.", "%{y}: $%{x:,.0f}<extra></extra>", "abc")
cu = ab.clase.value_counts()
if len(ab):
    st.markdown(f"**{cu.get('A', 0)} de {len(ab)} materiales (clase A) concentran {ab[ab.clase == 'A'].gasto.sum() / ab.gasto.sum():.0%} del gasto.** Son los que conviene contar más seguido.")
with st.expander("Ver la tabla ABC completa"):
    st.dataframe(pd.DataFrame({"Clase": ab.clase, "Código": ab.codigo, "Material": ab.nombre, "Gasto US$": ab.gasto.round(0), "Acumulado %": (ab.acumulado * 100).round(1)}), hide_index=True, width="stretch")

st.subheader("Consumo real frente al diseño")
p = d["pedidos"]
con = p[p.disparo.notna() & p.estado.isin(["Despachado", "Recibido"]) & (p.fecha >= ini) & (p.labor.isin(labs) | (not labs))]
it = d["items"].merge(con[["id", "disparo", "labor"]].rename(columns=dict(id="pedido_id")), on="pedido_id")
it["real"] = it.despachada - it.devuelta
z = it.groupby(["disparo", "labor", "material_id", "nombre", "unidad"], as_index=False).agg(diseno=("diseno", "sum"), real=("real", "sum"))
z = z[z.disparo.isin(it[it.diseno > 0].disparo)]
if z.empty:
    st.info("Aparece cuando se despachen pedidos creados desde RumiRurak.")
else:
    st.write(f"Suma de {z.disparo.nunique()} disparos con diseño de RumiRurak. Incluye los pedidos adicionales con el mismo código de disparo y descuenta lo devuelto.")
    q = z.groupby(["nombre", "unidad"], as_index=False)[["diseno", "real"]].sum()
    fuera = q[q.diseno <= 0]
    q = q[q.diseno > 0].assign(dif=lambda w: w.real / w.diseno - 1).sort_values("dif", ascending=False)
    g = go.Figure(go.Bar(x=q.dif[::-1], y=q.nombre[::-1], orientation="h", marker=dict(color=np.where(q.dif[::-1] > 0, "#dc3c3d", c.AZUL), cornerradius=4), text=[f"{v:+.1%}" for v in q.dif[::-1]],
                         textposition="outside", cliponaxis=False, customdata=np.c_[q.diseno[::-1], q.real[::-1], q.unidad[::-1]], hovertemplate="%{y}<br>Diseño %{customdata[0]:,.0f} · real %{customdata[1]:,.0f} %{customdata[2]}<extra></extra>"))
    lim = max(q.dif.abs().max() * 1.35, .02)
    g.update_xaxes(tickformat="+.0%", range=[min(0, -lim if q.dif.min() < 0 else 0), lim if q.dif.max() > 0 else 0], title="Diferencia sobre el diseño", zeroline=True, zerolinecolor=c.TINTA2)
    g.update_yaxes(showgrid=False, automargin=True, tickfont_color=c.TINTA)
    c.grafico(c.fig_base(g, 80 + 34 * len(q)), "dis")
    st.caption("Rojo: se consumió más de lo diseñado. Azul: menos.")
    if len(fuera):
        st.caption("Consumidos sin estar en el diseño: " + ", ".join(f"{y.nombre} ({c.n(y.real)} {y.unidad})" for y in fuera.itertuples()))
    with st.expander("Ver por disparo"):
        w = z.assign(d=np.where(z.diseno > 0, (z.real / z.diseno.replace(0, np.nan) - 1) * 100, np.nan)).sort_values("disparo")
        st.dataframe(w.rename(columns=dict(disparo="Disparo", labor="Labor", nombre="Material", unidad="Unidad", diseno="Diseño", real="Real", d="Diferencia %"))[["Disparo", "Labor", "Material", "Unidad", "Diseño", "Real", "Diferencia %"]].round(1), hide_index=True, width="stretch")
