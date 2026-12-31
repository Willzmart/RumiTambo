"""Consumo, punto de pedido, alertas y clasificación. Solo cálculo: no escribe en la base."""
import math
from datetime import timedelta
from statistics import NormalDist
import numpy as np
import pandas as pd

ORDEN = ["Sin stock", "Crítico", "Pedir ya", "Compra en camino", "Sin historial", "Normal"]
MIN_DIAS, MIN_RECEP, ADI_CORTE = 14, 4, 1.32


def consumo_diario(movs, hoy, ventana=90):
    """Matriz día × material con consumo neto (salidas menos devoluciones), con los días sin consumo en cero.
    La devolución se descuenta el día en que salió el material. Los ajustes no cuentan. Hoy no entra: está incompleto."""
    dias = pd.date_range(pd.Timestamp(hoy) - pd.Timedelta(days=ventana), pd.Timestamp(hoy) - pd.Timedelta(days=1))
    x = movs[movs.tipo.isin(["SALIDA", "DEVOLUCION"])]
    if x.empty:
        return pd.DataFrame(index=dias)
    f = movs.set_index("id").fecha
    dia = x.ref_id.map(f).fillna(x.fecha) if x.ref_id.notna().any() else x.fecha
    t = (-x.cantidad).groupby([pd.to_datetime(dia).dt.normalize(), x.material_id]).sum().unstack(fill_value=0)
    return t.reindex(dias, fill_value=0.0).fillna(0.0)


def _plazo_simulado(x, L, sL, g, n=4000):
    """Consumo total durante el plazo, simulado con el método de Willemain et al. (2004): una cadena de Markov decide qué días
    hay consumo, a partir del último día observado, y la cantidad sale del historial con una variación (jitter).
    Dos cambios frente al paper: la variación se redondea sin sesgo y solo se aplica desde 5 unidades,
    porque en repuestos que salen de uno en uno inflaba la compra. El plazo también se simula."""
    con = x > 0
    a, b = con[:-1], con[1:]
    base = con.mean()
    p1 = (a & b).sum() / a.sum() if a.any() else base       # hubo consumo ayer
    p0 = (~a & b).sum() / (~a).sum() if (~a).any() else base  # no hubo
    dias = np.maximum(1, np.rint(g.normal(L, sL, n))).astype(int) if sL > 0 else np.full(n, max(1, math.ceil(L)))
    est, tot, pos = np.full(n, con[-1]), np.zeros(n), x[con]
    for k in range(dias.max()):
        est = g.random(n) < np.where(est, p1, p0)
        v = g.choice(pos, n)
        j = np.rint(v + g.standard_normal(n) * np.sqrt(v))
        tot += np.where(est & (k < dias), np.where((v >= 5) & (j > 0), j, v), 0.0)
    return tot


def punto_pedido(serie, L, sL, servicio, semilla=7):
    """Devuelve (punto de pedido, stock de seguridad, método).
    Consumo regular: d·L + z·√(L·σd² + d²·σL²). Esporádico (ADI > 1,32): percentil del consumo simulado en el plazo."""
    x = np.asarray(serie, float)
    d, s = x.mean(), x.std(ddof=1) if len(x) > 1 else 0.0
    if d <= 0:
        return 0.0, 0.0, "Sin consumo"
    if len(x) / (x > 0).sum() > ADI_CORTE:
        r = max(float(np.quantile(_plazo_simulado(x, L, sL, np.random.default_rng(semilla)), servicio)), d * L)
        return r, r - d * L, "Esporádico"
    ss = NormalDist().inv_cdf(servicio) * math.sqrt(L * s * s + d * d * sL * sL)
    return d * L + ss, ss, "Regular"


def plazos_reales(compras):
    r = compras[compras.fecha_recepcion.notna()]
    if r.empty:
        return pd.DataFrame(columns=["n", "media", "desv"])
    dias = (pd.to_datetime(r.fecha_recepcion) - pd.to_datetime(r.fecha)).dt.total_seconds() / 86400
    return dias.groupby(r.material_id).agg(n="count", media="mean", desv="std")


def situacion(mats, lotes, movs, compras, items_ap, hoy, ventana=90, servicio=0.95, revision=15):
    # servicio: un valor para todos o {criticidad: valor}
    """Una fila por material activo, con stock, cobertura, punto de pedido, estado y compra sugerida."""
    hoy = pd.Timestamp(hoy)
    cons, pr = consumo_diario(movs, hoy, ventana), plazos_reales(compras)
    primero = pd.to_datetime(movs.groupby("material_id").fecha.min()).dt.normalize() if len(movs) else pd.Series(dtype="datetime64[ns]")
    v = pd.to_datetime(lotes.vencimiento)
    vig = lotes[v.isna() | (v >= hoy)].groupby("material_id").stock.sum()
    ven = lotes[v < hoy].groupby("material_id").stock.sum()
    cam = compras[compras.estado == "En camino"].assign(p=lambda d: d.cantidad - d.recibida)
    comp = (items_ap.aprobada - items_ap.despachada).groupby(items_ap.material_id).sum() if len(items_ap) else {}
    filas = []
    for m in mats[mats.activo.astype(bool)].itertuples():
        st, com = float(vig.get(m.id, 0)), float(comp.get(m.id, 0))
        k = cam[cam.material_id == m.id]
        tr = float(k.p.sum())
        serie = cons[m.id] if m.id in cons else pd.Series(0.0, index=cons.index)
        if m.id in primero.index:
            serie = serie[serie.index >= primero[m.id]]
        n = len(serie) if m.id in primero.index else 0
        z = servicio[m.criticidad] if isinstance(servicio, dict) else servicio
        L, sL, real = m.plazo_dias, m.plazo_desv, False
        if m.id in pr.index and pr.n[m.id] >= MIN_RECEP:
            L, sL, real = float(pr.media[m.id]), float(pr.desv[m.id]), True
        d = float(serie.mean()) if n else 0.0
        if n >= MIN_DIAS:
            r, ss, met = punto_pedido(serie, L, sL, z)
        else:
            r, ss, met = 0.0, 0.0, "Sin historial"
        rop, libre = max(r, m.stock_min), max(st - com, 0.0)
        pos = st - com + tr
        cob = libre / d if d > 0 else math.inf
        prox = pd.to_datetime(k.fecha_esperada).min() if len(k) else pd.NaT
        # una compra atrasada llega, en el mejor de los casos, mañana
        espera = max((prox - hoy).days, 1) if len(k) else None
        usa = d > 0 or m.stock_min > 0
        if st <= 1e-6 and usa:
            e = "Sin stock"
        elif usa and (cob < (espera or L) or libre < m.stock_min):  # se acaba antes de que pueda llegar la reposición
            e = "Crítico"
        elif usa and pos <= rop:
            e = "Pedir ya"
        elif usa and libre <= rop:
            e = "Compra en camino"
        elif met == "Sin historial" and not m.stock_min:
            e = "Sin historial"
        else:
            e = "Normal"
        sug = 0.0
        if usa and pos <= rop:
            sug = math.ceil(round(max(rop + d * revision - pos, m.multiplo) / m.multiplo, 6)) * m.multiplo
        filas.append(dict(material_id=m.id, codigo=m.codigo, nombre=m.nombre, categoria=m.categoria, unidad=m.unidad,
                          criticidad=m.criticidad, proveedor=m.proveedor, costo=m.costo, stock=st, vencido=float(ven.get(m.id, 0)),
                          comprometido=com, en_camino=tr, llega=prox, consumo_dia=d, cobertura=cob, plazo=L, plazo_desv=sL,
                          plazo_real=real, servicio=z, seguridad=ss, punto_pedido=rop, metodo=met, estado=e, sugerido=sug))
    s = pd.DataFrame(filas)
    if len(s):
        s["_o"] = s.estado.map(ORDEN.index)
        s = s.sort_values(["_o", "cobertura"]).drop(columns="_o").reset_index(drop=True)
    return s


def vencimientos(lotes, sit, hoy, aviso=60):
    """Lotes vencidos, por vencer, o que no se llegarán a usar al ritmo actual (se consume primero lo que vence antes)."""
    hoy, out = pd.Timestamp(hoy), []
    d = sit.set_index("material_id").consumo_dia
    l = lotes[lotes.vencimiento.notna()].copy()
    l["vencimiento"] = pd.to_datetime(l.vencimiento)
    for mid, g in l.sort_values("vencimiento").groupby("material_id"):
        ac, uso = 0.0, float(d.get(mid, 0))
        for r in g.itertuples():
            dias = (r.vencimiento - hoy).days
            if dias < 0:
                e, sob = "Vencido", r.stock
            else:
                sob = min(r.stock, max(0.0, ac + r.stock - uso * (dias + 1)))
                ac += r.stock - sob
                e = "Por vencer" if dias <= aviso else "No se usará a tiempo" if sob > 0.05 * r.stock and dias <= 365 else None
            if e:
                out.append(dict(material_id=mid, lote=r.lote, vencimiento=r.vencimiento, dias=dias, stock=r.stock, sobrante=sob, estado=e))
    return pd.DataFrame(out, columns=["material_id", "lote", "vencimiento", "dias", "stock", "sobrante", "estado"])


def abc(valor):
    """A: hasta 80 % del gasto acumulado; B: hasta 95 %; C: el resto."""
    v = valor[valor > 0].sort_values(ascending=False)
    ac = v.cumsum() / v.sum()
    antes = ac.shift(fill_value=0)
    return pd.DataFrame(dict(gasto=v, acumulado=ac, clase=np.where(antes < .8, "A", np.where(antes < .95, "B", "C"))))


# Criterios, categorías y pesos de Muniz et al. (2021), tablas 2 y 3 y figuras 3 a 6, para una gran minera.
CRITERIOS = [  # nombre, peso del grupo, peso dentro del grupo, (vital, esencial, deseable)
    ("Daño al ambiente o a la seguridad interna", .58, .03, ("Irreparable", "Reparable", "Ninguno")),
    ("Riesgo de accidente si falta", .58, .08, ("Puede causar una muerte", "Lesiones graves", "Lesiones leves")),
    ("Parada de producción", .58, .32, ("Más de 50 h", "Hasta 50 h", "Ninguna")),
    ("Disponibilidad que necesita el equipo", .58, .16, ("Más de 95 %", "90 a 95 %", "Menos de 90 %")),
    ("Pérdida de calidad del producto", .58, .08, ("Más de 5 %", "Hasta 5 %", "Ninguna")),
    ("Cómo queda el equipo sin la pieza", .58, .32, ("No funciona", "Con restricciones", "Normal")),
    ("Alternativas para seguir produciendo", .58, .02, ("Ninguna", "Una", "Más de una")),
    ("Producción que restringe el equipo", .31, .24, ("Más de 10 %", "Hasta 10 %", "Nada")),
    ("Diseño de la pieza", .31, .09, ("Propio de la empresa", "Del proveedor", "Estándar, sin plano")),
    ("Falla de la pieza", .31, .67, ("Impredecible", "Predecible", "No hace falta predecirla")),
    ("Tiempo de trámite de compra", .11, .09, ("Más de 45 días", "15 a 45 días", "Menos de 15 días")),
    ("Plazo de entrega", .11, .25, ("4 meses o más", "1 a 4 meses", "Hasta 1 mes")),
    ("Precio", .11, .09, ("Más de US$ 25,000", "US$ 1,000 a 25,000", "Menos de US$ 1,000")),
    ("Proveedores posibles", .11, .56, ("Solo uno", "2 a 5", "Más de 5"))]
PESO_VED = {"V": .57, "E": .29, "D": .14}


def criticidad(letras):
    """Puntaje de criticidad y clase. letras: una V, E o D por criterio.
    El paper da el puntaje, no los cortes: aquí se parte a la mitad entre «todo V», «todo E» y «todo D»."""
    p = sum(g * w * PESO_VED[l] for (_, g, w, _), l in zip(CRITERIOS, letras, strict=True))
    base = sum(g * w for _, g, w, _ in CRITERIOS)
    return p, "Vital" if p >= base * (.57 + .29) / 2 else "Esencial" if p >= base * (.29 + .14) / 2 else "Deseable"


CADA = {"A": 30, "B": 90, "C": 180}


def plan_conteo(mats, lotes, conteos, movs, hoy, ventana=180):
    """Lotes que toca contar. Explosivos, accesorios y clase A cada 30 días; B cada 90; C cada 180 (criterio de la app)."""
    hoy = pd.Timestamp(hoy)
    x = movs[(movs.tipo == "SALIDA") & (movs.fecha >= hoy - pd.Timedelta(days=ventana))]
    cl = abc((-x.cantidad * x.costo_unit).groupby(x.material_id).sum()).clase if len(x) else {}
    q = mats.set_index("id")
    ult = conteos.groupby(["material_id", "lote"]).fecha.max() if len(conteos) else {}
    ent = movs.groupby(["material_id", "lote"]).fecha.min()
    out = []
    for l in lotes.itertuples():
        ctl = q.clase[l.material_id] != "General"
        k = "A" if ctl else cl.get(l.material_id, "C")
        u = ult.get((l.material_id, l.lote))
        toca = (u if u is not None else ent[(l.material_id, l.lote)]).normalize() + pd.Timedelta(days=CADA[k])
        out.append(dict(material_id=l.material_id, lote=l.lote, stock=l.stock, clase=k, ultimo=u if u is not None else pd.NaT, toca=toca, atraso=(hoy - toca).days))
    return pd.DataFrame(out, columns=["material_id", "lote", "stock", "clase", "ultimo", "toca", "atraso"]).sort_values("atraso", ascending=False)


def polvorines(almacenes, mats, lotes):
    """Kilos de explosivo guardados en cada polvorín frente a su capacidad autorizada."""
    m = mats.set_index("id")
    k = lotes.assign(kg=lotes.stock * lotes.material_id.map(m.kg_por_unidad).fillna(0), a=lotes.material_id.map(m.almacen_id)).groupby("a").kg.sum()
    z = almacenes[almacenes.capacidad_kg.fillna(0) > 0]
    return pd.DataFrame([dict(id=x.id, nombre=x.nombre, kg=float(k.get(x.id, 0)), capacidad=x.capacidad_kg) for x in z.itertuples()], columns=["id", "nombre", "kg", "capacidad"])
