"""Pruebas: base SQLite temporal con los datos ficticios de demostración.

Con GT_PRUEBAS_DATABASE_URL se puede apuntar a una MariaDB de pruebas (vacía)."""
from __future__ import annotations

import os
import tempfile

_dir = tempfile.mkdtemp(prefix="gt-pruebas-")
os.environ["GT_DATABASE_URL"] = os.environ.get("GT_PRUEBAS_DATABASE_URL", f"sqlite:///{_dir}/gestion.db")
os.environ.update({"GT_ENTORNO": "pruebas", "GT_AUTH_MODE": "dev", "GT_STORAGE_BACKEND": "local",
                   "GT_STORAGE_LOCAL_DIR": f"{_dir}/archivos", "GT_COOKIE_SECURE": "true", "GT_USAR_REDIS": "false",
                   "GT_WHATSAPP_HMAC_SECRET": "secreto-de-pruebas-whatsapp-0123456789",
                   # Todas las pruebas salen de la misma IP: los límites por IP se prueban aparte (test_windows.py)
                   "GT_LIMITE_IP_GENERAL": "10000000", "GT_LIMITE_IP_AUTH": "10000000"})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, get_engine  # noqa: E402


@pytest.fixture(scope="session")
def bd():
    from app import models  # noqa: F401
    from app.core import esquema_mariadb
    from app.seed.demo import sembrar_demo

    motor = get_engine()
    Base.metadata.drop_all(motor)
    Base.metadata.create_all(motor)
    with motor.begin() as conn:
        esquema_mariadb.aplicar(conn)
    with SessionLocal() as s:
        sembrar_demo(s, dias_ot=3, calcular=True)
    return motor


@pytest.fixture(scope="session")
def app(bd):
    from app.main import app as aplicacion

    return aplicacion


@pytest.fixture(scope="session")
def como(app):
    """como("usuario") devuelve un cliente con sesión iniciada y token CSRF."""
    clientes: dict[str, TestClient] = {}

    def _como(username: str) -> TestClient:
        if username not in clientes:
            c = TestClient(app, base_url="https://testserver")
            r = c.post("/api/auth/dev-login", json={"username": username})
            assert r.status_code == 200, r.text
            c.headers["X-CSRF-Token"] = c.cookies.get("gt_csrf")
            clientes[username] = c
        return clientes[username]

    return _como


@pytest.fixture()
def db(bd):
    with SessionLocal() as s:
        yield s
