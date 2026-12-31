"""RumiTambo: pedidos, inventario y alertas de stock para mina. Módulo de la suite Rumi."""
from pathlib import Path
import streamlit as st

REC = Path(__file__).resolve().parent / "recursos"
st.set_page_config(page_title="RumiTambo", page_icon=str(REC / "icono.png"), layout="wide")
from sqlalchemy import func, select
from almacen import db, demo, servicios as sv
from paginas import comun as c

st.markdown("""<style>
.block-container{padding-top:2.6rem;max-width:1200px}
[data-testid="stMetric"]{border:1px solid #DDE4E0;border-radius:8px;padding:10px 14px}
[data-testid="stMetricValue"]{font-size:1.7rem}
[data-testid="stSidebarHeader"]{height:auto;padding-top:1rem;padding-bottom:.5rem;align-items:flex-start}
[data-testid="stSidebarLogo"]{height:auto;width:185px;max-width:100%}
@media(max-width:640px){.block-container{padding-left:1rem;padding-right:1rem}
.st-key-kpis [data-testid="stHorizontalBlock"]{flex-wrap:wrap}
.st-key-kpis [data-testid="stColumn"]{min-width:calc(50% - 1rem);flex:1 1 calc(50% - 1rem)}}
</style>""", unsafe_allow_html=True)

m = c.motor()


def marca():
    with st.container(horizontal_alignment="center"):
        st.image(str(REC / "logo.png"), width=230)
    st.markdown("<p style='text-align:center;color:#666'>Pedidos, inventario y alertas de stock para mina · Suite Rumi</p>", unsafe_allow_html=True)


def inicio():
    marca()
    st.write("La base de datos está vacía. ¿Cómo quieres empezar?")
    a, b = st.columns(2, gap="large")
    with a.container(border=True):
        st.subheader("Probar con datos simulados")
        st.write("Seis meses inventados de pedidos, compras y consumo en una mina pequeña, para ver todo funcionando.")
        if st.button("Cargar demostración", type="primary", width="stretch"):
            with st.spinner("Simulando seis meses de operación…"):
                demo.cargar_demo(m)
            c.leer.clear()
            st.rerun()
    with b.container(border=True), st.form("primero", border=False):
        st.subheader("Empezar mi almacén")
        nom, usr = st.text_input("Tu nombre"), st.text_input("Usuario")
        pin = st.text_input("PIN (mínimo 6 caracteres)", type="password")
        if st.form_submit_button("Crear almacén vacío", width="stretch"):
            try:
                sv.crear_base(m)
                sv.crear_usuario(m, usr, nom, "jefe", pin)
                c.leer.clear()
                st.rerun()
            except sv.ErrorRegla as e:
                st.error(str(e))


def entrar():
    _, x, _ = st.columns([1, 1.4, 1])
    with x:
        marca()
        with st.form("login"):
            u, p = st.text_input("Usuario"), st.text_input("PIN", type="password")
            if st.form_submit_button("Entrar", type="primary", width="stretch"):
                r, err = sv.ingresar(m, u, p)
                if r:
                    st.session_state.uid = r["id"]
                    st.rerun()
                st.error(err)
        if c.leer()["demo"]:
            with st.container(border=True):
                st.markdown(f"**Demostración con datos simulados.** El PIN de todos es `{demo.PIN}`.")
                for usr, _, r in demo.USUARIOS:
                    st.markdown(f"- `{usr}`: {sv.ROLES[r]}")


with m.connect() as con:
    hay = con.execute(select(func.count()).select_from(db.usuarios)).scalar()
if not hay:
    st.navigation([st.Page(inicio, title="Inicio")], position="hidden").run()
    st.stop()

d = c.leer()
yo = d["usuarios"][(d["usuarios"].id == st.session_state.get("uid")) & d["usuarios"].activo.astype(bool)]
if yo.empty:
    st.session_state.pop("uid", None)
    st.navigation([st.Page(entrar, title="Entrar")], position="hidden").run()
    st.stop()
yo = yo.iloc[0]
st.session_state.rol = yo.rol
if msg := st.session_state.pop("flash", None):
    st.toast(msg, icon="✅")

P = lambda f, t, i, **k: st.Page(f"paginas/{f}.py", title=t, icon=f":material/{i}:", **k)
pags = [P("panel", "Panel", "dashboard", default=True), P("pedidos", "Pedidos", "assignment"), P("inventario", "Inventario", "inventory_2")]
if sv.puede(yo.rol, "despachar"):
    pags.insert(2, P("despacho", "Despacho", "outbox"))
if yo.rol not in ("solicitante", "operador"):
    pags += [P("compras", "Compras", "local_shipping"), P("analisis", "Análisis", "bar_chart"), P("reportes", "Reportes", "description")]
if sv.puede(yo.rol, "operar"):
    pags.append(P("equipos", "Equipos", "agriculture"))
if yo.rol not in ("operador", "almacenero"):
    pags.append(P("flota", "Flota", "calculate"))
if yo.rol == "operador":  # el operador solo registra su equipo
    pags = [P("equipos", "Equipos", "agriculture", default=True)]
if sv.puede(yo.rol, "configurar"):
    pags.append(P("ajustes", "Configuración", "settings"))
nav = st.navigation(pags)
st.logo(str(REC / "logo_barra.png"), size="large", icon_image=str(REC / "icono.png"))
with st.sidebar:
    if d["demo"]:
        st.badge("Datos simulados", icon=":material/science:", color="orange")
    st.caption(f"{d['config'].get('unidad', '')}\n\n**{yo.nombre}** · {sv.ROLES[yo.rol]}")
    if st.button("Cerrar sesión", icon=":material/logout:", width="stretch"):
        st.session_state.clear()
        st.rerun()
nav.run()
