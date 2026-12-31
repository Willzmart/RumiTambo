"""Equipos: estados en vivo, ciclos y rendimiento."""
from datetime import datetime, timedelta
import pandas as pd
from sqlalchemy import delete, insert, select, update
from .db import ahora, equipo_ciclos, equipo_estados, equipos, labores
from .servicios import EPS, _exige, _num, _permiso

# tipo: (ámbito, actividad, unidad de producción)
TIPOS = {"Jackleg": ("Subterránea", "Perforación", "m"), "Jumbo": ("Subterránea", "Perforación", "m"),
         "Perforadora de taladros largos": ("Subterránea", "Perforación", "m"), "Scooptram": ("Subterránea", "Limpieza", "t"),
         "Camión de bajo perfil": ("Subterránea", "Acarreo", "t"), "Locomotora": ("Subterránea", "Acarreo", "t"),
         "Empernador": ("Subterránea", "Sostenimiento", "pernos"), "Perforadora de superficie": ("Superficie", "Perforación", "m"),
         "Pala o excavadora": ("Superficie", "Carguío", "t"), "Cargador frontal": ("Superficie", "Carguío", "t"),
         "Camión o volquete": ("Superficie", "Acarreo", "t")}
ESTADOS = ["Operando", "Demora", "Stand-by", "Mantenimiento", "Falla"]
MOTIVOS = {"Operando": [], "Demora": ["Espera de camión", "Espera de carga", "Traslado", "Ventilación o gases", "Refrigerio", "Agua, aire o energía", "Otro"],
           "Stand-by": ["Sin operador", "Sin labor disponible", "No programado", "Otro"],
           "Mantenimiento": ["Programado", "Inspección o engrase", "Espera de repuesto"],
           "Falla": ["Mecánica", "Hidráulica", "Eléctrica", "Neumáticos", "Espera de repuesto", "Otro"]}


def guardar_equipo(m, uid, d, eid=None):
    d = dict(d, codigo=d["codigo"].strip().upper())
    _exige(d["codigo"], "Escribe el código del equipo.")
    _exige(d["tipo"] in TIPOS, "Elige el tipo de equipo.")
    for k in ("capacidad", "nominal"):
        _exige(_num(d[k] or 0) >= 0, "Los valores no pueden ser negativos.")
    with m.begin() as c:
        _permiso(c, uid, "configurar")
        dup = c.execute(select(equipos.c.id).where(equipos.c.codigo == d["codigo"])).scalar()
        _exige(dup in (None, eid), "Ese código ya existe.")
        if eid:
            viejo = c.execute(select(equipos).where(equipos.c.id == eid)).mappings().one()
            _exige(TIPOS[viejo["tipo"]][2] == TIPOS[d["tipo"]][2] or not c.execute(select(equipo_ciclos.c.id).where(equipo_ciclos.c.equipo_id == eid).limit(1)).first(),
                   "Ya tiene producción registrada en otra unidad. Crea otro código.")
            c.execute(update(equipos).where(equipos.c.id == eid).values(**d))
        else:
            c.execute(insert(equipos).values(**{"activo": True, **d}))


def _equipo(c, eid):
    e = c.execute(select(equipos).where(equipos.c.id == eid).with_for_update()).mappings().first()
    _exige(e and e["activo"], "Ese equipo no está activo.")
    return e, c.execute(select(equipo_estados).where(equipo_estados.c.equipo_id == eid, equipo_estados.c.fin.is_(None))).mappings().first()


def _ultimo_fin(c, eid):
    return c.execute(select(equipo_estados.c.fin).where(equipo_estados.c.equipo_id == eid, equipo_estados.c.fin.is_not(None))
                     .order_by(equipo_estados.c.fin.desc()).limit(1)).scalar()


def cambiar_estado(m, uid, eid, estado, motivo=None, labor_id=None, hace_min=0):
    """Cierra el estado actual y abre otro. hace_min permite anotar un cambio que ya pasó."""
    _exige(estado in ESTADOS, "Elige el estado.")
    motivo = motivo or None
    _exige(not MOTIVOS[estado] or motivo in MOTIVOS[estado], "Elige el motivo.")
    hace = _num(hace_min, "El tiempo")
    _exige(0 <= hace <= 24 * 60, "Solo se puede anotar un cambio de las últimas 24 horas.")
    with m.begin() as c:
        _permiso(c, uid, "operar")
        e, ab = _equipo(c, eid)
        t = ahora() - timedelta(minutes=hace)
        if ab:
            _exige((ab["estado"], ab["motivo"], ab["labor_id"]) != (estado, motivo, labor_id), f"{e['codigo']} ya está así.")
            _exige(t >= ab["inicio"], f"El estado actual empezó a las {ab['inicio']:%H:%M}: el cambio no puede ser anterior.")
            c.execute(update(equipo_estados).where(equipo_estados.c.id == ab["id"]).values(fin=t))
        else:
            u = _ultimo_fin(c, eid)
            _exige(not u or t >= u, f"Ya hay tiempo registrado hasta las {u:%H:%M}." if u else "")
        c.execute(insert(equipo_estados).values(equipo_id=eid, inicio=t, estado=estado, motivo=motivo, labor_id=labor_id, usuario_id=uid))
        return e["codigo"]


def terminar(m, uid, eid):
    """Fin de guardia: deja de contar tiempo hasta el próximo estado."""
    with m.begin() as c:
        _permiso(c, uid, "operar")
        e, ab = _equipo(c, eid)
        _exige(ab, "El equipo no tiene un estado abierto.")
        c.execute(update(equipo_estados).where(equipo_estados.c.id == ab["id"]).values(fin=ahora()))
        return e["codigo"]


def ciclo(m, uid, eid, cantidad):
    """Un ciclo terminado ahora. Su duración corre desde el ciclo anterior o desde que empezó a operar."""
    cantidad = _num(cantidad)
    _exige(cantidad > 0, "La cantidad debe ser mayor que cero.")
    with m.begin() as c:
        _permiso(c, uid, "operar")
        e, ab = _equipo(c, eid)
        _exige(ab and ab["estado"] == "Operando", "Primero pon el equipo en «Operando».")
        t = ahora()
        u = c.execute(select(equipo_ciclos.c.fecha).where(equipo_ciclos.c.equipo_id == eid, equipo_ciclos.c.fecha >= ab["inicio"])
                      .order_by(equipo_ciclos.c.fecha.desc()).limit(1)).scalar()
        dur = (t - (u or ab["inicio"])).total_seconds()
        _exige(not u or dur >= 10, "Ese ciclo ya quedó registrado hace unos segundos.")
        c.execute(insert(equipo_ciclos).values(equipo_id=eid, fecha=t, n=1, cantidad=cantidad, dur_min=dur / 60, labor_id=ab["labor_id"], usuario_id=uid))
        return e["codigo"]


def borrar_ultimo(m, uid, eid):
    """Corrige un toque por error: solo el último ciclo, propio y de los últimos 10 minutos."""
    with m.begin() as c:
        _permiso(c, uid, "operar")
        _equipo(c, eid)
        u = c.execute(select(equipo_ciclos).where(equipo_ciclos.c.equipo_id == eid).order_by(equipo_ciclos.c.id.desc()).limit(1)).mappings().first()
        _exige(u and u["usuario_id"] == uid and u["fecha"] >= ahora() - timedelta(minutes=10), "Solo puedes borrar tu último ciclo, hasta 10 minutos después.")
        c.execute(delete(equipo_ciclos).where(equipo_ciclos.c.id == u["id"]))


def registrar_guardia(m, uid, eid, inicio, horas, paradas, cantidad, n, labor_id=None):
    """Guardia ya terminada, anotada sin señal. paradas: [(estado, motivo, horas)]; el resto cuenta como operando."""
    horas, cantidad = _num(horas, "La duración"), _num(cantidad)
    _exige(0 < horas <= 24, "La duración debe estar entre 0 y 24 horas.")
    _exige(cantidad >= 0 and n >= 0, "La producción no puede ser negativa.")
    ps = [(a, b, _num(h, "La duración de cada parada")) for a, b, h in paradas]
    for a, b, h in ps:
        _exige(a in ESTADOS and a != "Operando" and b in MOTIVOS[a], "Completa el estado y el motivo de cada parada.")
        _exige(h > 0, "Cada parada debe durar más de cero.")
    par = sum(h for *_, h in ps)
    _exige(par <= horas + EPS, f"Las paradas suman {par:g} h y la guardia dura {horas:g} h.")
    op = horas - par
    _exige(cantidad <= 0 or op > EPS, "Hay producción, pero ninguna hora operando.")
    fin = inicio + timedelta(hours=horas)
    _exige(fin <= ahora() + timedelta(minutes=1), "La guardia todavía no termina: usa el registro en vivo.")
    with m.begin() as c:
        _permiso(c, uid, "operar")
        e, ab = _equipo(c, eid)
        z = c.execute(select(equipo_estados.c.inicio).where(equipo_estados.c.equipo_id == eid, equipo_estados.c.inicio < fin,
                      (equipo_estados.c.fin > inicio) | equipo_estados.c.fin.is_(None))).first()
        _exige(not z, "Ese equipo ya tiene tiempo registrado dentro de esa guardia.")
        t = inicio
        for a, b, h in ([("Operando", None, op)] if op > EPS else []) + ps:
            f = t + timedelta(hours=h)
            c.execute(insert(equipo_estados).values(equipo_id=eid, inicio=t, fin=f, estado=a, motivo=b, labor_id=labor_id, usuario_id=uid))
            t = f
        if cantidad > 0:
            c.execute(insert(equipo_ciclos).values(equipo_id=eid, fecha=inicio + timedelta(hours=op), n=int(n) or 1, cantidad=cantidad, dur_min=None,
                                                   labor_id=labor_id, usuario_id=uid))
        return e["codigo"]


def leer(m):
    with m.connect() as c:
        t = lambda x: pd.DataFrame(c.execute(select(x)).mappings().all(), columns=[k.name for k in x.c])
        d = dict(equipos=t(equipos), estados=t(equipo_estados), ciclos=t(equipo_ciclos), labores=t(labores))
    for a, k in (("estados", "inicio"), ("estados", "fin"), ("ciclos", "fecha")):
        d[a][k] = pd.to_datetime(d[a][k])
    for a, k in (("ciclos", "cantidad"), ("ciclos", "n"), ("ciclos", "dur_min"), ("equipos", "capacidad"), ("equipos", "nominal")):
        d[a][k] = pd.to_numeric(d[a][k]).astype(float)
    d["estados"]["motivo"] = d["estados"].motivo.astype(object).where(d["estados"].motivo.notna(), None)
    d["equipos"]["modelo"] = d["equipos"].modelo.astype(object).where(d["equipos"].modelo.notna(), None)
    d["equipos"] = d["equipos"].sort_values("codigo").reset_index(drop=True)
    return d


def recortar(estados, desde, hasta):
    """Horas de cada estado dentro del periodo. El estado abierto llega hasta «hasta»."""
    e = estados.assign(a=estados.inicio.clip(lower=desde), b=estados.fin.fillna(hasta).clip(upper=hasta))
    e["horas"] = (e.b - e.a).dt.total_seconds() / 3600
    return e[e.horas > 0]


def _razon(a, b):
    return a / b if b > 0 else float("nan")


PESOS = (.53, .35, .12)  # disponibilidad, uso, desempeño: Basharaf, Sayadi y Rahimdel (2026), mina de hierro en Irán


def ponderado(a, u, p, w=PESOS):
    """Media geométrica ponderada (ecuación 10 de Basharaf). Sale más alta que la efectividad global: no son comparables."""
    return a ** w[0] * u ** w[1] * p ** w[2]


def perdidas(s):
    """Producción que se dejó de hacer frente al nominal, por equipo y causa. Las causas suman la pérdida total."""
    out = []
    for x in s.itertuples():
        nom = x.rend / x.desempeno if x.desempeno == x.desempeno and x.desempeno > 0 else None
        if not nom:
            continue
        pot = nom * x.horas
        for k in ("Falla", "Mantenimiento", "Stand-by", "Demora"):
            out.append(dict(clave=x.clave, causa=k, cantidad=nom * x.h.get(k, 0), parte=x.h.get(k, 0) / x.horas))
        out.append(dict(clave=x.clave, causa="Ritmo menor al nominal", cantidad=pot * x.h.get("Operando", 0) / x.horas - x.prod, parte=x.h.get("Operando", 0) / x.horas * (1 - x.desempeno)))
    return pd.DataFrame(out, columns=["clave", "causa", "cantidad", "parte"])


def indicadores(h, fallas, prod, nominal=None):
    """h: horas por estado.
    Disponibilidad = (total − falla − mantenimiento) / total. Uso = (operando + demora) / disponible.
    Eficiencia = operando / (operando + demora). Desempeño = rendimiento / nominal."""
    tot = sum(h.values())
    disp = tot - h.get("Falla", 0) - h.get("Mantenimiento", 0)
    trab = h.get("Operando", 0) + h.get("Demora", 0)
    dm, ut, ef = _razon(disp, tot), _razon(trab, disp), _razon(h.get("Operando", 0), trab)
    r = _razon(prod, h.get("Operando", 0))
    pf = r / nominal if nominal else float("nan")
    return dict(horas=tot, dm=dm, ut=ut, ef=ef, rend=r, desempeno=pf, global_=dm * ut * ef * pf, ponderado=ponderado(dm, ut * ef, pf), fallas=fallas,
                mtbf=_razon(trab, fallas), mttr=_razon(h.get("Falla", 0), fallas), prod=prod)


def _fallas(e, desde):
    """Fallas que empezaron en el periodo. Falla → falla con otro motivo (p. ej. espera de repuesto) es la misma."""
    e = e.sort_values(["equipo_id", "inicio"])
    sigue = (e.estado.shift() == "Falla") & (e.equipo_id.shift() == e.equipo_id) & (e.fin.shift() == e.inicio)
    return e[(e.estado == "Falla") & ~sigue & (e.inicio >= desde)].groupby("equipo_id").size()


def desempeno(d, desde, hasta, por="equipo"):
    """Indicadores por equipo o por tipo."""
    q = d["equipos"].set_index("id")
    r = recortar(d["estados"], desde, hasta)
    fl = _fallas(d["estados"], desde)
    c = d["ciclos"][(d["ciclos"].fecha >= desde) & (d["ciclos"].fecha <= hasta)]
    filas = []
    for k, ids in ({x: [x] for x in q.index} if por == "equipo" else q.groupby("tipo").groups).items():
        x = r[r.equipo_id.isin(list(ids))]
        if x.empty:
            continue
        cc = c[c.equipo_id.isin(list(ids))]
        h = x.groupby("estado").horas.sum().to_dict()
        op = x[x.estado == "Operando"].groupby("equipo_id").horas.sum()
        nom = q.nominal[op.index]
        nm = float((nom * op).sum() / op.sum()) if len(op) and (nom > 0).all() else None
        du = cc.dur_min.dropna()
        filas.append(dict(clave=k, equipos=len(ids), ciclos=cc.n.sum(), ciclo_min=du.median() if len(du) else float("nan"),
                          ciclo_cv=du.std() / du.mean() if len(du) >= 30 else float("nan"), h=h,
                          **indicadores(h, int(sum(fl.get(i, 0) for i in ids)), float(cc.cantidad.sum()), nm)))
    return pd.DataFrame(filas)
