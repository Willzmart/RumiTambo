from datetime import timedelta
from pathlib import Path
import streamlit as st
from almacen import servicios as sv
from paginas import comun as c
import puente_rumirurak as pr

d = c.leer()
r, hoy = c.rol(), d["hoy"].date()
mats = d["mats"][d["mats"].activo.astype(bool)]
labs = d["labores"][d["labores"].activo.astype(bool)]
sit = d["sit"].set_index("material_id") if len(d["sit"]) else d["sit"]
nom = {x.id: f"{x.nombre} ({x.codigo})" for x in mats.itertuples()}
lab = dict(zip(labs.id, labs.codigo))
st.title("Pedidos")
EJ = Path(__file__).resolve().parent.parent / "ejemplos" / "pedido_rumirurak.json"


def cabecera(k, labor=None):
    a, b = st.columns(2)
    l = a.selectbox("Labor", list(lab), format_func=lab.get, index=list(lab).index(labor) if labor in lab else None, placeholder="Elige la labor", key=k + "lab")
    g = b.segmented_control("Guardia", ["Día", "Noche"], default="Día", key=k + "gua")
    a, b = st.columns(2)
    f = a.date_input("Se necesita el", hoy, min_value=hoy, max_value=hoy + timedelta(days=90), format="DD/MM/YYYY", key=k + "fec")
    pri = b.segmented_control("Prioridad", ["Normal", "Urgente"], default="Normal", key=k + "pri")
    return l, g or "Día", f, pri or "Normal"


def disponible(mid, q):
    x = sit.loc[mid]
    libre = max(x.stock - x.comprometido, 0)
    if q > libre:
        st.caption(f":orange[Disponible: {c.u(libre, x.unidad)}: el resto quedaría pendiente.]")
    else:
        st.caption(f"Disponible: {c.u(libre, x.unidad)}")


def nuevo():
    if mats.empty or labs.empty:
        return st.info("Primero hay que registrar materiales y labores en Configuración.")
    l, g, f, pri = cabecera("n")
    sel = st.multiselect("Materiales", list(nom), format_func=nom.get, placeholder="Busca por nombre o código", key="nsel")
    lin = []
    for mid in sel:
        x = mats[mats.id == mid].iloc[0]
        with st.container(border=True):
            a, b = st.columns([3, 2], vertical_alignment="center")
            a.markdown(f"**{x.nombre}**")
            q = b.number_input(f"Cantidad ({x.unidad})", min_value=0.0, step=c.paso(x), value=0.0, format="%g", key=f"nq{mid}")
            with a:
                disponible(mid, q)
            lin.append(dict(material_id=mid, cantidad=q))
    dis = st.text_input("Código de disparo (opcional)", help="Úsalo para sumar este pedido al consumo real de un disparo diseñado en RumiRurak.", key="ndis")
    nota = st.text_input("Nota (opcional)", max_chars=300, key="nnot")
    if st.button("Enviar pedido", type="primary", disabled=not (l and lin), key="nenv"):
        c.hacer(sv.crear_pedido, l, g, f, pri, lin, dis, "Manual", nota, ok="Pedido {} enviado")


def desde_diseno():
    st.write("Sube la lista de materiales que exporta RumiRurak. La app busca cada material en el catálogo y convierte las unidades.")
    a, b = st.columns([3, 1], vertical_alignment="bottom")
    arch = a.file_uploader("Archivo JSON", type="json", key="rfile")
    if b.button("Usar ejemplo", width="stretch"):
        st.session_state.ej = True
    crudo = arch.getvalue() if arch else (EJ.read_bytes() if st.session_state.get("ej") and EJ.exists() else None)
    if not crudo:
        return
    try:
        x = pr.leer_json(crudo)
    except pr.ErrorArchivo as e:
        return st.error(str(e))
    hl = labs[labs.codigo.str.upper() == x["labor"].strip().upper()]
    st.markdown(f"**Disparo {x['disparo'] or 'sin código'}** · labor {x['labor'] or 'sin indicar'}")
    if x["labor"] and hl.empty:
        st.warning(f"La labor «{x['labor']}» no está en el catálogo: elige una.")
    l, g, f, pri = cabecera("r" + x["disparo"], hl.id.iloc[0] if len(hl) else None)
    lin, falta = {}, 0
    for i, y in enumerate(x["materiales"]):
        with st.container(border=True):
            hit = pr.emparejar(y, mats)
            st.markdown(f"**{y['nombre'] or y['codigo']}** · diseño: {c.n(y['cantidad'])} {y['unidad']}")
            if hit is None:
                mid = st.selectbox("No lo encontré en el catálogo. ¿Cuál es?", [0] + list(nom), format_func=lambda z: nom.get(z, "No pedir este material"),
                                   index=None, placeholder="Elige el equivalente", key=f"rm{x['disparo']}{i}")
                if mid is None:
                    falta += 1
                if not mid:
                    continue
                hit = mats[mats.id == mid].iloc[0]
            q, nota = pr.convertir(y["cantidad"], y["unidad"], hit)
            if q is None:
                st.warning(nota + ". Escribe la cantidad equivalente.")
                q = st.number_input(f"Cantidad ({hit.unidad})", min_value=0.0, step=c.paso(hit), format="%g", key=f"rq{x['disparo']}{i}")
                if not q:
                    falta += 1
                    continue
                nota = "Cantidad escrita a mano"
            st.markdown(f"→ {hit.nombre}: **{c.u(q, hit.unidad)}**" + (f"  \n:gray[{nota}]" if nota else ""))
            disponible(hit.id, q)
            mid = int(hit.id)
            z = lin.setdefault(mid, dict(material_id=mid, cantidad=0.0, diseno=0.0))
            z["cantidad"] += q
            z["diseno"] += q
    if falta:
        st.info(f"Falta resolver {falta} material(es) para enviar el pedido.")
    if st.button("Crear pedido del diseño", type="primary", disabled=bool(falta or not lin or not l)):
        st.session_state.ej = False
        c.hacer(sv.crear_pedido, l, g, f, pri, list(lin.values()), x["disparo"], "RumiRurak", ok="Pedido {} creado desde el diseño")


def tarjeta(p):
    its = d["items"][d["items"].pedido_id == p.id]
    with st.container(border=True):
        a, b = st.columns([3, 1])
        with a:
            st.markdown(f"**{p.codigo}** · {p.labor} · guardia {p.guardia}" + (" · :red[**Urgente**]" if p.prioridad == "Urgente" else ""))
            st.caption(f"{p.solicitante} · pedido el {p.fecha:%d/%m %H:%M} · para el {p.fecha_requerida:%d/%m}" + (f" · disparo {p.disparo}" if p.disparo else ""))
        with b:
            c.badge(p.estado, c.PEDIDO)
        ajuste, yo = {}, p.solicitante_id == st.session_state.uid
        if p.estado == "Pendiente" and sv.puede(r, "aprobar"):
            for i in its.itertuples():
                a, b = st.columns([3, 1], vertical_alignment="center")
                a.markdown(i.nombre)
                ajuste[i.id] = b.number_input(f"Aprobar ({i.unidad})", 0.0, float(i.solicitada), float(i.solicitada), c.paso(i), "%g", key=f"ap{i.id}")
                with a:
                    disponible(i.material_id, ajuste[i.id])
            mot = st.text_input("Motivo (solo si rechazas)", key=f"mo{p.id}")
            a, b = st.columns(2)
            if a.button("Aprobar", type="primary", key=f"ok{p.id}", width="stretch"):
                c.hacer(sv.decidir, p.id, True, ajuste, ok=f"{p.codigo} aprobado")
            if b.button("Rechazar", key=f"no{p.id}", width="stretch"):
                c.hacer(sv.decidir, p.id, False, None, mot, ok=f"{p.codigo} rechazado")
        else:
            for i in its.itertuples():
                ex = [f"pidió {c.n(i.solicitada)}"]
                if p.estado in ("Aprobado", "Parcial", "Despachado", "Recibido"):
                    ex += [f"aprobado {c.n(i.aprobada)}", f"entregado {c.n(i.despachada)}"] + ([f"devolvió {c.n(i.devuelta)}"] if i.devuelta else [])
                st.markdown(f"- {i.nombre} ({i.unidad}): " + ", ".join(ex))
        if sv.puede(r, "pedir") and (yo or r == "jefe"):
            if p.estado == "Despachado" and st.button("Confirmar que llegó", type="primary", key=f"co{p.id}"):
                c.hacer(sv.confirmar, p.id, ok=f"{p.codigo} recibido")
            if p.estado in ("Pendiente", "Aprobado") and st.button("Anular pedido", key=f"an{p.id}"):
                c.hacer(sv.anular, p.id, ok=f"{p.codigo} anulado")
        with st.expander("Historial"):
            nm = d["usuarios"].set_index("id").nombre
            for e in d["eventos"][d["eventos"].pedido_id == p.id].sort_values("id").itertuples():
                st.markdown(f"**{e.accion}** · {e.fecha:%d/%m/%Y %H:%M} · {nm.get(e.usuario_id)}" + (f"  \n:gray[{e.detalle}]" if e.detalle else ""))


def seguimiento():
    a, b = st.columns([2, 3])
    ver = a.segmented_control("Mostrar", ["Abiertos", "Todos"], default="Abiertos", key="sver")
    tx = b.text_input("Buscar por código, labor o disparo", key="sbus").strip().lower()
    p = d["pedidos"]
    if r == "solicitante":
        p = p[p.solicitante_id == st.session_state.uid]
    if ver != "Todos":
        p = p[p.estado.isin(["Pendiente", "Aprobado", "Parcial", "Despachado"])]
    if tx:
        p = p[(p.codigo + " " + p.labor + " " + p.disparo.fillna("")).str.lower().str.contains(tx, regex=False)]
    p = p.assign(o=p.estado.map({"Pendiente": 0, "Aprobado": 1, "Parcial": 1}).fillna(2)).sort_values(["o", "id"], ascending=[True, False])
    if p.empty:
        return st.info("No hay pedidos con ese filtro.")
    tope = st.session_state.get("stope", 10)
    for x in p.head(tope).itertuples():
        tarjeta(x)
    if len(p) > tope and st.button(f"Ver más ({len(p) - tope} restantes)"):
        st.session_state.stope = tope + 10
        st.rerun()


tabs = {"Seguimiento": seguimiento}
if sv.puede(r, "pedir"):
    tabs.update({"Nuevo pedido": nuevo, "Desde RumiRurak": desde_diseno})
for t, fn in zip(st.tabs(list(tabs)), tabs.values()):
    with t:
        fn()
