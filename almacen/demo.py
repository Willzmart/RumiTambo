"""Datos SIMULADOS para probar la app. Precios, consumos, plazos y nombres son inventados."""
import math
from datetime import datetime, time, timedelta
import numpy as np
from sqlalchemy import insert, select
from .db import (ahora, almacenes, compras, config, conteos, equipo_ciclos, equipo_estados, equipos, eventos, items, labores, materiales, movimientos, pedidos, usuarios)
from .servicios import crear_base, hash_pin

PIN = "rumi2027"
USUARIOS = [("jefe", "Jefe de logística (demo)", "jefe"), ("almacen", "Almacenero (demo)", "almacenero"),
            ("supervisor", "Supervisor de mina (demo)", "supervisor"), ("mina", "Solicitante de mina (demo)", "solicitante"), ("operador", "Operador de equipo (demo)", "operador")]
LABORES = [("GAL-450-E", "Galería 450 Este"), ("GAL-450-W", "Galería 450 Oeste"), ("TJ-806", "Tajeo 806"), ("TJ-814", "Tajeo 814"),
           ("CX-430-N", "Crucero 430 Norte"), ("CH-756", "Chimenea 756"), ("RP-120", "Rampa 120")]
# codigo, nombre, categoría, clase, unidad, kg/u, US$, proveedor, plazo, desv, mínimo, múltiplo, criticidad, uso/disparo, vida (días)
_V, _S, _P, _R = "Accesorios de voladura", "Sostenimiento", "Perforación", "Repuestos y servicios"
MATS = [
    ("EXP-001", "Emulsión encartuchada 1000, 1 1/8 × 8 in", "Explosivos", "Explosivo", "cartucho", .13, .48, "Proveedor A", 12, 3, 0, 192, "Vital", 95, 365),
    ("EXP-002", "Emulsión encartuchada 3000, 1 1/8 × 8 in", "Explosivos", "Explosivo", "cartucho", .13, .55, "Proveedor A", 12, 3, 0, 192, "Vital", 70, 365),
    ("EXP-003", "Emulsión encartuchada 500, 7/8 × 7 in", "Explosivos", "Explosivo", "cartucho", .08, .40, "Proveedor A", 12, 3, 0, 300, "Esencial", 22, 365),
    ("ACC-001", "Conector con mecha armada, 7 ft", _V, "Accesorio", "pieza", None, 1.15, "Proveedor A", 12, 3, 0, 150, "Vital", 34, 540),
    ("ACC-002", "Mecha rápida", _V, "Accesorio", "m", None, .62, "Proveedor A", 12, 3, 0, 100, "Vital", 13, 540),
    ("ACC-003", "Detonador no eléctrico, 4.2 m", _V, "Accesorio", "pieza", None, 2.35, "Proveedor B", 15, 4, 0, 90, "Vital", 9, 540),
    ("ACC-004", "Cordón detonante 5P", _V, "Accesorio", "m", None, .38, "Proveedor B", 15, 4, 0, 500, "Esencial", 6, 720),
    ("SOS-001", "Split set 5 ft con placa", _S, "General", "pieza", None, 6.8, "Proveedor C", 9, 2, 0, 50, "Vital", 7, None),
    ("SOS-002", "Split set 7 ft con placa", _S, "General", "pieza", None, 8.4, "Proveedor C", 9, 2, 0, 50, "Esencial", 3, None),
    ("SOS-003", "Malla electrosoldada 4 × 4 in", _S, "General", "m²", None, 3.9, "Proveedor C", 9, 2, 0, 50, "Vital", 9, None),
    ("SOS-004", "Barra helicoidal 7 ft", _S, "General", "pieza", None, 9.5, "Proveedor C", 14, 4, 0, 25, "Esencial", 1.6, None),
    ("SOS-005", "Cartucho de resina 28 × 305 mm", _S, "General", "pieza", None, 1.3, "Proveedor C", 14, 4, 0, 100, "Esencial", 5, 270),
    ("SOS-006", "Puntal de eucalipto 8 in × 3 m", _S, "General", "pieza", None, 14, "Proveedor D", 6, 2, 0, 10, "Esencial", 1.1, None),
    ("PER-001", "Barreno integral 6 ft", _P, "General", "pieza", None, 78, "Proveedor E", 18, 5, 2, 2, "Vital", .12, None),
    ("PER-002", "Barreno integral 4 ft", _P, "General", "pieza", None, 66, "Proveedor E", 18, 5, 2, 2, "Esencial", .10, None),
    ("PER-003", "Broca de botones 36 mm", _P, "General", "pieza", None, 31, "Proveedor E", 18, 5, 0, 5, "Esencial", .22, None),
    ("PER-004", "Aceite para perforadora", _P, "General", "galón", None, 13.5, "Proveedor E", 8, 2, 0, 5, "Esencial", .9, None),
    ("EPP-001", "Respirador, filtro P100", "EPP", "General", "par", None, 9.2, "Proveedor F", 7, 2, 0, 10, "Vital", .8, 1000),
    ("EPP-002", "Guantes de cuero", "EPP", "General", "par", None, 4.6, "Proveedor F", 7, 2, 0, 12, "Esencial", 1, None),
    ("EPP-003", "Tapón auditivo", "EPP", "General", "par", None, .9, "Proveedor F", 7, 2, 0, 50, "Esencial", 2.5, None),
    ("REP-001", "Kit de reparación de jackleg", _R, "General", "kit", None, 165, "Proveedor E", 25, 7, 2, 1, "Vital", .02, None),
    ("REP-002", "Bomba neumática de diafragma 2 in", _R, "General", "pieza", None, 1450, "Proveedor G", 45, 10, 1, 1, "Vital", 0, None),
    ("REP-003", "Manguera de aire 1 in", _R, "General", "m", None, 4.9, "Proveedor G", 10, 3, 0, 30, "Esencial", 1.4, None),
]


def cargar_demo(m, dias=180, semilla=42):
    crear_base(m)
    g, hoy = np.random.default_rng(semilla), ahora().date()
    ini = hoy - timedelta(days=dias)
    with m.begin() as c:
        alm = {r.clase: r.id for r in c.execute(select(almacenes))}
        c.execute(insert(usuarios), [dict(usuario=u, nombre=n, rol=r, pin_hash=hash_pin(PIN), activo=True, intentos=0) for u, n, r in USUARIOS])
        c.execute(insert(labores), [dict(codigo=a, nombre=b, activo=True) for a, b in LABORES])
        cols = "codigo nombre categoria clase unidad kg_por_unidad costo proveedor plazo_dias plazo_desv stock_min multiplo criticidad".split()
        c.execute(insert(materiales), [dict(zip(cols, x), almacen_id=alm[x[3]], activo=True) for x in MATS])
        c.execute(insert(config), [dict(clave="demo", valor="1"), dict(clave="unidad", valor="Mina de demostración")])
        U = {r.usuario: r.id for r in c.execute(select(usuarios))}
        LB = {r.codigo: r.id for r in c.execute(select(labores))}
        MT = {r.codigo: r._mapping for r in c.execute(select(materiales))}
        uso, vida = {x[0]: x[13] for x in MATS}, {x[0]: x[14] for x in MATS}
        lot, movs, peds, its, evs, comps, n = {k: [] for k in MT}, [], [], [], [], [], dict(m=0, i=0, l=0)

        def mov(f, tipo, cod, l, q, **k):
            n["m"] += 1
            base = dict(labor_id=None, item_id=None, compra_id=None, ref_id=None, receptor=None, documento=None, nota=None)
            movs.append({**base, **dict(id=n["m"], fecha=f, tipo=tipo, material_id=MT[cod]["id"], lote=l["lote"], vencimiento=l["venc"],
                                        cantidad=float(q), costo_unit=MT[cod]["costo"]), **k})
            return n["m"]

        def entra(f, cod, q, **k):
            n["l"] += 1
            v = vida[cod]
            l = dict(lote=f"L{n['l']:04d}", venc=f.date() + timedelta(days=int(v * g.uniform(.75, .95))) if v else None, q=q)
            lot[cod].append(l)
            mov(f, "INGRESO", cod, l, q, usuario_id=U["almacen"], documento=f"GR-{n['l']:05d}", **k)

        rate = {k: 3.2 * v for k, v in uso.items()}
        obj = {}
        for k, x in MT.items():  # política (s, S) de la simulación
            s = max(rate[k] * (x["plazo_dias"] + 2.0 * x["plazo_desv"] + 3), x["stock_min"])
            obj[k] = (s, s + max(rate[k] * 18, x["multiplo"]))
            mu = x["multiplo"]
            entra(datetime.combine(ini, time(7)), k, math.ceil(max(obj[k][1], 1) / mu) * mu, nota="Stock inicial")
        # Situaciones forzadas para ver todas las alertas: día (contando hacia atrás) desde el que ya no se compra
        corte = {"ACC-001": 24, "SOS-001": 14, "EPP-001": 34, "PER-004": 12, "EXP-003": 17, "SOS-003": 9, "EPP-002": 14}

        turno, vuelven = {}, []

        def pedido(d, lab, lineas, estado, hora=None, origen="Manual", disparo=None):
            pid = len(peds) + 1
            turno[d] = turno.get(d, -1) + 1
            f = datetime.combine(d, time(hora or 7, 30)) + timedelta(minutes=95 * turno[d] * (hora is None) + int(g.integers(0, 15)))
            f, hora = min(f, ahora()), f.hour
            ap = estado != "Pendiente"
            peds.append(dict(id=pid, codigo=f"PED-{pid:05d}", fecha=f, labor_id=LB[lab], guardia="Día" if hora < 14 else "Noche",
                             solicitante_id=U["mina"], prioridad="Normal" if g.random() < .85 else "Urgente", fecha_requerida=d, origen=origen,
                             disparo=disparo, estado=estado, aprobador_id=U["supervisor"] if ap else None, nota=None))
            ev = lambda t, u, a, x="": evs.append(dict(pedido_id=pid, usuario_id=U[u], fecha=f + timedelta(minutes=t), accion=a, detalle=x))
            ev(0, "mina", "Creado", f"{len(lineas)} materiales · {origen}")
            if ap:
                ev(20, "supervisor", "Aprobado", "Sin cambios")
            for cod, q, dis in lineas:
                n["i"] += 1
                it = dict(id=n["i"], pedido_id=pid, material_id=MT[cod]["id"], solicitada=float(q), aprobada=float(q) if ap else 0.0,
                          despachada=0.0, devuelta=0.0, diseno=dis)
                its.append(it)
                if estado not in ("Recibido", "Despachado", "Parcial"):
                    continue
                resto, sal = q, []
                for l in lot[cod]:
                    t = min(resto, l["q"]) if not l["venc"] or l["venc"] >= d else 0
                    if t > 0:
                        l["q"] -= t
                        resto -= t
                        sal.append((mov(f + timedelta(minutes=45), "SALIDA", cod, l, -t, labor_id=LB[lab], item_id=n["i"], usuario_id=U["almacen"],
                                        receptor="Personal de mina (demo)", documento=f"V-{pid:05d}"), l, t))
                it["despachada"] = float(q - resto)
                if resto > 0:  # sin stock suficiente: se cerró con lo que había
                    it["aprobada"] = it["despachada"]
                if sal and cod[:3] in ("EXP", "ACC") and g.random() < .18:
                    r, l, t = sal[-1]
                    dv = int(min(t, max(1, round(q * g.uniform(.03, .10)))))
                    it["devuelta"] = float(dv)
                    vuelven.append((cod, l, dv, dict(labor_id=LB[lab], item_id=n["i"], ref_id=r, usuario_id=U["almacen"])))
            if estado in ("Recibido", "Despachado", "Parcial"):
                ev(45, "almacen", "Despachado", "Recibe Personal de mina (demo)")
            if estado == "Recibido":
                ev(90, "mina", "Recibido")

        def disparo(d, lab, k, estado):
            esc = {"CH-756": .45, "RP-120": 1.35, "TJ-806": .8, "TJ-814": .8}.get(lab, 1.0)
            tag, dis, ln = f"{lab}-{d:%d%m%y}", g.random() < .4, []
            for cod in ("EXP-001", "EXP-002", "EXP-003", "ACC-001", "ACC-002", "ACC-003", "ACC-004"):
                if cod in ("ACC-003", "ACC-004") and lab not in ("RP-120", "TJ-806", "TJ-814"):
                    continue
                f = 7 / 3 if cod in ("ACC-003", "ACC-004") else 1
                b = max(1, round(uso[cod] * esc * f))
                ln.append((cod, max(1, round(b * g.normal(1.06, .09))) if dis else max(1, round(b * g.normal(1, .12))), float(b) if dis else None))
            pedido(d, lab, ln, estado, None if estado == "Recibido" else 5, "RumiRurak" if dis else "Manual", tag if dis else None)

        nombres = [a for a, _ in LABORES]
        for j in range(dias):
            d = ini + timedelta(days=j)
            falta = dias - j
            for cod, l, dv, k in vuelven:  # el sobrante vuelve al día siguiente, a primera hora
                l["q"] += dv
                mov(datetime.combine(d, time(6)), "DEVOLUCION", cod, l, dv, **k)
            vuelven.clear()
            for k in comps:
                if k["estado"] == "En camino" and k["_llega"] <= d:
                    entra(datetime.combine(d, time(7)), k["_cod"], k["cantidad"], compra_id=k["id"])
                    k.update(recibida=k["cantidad"], estado="Recibida", fecha_recepcion=datetime.combine(d, time(7)))
            for cod, x in MT.items():
                if falta <= corte.get(cod, 0) or uso[cod] == 0:
                    continue
                st = sum(l["q"] for l in lot[cod] if not l["venc"] or l["venc"] >= d)
                cam = sum(k["cantidad"] for k in comps if k["_cod"] == cod and k["estado"] == "En camino")
                if st + cam <= obj[cod][0]:
                    mu = x["multiplo"]
                    q = math.ceil((obj[cod][1] - st - cam) / mu) * mu
                    L = max(2, round(g.normal(x["plazo_dias"], x["plazo_desv"])))
                    comps.append(dict(id=len(comps) + 1, codigo=f"OC-{len(comps) + 1:05d}", material_id=x["id"], cantidad=float(q), recibida=0.0,
                                      fecha=datetime.combine(d, time(10)), fecha_esperada=d + timedelta(days=int(x["plazo_dias"])), fecha_recepcion=None,
                                      proveedor=x["proveedor"], costo=x["costo"], estado="En camino", usuario_id=U["jefe"], _cod=cod,
                                      _llega=d + timedelta(days=L)))
            if d.weekday() == 6 and g.random() < .7:
                continue  # casi todos los domingos sin disparos
            for k, lab in enumerate(g.choice(nombres, int(g.integers(2, 6)), replace=False)):
                disparo(d, str(lab), k, "Recibido")
            for lab in g.choice(nombres, 2, replace=False):
                ln = [(cod, int(q), None) for cod in uso if cod[:3] not in ("EXP", "ACC") for q in [g.poisson(rate[cod] / 2 * 7 / 6)] if q > 0]
                if ln:
                    pedido(d, str(lab), ln, "Recibido")
        for cod, l, dv, k in vuelven:
            mov(datetime.combine(hoy - timedelta(days=1), time(23)), "DEVOLUCION", cod, l, dv, **k)
        # Pedidos abiertos
        disparo(hoy, "GAL-450-E", 0, "Pendiente")
        pedido(hoy, "TJ-806", [("SOS-001", 12, None), ("SOS-003", 18, None)], "Pendiente", 6)
        disparo(hoy - timedelta(days=1), "TJ-814", 0, "Aprobado")
        pedido(hoy, "RP-120", [("PER-004", 2, None), ("EPP-002", 6, None)], "Aprobado", 6)
        # Lote de resina que vence pronto y un accesorio vencido
        for cod, dv, q in (("SOS-005", 20, 260), ("ACC-004", -9, 120)):
            l = dict(lote=f"L-ANT-{cod[-1]}", venc=hoy + timedelta(days=dv), q=q)
            mov(datetime.combine(ini, time(7, 5)), "INGRESO", cod, l, q, usuario_id=U["almacen"], documento="GR-ANT", nota="Stock inicial")
        for t, filas in ((pedidos, peds), (items, its), (eventos, evs), (compras, [{a: b for a, b in k.items() if a[0] != "_"} for k in comps]),
                         (movimientos, sorted(movs, key=lambda r: r["id"]))):
            for a in range(0, len(filas), 1000):
                c.execute(insert(t), filas[a:a + 1000])
        _equipos(c, g, U, LB)
        ids = [r.id for r in c.execute(select(almacenes).where(almacenes.c.clase == "Explosivo"))]
        c.execute(almacenes.update().where(almacenes.c.id.in_(ids)).values(capacidad_kg=2500))
        for cod, v in (("REP-002", "EDVVEVEVEVEEEE"), ("EPP-003", "DEDDDDDDDDDDDD")):
            c.execute(materiales.update().where(materiales.c.codigo == cod).values(criterios=v))
        # Conteos: se reparten en los últimos 45 días; varios quedan atrasados
        filas = [dict(fecha=datetime.combine(hoy - timedelta(days=int(g.integers(3, 45))), time(15)), material_id=MT[k]["id"], lote=l["lote"],
                      sistema=float(l["q"]), contado=float(l["q"]), usuario_id=U["almacen"]) for k, ls in lot.items() for l in ls if l["q"] > 0 and g.random() < .7]
        c.execute(insert(conteos), filas)
        if m.dialect.name == "postgresql":  # los id se pusieron a mano: se adelanta el contador
            for t in ("pedidos", "pedido_items", "compras", "movimientos", "equipos"):
                c.exec_driver_sql(f"SELECT setval(pg_get_serial_sequence('{t}','id'), (SELECT max(id) FROM {t}))")


# codigo, tipo, modelo, producción por ciclo, nominal por hora, minutos por ciclo, horas entre fallas, horas de reparación, demora
EQUIPOS = [("JL-01", "Jackleg", None, 1.6, 22, 5.0, 40, 2.0, .16), ("JL-02", "Jackleg", None, 1.6, 22, 5.2, 40, 2.0, .18), ("JL-03", "Jackleg", None, 1.6, 22, 5.6, 28, 3.0, .24),
           ("SC-01", "Scooptram", "2.2 yd³", 2.9, 45, 4.4, 35, 3.0, .15), ("SC-02", "Scooptram", "2.2 yd³", 2.9, 45, 5.0, 20, 5.0, .20),
           ("DU-01", "Camión de bajo perfil", "10 t", 9.5, 26, 24, 45, 3.0, .20), ("DU-02", "Camión de bajo perfil", "10 t", 9.5, 26, 25, 45, 3.0, .22),
           ("EX-01", "Pala o excavadora", "2.4 m³", 27, 330, 5.2, 60, 3.5, .15), ("VQ-01", "Camión o volquete", "15 m³", 27, 75, 24, 60, 3.0, .15),
           ("VQ-02", "Camión o volquete", "15 m³", 27, 75, 24, 60, 3.0, .15), ("VQ-03", "Camión o volquete", "15 m³", 27, 75, 26, 30, 4.0, .18),
           ("PS-01", "Perforadora de superficie", "3 1/2 in", 6.5, 28, 15, 50, 3.0, .16)]


def _equipos(c, g, U, LB, dias=30):
    from .equipos import MOTIVOS
    c.execute(insert(equipos), [dict(codigo=a, tipo=b, modelo=k, capacidad=q, nominal=nm, activo=True) for a, b, k, q, nm, *_ in EQUIPOS])
    ids, fin = {r.codigo: r.id for r in c.execute(select(equipos))}, ahora()
    lab, est, cic = [LB[k] for k in ("GAL-450-E", "TJ-806", "TJ-814", "GAL-450-W")], [], []
    for cod, tipo, _, q, _, mc, mtbf, mttr, dem in EQUIPOS:
        t, falla, listo = datetime.combine(fin.date() - timedelta(days=dias), time(7)), g.exponential(mtbf), False
        while not listo:
            turno, lb = t + timedelta(hours=10), lab[int(g.integers(0, 4))] if cod[:2] in ("JL", "SC", "DU") else None
            while not listo and t < turno:
                u = g.random()
                if falla <= 0:
                    e, mo, h = "Falla", "Espera de repuesto" if g.random() < .25 else MOTIVOS["Falla"][int(g.integers(0, 4))], g.gamma(2, mttr / 2)
                    falla = g.exponential(mtbf)
                elif u < dem + .12:
                    e, mo, h = "Demora", MOTIVOS["Demora"][int(g.choice(6, p=[.25, .15, .2, .15, .15, .1]))], g.uniform(.2, .9)
                elif u < dem + .17:
                    e, mo, h = "Stand-by", MOTIVOS["Stand-by"][int(g.integers(0, 2))], g.uniform(.3, 1.5)
                elif u < dem + .20:
                    e, mo, h = "Mantenimiento", "Programado", g.uniform(.5, 2)
                else:
                    e, mo, h = "Operando", None, g.uniform(.8, 2.6)
                b = min(t + timedelta(minutes=round(h * 60)), turno)
                if e in ("Operando", "Demora"):
                    falla -= (b - t).total_seconds() / 3600
                if b >= fin:
                    b, listo = None, True
                est.append(dict(equipo_id=ids[cod], inicio=t, fin=b, estado=e, motivo=mo, labor_id=lb, usuario_id=U["operador"]))
                if e == "Operando":
                    x = t
                    while True:
                        dm = mc * g.lognormal(-.02, .2)
                        x += timedelta(minutes=dm)
                        if x > (b or fin):
                            break
                        cic.append(dict(equipo_id=ids[cod], fecha=x, n=1, cantidad=q, dur_min=dm, labor_id=lb, usuario_id=U["operador"]))
                t = b
            if not listo:
                t = turno + timedelta(hours=2)
                if t.date() < fin.date() and t.weekday() == 6 and t.hour == 7 and g.random() < .5:
                    t += timedelta(days=1)
                if t >= fin:
                    listo = True
    for tb, filas in ((equipo_estados, est), (equipo_ciclos, cic)):
        for a in range(0, len(filas), 1000):
            c.execute(insert(tb), filas[a:a + 1000])
