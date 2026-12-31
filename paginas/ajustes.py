import streamlit as st
from almacen import calculo as ca, equipos as eq, servicios as sv
from paginas import comun as c

d = c.leer()
st.title("Configuración")
t1, t5, t2, t3, t4 = st.tabs(["Materiales", "Equipos", "Labores", "Usuarios", "Alertas"])
UNI = ["pieza", "cartucho", "kg", "m", "m²", "galón", "par", "kit", "saco", "caja"]
CRIT = ["Vital", "Esencial", "Deseable"]
alm = d["almacenes"]
with t1:
    nom = {0: "➕ Nuevo material", **{x.id: f"{x.nombre} ({x.codigo})" + ("" if x.activo else " · inactivo") for x in d["mats"].itertuples()}}
    mid = st.selectbox("Material", list(nom), format_func=nom.get)
    x = d["mats"].set_index("id").loc[mid].to_dict() if mid else {}
    ix = lambda l, v: l.index(v) if v in l else 0
    with st.form(f"mat{mid}"):
        a, b = st.columns([1, 3])
        cod, nm = a.text_input("Código", x.get("codigo", "")), b.text_input("Nombre", x.get("nombre", ""))
        a, b, e = st.columns(3)
        cat = a.selectbox("Categoría", sv.CATEGORIAS, ix(sv.CATEGORIAS, x.get("categoria")))
        al = b.selectbox("Se guarda en", list(alm.id), ix(list(alm.id), x.get("almacen_id", alm[alm.clase == "General"].id.iloc[0])), format_func=dict(zip(alm.id, alm.nombre)).get)
        us = UNI if x.get("unidad", "pieza") in UNI else UNI + [x["unidad"]]
        un = e.selectbox("Unidad", us, ix(us, x.get("unidad")))
        a, b, e = st.columns(3)
        co = a.number_input("Costo (US$)", 0.0, value=float(x.get("costo", 0)), format="%.2f")
        pv = b.text_input("Proveedor", x.get("proveedor") or "")
        kg = x.get("kg_por_unidad")
        kg = e.number_input("kg por unidad (0 = no aplica)", 0.0, value=float(kg) if kg and kg == kg else 0.0, format="%.4f", help="Sirve para convertir los kg de explosivo del diseño a cartuchos.")
        a, b, e = st.columns(3)
        pl = a.number_input("Plazo de entrega (días)", 0.0, value=float(x.get("plazo_dias", 7)), format="%g")
        ds = b.number_input("Variación del plazo (± días)", 0.0, value=float(x.get("plazo_desv", 2)), format="%g")
        mu = e.number_input("Se compra en múltiplos de", 0.0, value=float(x.get("multiplo", 1)), format="%g")
        a, b, e = st.columns(3)
        mn = a.number_input("Stock mínimo fijo", 0.0, value=float(x.get("stock_min", 0)), format="%g", help="Para repuestos críticos con poco o ningún consumo.")
        cr = b.selectbox("Criticidad", CRIT, ix(CRIT, x.get("criticidad", "Esencial")))
        ac = e.checkbox("Activo", bool(x.get("activo", True)))
        if st.form_submit_button("Guardar", type="primary"):
            c.hacer(sv.guardar_material, dict(codigo=cod, nombre=nm, categoria=cat, almacen_id=int(al), clase=alm.set_index("id").clase[al], unidad=un, costo=co, proveedor=pv or None,
                    kg_por_unidad=kg or None, plazo_dias=pl, plazo_desv=ds, multiplo=mu, stock_min=mn, criticidad=cr, activo=ac), int(mid) or None, ok="Material guardado")
    st.caption("El almacén define la separación: explosivos, accesorios y materiales generales no se mezclan. Clasifica cada producto según la tabla de compatibilidad vigente de SUCAMEC.")
    if mid:
        with st.expander("Evaluar la criticidad con 14 criterios"):
            st.write("Criterios y pesos del estudio de Muniz y otros (2021) en una gran minera. Los límites en dólares y meses son de esa empresa: ajústalos a tu mina con criterio.")
            pr = x.get("criterios") or "E" * 14
            le = "".join("VED"[st.radio(nb, [0, 1, 2], "VED".index(pr[i]), format_func=op.__getitem__, horizontal=True, key=f"cr{mid}{i}")]
                         for i, (nb, _, _, op) in enumerate(ca.CRITERIOS))
            pt, cl = ca.criticidad(le)
            st.markdown(f"Puntaje **{pt:.3f}** (de 0.141 a 0.573) → **{cl}**. Ahora está como {x['criticidad']}.")
            st.caption("El estudio da el puntaje; los cortes entre las tres clases son un criterio de la app.")
            if st.button("Guardar esta criticidad", type="primary"):
                c.hacer(sv.guardar_criticidad, int(mid), le, cl, ok=f"Criticidad: {cl}")
with t5:
    de = c.leer_eq()["equipos"]
    et = {0: "➕ Nuevo equipo", **{x.id: f"{x.codigo} · {x.tipo}" + ("" if x.activo else " · inactivo") for x in de.itertuples()}}
    eid = st.selectbox("Equipo", list(et), format_func=et.get)
    x = de.set_index("id").loc[eid].to_dict() if eid else {}
    tp = st.selectbox("Tipo", list(eq.TIPOS), list(eq.TIPOS).index(x.get("tipo", "Jackleg")), format_func=lambda k: f"{k} ({eq.TIPOS[k][0].lower()})", key=f"tp{eid}")
    un = eq.TIPOS[tp][2]
    nv = lambda k: float(x[k]) if x.get(k) and x[k] == x[k] else 0.0
    with st.form(f"eq{eid}"):
        a, b = st.columns(2)
        co, mo = a.text_input("Código", x.get("codigo", "")), b.text_input("Modelo (opcional)", x.get("modelo") or "")
        ca_ = a.number_input(f"Producción normal por ciclo ({un})", 0.0, value=nv("capacidad"), format="%g", help="Lo que hace en cada viaje, cucharada o taladro. Aparece ya escrito al registrar un ciclo.")
        no = b.number_input(f"Rendimiento nominal ({un} por hora operando)", 0.0, value=nv("nominal"), format="%g", help="Meta o dato del fabricante para tus condiciones. Con 0 no se calcula el desempeño.")
        ac = st.checkbox("Activo", bool(x.get("activo", True)))
        if st.form_submit_button("Guardar equipo", type="primary"):
            c.hacer(eq.guardar_equipo, dict(codigo=co, tipo=tp, modelo=mo or None, capacidad=ca_, nominal=no, activo=ac), int(eid) or None, ok="Equipo guardado")
with t2:
    with st.form("lab", clear_on_submit=True):
        a, b = st.columns([1, 2])
        cod, nm = a.text_input("Código de labor"), b.text_input("Nombre")
        if st.form_submit_button("Agregar labor", type="primary"):
            c.hacer(sv.guardar_labor, cod, nm, ok="Labor agregada")
    for x in d["labores"].itertuples():
        a, b = st.columns([4, 1], vertical_alignment="center")
        a.markdown(f"**{x.codigo}** · {x.nombre or ''}")
        if (z := b.toggle("Activa", bool(x.activo), key=f"la{x.id}")) != bool(x.activo):
            c.hacer(sv.estado_labor, x.id, z, ok="Labor actualizada")
with t3:
    with st.form("usr", clear_on_submit=True):
        a, b = st.columns(2)
        u, nm = a.text_input("Usuario"), b.text_input("Nombre completo")
        ro = a.selectbox("Rol", list(sv.ROLES), format_func=sv.ROLES.get)
        pin = b.text_input("PIN inicial (mínimo 6 caracteres)", type="password")
        if st.form_submit_button("Crear usuario", type="primary"):
            c.hacer(lambda m, uid: sv.crear_usuario(m, u, nm, ro, pin, uid) and None, ok="Usuario creado")
    for x in d["usuarios"].itertuples():
        with st.expander(f"{x.nombre} · {sv.ROLES[x.rol]}" + ("" if x.activo else " · inactivo")):
            p = st.text_input("PIN nuevo", type="password", key=f"pi{x.id}")
            a, b = st.columns(2)
            if a.button("Cambiar PIN", key=f"cp{x.id}", disabled=not p):
                c.hacer(sv.cambiar_usuario, x.id, None, p, ok="PIN cambiado")
            if b.button("Desactivar" if x.activo else "Activar", key=f"ac{x.id}"):
                c.hacer(sv.cambiar_usuario, x.id, not x.activo, ok="Usuario actualizado")
with t4:
    p = d["par"]
    with st.form("cfg"):
        un = st.text_input("Nombre de la unidad minera", d["config"].get("unidad", ""))
        st.markdown("**Nivel de servicio según la criticidad del material**")
        st.caption("Probabilidad de no quedarte sin stock mientras llega la compra. Más alto = más inventario.")
        q = st.columns(3)
        ns = {k: w.slider(k, 80, 99, round(p["servicio"][k] * 100), format="%d%%") for k, w in zip(CRIT, q)}
        st.markdown("**Capacidad autorizada de los polvorines (kg de explosivo; 0 = sin control)**")
        kg = {x.id: st.number_input(x.nombre, 0.0, value=float(x.capacidad_kg) if x.capacidad_kg == x.capacidad_kg and x.capacidad_kg else 0.0, format="%g")
              for x in alm[alm.clase == "Explosivo"].itertuples()}
        a, b, e = st.columns(3)
        ve = a.number_input("Días de historial", 30, 365, p["ventana"])
        re = b.number_input("Días extra por compra", 1, 90, p["revision"])
        av = e.number_input("Avisar vencimientos con (días)", 7, 365, p["aviso"])
        if st.form_submit_button("Guardar", type="primary"):
            for i, v in kg.items():
                sv.capacidad_almacen(c.motor(), st.session_state.uid, i, v)
            c.hacer(sv.guardar_config, dict(unidad=un, servicio=ns["Esencial"] / 100, servicio_vital=ns["Vital"] / 100, servicio_deseable=ns["Deseable"] / 100, ventana=int(ve), revision=int(re), aviso=int(av)), ok="Configuración guardada")
