import pandas as pd
import streamlit as st
from almacen import servicios as sv
from paginas import comun as c

d = c.leer()
s, v, p, k, hoy = d["sit"], d["venc"], d["pedidos"], d["compras"], d["hoy"]
st.title("Panel")
if s.empty:
    st.info("Todavía no hay materiales. El jefe de logística puede crearlos en Configuración.")
    st.stop()
urg, pedir = s[s.estado.isin(["Sin stock", "Crítico"])], s[s.estado == "Pedir ya"]
valor = float((d["movs"].cantidad * d["movs"].costo_unit).sum()) if len(d["movs"]) else 0.0
with st.container(key="kpis"):
    a, b, e, f = st.columns(4)
    a.metric("Sin stock o críticos", len(urg), help="Se acaban antes de que pueda llegar la reposición, al consumo promedio.")
    b.metric("Por pedir", len(pedir), help="Ya llegaron a su punto de pedido y no hay compra que lo cubra.")
    e.metric("Pedidos por atender", int(p.estado.isin(["Pendiente", "Aprobado", "Parcial"]).sum()), help="Pendientes de aprobar o de despachar.")
    f.metric("Valor del inventario", f"US$ {c.n(valor, 0)}")

r = c.rol()
tareas = []
pend, por = p[p.estado == "Pendiente"], p[p.estado.isin(["Aprobado", "Parcial"])]
if sv.puede(r, "aprobar") and len(pend):
    tareas.append(("pedidos", f"{len(pend)} pedidos esperan aprobación", ":material/fact_check:"))
if sv.puede(r, "despachar") and len(por):
    tareas.append(("despacho", f"{len(por)} pedidos listos para despachar", ":material/outbox:"))
if sv.puede(r, "pedir") and (x := int(((p.estado == "Despachado") & (p.solicitante_id == st.session_state.uid)).sum())):
    tareas.append(("pedidos", f"{x} entregas por confirmar", ":material/inventory:"))
if sv.puede(r, "comprar") and (s.sugerido > 0).any():
    tareas.append(("compras", f"{int((s.sugerido > 0).sum())} compras sugeridas", ":material/shopping_cart:"))
de = c.leer_eq()
ab = de["estados"][de["estados"].fin.isna()].merge(de["equipos"][["id", "codigo", "tipo"]].rename(columns=dict(id="equipo_id")), on="equipo_id")
par = ab[ab.estado.isin(["Falla", "Mantenimiento"])]
if len(par) and sv.puede(r, "operar"):
    tareas.append(("equipos", f"{len(par)} equipos parados por falla o mantenimiento", ":material/build:"))
cont = d["conteo"][d["conteo"].atraso >= 0]
if sv.puede(r, "ingresar") and len(cont):
    tareas.append(("inventario", f"{len(cont)} lotes por contar", ":material/checklist:"))
if tareas:
    st.subheader("Te toca")
    for i, (pg, t, ic) in enumerate(tareas):
        st.page_link(f"paginas/{pg}.py", label=t, icon=ic)

for x in d["polv"][d["polv"].kg > d["polv"].capacidad].itertuples():
    st.error(f"**{x.nombre}** guarda {c.n(x.kg, 0)} kg de explosivo y su capacidad es de {c.n(x.capacidad, 0)} kg.", icon=":material/warning:")
esp = ab[(ab.motivo == "Espera de repuesto")]
if len(esp):
    st.warning("Parados esperando repuesto: " + ", ".join(f"**{x.codigo}** ({x.tipo.lower()}, desde el {x.inicio:%d/%m %H:%M})" for x in esp.itertuples()), icon=":material/build:")
st.subheader("Alertas de stock")
al = pd.concat([urg, pedir])
if al.empty:
    st.success("Todo el stock cubre el plazo de reposición.")
for x in al.itertuples():
    with st.container(border=True):
        a, b = st.columns([3, 2], vertical_alignment="center")
        with a:
            c.badge(x.estado)
            st.markdown(f"**{x.nombre}** · {x.codigo}")
        if x.estado == "Sin stock":
            t = "No queda stock vigente. " + (f"Reponer toma unos {x.plazo:.0f} días." if not x.en_camino else f"Vienen {c.u(x.en_camino, x.unidad)}, " + (
            f"con atraso desde el {x.llega:%d/%m}." if x.llega < hoy else f"que llegan el {x.llega:%d/%m}."))
        elif x.estado == "Crítico" and x.en_camino > 0:
            t = (f"Alcanza para {c.dias(x.cobertura)}, pero la compra " + (f"está atrasada desde el {x.llega:%d/%m}." if x.llega < hoy else f"llega el {x.llega:%d/%m}."))
        elif x.cobertura == 0:
            t = f"Quedan {c.u(x.stock, x.unidad)}, ya comprometidos en pedidos aprobados. Reponer toma unos {x.plazo:.0f} días."
        elif x.cobertura == float("inf"):
            t = f"Quedan {c.n(x.stock)}; el mínimo fijado es {c.n(x.punto_pedido)}."
        else:
            t = f"Quedan {c.u(x.stock, x.unidad)}: alcanzan para {c.dias(x.cobertura)}. Reponer toma unos {x.plazo:.0f} días."
        b.write(t + (f" **Pedir {c.u(x.sugerido, x.unidad)}.**" if x.sugerido else ""))

i, j = st.columns(2, gap="large")
with i:
    st.subheader("Vencimientos")
    if v.empty:
        st.caption("Ningún lote vencido ni por vencer.")
    else:
        t = v.merge(d["mats"][["id", "codigo", "nombre", "unidad"]].rename(columns=dict(id="material_id")), on="material_id")
        for x in t.itertuples():
            with st.container(border=True):
                c.badge(x.estado)
                txt = (f"Venció el {x.vencimiento:%d/%m/%Y}. No se puede despachar: sepáralo y dalo de baja." if x.estado == "Vencido" else
                       f"Vence el {x.vencimiento:%d/%m/%Y} (en {x.dias} días)." + (f" Al ritmo actual sobrarían {c.n(x.sobrante, 0)}." if x.sobrante > 1 else " Se consume a tiempo al ritmo actual."))
                st.markdown(f"**{x.nombre}** · lote {x.lote} · {c.u(x.stock, x.unidad)}  \n{txt}")
with j:
    st.subheader("Atrasos")
    pa = por[por.fecha_requerida < hoy]
    ca = k[(k.estado == "En camino") & (k.fecha_esperada < hoy)].merge(d["mats"][["id", "nombre"]].rename(columns=dict(id="material_id")), on="material_id")
    if pa.empty and ca.empty:
        st.caption("Sin pedidos ni compras atrasadas.")
    for x in pa.itertuples():
        with st.container(border=True):
            st.markdown(f"**{x.codigo}** · {x.labor}  \nSe necesitaba el {x.fecha_requerida:%d/%m} y sigue sin despachar completo.")
    for x in ca.itertuples():
        with st.container(border=True):
            st.markdown(f"**{x.codigo}** · {x.nombre}  \nDebía llegar el {x.fecha_esperada:%d/%m} ({(hoy - x.fecha_esperada).days} días de atraso).")
