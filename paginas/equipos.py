from datetime import datetime, time, timedelta
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from almacen import db, equipos as eq, reportes as rp, servicios as sv
from paginas import comun as c

d = c.leer_eq()
E = d["equipos"][d["equipos"].activo.astype(bool)]
lab = {x.id: x.codigo for x in d["labores"][d["labores"].activo.astype(bool)].itertuples()}
st.title("Equipos")
if E.empty:
    st.info("Todavía no hay equipos. El jefe de logística puede crearlos en Configuración → Equipos.")
    st.stop()
nom = {x.id: f"{x.codigo} · {x.tipo}" for x in E.itertuples()}


def hace(t, hoy):
    m = max(0, int((hoy - t).total_seconds() // 60))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min" if m < 2880 else f"{m // 1440} días"


@st.fragment(run_every="15s")
def tablero():
    d, ya = c.leer_eq(), pd.Timestamp(db.ahora())
    ab = d["estados"][d["estados"].fin.isna()].set_index("equipo_id")
    hoy = ya.normalize()
    r = eq.recortar(d["estados"], hoy, ya)
    cy = d["ciclos"][d["ciclos"].fecha >= hoy].groupby("equipo_id").agg(n=("n", "sum"), q=("cantidad", "sum"))
    k = ab.estado.value_counts()
    st.markdown(" · ".join(f"{c.EQUIPO[e][0]} **{k.get(e, 0)}** {e.lower()}" for e in eq.ESTADOS) + f" · **{len(E) - len(ab[ab.index.isin(E.id)])}** sin guardia")
    st.caption(f"Se actualiza solo cada 15 segundos. Última lectura: {ya:%H:%M:%S}")
    for tipo, g in E.groupby("tipo", sort=False):
        st.markdown(f"**{tipo}**")
        cols = st.columns(3)
        for i, x in enumerate(g.itertuples()):
            with cols[i % 3].container(border=True):
                un = eq.TIPOS[x.tipo][2]
                if x.id in ab.index:
                    a = ab.loc[x.id]
                    c.badge(a.estado, c.EQUIPO)
                    st.markdown(f"**{x.codigo}**{' · ' + lab[a.labor_id] if a.labor_id in lab else ''}  \n{a.motivo or 'Trabajando'}, hace {hace(a.inicio, ya)}")
                    if (ya - a.inicio).total_seconds() > 12 * 3600 and a.estado in ("Operando", "Demora", "Stand-by"):
                        st.caption(":orange[Lleva más de 12 h así. ¿Olvidaron cerrar la guardia?]")
                else:
                    st.badge("Sin guardia", color="gray")
                    st.markdown(f"**{x.codigo}**  \nSin registro abierto")
                op = r[(r.equipo_id == x.id) & (r.estado == "Operando")].horas.sum()
                q = cy.q.get(x.id, 0)
                st.caption(f"Hoy: {op:.1f} h operando · {c.n(q)} {un}" + (f" · {c.n(q / op, 1)} {un}/h" if op > .25 and q else ""))


def en_vivo():
    if sv.puede(c.rol(), "operar"):
        with st.expander("Registrar en mi equipo", expanded=c.rol() == "operador", icon=":material/touch_app:"):
            eid = st.selectbox("Equipo", list(nom), format_func=nom.get, index=None, placeholder="Elige tu equipo", key="veq")
            if eid:
                registrar(eid)
    tablero()


def registrar(eid):
    x = E[E.id == eid].iloc[0]
    un = eq.TIPOS[x.tipo][2]
    z = d["estados"][(d["estados"].equipo_id == eid) & d["estados"].fin.isna()]
    a = z.iloc[0] if len(z) else None
    if a is not None:
        c.badge(a.estado, c.EQUIPO)
        st.caption(f"{a.motivo + ' · ' if a.motivo else ''}desde las {a.inicio:%H:%M}")
    if a is not None and a.estado == "Operando":
        p, q = st.columns(2, vertical_alignment="bottom")
        n = p.number_input(f"Producción del ciclo ({un})", min_value=0.0, value=float(x.capacidad) if x.capacidad == x.capacidad else 0.0, format="%g", key=f"cq{eid}")
        if q.button("＋ Ciclo terminado", type="primary", width="stretch", key=f"cb{eid}"):
            c.hacer(eq.ciclo, eid, n, ok="{}: ciclo registrado")
        u = d["ciclos"][d["ciclos"].equipo_id == eid].tail(1)
        if len(u) and (pd.Timestamp(db.ahora()) - u.fecha.iloc[0]).total_seconds() < 600 and u.usuario_id.iloc[0] == st.session_state.uid:
            if st.button(f"Borrar el último ({u.fecha.iloc[0]:%H:%M}, {c.n(u.cantidad.iloc[0])} {un})", key=f"cx{eid}"):
                c.hacer(eq.borrar_ultimo, eid, ok="Ciclo borrado")
        st.divider()
    e = st.pills("Cambiar a", eq.ESTADOS, format_func=lambda k: f"{c.EQUIPO[k][0]} {k}", key=f"es{eid}")
    if e:
        mo = st.pills("Motivo", eq.MOTIVOS[e], key=f"mo{eid}{e}") if eq.MOTIVOS[e] else None
        p, q = st.columns(2)
        ant = a.labor_id if a is not None and a.labor_id in lab else None
        l = p.selectbox("Labor", list(lab), format_func=lab.get, index=list(lab).index(ant) if ant else None, placeholder="Sin labor", key=f"la{eid}")
        h = q.number_input("¿Hace cuántos minutos pasó?", 0, 1440, 0, 5, key=f"ha{eid}")
        if st.button(f"Cambiar a {e.lower()}", type="primary", key=f"ce{eid}", disabled=bool(eq.MOTIVOS[e]) and not mo):
            c.hacer(eq.cambiar_estado, eid, e, mo, l, h, ok="{}: " + e.lower())
    if a is not None and st.button("Terminar guardia", key=f"te{eid}", help="El equipo deja de contar horas hasta su próximo registro. Si sigue en falla, no la termines: esas horas cuentan."):
        c.hacer(eq.terminar, eid, ok="{}: guardia terminada")


def guardia():
    st.write("Para labores sin señal: anota la guardia al salir. Lo que no pongas como parada cuenta como tiempo operando.")
    eid = st.selectbox("Equipo", list(nom), format_func=nom.get, index=None, placeholder="Elige el equipo", key="geq")
    if not eid:
        return
    x = E[E.id == eid].iloc[0]
    un = eq.TIPOS[x.tipo][2]
    hoy = db.ahora().date()
    a, b, e = st.columns(3)
    f = a.date_input("Fecha de inicio", hoy - timedelta(days=1), max_value=hoy, format="DD/MM/YYYY", key="gf")
    h = b.time_input("Hora de inicio", time(7), key="gh")
    du = e.number_input("Duración (h)", .5, 24.0, 10.0, .5, format="%g", key="gd")
    l = a.selectbox("Labor", list(lab), format_func=lab.get, index=None, placeholder="Sin labor", key="gl")
    n = b.number_input("Ciclos", 0, 2000, 0, key=f"gn{eid}")
    q = e.number_input(f"Producción total ({un})", min_value=0.0, value=float(n * x.capacidad) if x.capacidad == x.capacidad else 0.0, format="%g", key=f"gq{eid}{n}")
    st.markdown("**Paradas**")
    par, k = [], st.number_input("¿Cuántas paradas hubo?", 0, 12, 0, key=f"gk{eid}")
    for i in range(k):
        a, b, e = st.columns([1, 1.4, .8])
        es = a.selectbox("Estado", eq.ESTADOS[1:], key=f"ge{i}")
        mo = b.selectbox("Motivo", eq.MOTIVOS[es], key=f"gm{i}{es}")
        par.append((es, mo, e.number_input("Horas", 0.0, 24.0, .5, .25, format="%g", key=f"gx{i}")))
    op = du - sum(p[2] for p in par)
    st.markdown(f"Operando: **{op:g} h**" + (f" · {c.n(q / op, 1)} {un}/h" if op > 0 and q else ""))
    if st.button("Guardar guardia", type="primary"):
        c.hacer(eq.registrar_guardia, eid, datetime.combine(f, h), du, par, q, n, l, ok="{}: guardia guardada")


def rendimiento():
    ya = pd.Timestamp(db.ahora())
    a, b = st.columns(2)
    opc = {"Hoy": ya.normalize(), "7 días": ya - pd.Timedelta(days=7), "30 días": ya - pd.Timedelta(days=30), "90 días": ya - pd.Timedelta(days=90)}
    per = a.segmented_control("Periodo", list(opc), default="30 días", key="rper") or "30 días"
    tp = b.multiselect("Tipo", list(dict.fromkeys(E.tipo)), placeholder="Todos", key="rtip")
    ids = E[E.tipo.isin(tp) | (not tp)]
    dd = dict(d, equipos=ids, estados=d["estados"][d["estados"].equipo_id.isin(ids.id)], ciclos=d["ciclos"][d["ciclos"].equipo_id.isin(ids.id)])
    s = eq.desempeno(dd, opc[per], ya)
    if s.empty:
        return st.info("Sin horas registradas en este periodo.")
    q = ids.set_index("id")
    s["codigo"], s["tipo"] = s.clave.map(q.codigo), s.clave.map(q.tipo)
    H = pd.DataFrame(s.h.tolist()).reindex(columns=eq.ESTADOS).fillna(0).sum()
    t = eq.indicadores(H.to_dict(), int(s.fallas.sum()), 0)
    with st.container(key="kpis"):
        w = st.columns(4)
        w[0].metric("Disponibilidad mecánica", c.pct(t["dm"]), help="Horas sin falla ni mantenimiento, sobre el total registrado.")
        w[1].metric("Uso de la disponibilidad", c.pct(t["ut"]), help="Horas operando o en demora, sobre las disponibles.")
        w[2].metric("Eficiencia operativa", c.pct(t["ef"]), help="Horas operando, sobre operando más demoras.")
        w[3].metric("Entre fallas", f"{t['mtbf']:.0f} h" if t["mtbf"] == t["mtbf"] else "–", help="Tiempo medio entre fallas (MTBF): horas trabajadas por cada falla.")
    st.subheader("En qué se va el tiempo")
    g = go.Figure()
    z = s.iloc[::-1]
    for e in eq.ESTADOS:
        v = [r.get(e, 0) for r in z.h]
        g.add_bar(y=z.codigo, x=[a / b for a, b in zip(v, z.horas)], name=e, orientation="h", customdata=v, marker=dict(color=c.EQUIPO[e][2], line=dict(color="white", width=1.5)),
                  hovertemplate="%{y}: %{customdata:.1f} h (%{x:.0%})<extra>" + e + "</extra>")
    g.update_layout(barmode="stack", bargap=.3, legend_traceorder="normal")
    g.update_xaxes(tickformat=".0%", range=[0, 1])
    g.update_yaxes(showgrid=False, tickfont_color=c.TINTA)
    c.grafico(c.fig_base(g, 90 + 30 * len(s), True), "tiempo")
    st.subheader("Por equipo")
    v = pd.DataFrame({"Equipo": s.codigo, "Tipo": s.tipo, "Horas": s.horas, "Disponibilidad": s.dm * 100, "Uso": s.ut * 100, "Eficiencia": s.ef * 100, "Rendimiento": s.rend,
                      "Unidad": s.tipo.map(lambda k: eq.TIPOS[k][2] + "/h"), "Frente al nominal": s.desempeno * 100, "Efectividad global": s.global_ * 100, "Índice ponderado": s.ponderado * 100, "Producción": s["prod"],
                      "Ciclo típico (min)": s.ciclo_min, "Fallas": s.fallas, "Entre fallas (h)": s.mtbf, "Reparación (h)": s.mttr}).round(1)
    P = st.column_config.NumberColumn(format="%.0f%%")
    st.dataframe(v, hide_index=True, width="stretch", column_config={**{k: P for k in ("Disponibilidad", "Uso", "Eficiencia", "Frente al nominal", "Efectividad global", "Índice ponderado")}, "Producción": st.column_config.NumberColumn(format="localized")})
    st.caption("Rendimiento: producción por hora operando. Efectividad global: disponibilidad × uso × eficiencia × rendimiento frente al nominal; no incluye calidad. Índice ponderado: los mismos datos con pesos de 0.53, 0.35 y 0.12, tomados de una mina de hierro. Sirve para ordenar tus equipos, no para compararse con metas como 85 %, porque siempre sale más alto.")
    peor = s[s.desempeno.round(2) < .8]
    if len(peor):
        st.info("Rinden menos de 80 % de su nominal: " + ", ".join(f"**{x.codigo}** ({x.desempeno:.0%})" for x in peor.itertuples()) + ". Revisa la labor, la distancia y el equipo antes de concluir que es el operador.")
    pe = eq.perdidas(s)
    pe = pe[(pe.causa != "Mantenimiento") & (pe.cantidad > 0)].merge(s[["clave", "codigo", "tipo"]], on="clave")
    if len(pe):
        st.subheader("Dónde ganarías más producción")
        dd_ = max((ya - max(opc[per], dd["estados"].inicio.min())).total_seconds() / 86400, 1)
        for x in pe.sort_values("parte", ascending=False).head(5).itertuples():
            st.markdown(f"- **{x.codigo}** · {x.causa.lower()}: deja de hacer **{c.n(x.cantidad / dd_, 0)} {eq.TIPOS[x.tipo][2]} por día** ({x.parte:.0%} de lo que podría)")
        st.caption("Compara con el rendimiento nominal que pusiste en cada equipo. No incluye el mantenimiento programado, porque recortarlo suele traer más fallas.")
    with st.expander("Valores de otras minas para comparar"):
        st.dataframe(pd.DataFrame([("Subterránea, Zambia", "Jumbos", 82, 17, 7), ("Subterránea, Zambia", "Cargadores (scooptram)", 81, 46, 37), ("Subterránea, Zambia", "Camiones", 81, 54, 41),
                                   ("Tajo de hierro, Irán", "Excavadoras (4)", 74, 79, 40), ("Tajo de hierro, Irán", "Camiones (4)", 85, 90, 68)],
                                  columns=["Mina", "Equipo", "Disponibilidad %", "Uso efectivo %", "Efectividad global %"]), hide_index=True, width="stretch")
        st.caption("Zambia: Samatemba y otros (2020), promedios de dos años. Irán: promedios simples calculados con la tabla 5 de Basharaf y otros (2026). Cada estudio define sus indicadores a su manera: tómalos como orden de magnitud.")
    st.subheader("Paradas que más horas quitan")
    r = eq.recortar(dd["estados"], opc[per], ya)
    r = r[r.estado != "Operando"]
    if len(r):
        x = r.groupby(["estado", "motivo"]).horas.sum().sort_values(ascending=False).head(10).iloc[::-1]
        g = go.Figure(go.Bar(x=x.values, y=[f"{b} ({a.lower()})" for a, b in x.index], orientation="h", marker=dict(color=c.AZUL, cornerradius=4), text=[f"{k:,.0f} h" for k in x.values], textposition="outside",
                             cliponaxis=False, hovertemplate="%{y}: %{x:,.1f} h<extra></extra>"))
        g.update_xaxes(range=[0, x.max() * 1.2], title="Horas")
        g.update_yaxes(showgrid=False, automargin=True, tickfont_color=c.TINTA)
        c.grafico(c.fig_base(g, 70 + 32 * len(x)), "paradas")
        er = r[r.motivo == "Espera de repuesto"].horas.sum()
        if er:
            st.markdown(f"**{er:,.0f} h parados esperando repuesto.** Sirve para decidir qué repuestos marcar como vitales en el almacén.")
    if st.button("Preparar Excel", key="reqx"):
        st.session_state.eqx = rp.excel({"Rendimiento": v}, ("DATOS SIMULADOS. " if c.leer()["demo"] else "") + f"Periodo: {per}, hasta {ya:%d/%m/%Y %H:%M}")
    if "eqx" in st.session_state:
        st.download_button("Descargar rendimiento.xlsx", st.session_state.eqx, "rendimiento.xlsx", type="primary", icon=":material/download:")


tabs = {"En vivo": en_vivo, "Registrar guardia": guardia, "Rendimiento": rendimiento}
for t, fn in zip(st.tabs(list(tabs)), tabs.values()):
    with t:
        fn()
