"""Base de datos. SQLite en tu PC; PostgreSQL (p. ej. Supabase) con DATABASE_URL."""
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from sqlalchemy import (Boolean, CheckConstraint, Column, Date, DateTime, Float, ForeignKey, Index,
                        Integer, MetaData, String, Table, create_engine, event, inspect)

# pandas entrega números de numpy: se convierten antes de llegar a la base
sqlite3.register_adapter(np.int64, int)
sqlite3.register_adapter(np.float64, float)
try:
    from psycopg2.extensions import AsIs, Float as PgFloat, register_adapter
    register_adapter(np.int64, lambda v: AsIs(int(v)))
    register_adapter(np.float64, lambda v: PgFloat(float(v)))
except ImportError:
    pass

LIMA = ZoneInfo("America/Lima")


def ahora():
    return datetime.now(LIMA).replace(tzinfo=None, microsecond=0)


md = MetaData()
config = Table("config", md, Column("clave", String(40), primary_key=True), Column("valor", String(200)))
usuarios = Table("usuarios", md, Column("id", Integer, primary_key=True),
                 Column("usuario", String(40), unique=True, nullable=False), Column("nombre", String(80), nullable=False),
                 Column("rol", String(20), nullable=False), Column("pin_hash", String(200), nullable=False),
                 Column("activo", Boolean, nullable=False, default=True),
                 Column("intentos", Integer, nullable=False, default=0), Column("bloqueado_hasta", DateTime))
almacenes = Table("almacenes", md, Column("id", Integer, primary_key=True),
                  Column("nombre", String(80), unique=True, nullable=False),
                  Column("clase", String(20), nullable=False),  # Explosivo | Accesorio | General
                  Column("capacidad_kg", Float))
labores = Table("labores", md, Column("id", Integer, primary_key=True),
                Column("codigo", String(40), unique=True, nullable=False), Column("nombre", String(80)),
                Column("activo", Boolean, nullable=False, default=True))
materiales = Table("materiales", md, Column("id", Integer, primary_key=True),
                   Column("codigo", String(30), unique=True, nullable=False), Column("nombre", String(120), nullable=False),
                   Column("categoria", String(30), nullable=False), Column("clase", String(20), nullable=False),
                   Column("unidad", String(15), nullable=False), Column("kg_por_unidad", Float),
                   Column("costo", Float, nullable=False, default=0), Column("proveedor", String(80)),
                   Column("plazo_dias", Float, nullable=False, default=7), Column("plazo_desv", Float, nullable=False, default=0),
                   Column("stock_min", Float, nullable=False, default=0), Column("multiplo", Float, nullable=False, default=1),
                   Column("criticidad", String(12), nullable=False, default="Esencial"),
                   Column("almacen_id", ForeignKey("almacenes.id"), nullable=False),
                   Column("criterios", String(20)),  # V, E o D en cada criterio de criticidad
                   Column("activo", Boolean, nullable=False, default=True))
pedidos = Table("pedidos", md, Column("id", Integer, primary_key=True), Column("codigo", String(20), unique=True),
                Column("fecha", DateTime, nullable=False), Column("labor_id", ForeignKey("labores.id"), nullable=False),
                Column("guardia", String(10)), Column("solicitante_id", ForeignKey("usuarios.id"), nullable=False),
                Column("prioridad", String(10), nullable=False), Column("fecha_requerida", Date, nullable=False),
                Column("origen", String(20), nullable=False), Column("disparo", String(40)),
                Column("estado", String(12), nullable=False), Column("aprobador_id", ForeignKey("usuarios.id")),
                Column("nota", String(300)), Index("ix_ped_estado", "estado"))
items = Table("pedido_items", md, Column("id", Integer, primary_key=True),
              Column("pedido_id", ForeignKey("pedidos.id"), nullable=False, index=True),
              Column("material_id", ForeignKey("materiales.id"), nullable=False),
              Column("solicitada", Float, nullable=False), Column("aprobada", Float, nullable=False, default=0),
              Column("despachada", Float, nullable=False, default=0), Column("devuelta", Float, nullable=False, default=0),
              Column("diseno", Float), CheckConstraint("devuelta <= despachada + 0.000001"),
              CheckConstraint("despachada <= aprobada + 0.000001"))
eventos = Table("pedido_eventos", md, Column("id", Integer, primary_key=True),
                Column("pedido_id", ForeignKey("pedidos.id"), nullable=False, index=True), Column("fecha", DateTime, nullable=False),
                Column("usuario_id", ForeignKey("usuarios.id"), nullable=False), Column("accion", String(30), nullable=False),
                Column("detalle", String(400)))
compras = Table("compras", md, Column("id", Integer, primary_key=True), Column("codigo", String(20), unique=True),
                Column("material_id", ForeignKey("materiales.id"), nullable=False), Column("cantidad", Float, nullable=False),
                Column("recibida", Float, nullable=False, default=0), Column("fecha", DateTime, nullable=False),
                Column("fecha_esperada", Date, nullable=False), Column("fecha_recepcion", DateTime),
                Column("proveedor", String(80)), Column("costo", Float, nullable=False),
                Column("estado", String(12), nullable=False), Column("usuario_id", ForeignKey("usuarios.id"), nullable=False))
# Libro de movimientos: solo se agregan filas. El stock es la suma de "cantidad".
movimientos = Table("movimientos", md, Column("id", Integer, primary_key=True), Column("fecha", DateTime, nullable=False),
                    Column("tipo", String(12), nullable=False), Column("material_id", ForeignKey("materiales.id"), nullable=False),
                    Column("lote", String(40), nullable=False), Column("vencimiento", Date),
                    Column("cantidad", Float, nullable=False), Column("costo_unit", Float, nullable=False),
                    Column("labor_id", ForeignKey("labores.id")), Column("item_id", ForeignKey("pedido_items.id")),
                    Column("compra_id", ForeignKey("compras.id")), Column("ref_id", ForeignKey("movimientos.id")),
                    Column("usuario_id", ForeignKey("usuarios.id"), nullable=False), Column("receptor", String(80)),
                    Column("documento", String(60)), Column("nota", String(300)),
                    Index("ix_mov_mat_fecha", "material_id", "fecha"))


conteos = Table("conteos", md, Column("id", Integer, primary_key=True), Column("fecha", DateTime, nullable=False),
                Column("material_id", ForeignKey("materiales.id"), nullable=False, index=True), Column("lote", String(40), nullable=False),
                Column("sistema", Float, nullable=False), Column("contado", Float, nullable=False),
                Column("usuario_id", ForeignKey("usuarios.id"), nullable=False))
equipos = Table("equipos", md, Column("id", Integer, primary_key=True), Column("codigo", String(30), unique=True, nullable=False),
                Column("tipo", String(40), nullable=False), Column("modelo", String(80)),
                Column("capacidad", Float), Column("nominal", Float),  # producción por ciclo; rendimiento nominal por hora
                Column("activo", Boolean, nullable=False, default=True))
equipo_estados = Table("equipo_estados", md, Column("id", Integer, primary_key=True),
                       Column("equipo_id", ForeignKey("equipos.id"), nullable=False), Column("inicio", DateTime, nullable=False),
                       Column("fin", DateTime), Column("estado", String(15), nullable=False), Column("motivo", String(40)),
                       Column("labor_id", ForeignKey("labores.id")), Column("usuario_id", ForeignKey("usuarios.id"), nullable=False),
                       Index("ix_est_equipo", "equipo_id", "inicio"))
equipo_ciclos = Table("equipo_ciclos", md, Column("id", Integer, primary_key=True),
                      Column("equipo_id", ForeignKey("equipos.id"), nullable=False), Column("fecha", DateTime, nullable=False),
                      Column("n", Integer, nullable=False), Column("cantidad", Float, nullable=False), Column("dur_min", Float),
                      Column("labor_id", ForeignKey("labores.id")), Column("usuario_id", ForeignKey("usuarios.id"), nullable=False),
                      Index("ix_cic_equipo", "equipo_id", "fecha"))


def _actualizar(m):
    """Agrega a una base de una versión anterior las columnas nuevas (todas admiten vacío)."""
    ins = inspect(m)
    for t in md.sorted_tables:
        hay = {k["name"] for k in ins.get_columns(t.name)}
        for k in t.c:
            if k.name not in hay:
                with m.begin() as c:
                    c.exec_driver_sql(f"ALTER TABLE {t.name} ADD COLUMN {k.name} {k.type.compile(m.dialect)}")


def crear_motor(url=None):
    url = url or os.environ.get("DATABASE_URL")
    if not url:
        carpeta = Path(__file__).resolve().parent.parent / "datos"
        carpeta.mkdir(exist_ok=True)
        vieja = carpeta / "rumi_almacen.db"  # nombre de la v0.1: si existe, se siguen usando esos datos
        url = f"sqlite:///{vieja if vieja.exists() else carpeta / 'rumi_tambo.db'}"
    for pre in ("postgres://", "postgresql://"):  # se fija el controlador: SQLAlchemy 2.1 cambió el que usa por defecto
        if url.startswith(pre):
            url = "postgresql+psycopg2://" + url[len(pre):]
    if url.startswith("sqlite"):
        m = create_engine(url, connect_args={"timeout": 20, "check_same_thread": False})

        @event.listens_for(m, "connect")
        def _con(c, _):
            c.isolation_level = None
            c.execute("PRAGMA foreign_keys=ON")
            c.execute("PRAGMA journal_mode=WAL")

        @event.listens_for(m, "begin")
        def _beg(c):  # un solo escritor a la vez: dos despachos no toman el mismo stock
            c.exec_driver_sql("BEGIN IMMEDIATE")
    else:
        m = create_engine(url, pool_pre_ping=True, pool_size=5)
    md.create_all(m)
    _actualizar(m)
    return m
