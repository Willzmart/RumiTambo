"""Pruebas: python -m pytest. Con TEST_PG_URL también corre en PostgreSQL."""
import io
import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from pathlib import Path
import numpy as np
import openpyxl
import pandas as pd
import pytest
from sqlalchemy import insert, inspect, select

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import puente_rumirurak as pr
from almacen import calculo as ca, datos, db, demo, equipos as eq, flota as fl, reportes as rp, servicios as sv

HOY = db.ahora().date()
D = lambda n: HOY + timedelta(days=n)
MOTORES = ["sqlite"] + (["pg"] if os.environ.get("TEST_PG_URL") else [])


@pytest.fixture(params=MOTORES)
def m(request, tmp_path):
    e = db.crear_motor(f"sqlite:///{tmp_path / 'x.db'}" if request.param == "sqlite" else os.environ["TEST_PG_URL"])
    db.md.drop_all(e)
    db.md.create_all(e)
    yield e
    db.md.drop_all(e)
    e.dispose()


@pytest.fixture
def b(m):
    sv.crear_base(m)
    j = sv.crear_usuario(m, "jefe", "Jefe", "jefe", "123456")
    U = dict(jefe=j, **{r: sv.crear_usuario(m, r, r, r, "123456", j) for r in ("solicitante", "supervisor", "almacenero")})
    with m.connect() as c:
        al = {r.clase: r.id for r in c.execute(select(db.almacenes))}
    base = dict(categoria="Explosivos", unidad="cartucho", kg_por_unidad=.13, costo=.5, proveedor="A", plazo_dias=10, plazo_desv=3, stock_min=0, multiplo=100, criticidad="Vital")
    sv.guardar_material(m, j, dict(base, codigo="E1", nombre="Emulsión", clase="Explosivo", almacen_id=al["Explosivo"]))
    sv.guardar_material(m, j, dict(base, codigo="G1", nombre="Split set", clase="General", unidad="pieza", categoria="Sostenimiento", almacen_id=al["General"]))
    sv.guardar_labor(m, j, "GAL-1", "")
    return dict(m=m, U=U, al=al, base=base, e=1, g=2, l=1)


def stock(m, mid):
    with m.connect() as c:
        return {l["lote"]: l["stock"] for l in sv.lotes(c, mid)}


def pedir(b, lin, aprobar=True, **k):
    sv.crear_pedido(b["m"], b["U"]["solicitante"], b["l"], "Día", HOY, "Normal", [dict(material_id=a, cantidad=q) for a, q in lin], **k)
    p = datos.leer(b["m"])["pedidos"].id.max()
    if aprobar:
        sv.decidir(b["m"], b["U"]["supervisor"], p, True)
    d = datos.leer(b["m"])["items"]
    return p, list(d[d.pedido_id == p].id)


def test_fefo_vencido_y_devolucion(b):
    m, U = b["m"], b["U"]
    for lo, v, q in (("B", 90, 50), ("A", 30, 40), ("V", -1, 99)):
        sv.registrar_ingreso(m, U["almacenero"], b["e"], lo, D(v), q, .5, "GR")
    p, (i,) = pedir(b, [(b["e"], 60)])
    assert sv.despachar(m, U["almacenero"], p, {i: 60}, "Juan", "V1") == "Despachado"
    assert stock(m, b["e"]) == {"V": 99, "B": 30}
    sv.devolver(m, U["almacenero"], i, 25)  # 20 vuelven a B y 5 a A
    assert stock(m, b["e"]) == {"V": 99, "B": 50, "A": 5}
    with pytest.raises(sv.ErrorRegla):
        sv.devolver(m, U["almacenero"], i, 36)
    p, (i,) = pedir(b, [(b["e"], 60)])
    with pytest.raises(sv.ErrorRegla, match="solo hay 55"):
        sv.despachar(m, U["almacenero"], p, {i: 60}, "Juan", "V2")
    assert stock(m, b["e"]) == {"V": 99, "B": 50, "A": 5}  # el intento fallido no dejó rastro


def test_parcial_y_cierre(b):
    m, U = b["m"], b["U"]
    sv.registrar_ingreso(m, U["almacenero"], b["g"], "", None, 10, 7, "")
    p, (i,) = pedir(b, [(b["g"], 10)])
    assert sv.despachar(m, U["almacenero"], p, {i: 4}, "Juan", "") == "Parcial"
    with pytest.raises(sv.ErrorRegla):
        sv.despachar(m, U["almacenero"], p, {i: 7}, "Juan", "")
    sv.cerrar_saldo(m, U["almacenero"], p)
    sv.confirmar(m, U["solicitante"], p)
    d = datos.leer(m)
    assert d["pedidos"].estado.tolist() == ["Recibido"] and d["items_ap"].empty


def test_controles(b):
    m, U = b["m"], b["U"]
    with pytest.raises(sv.ErrorRegla, match="lote"):
        sv.registrar_ingreso(m, U["almacenero"], b["e"], "", None, 5, 1, "GR")
    with pytest.raises(sv.ErrorRegla, match="no puede"):
        sv.registrar_ingreso(m, U["solicitante"], b["g"], "", None, 5, 1, "")
    with pytest.raises(sv.ErrorRegla, match="por separado"):
        sv.guardar_material(m, U["jefe"], dict(b["base"], codigo="E2", nombre="x", clase="Explosivo", almacen_id=b["al"]["Accesorio"]))
    sv.registrar_ingreso(m, U["almacenero"], b["e"], "A", D(9), 5, 1, "GR")
    with pytest.raises(sv.ErrorRegla, match="otra fecha"):
        sv.registrar_ingreso(m, U["almacenero"], b["e"], "A", D(10), 5, 1, "GR")
    p, (i,) = pedir(b, [(b["e"], 2)])
    with pytest.raises(sv.ErrorRegla, match="vale"):
        sv.despachar(m, U["almacenero"], p, {i: 2}, "Juan", " ")
    sv.crear_pedido(m, U["jefe"], 1, "Día", HOY, "Normal", [dict(material_id=b["e"], cantidad=1)])
    with pytest.raises(sv.ErrorRegla, match="otra persona"):
        sv.decidir(m, U["jefe"], p + 1, True)
    for q in (float("nan"), float("inf"), -1, 0):
        with pytest.raises(sv.ErrorRegla):
            sv.registrar_ingreso(m, U["almacenero"], b["g"], "", None, q, 1, "")


def test_ajuste_y_costo_promedio(b):
    m, U = b["m"], b["U"]
    sv.registrar_ingreso(m, U["almacenero"], b["g"], "", None, 10, 6, "")
    sv.registrar_ingreso(m, U["almacenero"], b["g"], "N", None, 30, 10, "")
    with m.connect() as c:
        assert sv.costo_promedio(c, b["g"]) == pytest.approx(9)
    p, (i,) = pedir(b, [(b["g"], 20)])
    sv.despachar(m, U["almacenero"], p, {i: 20}, "J", "")
    sv.ajustar(m, U["jefe"], b["g"], "S/L" if "S/L" in stock(m, b["g"]) else "N", 5, "Conteo mensual")
    with m.connect() as c:
        assert sv.costo_promedio(c, b["g"]) == pytest.approx(9)
    d = datos.leer(m)
    assert rp.kardex(d, b["g"]).Saldo.iloc[-1] == pytest.approx(sum(stock(m, b["g"]).values()))


def test_dos_despachos_a_la_vez(b):
    m, U = b["m"], b["U"]
    sv.registrar_ingreso(m, U["almacenero"], b["g"], "", None, 10, 7, "")
    ps = [pedir(b, [(b["g"], 3)]) for _ in range(8)]

    def f(x):
        try:
            return sv.despachar(m, U["almacenero"], x[0], {x[1][0]: 3}, "J", "")
        except sv.ErrorRegla:
            return None
    with ThreadPoolExecutor(8) as ex:
        r = list(ex.map(f, ps))
    assert r.count("Despachado") == 3 and stock(m, b["g"]) == {"S/L": 1}
    p, (i,) = pedir(b, [(b["g"], 1)])
    with ThreadPoolExecutor(4) as ex:  # doble clic en el mismo pedido
        r = list(ex.map(f, [(p, [i])] * 4))
    assert stock(m, b["g"]) == {"S/L": 1}  # f pide 3 y solo hay 1 aprobado: nadie despacha


def test_compra_por_partes(b):
    m, U = b["m"], b["U"]
    sv.crear_compra(m, U["jefe"], b["g"], 100, D(5), "A", 7)
    sv.recibir_compra(m, U["almacenero"], 1, 60, "", None, "")
    d = datos.leer(m)
    s = ca.situacion(d["mats"], d["lotes"], d["movs"], d["compras"], d["items_ap"], HOY).set_index("material_id")
    assert (s.stock[2], s.en_camino[2]) == (60, 40)
    with pytest.raises(sv.ErrorRegla):
        sv.recibir_compra(m, U["almacenero"], 1, 41, "", None, "")
    sv.recibir_compra(m, U["almacenero"], 1, 10, "", None, "", cerrar=True)
    assert datos.leer(m)["compras"].estado[0] == "Recibida"


def test_almacen_recien_creado(b):
    def todo():
        d = datos.leer(b["m"])
        s = ca.situacion(d["mats"], d["lotes"], d["movs"], d["compras"], d["items_ap"], HOY)
        ca.vencimientos(d["lotes"], s, HOY)
        rp.excel({"K": rp.kardex(d), "P": rp.registro_polvorines(d, HOY.year, HOY.month)})
        return len(rp.kardex(d))
    assert todo() == 0
    sv.registrar_ingreso(b["m"], b["U"]["jefe"], b["g"], "", None, 5, 0, "")
    assert todo() == 1


def test_bloqueo_pin(b):
    for _ in range(5):
        assert sv.ingresar(b["m"], "jefe", "mal")[0] is None
    assert "5 minutos" in sv.ingresar(b["m"], "jefe", "123456")[1]
    assert sv.ingresar(b["m"], "supervisor", "123456")[0]


# ---------- cálculo ----------
def test_punto_pedido_a_mano():
    x = np.array([1.0, 3.0] * 45)  # media 2; sigma muestral 1.00560
    r, ss, met = ca.punto_pedido(x, 10, 3, .95)
    assert met == "Regular" and r == pytest.approx(20 + 1.6448536 * math.sqrt(10 * x.var(ddof=1) + 4 * 9), abs=1e-4)
    assert 31 < r < 31.3


def test_esporadico_contra_poisson():
    g = np.random.default_rng(1)
    x = g.poisson(.2, 4000).astype(float)
    r, _, met = ca.punto_pedido(x, 20, 0, .95)
    assert met == "Esporádico" and r in (7, 8)  # Poisson(4): percentil 95 = 8


def test_devolucion_va_al_dia_de_salida():
    f = pd.Timestamp(HOY)
    mv = pd.DataFrame(dict(id=[1, 2, 3, 4], fecha=[f - pd.Timedelta(days=5), f - pd.Timedelta(days=3), f - pd.Timedelta(days=2), f],
                           tipo=["SALIDA", "DEVOLUCION", "AJUSTE", "SALIDA"], material_id=1, cantidad=[-10, 4, -7, -50], ref_id=[None, 1, None, None]))
    c = ca.consumo_diario(mv, HOY, 10)[1]
    assert len(c) == 10 and c.sum() == 6 and c[f - pd.Timedelta(days=5)] == 6


def test_abc():
    a = ca.abc(pd.Series({1: 70, 2: 15, 3: 10, 4: 5, 5: 0}))
    assert a.clase.to_dict() == {1: "A", 2: "A", 3: "B", 4: "C"}


def test_vencimiento_con_sobrante():
    l = pd.DataFrame(dict(material_id=1, lote=["a", "b"], vencimiento=pd.to_datetime([D(9), D(19)]), stock=[50.0, 200.0]))
    v = ca.vencimientos(l, pd.DataFrame(dict(material_id=[1], consumo_dia=[10.0])), HOY)
    assert v.sobrante.tolist() == [0, 50]


# ---------- puente y reportes ----------
def test_puente(b):
    ms = datos.leer(b["m"])["mats"]
    x = pr.leer_json(pr.lista_json("GAL-1", "D1", [dict(codigo="e1", nombre="", cantidad=1.0, unidad="kg"), dict(nombre="SPLIT SET", cantidad=2, unidad="pzas")]))
    a, g = [pr.emparejar(y, ms) for y in x["materiales"]]
    assert pr.convertir(1.0, "kg", a)[0] == 8 and pr.convertir(2, "pzas", g)[0] == 2
    assert pr.convertir(2, "caja", g)[0] is None
    for malo in (b"no", b"[]", b'{"formato":"otro"}', b'{"formato":"rumi-materiales/1","materiales":[{"cantidad":"x"}]}'):
        with pytest.raises(pr.ErrorArchivo):
            pr.leer_json(malo)


def test_demo_coherente(m):
    demo.cargar_demo(m)
    d = datos.leer(m)
    mv = d["movs"].sort_values(["fecha", "id"])
    assert mv.groupby(["material_id", "lote"]).cantidad.cumsum().min() > -1e-6
    assert (mv.fecha <= db.ahora()).all()
    des = -mv[mv.tipo == "SALIDA"].groupby("item_id").cantidad.sum()
    it = d["items"].set_index("id")
    assert np.allclose(des, it.despachada[des.index]) and it[it.despachada > 0].index.isin(des.index).all()
    # saldos del registro mensual: encadenan y cierran con el libro
    a = HOY.replace(day=1)
    r = rp.registro_polvorines(d, a.year, a.month)
    assert np.allclose(r["Saldo inicial"] + r.Ingresos - r.Egresos + r.Devoluciones + r.Ajustes, r["Saldo final"])
    ctl = d["mats"][d["mats"].clase != "General"].id
    assert r.groupby("Código")["Saldo final"].last().sum() == pytest.approx(mv[mv.material_id.isin(ctl)].cantidad.sum())
    wb = openpyxl.load_workbook(io.BytesIO(rp.excel({"K": rp.kardex(d)}, "DATOS SIMULADOS")))
    assert wb["K"].max_row == len(mv) + 3
    # los id siguen corriendo después de la carga
    U = d["usuarios"].set_index("usuario").id
    assert sv.crear_pedido(m, U["mina"], 1, "Día", HOY, "Normal", [dict(material_id=1, cantidad=1)]) == f"PED-{len(d['pedidos']) + 1:05d}"


# ---------- equipos ----------
@pytest.fixture
def q(b):
    eq.guardar_equipo(b["m"], b["U"]["jefe"], dict(codigo="sc-1", tipo="Scooptram", modelo=None, capacidad=3, nominal=40))
    b["o"] = sv.crear_usuario(b["m"], "operador", "Op", "operador", "123456", b["U"]["jefe"])
    return b


def test_estados_en_vivo(q):
    m, o = q["m"], q["o"]
    with pytest.raises(sv.ErrorRegla, match="Operando"):
        eq.ciclo(m, o, 1, 3)
    eq.cambiar_estado(m, o, 1, "Operando", None, None, 120)
    eq.ciclo(m, o, 1, 3)
    with pytest.raises(sv.ErrorRegla, match="segundos"):  # doble toque
        eq.ciclo(m, o, 1, 3)
    with pytest.raises(sv.ErrorRegla, match="motivo"):
        eq.cambiar_estado(m, o, 1, "Falla")
    with pytest.raises(sv.ErrorRegla, match="anterior"):
        eq.cambiar_estado(m, o, 1, "Falla", "Mecánica", None, 121)
    eq.cambiar_estado(m, o, 1, "Falla", "Mecánica", None, 60)
    eq.cambiar_estado(m, o, 1, "Falla", "Espera de repuesto", None, 30)
    ya = pd.Timestamp(db.ahora())
    r = eq.desempeno(eq.leer(m), ya - pd.Timedelta(hours=5), ya).iloc[0]
    assert (r.fallas, r["prod"]) == (1, 3)  # la espera de repuesto es la misma falla
    assert r.dm == pytest.approx(.5, abs=.002) and r.rend == pytest.approx(3, abs=.01) and r.mttr == pytest.approx(1, abs=.01)
    assert eq.leer(m)["ciclos"].dur_min[0] == pytest.approx(120, abs=.1)
    eq.terminar(m, o, 1)
    with pytest.raises(sv.ErrorRegla, match="tiempo registrado"):
        eq.cambiar_estado(m, o, 1, "Operando", None, None, 10)
    with pytest.raises(sv.ErrorRegla, match="no puede"):
        eq.cambiar_estado(m, q["U"]["almacenero"], 1, "Operando")


def test_un_solo_estado_abierto(q):
    def f(k):
        try:
            return eq.cambiar_estado(q["m"], q["o"], 1, "Demora", eq.MOTIVOS["Demora"][k])
        except sv.ErrorRegla:
            return None
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(f, range(5)))
    assert eq.leer(q["m"])["estados"].fin.isna().sum() == 1


def test_guardia_a_mano(q):
    m, o, ini = q["m"], q["o"], datetime.combine(D(-2), time(7))
    eq.registrar_guardia(m, o, 1, ini, 10, [("Demora", "Refrigerio", 1), ("Falla", "Eléctrica", 2), ("Stand-by", "Sin operador", 1)], 180, 60)
    with pytest.raises(sv.ErrorRegla, match="dentro de esa guardia"):
        eq.registrar_guardia(m, o, 1, ini + timedelta(hours=9), 5, [], 0, 0)
    with pytest.raises(sv.ErrorRegla, match="suman"):
        eq.registrar_guardia(m, o, 1, ini - timedelta(days=1), 2, [("Demora", "Refrigerio", 3)], 0, 0)
    r = eq.desempeno(eq.leer(m), pd.Timestamp(ini), pd.Timestamp(ini) + pd.Timedelta(hours=10)).iloc[0]
    assert (r.dm, r.ut, r.ef, r.rend, r.desempeno, r.mtbf) == pytest.approx((.8, 7 / 8, 6 / 7, 30, .75, 7))
    r = eq.desempeno(eq.leer(m), pd.Timestamp(ini), pd.Timestamp(ini) + pd.Timedelta(hours=5)).iloc[0]
    assert r.horas == 5 and r.dm == 1  # solo cuenta lo que cae en el periodo


# ---------- flota ----------
@pytest.mark.parametrize("n, traslado, llegadas, taller, disp, espera", [(6, 2.0, .136, .360, .871, 1.0), (5, 1.34, .116, .306, .889, .8)])
def test_simulador_contra_sahba_2013(n, traslado, llegadas, taller, disp, espera):
    """Jumbos y taller de Sahba y Hindle (2013), tablas 1 y 2: MTBF 38.46 h, reparación 2.65 h."""
    s = fl.simular(n, 1, 2.65 * 60, (38.46 + traslado) * 60, 1, "exp", viajes=200_000)
    assert s["viajes_h"] == pytest.approx(llegadas, abs=.0015)
    assert s["ocupacion"] == pytest.approx(taller, abs=.006)
    assert s["viajes_h"] * 38.46 / n == pytest.approx(disp, abs=.006)
    assert s["espera"] / 60 == pytest.approx(espera, abs=.06)


def test_simulador_sin_variacion():
    assert fl.simular(3, 1, 4, 16, 0)["viajes_h"] == pytest.approx(9, rel=.01)   # 3 camiones cada 20 min
    assert fl.simular(9, 1, 4, 16, 0)["viajes_h"] == pytest.approx(15, rel=.01)  # manda el cargador
    assert fl.simular(9, 2, 4, 16, 0)["viajes_h"] == pytest.approx(27, rel=.01)
    assert fl.factor_acople(5, 4, 1, 20) == 1


def test_acarreo_es_la_menor_flota():
    r = fl.acarreo(600, 40, 3, 20)
    tph = {x["camiones"]: x["tph"] for x in r["curva"]}
    assert tph[r["camiones"]] >= 600 > tph[r["camiones"] - 1]
    assert fl.acarreo(1000, 40, 3, 20)["cargadores"] == 2  # un cargador da como máximo 800 t/h


def test_formulas_de_flota():
    assert fl.disparo(2, 2.3, 1, 1.6, .7, 0, 2.7)["avance"] == pytest.approx(1.12)  # avance medido en González y Seccatore 2020
    assert fl.pases(27, 7) == (4, 27) and fl.pases(20, 8) == (3, 20) and fl.pases(10, 2.7)[0] == 4
    b = fl.banco(3900, 2.5, 3, 5, .8, 2.6)
    assert (b["t_taladro"], b["taladros"], b["metros"]) == pytest.approx((97.5, 40, 232))
    r = fl.por_horas(400, 20, 20, .8, .5, .9)  # 20 h de trabajo; cada equipo da 10 h, u 8 contando su disponibilidad
    assert (r["operando"], r["minimo"], r["reserva"]) == (2, 3, 4)


def test_reserva_binomial():
    assert fl.con_reserva(2, .8, .89) == 3 and fl.con_reserva(2, .8, .90) == 4  # P(2 de 3) = 0.896
    assert fl.con_reserva(1, .95, .9) == 1


def test_criticidad_de_muniz():
    p, k = ca.criticidad("V" * 14)
    assert p == pytest.approx(.573, abs=.001) and k == "Vital"
    assert ca.criticidad("D" * 14)[0] == pytest.approx(.140, abs=.001) and ca.criticidad("E" * 14)[1] == "Esencial"


# ---------- conteo, polvorín y actualización ----------
def test_conteo_que_coincide(b):
    m, U = b["m"], b["U"]
    sv.registrar_ingreso(m, U["almacenero"], b["g"], "", None, 10, 7, "")
    assert sv.ajustar(m, U["almacenero"], b["g"], "S/L", 10, "") == 0
    with pytest.raises(sv.ErrorRegla):  # con diferencia, solo el jefe
        sv.ajustar(m, U["almacenero"], b["g"], "S/L", 9, "Conteo mensual")
    d = datos.leer(m)
    assert len(d["conteos"]) == 1 and len(d["movs"]) == 1
    k = ca.plan_conteo(d["mats"], d["lotes"], d["conteos"], d["movs"], D(181))
    assert (k.clase[0], k.atraso[0]) == ("C", 1)


def test_polvorin(b):
    sv.capacidad_almacen(b["m"], b["U"]["jefe"], b["al"]["Explosivo"], 10)
    sv.registrar_ingreso(b["m"], b["U"]["jefe"], b["e"], "A", D(90), 100, 1, "GR")
    d = datos.leer(b["m"])
    p = ca.polvorines(d["almacenes"], d["mats"], d["lotes"]).iloc[0]
    assert (p.kg, p.capacidad) == (pytest.approx(13), 10)


def test_base_de_la_version_anterior(m):
    with m.begin() as c:
        c.execute(insert(db.almacenes).values(nombre="A", clase="General"))
        c.exec_driver_sql("ALTER TABLE almacenes DROP COLUMN capacidad_kg")
        c.exec_driver_sql("ALTER TABLE materiales DROP COLUMN criterios")
    db._actualizar(m)
    assert "criterios" in {k["name"] for k in inspect(m).get_columns("materiales")}
    assert datos.leer(m)["almacenes"].nombre.tolist() == ["A"]


# ---------- papers de flota y rendimiento ----------
@pytest.mark.parametrize("n, tcc, kag, kac", [(9, 12, .2374, .0679), (10, 12, .1774, .0952), (11, 12, .1271, .1271), (13, 18, .2003, .0772), (17, 24.5, .1868, .0752)])
def test_colas_contra_komljenovic_2004(n, tcc, kag, kac):
    """Tabla 7: 3 palas CAT 5230 con camiones CAT 793C, carga de 4.5 min."""
    s = fl.simular(n, 3, 4.5, tcc, 1, "exp", viajes=200_000)
    assert 1 - s["ocupacion"] == pytest.approx(kag, abs=.003)
    assert s["espera"] * s["viajes_h"] / 60 / n == pytest.approx(kac, abs=.003)


def test_pases_optimos_tabla_4():
    for tcg, tcc, mu in ((.4, 8, 6.33), (.4, 20, 9.39), (.5, 8, 5.20), (.5, 32, 9.43)):
        assert fl.pases_optimos(tcg, .6, tcc) == pytest.approx(mu, abs=.01)


def test_indice_ponderado_tabla_5():
    for a, u, p, r in ((.8224, .8373, .6606, .8061), (.9371, .7494, .6847, .8345), (.9381, .9329, .8375, .9236)):
        assert eq.ponderado(a, u, p) == pytest.approx(r, abs=.001)


def test_perdidas_suman_todo(q):
    ini = datetime.combine(D(-2), time(7))
    eq.registrar_guardia(q["m"], q["o"], 1, ini, 10, [("Demora", "Refrigerio", 1), ("Falla", "Eléctrica", 2), ("Mantenimiento", "Programado", 1)], 180, 60)
    s = eq.desempeno(eq.leer(q["m"]), pd.Timestamp(ini), pd.Timestamp(ini) + pd.Timedelta(hours=10))
    p = eq.perdidas(s).set_index("causa").cantidad
    assert p.sum() == pytest.approx(10 * 40 - 180) and p["Falla"] == pytest.approx(80) and p["Ritmo menor al nominal"] == pytest.approx(60)


def test_rampa_y_costos():
    ra = (3.75, 2.73, 1.3)
    assert fl.cruces(1, 1, 4, 40, *ra) == 0 < fl.cruces(4, 1, 4, 40, *ra) < fl.cruces(8, 1, 4, 40, *ra)
    a, b = fl.acarreo(300, 30, 4, 40), fl.acarreo(300, 30, 4, 40, rampa=ra, costos=(100, 60))
    assert b["camiones"] >= a["camiones"] and b["costo"] == pytest.approx((100 + 60 * b["camiones"]) / b["tph"])
    assert b["barato"]["costo"] == min(x["costo"] for x in b["curva"][b["camiones"] - 1:])
    # con el cargador casi gratis conviene la flota mínima; con el camión casi gratis, más camiones
    assert fl.acarreo(300, 30, 4, 40, costos=(.01, 60))["barato"]["camiones"] <= fl.acarreo(300, 30, 4, 40, costos=(900, 1))["barato"]["camiones"]
