import math
import os
import pandas as pd
import streamlit as st
from almacen import calculo, datos, db, equipos as eq, servicios as sv

TINTA, TINTA2, REJA, AZUL = "#191919", "#666666", "#E6EAE8", "#257de0"
COLOR_CAT = dict(zip(sv.CATEGORIAS, ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]))
# estado: (icono, color de st.badge, fondo en tablas)
ESTADOS = {"Sin stock": ("⛔", "red", "#FBE3E3"), "Crítico": ("🔴", "red", "#FBE3E3"), "Pedir ya": ("🟠", "orange", "#FDECD9"),
           "Compra en camino": ("🚚", "blue", "#E3EFFC"), "Sin historial": ("⚪", "gray", ""), "Normal": ("🟢", "green", ""),
           "Vencido": ("⛔", "red", "#FBE3E3"), "Por vencer": ("🟠", "orange", "#FDECD9"), "No se usará a tiempo": ("🟡", "yellow", "#FFF6DB")}
PEDIDO = {"Pendiente": ("⏳", "orange"), "Aprobado": ("✅", "blue"), "Parcial": ("🟡", "yellow"), "Despachado": ("📦", "violet"),
          "Recibido": ("🟢", "green"), "Rechazado": ("❌", "red"), "Anulado": ("⚪", "gray")}


@st.cache_resource(show_spinner="Abriendo la base de datos…")
def _motor(url):
    return db.crear_motor(url)


def motor():
    url = os.environ.get("DATABASE_URL")
    if not url:
        try:
            url = st.secrets.get("DATABASE_URL")
        except FileNotFoundError:
            url = None
    return _motor(url)


@st.cache_data(ttl=20, show_spinner="Leyendo el almacén…")
def leer():
    d = datos.leer(motor())
    cf = d["config"]
    d["par"] = dict(ventana=int(cf.get("ventana", 90)), servicio={"Vital": float(cf.get("servicio_vital", .98)), "Esencial": float(cf.get("servicio", .95)),
                                                                          "Deseable": float(cf.get("servicio_deseable", .90))},
                    revision=int(cf.get("revision", 15)), aviso=int(cf.get("aviso", 60)))
    p = d["par"]
    d["hoy"] = pd.Timestamp(db.ahora().date())
    d["sit"] = calculo.situacion(d["mats"], d["lotes"], d["movs"], d["compras"], d["items_ap"], d["hoy"], p["ventana"], p["servicio"], p["revision"])
    d["venc"] = (calculo.vencimientos(d["lotes"], d["sit"], d["hoy"], p["aviso"]) if len(d["sit"]) else calculo.vencimientos(
        d["lotes"].iloc[0:0], pd.DataFrame(columns=["material_id", "consumo_dia"]), d["hoy"]))
    d["conteo"] = calculo.plan_conteo(d["mats"], d["lotes"], d["conteos"], d["movs"], d["hoy"])
    d["polv"] = calculo.polvorines(d["almacenes"], d["mats"], d["lotes"])
    d["demo"] = cf.get("demo") == "1"
    return d


@st.cache_data(ttl=10, show_spinner=False)
def leer_eq():
    return eq.leer(motor())


def hacer(fn, *a, ok="Listo", **k):
    """Ejecuta una operación; muestra el error de regla o confirma y recarga."""
    try:
        r = fn(motor(), st.session_state.uid, *a, **k)
    except sv.ErrorRegla as e:
        st.error(str(e), icon=":material/block:")
        leer.clear()
        leer_eq.clear()
        return False
    st.session_state.flash = ok.format(r) if isinstance(r, (str, float, int)) else ok
    leer.clear()
    leer_eq.clear()
    st.rerun()


EQUIPO = {"Operando": ("🟢", "green", "#1F8A4C"), "Demora": ("🟡", "yellow", "#E0A100"), "Stand-by": ("⚪", "gray", "#A7ADA9"),
          "Mantenimiento": ("🔧", "blue", "#257DE0"), "Falla": ("🔴", "red", "#C93434")}


def pct(x, dec=0):
    return "–" if x is None or x != x else f"{x:.{dec}%}"


def rol():
    return st.session_state.rol


def n(x, dec=None):
    """Formato peruano: coma de miles y punto decimal."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    if dec is None:
        dec = 0 if abs(x - round(x)) < 1e-6 or abs(x) >= 100 else 1
    return f"{x:,.{dec}f}"


def u(cant, unidad):
    """Cantidad con su unidad en singular o plural: 1 pieza, 3 piezas, 2 galones."""
    pl = {"galón": "galones", "par": "pares", "kg": "kg", "m": "m", "m²": "m²"}.get(unidad, unidad + "s")
    return f"{n(cant)} {unidad if cant == 1 else pl}"


def dias(x):
    return "Sin consumo" if math.isinf(x) else "0 días" if x == 0 else f"{x:,.0f} días" if x >= 10 else f"{x:.1f} días"


def badge(e, tabla=None):
    i, c = (tabla or ESTADOS)[e][:2]
    st.badge(e, icon=i, color=c)


def con_icono(e, tabla=None):
    return f"{(tabla or ESTADOS)[e][0]} {e}"


def pintar(df, col="Estado"):
    fondo = {con_icono(k): v[2] for k, v in ESTADOS.items() if v[2]}
    return df.style.map(lambda v: f"background-color:{fondo[v]}" if v in fondo else "", subset=[col])


def paso(m):
    """Piezas, cartuchos, pares y kits van en enteros."""
    return 1.0 if m.unidad in ("pieza", "cartucho", "par", "kit") else 0.5


def fig_base(f, alto=320, leyenda=False):
    f.update_layout(height=alto, margin=dict(l=8, r=16, t=28 if leyenda else 8, b=8), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                    font=dict(family='"Source Sans", "Source Sans Pro", sans-serif' , size=13, color=TINTA), showlegend=leyenda, dragmode=False,
                    legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title=None, font=dict(size=12)),
                    hoverlabel=dict(bgcolor="white", font_color=TINTA, bordercolor=REJA), separators=".,")
    f.update_xaxes(gridcolor=REJA, zeroline=False, linecolor=REJA, title_font_color=TINTA2, tickfont_color=TINTA2)
    f.update_yaxes(gridcolor=REJA, zeroline=False, title_font_color=TINTA2, tickfont_color=TINTA2)
    return f


def grafico(f, key):
    st.plotly_chart(f, width="stretch", key=key, config={"displayModeBar": False, "locale": "es"})
