"""Motor de base de datos, sesión y tipos comunes."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, Integer, MetaData, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.config import get_settings

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# BIGINT en MariaDB, INTEGER en SQLite (para autoincremento en pruebas)
BigId = BigInteger().with_variant(Integer, "sqlite")


class UTCDateTime(TypeDecorator):
    """Guarda fechas en UTC sin zona y las devuelve con zona UTC."""

    impl = DateTime
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name in ("mysql", "mariadb"):
            from sqlalchemy.dialects.mysql import DATETIME

            return dialect.type_descriptor(DATETIME(fsp=6))  # microsegundos: la huella de auditoría los incluye
        return dialect.type_descriptor(DateTime())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Se requiere fecha con zona horaria")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


def ahora() -> datetime:
    return datetime.now(UTC)


_engine = None
_SessionLocal: sessionmaker | None = None


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        url = get_settings().database_url
        cfg = get_settings()
        kwargs: dict = {"pool_pre_ping": True, "future": True}
        if url.startswith("sqlite"):
            # timeout = espera ante un bloqueo de escritura (busy_timeout) antes de fallar con "database is locked"
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": cfg.sqlite_espera_s}
            kwargs.update(pool_size=cfg.bd_pool, max_overflow=cfg.bd_pool_extra)
        else:
            kwargs.update(pool_size=cfg.bd_pool, max_overflow=cfg.bd_pool_extra, pool_recycle=1800)
        _engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - solo sqlite
                preparar_sqlite(dbapi_conn, cfg.sqlite_espera_s)
        _SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=False)
    return _engine


def preparar_sqlite(dbapi_conn, espera_s: float) -> None:
    """Ajustes por conexión de SQLite para varios procesos y usuarios concurrentes.

    - WAL: los lectores no bloquean al escritor ni al revés (un solo escritor a la vez).
    - busy_timeout: un escritor espera su turno en lugar de fallar de inmediato.
    - synchronous=NORMAL: seguro con WAL; ante un corte de energía se pierde como mucho la última transacción.
    - foreign_keys: SQLite no valida claves foráneas si no se pide.
    El controlador sqlite3 de Python solo abre transacción (BEGIN) antes de la primera escritura, así que las
    lecturas no retienen instantáneas y no hay errores SQLITE_BUSY_SNAPSHOT al pasar de leer a escribir."""
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute(f"PRAGMA busy_timeout={int(espera_s * 1000)}")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA temp_store=MEMORY")
    cur.close()


@event.listens_for(Session, "do_orm_execute")
def _bloqueo_para_actualizar_sqlite(estado) -> None:
    """SELECT ... FOR UPDATE en SQLite: toma el bloqueo de escritura antes de leer.

    MariaDB y PostgreSQL bloquean la fila leída con FOR UPDATE hasta el commit; así se serializan la cadena de
    auditoría, las secuencias (códigos INC-AAAA-NNNNNN) y los cambios de estado. SQLite no conoce FOR UPDATE
    (SQLAlchemy lo omite) y su controlador no abre transacción antes de una lectura: dos peticiones simultáneas
    leían el mismo «último valor» (se observó una bifurcación de la cadena de auditoría con 400 inicios de sesión
    concurrentes). Aquí, si la consulta pide FOR UPDATE y la conexión no tiene transacción abierta, se abre con
    BEGIN IMMEDIATE: la transacción espera su turno de escritor (busy_timeout) y desde ese momento todo lo que lee
    está al día y nadie más escribe hasta el commit. Si ya hay transacción, el controlador la abrió antes de una
    escritura y el bloqueo ya está tomado."""
    if not (estado.is_select and getattr(estado.statement, "_for_update_arg", None) is not None):
        return
    conexion = estado.session.connection()
    if conexion.dialect.name != "sqlite":
        return
    if not conexion.connection.driver_connection.in_transaction:
        # Por SQLAlchemy (no por el controlador directo) para que una espera agotada llegue como
        # sqlalchemy.exc.OperationalError y el manejador de app/main.py responda 503 «ocupado», no 500.
        conexion.exec_driver_sql("BEGIN IMMEDIATE")


def es_sqlite(db: Session) -> bool:
    return db.get_bind().dialect.name == "sqlite"


def configurar_engine(url: str):
    """Permite a las pruebas fijar otro motor."""
    global _engine, _SessionLocal
    _engine = None
    _SessionLocal = None
    get_settings().database_url = url
    return get_engine()


def SessionLocal() -> Session:
    get_engine()
    if _SessionLocal is None:
        raise RuntimeError("La base de datos no está configurada")
    return _SessionLocal()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def es_mariadb(db: Session) -> bool:
    return db.get_bind().dialect.name in ("mysql", "mariadb")
