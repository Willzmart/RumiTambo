"""Reglas del almacén. Todo cambio pasa por aquí, dentro de una transacción."""
import hashlib
import hmac
import math
import os
from datetime import date, datetime, timedelta
from sqlalchemy import func, insert, select, update
from .db import (ahora, almacenes, compras, config, conteos, eventos, items, labores, materiales, movimientos, pedidos, usuarios)

ROLES = {"solicitante": "Solicitante (mina)", "supervisor": "Supervisor (aprueba)",
         "almacenero": "Almacenero", "operador": "Operador de equipo", "jefe": "Jefe de logística"}
PERMISOS = {"pedir": {"solicitante", "supervisor", "jefe"}, "aprobar": {"supervisor", "jefe"},
            "despachar": {"almacenero", "jefe"}, "ingresar": {"almacenero", "jefe"},
            "comprar": {"jefe"}, "operar": {"operador", "solicitante", "supervisor", "jefe"}, "ajustar": {"jefe"}, "configurar": {"jefe"}}
CONTROLADOS = {"Explosivo", "Accesorio"}
CATEGORIAS = ["Explosivos", "Accesorios de voladura", "Sostenimiento", "Perforación", "EPP", "Repuestos y servicios"]
EPS = 1e-6


class ErrorRegla(Exception):
    """Mensaje listo para mostrar al usuario."""


def _exige(cond, msg):
    if not cond:
        raise ErrorRegla(msg)


def puede(rol, accion):
    return rol in PERMISOS[accion]


def _permiso(c, uid, accion):
    u = c.execute(select(usuarios).where(usuarios.c.id == uid)).mappings().first()
    _exige(u and u["activo"], "Tu usuario no está activo.")
    _exige(puede(u["rol"], accion), f"El rol «{ROLES[u['rol']]}» no puede hacer esta operación.")
    return u


def _num(x, nombre="La cantidad"):
    try:
        x = float(x)
    except (TypeError, ValueError):
        raise ErrorRegla(f"{nombre} no es un número.")
    _exige(math.isfinite(x), f"{nombre} no es un número válido.")
    return x


# ---------- usuarios ----------
def hash_pin(pin, sal=None):
    sal = sal or os.urandom(16)
    return sal.hex() + "$" + hashlib.pbkdf2_hmac("sha256", pin.encode(), sal, 200_000).hex()


def _pin_ok(pin, guardado):
    return hmac.compare_digest(hash_pin(pin, bytes.fromhex(guardado.split("$")[0])), guardado)


def ingresar(m, usuario, pin):
    with m.begin() as c:
        u = c.execute(select(usuarios).where(usuarios.c.usuario == usuario.strip().lower()).with_for_update()).mappings().first()
        if not u or not u["activo"]:
            return None, "Usuario o PIN incorrecto."
        if u["bloqueado_hasta"] and u["bloqueado_hasta"] > ahora():
            return None, "Demasiados intentos. Espera 5 minutos."
        ok = _pin_ok(pin, u["pin_hash"])
        n = 0 if ok else u["intentos"] + 1
        c.execute(update(usuarios).where(usuarios.c.id == u["id"]).values(
            intentos=0 if n >= 5 else n, bloqueado_hasta=ahora() + timedelta(minutes=5) if n >= 5 else None))
        return (dict(u), None) if ok else (None, "Usuario o PIN incorrecto.")


def crear_usuario(m, usuario, nombre, rol, pin, uid=None):
    usuario = usuario.strip().lower()
    _exige(usuario and nombre.strip(), "Completa el usuario y el nombre.")
    _exige(rol in ROLES, "Rol no válido.")
    _exige(len(pin) >= 6, "El PIN necesita al menos 6 caracteres.")
    with m.begin() as c:
        if c.execute(select(func.count()).select_from(usuarios)).scalar():
            _permiso(c, uid, "configurar")
        else:
            _exige(rol == "jefe", "El primer usuario debe ser jefe de logística.")
        _exige(not c.execute(select(usuarios.c.id).where(usuarios.c.usuario == usuario)).first(), "Ese usuario ya existe.")
        return c.execute(insert(usuarios).values(usuario=usuario, nombre=nombre.strip(), rol=rol, pin_hash=hash_pin(pin),
                                                 activo=True, intentos=0)).inserted_primary_key[0]


def cambiar_usuario(m, uid, otro_id, activo=None, pin=None):
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        v = {}
        if activo is not None:
            _exige(activo or otro_id != uid, "No puedes desactivar tu propio usuario.")
            v["activo"] = activo
        if pin:
            _exige(len(pin) >= 6, "El PIN necesita al menos 6 caracteres.")
            v.update(pin_hash=hash_pin(pin), intentos=0, bloqueado_hasta=None)
        if v:
            c.execute(update(usuarios).where(usuarios.c.id == otro_id).values(**v))


# ---------- stock ----------
def _bloquea(c, ids):
    """Bloquea las filas de los materiales (PostgreSQL). SQLite ya admite un solo escritor."""
    return {r["id"]: r for r in c.execute(select(materiales).where(materiales.c.id.in_(sorted(set(ids))))
                                          .order_by(materiales.c.id).with_for_update()).mappings()}


def lotes(c, mid):
    s = func.sum(movimientos.c.cantidad)
    q = (select(movimientos.c.lote, movimientos.c.vencimiento, s.label("stock")).where(movimientos.c.material_id == mid)
         .group_by(movimientos.c.lote, movimientos.c.vencimiento).having(s > EPS))
    return sorted(c.execute(q).mappings().all(), key=lambda r: (r["vencimiento"] or date.max, r["lote"]))


def costo_promedio(c, mid):
    q, v = c.execute(select(func.sum(movimientos.c.cantidad), func.sum(movimientos.c.cantidad * movimientos.c.costo_unit))
                     .where(movimientos.c.material_id == mid)).one()
    if q and q > EPS and v > 0:
        return v / q
    return c.execute(select(materiales.c.costo).where(materiales.c.id == mid)).scalar()


def _mov(c, **v):
    v.setdefault("fecha", ahora())
    return c.execute(insert(movimientos).values(**v)).inserted_primary_key[0]


def _evento(c, pid, uid, accion, detalle=""):
    c.execute(insert(eventos).values(pedido_id=pid, usuario_id=uid, fecha=ahora(), accion=accion, detalle=detalle[:400]))


def _ingreso(c, uid, mid, lote, venc, cant, costo, doc, compra_id=None, nota=None):
    cant, costo, lote = _num(cant), _num(costo, "El costo"), (lote or "").strip()
    _exige(cant > 0, "La cantidad debe ser mayor que cero.")
    _exige(costo >= 0, "El costo no puede ser negativo.")
    mat = _bloquea(c, [mid]).get(mid)
    _exige(mat, "Material no encontrado.")
    if mat["clase"] in CONTROLADOS:
        _exige(lote and venc, "Los explosivos y accesorios necesitan lote y fecha de vencimiento.")
        _exige((doc or "").strip(), "Los explosivos y accesorios necesitan guía o documento de ingreso.")
    lote = lote or "S/L"
    otro = c.execute(select(movimientos.c.vencimiento).where(movimientos.c.material_id == mid, movimientos.c.lote == lote)).first()
    _exige(not otro or otro[0] == venc, f"El lote {lote} ya existe con otra fecha de vencimiento.")
    return _mov(c, tipo="INGRESO", material_id=mid, lote=lote, vencimiento=venc, cantidad=cant, costo_unit=costo,
                usuario_id=uid, documento=doc, compra_id=compra_id, nota=nota)


def registrar_ingreso(m, uid, mid, lote, venc, cant, costo, doc, nota=None):
    with m.begin() as c:
        _permiso(c, uid, "ingresar")
        return _ingreso(c, uid, mid, lote, venc, cant, costo, doc, nota=nota)


def ajustar(m, uid, mid, lote, contado, motivo):
    """Conteo físico: queda registrado siempre. Si hay diferencia, se agrega un ajuste; el stock no se reemplaza."""
    contado = _num(contado)
    _exige(contado >= 0, "El conteo no puede ser negativo.")
    with m.begin() as c:
        _permiso(c, uid, "ingresar")
        _bloquea(c, [mid])
        l = next((x for x in lotes(c, mid) if x["lote"] == lote), None)
        _exige(l, "Ese lote no tiene stock.")
        dif = contado - l["stock"]
        c.execute(insert(conteos).values(fecha=ahora(), material_id=mid, lote=lote, sistema=l["stock"], contado=contado, usuario_id=uid))
        if abs(dif) <= EPS:
            return 0.0
        _permiso(c, uid, "ajustar")  # si no puede ajustar, tampoco queda el conteo: la transacción se deshace
        _exige(len((motivo or "").strip()) >= 5, "Explica el motivo del ajuste.")
        _mov(c, tipo="AJUSTE", material_id=mid, lote=lote, vencimiento=l["vencimiento"], cantidad=dif,
             costo_unit=costo_promedio(c, mid), usuario_id=uid, nota=motivo.strip()[:300])
        return dif


# ---------- pedidos ----------
def crear_pedido(m, uid, labor_id, guardia, fecha_req, prioridad, lineas, disparo=None, origen="Manual", nota=None):
    """lineas: [{material_id, cantidad, diseno?}]"""
    _exige(lineas, "Agrega al menos un material.")
    _exige(fecha_req >= ahora().date(), "La fecha requerida ya pasó.")
    ids = [l["material_id"] for l in lineas]
    _exige(len(ids) == len(set(ids)), "Hay un material repetido: junta sus cantidades en una sola línea.")
    for l in lineas:
        _exige(_num(l["cantidad"]) > 0, "Todas las cantidades deben ser mayores que cero.")
    with m.begin() as c:
        _permiso(c, uid, "pedir")
        ok = {r[0] for r in c.execute(select(materiales.c.id).where(materiales.c.id.in_(ids), materiales.c.activo))}
        _exige(ok == set(ids), "Hay materiales que no existen o están inactivos.")
        _exige(c.execute(select(labores.c.id).where(labores.c.id == labor_id, labores.c.activo)).first(), "Elige una labor activa.")
        pid = c.execute(insert(pedidos).values(fecha=ahora(), labor_id=labor_id, guardia=guardia, solicitante_id=uid, prioridad=prioridad,
                        fecha_requerida=fecha_req, origen=origen, disparo=(disparo or "").strip() or None, estado="Pendiente",
                        nota=(nota or "")[:300])).inserted_primary_key[0]
        cod = f"PED-{pid:05d}"
        c.execute(update(pedidos).where(pedidos.c.id == pid).values(codigo=cod))
        c.execute(insert(items), [dict(pedido_id=pid, material_id=l["material_id"], solicitada=float(l["cantidad"]), aprobada=0,
                                       despachada=0, devuelta=0, diseno=l.get("diseno")) for l in lineas])
        _evento(c, pid, uid, "Creado", f"{len(lineas)} materiales · {origen}")
        return cod


def _pedido(c, pid, estados):
    p = c.execute(select(pedidos).where(pedidos.c.id == pid).with_for_update()).mappings().first()
    _exige(p, "Pedido no encontrado.")
    _exige(p["estado"] in estados, f"El pedido {p['codigo']} está «{p['estado']}»: alguien ya lo movió. Actualiza la página.")
    its = c.execute(select(items).where(items.c.pedido_id == pid).order_by(items.c.id)).mappings().all()
    return p, its


def decidir(m, uid, pid, aprobar, cantidades=None, motivo=""):
    with m.begin() as c:
        _permiso(c, uid, "aprobar")
        p, its = _pedido(c, pid, {"Pendiente"})
        mats = _bloquea(c, [i["material_id"] for i in its])
        if not aprobar:
            _exige(len(motivo.strip()) >= 5, "Explica por qué se rechaza.")
            c.execute(update(pedidos).where(pedidos.c.id == pid).values(estado="Rechazado", aprobador_id=uid))
            return _evento(c, pid, uid, "Rechazado", motivo.strip())
        if any(mats[i["material_id"]]["clase"] in CONTROLADOS for i in its):
            _exige(uid != p["solicitante_id"], "El pedido lleva explosivos o accesorios: debe aprobarlo otra persona.")
        tot, cambios = 0, []
        for i in its:
            q = _num((cantidades or {}).get(i["id"], i["solicitada"]))
            _exige(0 <= q <= i["solicitada"] + EPS, "Lo aprobado no puede superar lo solicitado.")
            tot += q
            if abs(q - i["solicitada"]) > EPS:
                cambios.append(f"{mats[i['material_id']]['codigo']}: {i['solicitada']:g} → {q:g}")
            c.execute(update(items).where(items.c.id == i["id"]).values(aprobada=q))
        _exige(tot > 0, "Si no apruebas ninguna cantidad, rechaza el pedido.")
        c.execute(update(pedidos).where(pedidos.c.id == pid).values(estado="Aprobado", aprobador_id=uid))
        _evento(c, pid, uid, "Aprobado", "; ".join(cambios) or "Sin cambios")


def despachar(m, uid, pid, cantidades, receptor, vale):
    """Descuenta primero el lote que vence antes (FEFO). Nunca entrega lotes vencidos."""
    with m.begin() as c:
        _permiso(c, uid, "despachar")
        p, its = _pedido(c, pid, {"Aprobado", "Parcial"})
        mats = _bloquea(c, [i["material_id"] for i in its])
        _exige((receptor or "").strip(), "Anota quién recibe el material.")
        hoy, detalle, falta = ahora().date(), [], 0
        for i in its:
            mat, q = mats[i["material_id"]], _num(cantidades.get(i["id"], 0))
            pend = i["aprobada"] - i["despachada"]
            _exige(q >= 0, "La cantidad no puede ser negativa.")
            _exige(q <= pend + EPS, f"{mat['nombre']}: quedan {pend:g} por despachar.")
            falta += pend - q
            if q <= EPS:
                continue
            if mat["clase"] in CONTROLADOS:
                _exige((vale or "").strip(), "Los explosivos y accesorios necesitan número de vale.")
            vig = [l for l in lotes(c, mat["id"]) if not l["vencimiento"] or l["vencimiento"] >= hoy]
            disp = sum(l["stock"] for l in vig)
            _exige(q <= disp + EPS, f"{mat['nombre']}: solo hay {disp:g} {mat['unidad']} vigentes.")
            costo, resto, usados = costo_promedio(c, mat["id"]), q, []
            for l in vig:
                t = min(resto, l["stock"])
                if t <= EPS:
                    break
                _mov(c, tipo="SALIDA", material_id=mat["id"], lote=l["lote"], vencimiento=l["vencimiento"], cantidad=-t, costo_unit=costo,
                     labor_id=p["labor_id"], item_id=i["id"], usuario_id=uid, receptor=receptor.strip(), documento=(vale or "").strip() or None)
                usados.append(l["lote"])
                resto -= t
            c.execute(update(items).where(items.c.id == i["id"]).values(despachada=items.c.despachada + q))
            detalle.append(f"{mat['codigo']} {q:g} (lote {', '.join(usados)})")
        _exige(detalle, "Indica al menos una cantidad para despachar.")
        est = "Despachado" if falta <= EPS else "Parcial"
        c.execute(update(pedidos).where(pedidos.c.id == pid).values(estado=est))
        _evento(c, pid, uid, est, f"Recibe {receptor.strip()}. " + "; ".join(detalle))
        return est


def cerrar_saldo(m, uid, pid):
    with m.begin() as c:
        _permiso(c, uid, "despachar")
        _pedido(c, pid, {"Parcial"})
        c.execute(update(items).where(items.c.pedido_id == pid).values(aprobada=items.c.despachada))
        c.execute(update(pedidos).where(pedidos.c.id == pid).values(estado="Despachado"))
        _evento(c, pid, uid, "Saldo cerrado", "Lo pendiente ya no se entregará")


def confirmar(m, uid, pid):
    with m.begin() as c:
        u = _permiso(c, uid, "pedir")
        p, _ = _pedido(c, pid, {"Despachado"})
        _exige(p["solicitante_id"] == uid or u["rol"] == "jefe", "Solo quien pidió puede confirmar la recepción.")
        c.execute(update(pedidos).where(pedidos.c.id == pid).values(estado="Recibido"))
        _evento(c, pid, uid, "Recibido")


def anular(m, uid, pid):
    with m.begin() as c:
        u = _permiso(c, uid, "pedir")
        p, _ = _pedido(c, pid, {"Pendiente", "Aprobado"})
        _exige(p["solicitante_id"] == uid or u["rol"] == "jefe", "Solo quien pidió puede anular.")
        c.execute(update(pedidos).where(pedidos.c.id == pid).values(estado="Anulado"))
        _evento(c, pid, uid, "Anulado")


def devolver(m, uid, item_id, cant, nota=""):
    """El sobrante vuelve a los mismos lotes de los que salió."""
    cant = _num(cant)
    _exige(cant > 0, "La cantidad debe ser mayor que cero.")
    with m.begin() as c:
        _permiso(c, uid, "despachar")
        pid = c.execute(select(items.c.pedido_id).where(items.c.id == item_id)).scalar()
        _pedido(c, pid, {"Parcial", "Despachado", "Recibido"})
        i = c.execute(select(items).where(items.c.id == item_id)).mappings().one()
        mat = _bloquea(c, [i["material_id"]])[i["material_id"]]
        _exige(cant <= i["despachada"] - i["devuelta"] + EPS, f"Solo se pueden devolver {i['despachada'] - i['devuelta']:g}.")
        dev = {r[0]: r[1] for r in c.execute(select(movimientos.c.ref_id, func.sum(movimientos.c.cantidad)).where(
            movimientos.c.item_id == item_id, movimientos.c.tipo == "DEVOLUCION").group_by(movimientos.c.ref_id))}
        resto = cant
        for s in c.execute(select(movimientos).where(movimientos.c.item_id == item_id, movimientos.c.tipo == "SALIDA")
                           .order_by(movimientos.c.id.desc())).mappings().all():
            t = min(resto, -s["cantidad"] - dev.get(s["id"], 0))
            if t <= EPS:
                continue
            _mov(c, tipo="DEVOLUCION", material_id=s["material_id"], lote=s["lote"], vencimiento=s["vencimiento"], cantidad=t,
                 costo_unit=s["costo_unit"], labor_id=s["labor_id"], item_id=item_id, ref_id=s["id"], usuario_id=uid, nota=nota[:300])
            resto -= t
        c.execute(update(items).where(items.c.id == item_id).values(devuelta=items.c.devuelta + cant))
        _evento(c, pid, uid, "Devolución", f"{mat['codigo']} {cant:g} {mat['unidad']}")


# ---------- compras ----------
def crear_compra(m, uid, mid, cant, esperada, proveedor, costo):
    cant, costo = _num(cant), _num(costo, "El costo")
    _exige(cant > 0 and costo >= 0, "Revisa la cantidad y el costo.")
    _exige(esperada >= ahora().date(), "La fecha esperada ya pasó.")
    with m.begin() as c:
        _permiso(c, uid, "comprar")
        cid = c.execute(insert(compras).values(material_id=mid, cantidad=cant, recibida=0, fecha=ahora(), fecha_esperada=esperada,
                        proveedor=proveedor, costo=costo, estado="En camino", usuario_id=uid)).inserted_primary_key[0]
        cod = f"OC-{cid:05d}"
        c.execute(update(compras).where(compras.c.id == cid).values(codigo=cod))
        return cod


def recibir_compra(m, uid, cid, cant, lote, venc, doc, cerrar=False):
    with m.begin() as c:
        _permiso(c, uid, "ingresar")
        k = c.execute(select(compras).where(compras.c.id == cid).with_for_update()).mappings().first()
        _exige(k and k["estado"] == "En camino", "Esa compra ya no está en camino.")
        _exige(_num(cant) <= k["cantidad"] - k["recibida"] + EPS, f"Faltan recibir {k['cantidad'] - k['recibida']:g}.")
        _ingreso(c, uid, k["material_id"], lote, venc, cant, k["costo"], doc, compra_id=cid)
        rec = k["recibida"] + float(cant)
        fin = cerrar or rec >= k["cantidad"] - EPS
        c.execute(update(compras).where(compras.c.id == cid).values(recibida=rec, estado="Recibida" if fin else "En camino",
                                                                     fecha_recepcion=k["fecha_recepcion"] or ahora()))


def anular_compra(m, uid, cid):
    with m.begin() as c:
        _permiso(c, uid, "comprar")
        k = c.execute(select(compras).where(compras.c.id == cid).with_for_update()).mappings().first()
        _exige(k and k["estado"] == "En camino", "Esa compra ya no está en camino.")
        c.execute(update(compras).where(compras.c.id == cid).values(estado="Recibida" if k["recibida"] > 0 else "Anulada"))


# ---------- catálogo ----------
def guardar_material(m, uid, datos, mid=None):
    d = dict(datos)
    d["codigo"], d["nombre"] = d["codigo"].strip().upper(), d["nombre"].strip()
    _exige(d["codigo"] and d["nombre"] and d["unidad"].strip(), "Completa código, nombre y unidad.")
    for k in ("costo", "plazo_dias", "plazo_desv", "stock_min"):
        _exige(_num(d[k]) >= 0, "Los valores no pueden ser negativos.")
    _exige(_num(d["multiplo"]) > 0, "El múltiplo de compra debe ser mayor que cero.")
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        alm = c.execute(select(almacenes).where(almacenes.c.id == d["almacen_id"])).mappings().first()
        _exige(alm and alm["clase"] == d["clase"], "La clase del material no corresponde a ese almacén: explosivos, accesorios "
               "y materiales generales se guardan por separado.")
        dup = c.execute(select(materiales.c.id).where(materiales.c.codigo == d["codigo"])).scalar()
        _exige(dup in (None, mid), "Ese código ya existe.")
        if mid:
            viejo = c.execute(select(materiales).where(materiales.c.id == mid)).mappings().one()
            if (viejo["unidad"], viejo["clase"]) != (d["unidad"], d["clase"]):
                _exige(not c.execute(select(movimientos.c.id).where(movimientos.c.material_id == mid).limit(1)).first(),
                       "Ya tiene movimientos: no se puede cambiar su unidad ni su clase. Crea otro código.")
            c.execute(update(materiales).where(materiales.c.id == mid).values(**d))
        else:
            c.execute(insert(materiales).values(activo=True, **{k: v for k, v in d.items() if k != "activo"}))


def guardar_criticidad(m, uid, mid, letras, clase):
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        c.execute(update(materiales).where(materiales.c.id == mid).values(criterios=letras, criticidad=clase))


def guardar_labor(m, uid, codigo, nombre):
    codigo = codigo.strip().upper()
    _exige(codigo, "Escribe el código de la labor.")
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        _exige(not c.execute(select(labores.c.id).where(labores.c.codigo == codigo)).first(), "Esa labor ya existe.")
        c.execute(insert(labores).values(codigo=codigo, nombre=nombre.strip(), activo=True))


def estado_labor(m, uid, lid, activo):
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        c.execute(update(labores).where(labores.c.id == lid).values(activo=activo))


def capacidad_almacen(m, uid, aid, kg):
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        c.execute(update(almacenes).where(almacenes.c.id == aid).values(capacidad_kg=_num(kg) or None))


def guardar_config(m, uid, valores):
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        for k, v in valores.items():
            if not c.execute(update(config).where(config.c.clave == k).values(valor=str(v))).rowcount:
                c.execute(insert(config).values(clave=k, valor=str(v)))


def crear_base(m):
    """Almacenes mínimos: uno por clase, para no mezclar explosivos con accesorios."""
    with m.begin() as c:
        if not c.execute(select(func.count()).select_from(almacenes)).scalar():
            c.execute(insert(almacenes), [dict(nombre="Polvorín de explosivos", clase="Explosivo"),
                                          dict(nombre="Polvorín de accesorios", clase="Accesorio"),
                                          dict(nombre="Almacén general", clase="General")])
