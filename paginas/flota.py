import math
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from almacen import db, equipos as eq, flota as fl, reportes as rp
from paginas import comun as c

st.title("Flota")
st.write("Calcula cuántos equipos necesitas en cada tarea del ciclo de minado para cumplir tu meta.")
ya = pd.Timestamp(db.ahora())
med = eq.desempeno(c.leer_eq(), ya - pd.Timedelta(days=30), ya, "tipo")
med = med[med.horas >= 24].set_index("clave") if len(med) else med
N = lambda w, t, v, k, mn=0.0, mx=None, paso=None, h=None: w.number_input(t, mn, mx, v, paso, format="%g", key=k, help=h)
MIN = 0.01


def tiempos():
    """Horas y seguridad comunes a todos los equipos."""
    with st.expander("Horas de trabajo y margen", icon=":material/schedule:"):
        a, b, e = st.columns(3)
        g = N(a, "Guardias por día", 2, "tg", 1, 3)
        h = N(b, "Horas por guardia", 10.0, "th", 1.0, 12.0)
        cf = e.slider("Confianza de la reserva", 70, 99, 90, format="%d%%", key="tc", help="Probabilidad de tener operativos los equipos que hacen falta, según su disponibilidad.") / 100
        if g * h > 24:
            st.error("Las guardias suman más de 24 h.")
            st.stop()
        return g * h, cf


def equipo(titulo, tipos, k, dm=85, us=65):
    """Tipo de equipo con su disponibilidad y uso. Si hay historial del tipo, se ofrece usarlo."""
    t = st.selectbox(titulo, tipos, key=k + "_t") if len(tipos) > 1 else tipos[0]
    z = med.loc[t] if t in med.index else None
    usa = False
    if z is not None:
        usa = st.toggle(f"Usar lo medido en tus equipos (30 días): disponibilidad {z.dm:.0%}, uso efectivo {z.ut * z.ef:.0%}", True, key=k + "_m" + t)
    if usa:
        return t, float(z.dm), float(z.ut * z.ef), z
    a, b = st.columns(2)
    return t, a.slider("Disponibilidad mecánica", 40, 98, dm, format="%d%%", key=k + "_d") / 100, b.slider(
        "Uso efectivo", 20, 95, us, format="%d%%", key=k + "_u", help="Uso de la disponibilidad × eficiencia operativa. Sin contar la cola entre camiones y cargador, que se calcula aparte.") / 100, None


def cv_de(z):
    return float(min(max(z.ciclo_cv, .05), .8)) if z is not None and z.ciclo_cv == z.ciclo_cv else .2


def material(k, d0, e0):
    a, b = st.columns(2)
    return N(a, "Densidad in situ (t/m³)", d0, k + "_rho", 1.0, 6.0), N(b, "Esponjamiento (%)", e0, k + "_esp", 0.0, 100.0) / 100


def tramos(k, base):
    n = st.number_input("Tramos de la ruta", 1, 5, len(base), key=k + "n", help="Separa la ruta donde cambie la velocidad: rampa, plano, botadero.")
    out = []
    for i in range(n):
        d0, x0, y0 = base[i] if i < len(base) else base[-1]
        a, b, e = st.columns(3)
        out.append((N(a, f"Tramo {i + 1} (m)", d0, f"{k}a{i}", 0.0), N(b, "Cargado (km/h)", x0, f"{k}b{i}", 1.0, 80.0), N(e, "Vacío (km/h)", y0, f"{k}c{i}", 1.0, 80.0)))
    return out


def fila(act, tipo, trabajo, un, rend, r, dm, uso):
    return dict(hdia=st.session_state.get("tg", 2) * st.session_state.get("th", 10.0), act=act, tipo=tipo, trabajo=trabajo, un=un, rend=rend, dm=dm, uso=uso, **r)


def carga_y_acarreo(t_dia, dens, esp, h_dia, cf, k, sub):
    """Carguío o limpieza y acarreo. Devuelve filas, detalle del acarreo y t/h del cargador."""
    filas, det = [], None
    with st.expander("Limpieza y acarreo" if sub else "Carguío y acarreo", icon=":material/local_shipping:", expanded=True):
        t, dm, us, z = equipo("Equipo de limpieza" if sub else "Equipo de carguío", ["Scooptram"] if sub else ["Pala o excavadora", "Cargador frontal"], k + "c", *((81, 46) if sub else (85, 65)))
        a, b, e = st.columns(3)
        cu = N(a, "Cuchara (m³)", 1.7 if sub else 2.4, k + "cu", .1)
        ll = N(b, "Llenado de la cuchara (%)", 85.0 if sub else 90.0, k + "ll", 10.0, 120.0) / 100
        tope = N(e, "Carga máxima del equipo (t)", 3.6 if sub else 0.0, k + "tp", 0.0, h="0 = sin límite de peso.")
        tc = fl.t_cuchara(cu, ll, dens, esp, tope or None)
        if sub:
            a, b, e = st.columns(3)
            ds = N(a, "Distancia del frente a la descarga (m)", 120.0, k + "ds", 0.0)
            vl, vv = N(b, "Velocidad cargado (km/h)", 6.0, k + "vl", 1.0, 30.0), N(e, "Velocidad vacío (km/h)", 8.0, k + "vv", 1.0, 30.0)
            fj = N(a, "Cargar, descargar y maniobras (min)", 2.2, k + "fj", .1)
            ida, vuelta = fl.viaje([(ds, vl, vv)])
            tp = ida + vuelta + fj
        else:
            tp = N(st, "Tiempo por pase (min)", .55, k + "pa", .1)
        # disponibilidad y uso iniciales en subterránea: promedios de Chibuluma South (Samatemba y otros, 2020)
        rl = tc / tp * 60
        st.caption(f"Lleva **{tc:.2f} t** por cuchara, en ciclos de **{tp:.2f} min**: **{rl:.0f} t por hora efectiva**.")
        con = st.toggle("Descarga en camiones", not sub or t_dia > 150, key=k + "con") if sub else True
        if not con:
            return [fila("Limpieza", t, t_dia, "t", rl, fl.por_horas(t_dia, rl, h_dia, dm, us, cf), dm, us)], None, rl
        st.divider()
        tt, dt, ut, zt = equipo("Equipo de acarreo", ["Camión de bajo perfil", "Locomotora"] if sub else ["Camión o volquete"], k + "h", *((81, 54) if sub else (85, 65)))
        a, b, e = st.columns(3)
        cap = N(a, "Capacidad (t)", 10.0 if sub else 27.0, k + "cp", .5)
        vol = N(b, "Tolva (m³)", 6.0 if sub else 15.0, k + "vo", .5)
        man = N(e, "Descarga y maniobras (min)", 3.0, k + "mn", 0.0)
        aco = N(a, "Acomodo en el cargador (min)", 1.0 if sub else .6, k + "aco", 0.0, h="Lo que tarda el camión en ubicarse para que lo carguen. Mientras tanto, el cargador espera.")
        dem = N(b, "Otras esperas por viaje (min)", 5.0 if sub else 0.0, k + "dem", 0.0, h="Tráfico, cruces, relevos o descarga ocupada. En la mina subterránea Chibuluma South (Zambia), con 7 camiones y un cargador, "
                "la cola medida fue de 7 a 19 min por viaje: entre 4 y 15 min más de lo que explica la espera por carguío. Mide la tuya y cámbiala.")
        tr = tramos(k + "r", [(900.0, 8.0, 11.0)] if sub else [(600.0, 12.0, 25.0), (1200.0, 25.0, 35.0)])
        ct = min(cap, vol * dens / (1 + esp))
        np_, lleva = fl.pases(ct, tc)
        ida, vuelta = fl.viaje(tr)
        tcar, resto = np_ * tp + aco, ida + vuelta + man + dem
        rampa = None
        if st.toggle("La ruta tiene una rampa de un solo carril", False, key=k + "ramp"):
            a, b, e, f_ = st.columns(4)
            lr, rf = N(a, "Largo (m)", 500.0, k + "rl", 1.0), N(b, "Entre refugios (m)", 100.0, k + "rf", 1.0)
            vs, vb = N(e, "Subida (km/h)", 8.0, k + "rs", 1.0), N(f_, "Bajada (km/h)", 11.0, k + "rb", 1.0)
            rampa = (lr / 1000 / vs * 60, lr / 1000 / vb * 60, rf / 1000 / vs * 60 + rf / 1000 / vb * 60)
            st.caption("El camión que baja cede el paso y espera en el refugio. El recorrido de la rampa ya debe estar en los tramos: aquí solo se suma la espera. Si ya la incluiste en «Otras esperas», bájala allí.")
        cc, ct_ = 0.0, 0.0
        if st.toggle("Comparar costos", False, key=k + "cost"):
            a, b = st.columns(2)
            cc, ct_ = N(a, "Costo del cargador (US$/h)", 90.0, k + "c1", 0.0, h="Propiedad y operación. Valor de ejemplo: pon el tuyo."), N(b, "Costo de cada camión (US$/h)", 55.0, k + "c2", 0.0, h="Propiedad y operación. Valor de ejemplo: pon el tuyo.")
        if ct < cap * .98:
            st.caption(f":orange[La tolva se llena por volumen antes que por peso: lleva {ct:.1f} t de {cap:g} t.]")
        st.caption(f"**{np_} pases** cargan **{lleva:.1f} t** en {tcar:.1f} min. Ciclo sin cola: **{tcar + resto:.1f} min**.")
        opt = fl.pases_optimos(tp, max(aco, .01), resto)
        if np_ > opt * 1.6 or np_ < opt / 1.6:
            st.caption(f":orange[Para este recorrido, el equilibrio entre cargador y camión está cerca de {opt:.0f} pases: prueba con un {'cargador más grande o un camión más chico' if np_ > opt else 'camión más grande o un cargador más chico'}.]")
        uso = min(us, ut)
        req = t_dia / (h_dia * uso)
        s = fl.acarreo(req, lleva, tcar, resto, max(cv_de(z), cv_de(zt)), rampa=rampa, costos=(cc, ct_) if cc + ct_ > 0 else None)
        if not s:
            st.error("Con estos datos no se llega a la meta ni con 80 camiones. Revisa la distancia, la capacidad o reparte la meta en más frentes.")
            st.stop()
    for act, tp_, op, d_, un_r in (("Limpieza" if sub else "Carguío", t, s["cargadores"], dm, lleva / tcar * 60), ("Acarreo", tt, s["camiones"], dt, lleva / (tcar + resto + s["espera"] + s["cruce"]) * 60)):
        mn = max(op, fl.techo(t_dia / un_r / (h_dia * uso * d_)))
        filas.append(fila(act, tp_, t_dia, "t", un_r, dict(horas=t_dia / un_r, operando=op, minimo=mn, reserva=max(mn, fl.con_reserva(op, d_, cf)), ocupacion=min(1.0, t_dia / un_r / (op * h_dia * uso))), d_, uso))
    return filas, dict(s, req=req, uso=uso, h=h_dia, tipo=tt.lower(), carg=t.lower()), lleva / tcar * 60


def resultados(filas, det, resumen, datos, nombre):
    st.header("Resultado")
    for x in resumen:
        st.markdown(x)
    st.markdown("**Flota que necesitas**\n" + "\n".join(f"- {f['act']}: **{f['minimo']}** {f['tipo'].lower()}" + (f", o **{f['reserva']}** con reserva" if f["reserva"] > f["minimo"] else "") for f in filas))
    v = pd.DataFrame([{"Tarea": f["act"], "Equipo": f["tipo"], "Trabajo por día": f"{c.n(f['trabajo'], 0)} {f['un']}", "Rendimiento": f"{c.n(f['rend'], 1)} {f['un']}/h", "Trabajando a la vez": f["operando"],
                       "Flota mínima": f["minimo"], "Flota con reserva": f["reserva"], "Disponibilidad": c.pct(f["dm"]), "Uso efectivo": c.pct(f["uso"])} for f in filas])
    st.dataframe(v, hide_index=True, width="stretch")
    st.caption("Flota mínima: alcanza en promedio, contando la disponibilidad. Con reserva: además cubre los días con equipos parados, con la confianza que elegiste. "
               "No descuenta límites de ventilación ni interferencias que no hayas puesto como espera.")
    rep = pd.Series([f["tipo"] for f in filas])
    for t in rep[rep.duplicated()].unique():
        g = [f for f in filas if f["tipo"] == t]
        k = fl.techo(sum(f["horas"] / (f["hdia"] * f["uso"] * f["dm"]) for f in g))
        st.markdown(f"**{t}** aparece en {' y '.join(f['act'].lower() for f in g)}. Si compartes los equipos entre esas tareas, bastan **{k}** en promedio, siempre que no se necesiten a la misma hora.")
    if det:
        st.subheader("Producción según el número de camiones")
        q = pd.DataFrame(det["curva"])
        y = q.tph * det["h"] * det["uso"]
        g = go.Figure(go.Bar(x=q.camiones, y=y, marker=dict(color=[c.AZUL if n == det["camiones"] else "#B9CFE9" for n in q.camiones], cornerradius=4), text=[f"{k:,.0f}" for k in y] if len(q) <= 14 else None, textposition="outside",
                             cliponaxis=False, customdata=q[["ocupacion", "espera", "acople"]], hovertemplate="%{x} camiones: %{y:,.0f} t/día<br>Cargador ocupado %{customdata[0]:.0%}<br>Espera por viaje %{customdata[1]:.1f} min<br>Factor de acople %{customdata[2]:.2f}<extra></extra>"))
        g.add_hline(y=det["req"] * det["h"] * det["uso"], line=dict(color=c.TINTA2, width=1.5, dash="dash"), annotation_text="Meta", annotation_position="top left")
        g.update_xaxes(title=f"Camiones trabajando a la vez con {det['cargadores']} {det['carg']}" , dtick=1 if len(q) <= 20 else None, showgrid=False)
        g.update_yaxes(title="t por día")
        c.grafico(c.fig_base(g, 340), "curva")
        st.markdown(f"Con **{det['camiones']}** camiones, el cargador trabaja {det['ocupacion']:.0%} del tiempo y cada camión espera {det['espera']:.1f} min por viaje. Factor de acople: **{det['acople']:.2f}** "
                    + ("(sobran camiones: hacen cola)." if det["acople"] > 1.05 else "(equilibrado)." if det["acople"] >= .9 else "(el cargador espera camiones)."))
        if det["cruce"]:
            st.markdown(f"Ceder el paso en la rampa le cuesta a cada camión **{det['cruce']:.1f} min por viaje**.")
        if det.get("barato"):
            b = det["barato"]
            st.markdown(f"**Costo de carguío y acarreo: US$ {det['costo']:.2f}/t** con {det['camiones']} camiones. " + ("Es la opción más barata que cumple la meta." if b["camiones"] == det["camiones"] else
                        f"Con **{b['camiones']}** bajaría a US$ {b['costo']:.2f}/t, porque el cargador espera menos."))
            st.dataframe(pd.DataFrame({"Camiones": q.camiones, "t/día": y.round(0), "US$/t": q.costo, "Cargador ocupado": q.ocupacion * 100, "Espera por viaje (min)": q.espera.round(1)}), hide_index=True, width="stretch",
                         column_config={"US$/t": st.column_config.NumberColumn(format="%.2f"), "t/día": st.column_config.NumberColumn(format="localized"), "Cargador ocupado": st.column_config.NumberColumn(format="%.0f%%")})
            st.caption("Supone que se paga solo por hora trabajada. Los camiones de reserva y los días parados cuestan aparte.")
    x = pd.DataFrame([dict(Dato=a, Valor=b) for a, b in datos])
    st.download_button("Descargar el cálculo en Excel", rp.excel({"Flota": v, "Datos": x}, ("DATOS SIMULADOS. " if c.leer()["demo"] else "") + f"Cálculo del {ya:%d/%m/%Y %H:%M}"), nombre, icon=":material/download:")


def avance():
    h_dia, cf = tiempos()
    with st.expander("Meta y sección de la labor", icon=":material/flag:", expanded=True):
        a, b, e = st.columns(3)
        meta = N(a, "Avance total (m/día)", 6.0, "am", MIN, h="Suma de todas las labores que avanzan a la vez.")
        nf = N(b, "Frentes disponibles", 4, "anf", 1, 100)
        ve = N(e, "Voladuras posibles por frente al día", 2, "ave", 1, 6, h="Normalmente una por cambio de guardia.")
        an, al, fo = N(a, "Ancho (m)", 2.4, "aan", .5), N(b, "Alto (m)", 2.4, "aal", .5), N(e, "Forma de la sección (%)", 92.0, "afo", 50.0, 100.0, h="100 % = rectangular; menos si el techo es en arco.") / 100
        la, ef, so = N(a, "Largo del taladro (m)", 1.8, "ala", .5), N(b, "Eficiencia del disparo (%)", 90.0, "aef", 30.0, 100.0) / 100, N(e, "Sobrerotura (%)", 10.0, "aso", 0.0, 100.0) / 100
        dens, esp = material("a", 2.7, 45.0)
        q = fl.disparo(an, al, fo, la, ef, so, dens)
        nd = meta / q["avance"]
        st.caption(f"Cada disparo avanza **{q['avance']:.2f} m** y rompe **{q['t']:.1f} t**. Necesitas **{nd:.1f} disparos por día**.")
    with st.expander("Perforación", icon=":material/construction:", expanded=True):
        tp, dm, us, z = equipo("Equipo de perforación", ["Jackleg", "Jumbo"], "ap", 85, 55)
        a, b, e = st.columns(3)
        nt = N(a, "Taladros por disparo", 32 if tp == "Jackleg" else 45, "ant" + tp, 1, 300)
        r0 = float(round(z.rend, 1)) if z is not None and z.rend == z.rend else (19.7 if tp == "Jackleg" else 70.0)
        rp_ = N(b, "Rendimiento (m por hora efectiva)", r0, f"arp{tp}{z is not None}", .5, h="Con todos los brazos, incluido el cambio de taladro. En una mina pequeña de Chile (González y Seccatore, 2020) se midieron 25 taladros de 1.6 m en 2 h 02 min con una perforadora: 19.7 m/h.")
        ip = N(e, "Instalar y retirar el equipo (min)", 20.0 if tp == "Jackleg" else 25.0, "aip" + tp, 0.0)
        xf = N(a, "Perforadoras por frente", 1, "axf", 1, 4)
        md = nt * la
        hp = md / rp_ / xf + ip / 60
    with st.expander("Sostenimiento", icon=":material/foundation:"):
        a, b, e = st.columns(3)
        pm = N(a, "Pernos por metro de avance", 3.0, "apm", 0.0)
        pr = N(b, "Pernos por hora efectiva", 8.0, "apr", .5)
        ts = e.selectbox("Equipo", ["Jackleg", "Empernador"], key="ats")
        np_ = pm * q["avance"]
    with st.expander("Tareas sin equipo que ocupan el frente", icon=":material/hourglass_empty:"):
        a, b, e = st.columns(3)
        ca, ven, des = N(a, "Carguío de explosivos (min)", 45.0, "aca", 0.0), N(b, "Voladura y ventilación (min)", 45.0, "avn", 0.0), N(e, "Desatado y limpieza del frente (min)", 25.0, "ade", 0.0)
    t_dia = q["t"] * nd
    fs, det, rl = carga_y_acarreo(t_dia, dens, esp, h_dia, cf, "a", True)
    # ciclo de un frente: las tareas van una detrás de otra
    pasos = [("Perforación", hp), ("Carguío de explosivos", ca / 60), ("Voladura y ventilación", ven / 60), ("Desatado", des / 60), ("Limpieza", q["t"] / rl), ("Sostenimiento", np_ / pr)]
    ciclo = sum(h for _, h in pasos)
    f = fl.frentes(nd, ciclo, h_dia * .85, ve)
    rend = nt * la / (md / rp_ + ip / 60)
    filas = [fila("Perforación", tp, md * nd, "m", rend, fl.por_horas(md * nd, rend, h_dia, dm, us, cf), dm, us)] + fs
    if np_:
        zs = med.loc[ts] if ts in med.index else None
        ds, uu = (float(zs.dm), float(zs.ut * zs.ef)) if zs is not None else (.85, .55)
        filas.append(fila("Sostenimiento", ts, np_ * nd, "pernos", pr, fl.por_horas(np_ * nd, pr, h_dia, ds, uu, cf), ds, uu))
    res = [f"Un ciclo completo toma **{ciclo:.1f} h** por frente, así que cada frente da hasta **{f['por_frente']:.1f} disparos por día**. Para {c.n(meta, 1)} m/día necesitas **{f['frentes']} frentes** a la vez."]
    if f["frentes"] > nf:
        res.append(f":red[**Solo tienes {nf} frentes: con más equipos no alcanzarás la meta.** Con ellos el máximo es {nf * f['por_frente'] * q['avance']:.1f} m/día.]")
    cu = max(pasos, key=lambda p: p[1])
    res.append(f"La tarea que más demora el ciclo es **{cu[0].lower()}** ({cu[1]:.1f} h, {cu[1] / ciclo:.0%}).")
    resultados(filas, det, res, [("Avance (m/día)", meta), ("Sección (m)", f"{an:g} × {al:g}"), ("Taladro (m)", la), ("Taladros por disparo", nt), ("Eficiencia del disparo", ef), ("Densidad (t/m³)", dens), ("Esponjamiento", esp),
                                 ("Disparos por día", round(nd, 2)), ("Toneladas por disparo", round(q["t"], 1)), ("Horas por día", h_dia), ("Confianza", cf)] + [(f"Ciclo: {a} (h)", round(b, 2)) for a, b in pasos], "flota_avance.xlsx")
    st.subheader("Ciclo de un frente")
    g, t = go.Figure(), 0.0
    for a, b in pasos:
        g.add_bar(y=[a], x=[b], base=[t], orientation="h", marker=dict(color=c.AZUL if a == cu[0] else "#B9CFE9", cornerradius=4), text=[f"{b:.1f} h"], textposition="outside", cliponaxis=False,
                  hovertemplate=f"{a}: de {t:.1f} a {t + b:.1f} h<extra></extra>")
        t += b
    g.update_yaxes(autorange="reversed", showgrid=False, automargin=True, tickfont_color=c.TINTA)
    g.update_xaxes(title="Horas desde el inicio del ciclo", range=[0, t * 1.1])
    c.grafico(c.fig_base(g, 300), "ciclo")


def tajeo():
    h_dia, cf = tiempos()
    with st.expander("Meta del tajeo", icon=":material/flag:", expanded=True):
        a, b = st.columns(2)
        td = N(a, "Producción (t/día)", 300.0, "jt", MIN)
        tm = N(b, "Toneladas por metro perforado", 4.0, "jm", .1, h="Sale de tu malla en RumiRurak: toneladas del disparo entre metros perforados.")
        dens, esp = material("j", 3.0, 45.0)
    with st.expander("Perforación", icon=":material/construction:", expanded=True):
        tp, dm, us, z = equipo("Equipo de perforación", ["Perforadora de taladros largos", "Jackleg"], "jp", 82, 55)
        r = N(st, "Rendimiento (m por hora efectiva)", float(round(z.rend, 1)) if z is not None and z.rend == z.rend else (18.0 if tp != "Jackleg" else 19.7), f"jr{tp}{z is not None}", .5)
    fs, det, _ = carga_y_acarreo(td, dens, esp, h_dia, cf, "j", True)
    filas = [fila("Perforación", tp, td / tm, "m", r, fl.por_horas(td / tm, r, h_dia, dm, us, cf), dm, us)] + fs
    resultados(filas, det, [f"Para **{c.n(td, 0)} t/día** hay que perforar **{c.n(td / tm, 0)} m/día**."], [("Producción (t/día)", td), ("t por metro perforado", tm), ("Densidad (t/m³)", dens), ("Esponjamiento", esp), ("Horas por día", h_dia), ("Confianza", cf)], "flota_tajeo.xlsx")


def superficie():
    h_dia, cf = tiempos()
    with st.expander("Meta y banco", icon=":material/flag:", expanded=True):
        a, b, e = st.columns(3)
        mi, de = N(a, "Mineral (t/día)", 2000.0, "sm", 0.0), N(b, "Desmonte (t/día)", 2000.0, "sd", 0.0)
        td = mi + de
        if td <= 0:
            st.info("Escribe la producción diaria.")
            st.stop()
        H = N(e, "Altura de banco (m)", 5.0, "sh", 1.0, 20.0)
        B, S, J = N(a, "Burden (m)", 2.5, "sb", .3), N(b, "Espaciamiento (m)", 3.0, "ss", .3), N(e, "Sobreperforación (m)", .8, "sj", 0.0)
        dens, esp = material("s", 2.6, 40.0)
        q = fl.banco(td, B, S, H, J, dens)
        st.caption(f"Cada taladro rompe **{q['t_taladro']:.0f} t**. Son **{q['taladros']:.0f} taladros** y **{q['metros']:.0f} m por día**.")
    with st.expander("Perforación", icon=":material/construction:", expanded=True):
        tp, dm, us, z = equipo("Equipo de perforación", ["Perforadora de superficie"], "sp", 85, 65)
        r = N(st, "Rendimiento (m por hora efectiva)", float(round(z.rend, 1)) if z is not None and z.rend == z.rend else 25.0, f"sr{z is not None}", .5, h="Incluye el traslado entre taladros.")
    fs, det, _ = carga_y_acarreo(td, dens, esp, h_dia, cf, "s", False)
    filas = [fila("Perforación", tp, q["metros"], "m", r, fl.por_horas(q["metros"], r, h_dia, dm, us, cf), dm, us)] + fs
    resultados(filas, det, [f"Para mover **{c.n(td, 0)} t/día** (relación desmonte a mineral {de / mi:.1f})." if mi else f"Para mover **{c.n(td, 0)} t/día** de desmonte."],
               [("Mineral (t/día)", mi), ("Desmonte (t/día)", de), ("Banco (m)", H), ("Burden × espaciamiento (m)", f"{B:g} × {S:g}"), ("Densidad (t/m³)", dens), ("Esponjamiento", esp), ("Horas por día", h_dia), ("Confianza", cf)], "flota_superficie.xlsx")
    st.caption("Los equipos auxiliares (tractor, motoniveladora, cisterna) no se calculan: dependen de las vías y botaderos.")


M = {"Subterránea: avance": avance, "Subterránea: tajeo": tajeo, "Superficie": superficie}
M[st.segmented_control("Operación", list(M), default="Subterránea: avance", key="modo") or "Subterránea: avance"]()
with st.expander("Cómo se calcula", icon=":material/info:"):
    st.markdown("""- **Equipos de perforación y sostenimiento:** horas de trabajo que pide la meta, entre las horas efectivas que da cada equipo por día.
- **Camiones y cargadores:** se simulan 4,000 viajes con tiempos variables y una cola en el cargador, y se busca la menor cantidad que cumple la meta. Todos los camiones y cargadores se tratan como iguales y comparten una sola cola.
- **La cola calculada solo cubre la espera por carguío.** En una mina real suele ser mayor; el resto va en «Otras esperas por viaje».
- **Factor de acople:** camiones × tiempo de carga ÷ (cargadores × ciclo del camión).
- **Reserva:** distribución binomial con la disponibilidad mecánica, suponiendo que los equipos fallan por separado.
- **Frentes:** las tareas van una tras otra y se aprovecha 85 % de las horas de guardia.
- Los valores que aparecen al abrir son puntos de partida, no recomendaciones: cámbialos por los de tu mina.""")
