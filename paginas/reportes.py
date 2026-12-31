import pandas as pd
import streamlit as st
from almacen import reportes as rp
from paginas import comun as c

d = c.leer()
hoy = d["hoy"]
sim = "DATOS SIMULADOS. " if d["demo"] else ""
XL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MES = "Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre".split()
st.title("Reportes")


def bloque(titulo, texto, key, arma, nombre):
    if st.button("Preparar Excel", key=key + "p"):
        with st.spinner("Armando el archivo…"):
            st.session_state[key] = (nombre, arma())
    if key in st.session_state and st.session_state[key][0] == nombre:
        st.download_button(f"Descargar {nombre}", st.session_state[key][1], nombre, XL, icon=":material/download:", type="primary", key=key + "d")


with st.container(border=True):
    st.subheader("Registro mensual de polvorines")
    st.write("Ingresos, egresos y saldo de cada día, por polvorín y material.")
    ms = [hoy.replace(day=1) - pd.DateOffset(months=i) for i in range(12)]
    m = st.selectbox("Mes", ms, format_func=lambda x: f"{MES[x.month - 1]} {x.year}", index=1)
    t = rp.registro_polvorines(d, m.year, m.month)
    if t.empty:
        st.info("Sin explosivos ni accesorios en ese mes.")
    else:
        st.dataframe(t, hide_index=True, width="stretch", height=280, column_config={"Fecha": st.column_config.DateColumn(format="DD/MM/YYYY")})
        bloque("", "", "pol", lambda: rp.excel({x[:31]: g.drop(columns="Polvorín") for x, g in t.groupby("Polvorín")}, sim + "Borrador interno: no es el formato oficial de SUCAMEC."), f"polvorines_{m:%Y-%m}.xlsx")
    st.caption("La directiva de SUCAMEC (Res. 123-2020) pide remitir este registro en los primeros diez días hábiles de cada mes, con los formatos de sus anexos. "
               "Este Excel reúne los datos, pero **no es el formato oficial**: confirma los campos y la vigencia de la norma antes de presentarlo.")
with st.container(border=True):
    st.subheader("Kardex valorizado")
    a, b = st.columns(2)
    i = a.date_input("Desde", (hoy - pd.Timedelta(days=30)).date(), format="DD/MM/YYYY")
    f = b.date_input("Hasta", hoy.date(), format="DD/MM/YYYY")
    if i > f:
        st.error("La fecha inicial es posterior a la final.")
    else:
        bloque("", "", "kar", lambda: rp.excel({"Kardex": rp.kardex(d, None, i, f)}, sim + "Salidas a costo promedio ponderado.") , f"kardex_{i:%Y%m%d}_{f:%Y%m%d}.xlsx")
with st.container(border=True):
    st.subheader("Inventario y alertas")
    st.write("Stock, cobertura, punto de pedido y compra sugerida de hoy, con el detalle de lotes.")

    def inv():
        s = d["sit"].drop(columns=["material_id"]).replace([float("inf")], None)
        s["plazo_real"] = s.plazo_real.map({True: "Medido", False: "Catálogo"})
        num = s.select_dtypes("float").columns
        s[num] = s[num].round(2)
        s.columns = ["Código", "Material", "Categoría", "Unidad", "Criticidad", "Proveedor", "Costo US$", "Stock vigente", "Vencido", "Comprometido", "En camino", "Próxima llegada", "Consumo diario", "Cobertura (días)",
                     "Plazo (días)", "Desv. plazo", "Origen del plazo", "Nivel de servicio", "Stock de seguridad", "Punto de pedido", "Método", "Estado", "Compra sugerida"]
        l = d["lotes"].merge(d["mats"][["id", "codigo", "nombre", "unidad"]].rename(columns=dict(id="material_id")), on="material_id")
        return rp.excel({"Inventario": s, "Lotes": l[["codigo", "nombre", "lote", "vencimiento", "stock", "unidad"]].rename(columns=str.capitalize)}, (sim + f"Al {hoy:%d/%m/%Y}"))
    bloque("", "", "inv", inv, f"inventario_{hoy:%Y%m%d}.xlsx")
