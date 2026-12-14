"""Piezas de la instalación nativa en Windows Server: programador sin Celery, sesiones en archivo, límites por IP,
antivirus Microsoft Defender. Corren también en Linux (no dependen de Windows)."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.core.utilidades import ErrorNegocio

# --- Programador ---------------------------------------------------------------------------------------------

def test_calendario_unico_para_ambos_ejecutores():
    from app.tasks import tareas
    from app.tasks.calendario import CALENDARIO
    from app.tasks.programador import construir

    for _i, funcion, _c, _d in CALENDARIO:
        assert callable(getattr(tareas, funcion)), funcion
    prog = construir(bloqueante=False)
    prog.start(paused=True)
    try:
        trabajos = {j.id: j for j in prog.get_jobs()}
        assert set(trabajos) == {i for i, *_ in CALENDARIO}
        assert all(j.next_run_time is not None for j in trabajos.values())
        nocturna = trabajos["sig-verificacion"].next_run_time
        assert (nocturna.hour, nocturna.minute) == (2, 0)
        assert str(nocturna.tzinfo) == get_settings().zona_horaria
    finally:
        prog.shutdown(wait=False)


def test_celery_usa_el_mismo_calendario():
    pytest.importorskip("celery")
    from app.tasks.calendario import CALENDARIO
    from app.tasks.celery_app import celery

    assert set(celery.conf.beat_schedule) == {i for i, *_ in CALENDARIO}


def test_programador_instancia_unica(tmp_path):
    from app.tasks.programador import BloqueoInstancia

    a, b = BloqueoInstancia(str(tmp_path / "p.lock")), BloqueoInstancia(str(tmp_path / "p.lock"))
    assert a.adquirir() is True
    assert b.adquirir() is False  # segunda copia del servicio
    a.liberar()
    assert b.adquirir() is True
    b.liberar()


def test_tarea_fallida_no_detiene_al_programador(caplog):
    from app.tasks.programador import _envolver

    def rompe():
        raise RuntimeError("falla simulada")

    _envolver("rompe", rompe)()  # no lanza
    assert "estado=error" in caplog.text


def test_ejecutar_tarea_desconocida_es_rechazada():
    from app.tasks.programador import main

    assert main(["--ahora", "os.system"]) == 2


# --- Sesiones en archivo ---------------------------------------------------------------------------------------

def test_almacen_archivo_operaciones_y_vencimiento(tmp_path):
    from app.security.sesiones import _AlmacenArchivo

    a = _AlmacenArchivo(str(tmp_path / "s.db"))
    a.set("k", "v", 60)
    assert a.get("k") == "v"
    a.delete("k")
    assert a.get("k") is None
    a.set("corto", "v", -1)
    assert a.get("corto") is None
    assert [a.incr("c", 60) for _ in range(3)] == [1, 2, 3]
    a.set("vencido", "9", -1)
    assert a.incr("vencido", 60) == 1  # un contador vencido vuelve a empezar


def test_almacen_archivo_incr_concurrente_sin_perder_cuentas(tmp_path):
    """Varios hilos (y procesos, que usan el mismo archivo) cuentan sin pisarse."""
    from app.security.sesiones import _AlmacenArchivo

    a = _AlmacenArchivo(str(tmp_path / "s.db"))
    b = _AlmacenArchivo(str(tmp_path / "s.db"))  # otra "instancia" como la de otro proceso

    def contar(alm):
        for _ in range(100):
            alm.incr("rl", 60)

    hilos = [threading.Thread(target=contar, args=(a if i % 2 else b,)) for i in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert a.incr("rl", 60) == 801


def test_almacen_archivo_varios_procesos_sin_database_is_locked(tmp_path):
    """Regresión (prueba de carga con 4 procesos): escrituras simultáneas desde procesos distintos no fallan."""
    import multiprocessing as mp

    ruta = str(tmp_path / "s.db")
    from app.security.sesiones import _AlmacenArchivo

    _AlmacenArchivo(ruta)
    ctx = mp.get_context("spawn")  # como Windows
    with ctx.Pool(6) as pool:
        resultados = pool.starmap(_martillar, [(ruta, i) for i in range(6)])
    assert all(r == "ok" for r in resultados), resultados
    assert _AlmacenArchivo(ruta).incr("comun", 60) == 6 * 300 + 1


def test_almacen_memoria_purga_vencidos():
    from app.security.sesiones import _AlmacenMemoria

    m = _AlmacenMemoria()
    for i in range(5000):
        m.incr(f"rl:{i}", -1)  # contadores ya vencidos (minutos pasados)
    assert len(m._d) < 2100


def test_rotacion_no_rompe_peticiones_paralelas(monkeypatch):
    from app.security import sesiones

    monkeypatch.setattr(sesiones, "_almacen", sesiones._AlmacenMemoria())
    s = sesiones.crear(1)
    viejo = s.sid
    s.rotada -= 3600  # fuerza la rotación
    s.ultimo_uso -= 120
    nueva = sesiones.tocar(s)
    assert nueva.sid != viejo
    # Una petición que salió con el identificador anterior sigue funcionando unos segundos
    assert sesiones.obtener(viejo).sid == nueva.sid
    # Al cerrar sesión el alias deja de servir
    sesiones.eliminar(nueva.sid)
    assert sesiones.obtener(viejo) is None


def test_tocar_no_escribe_en_cada_peticion(monkeypatch):
    from app.security import sesiones

    alm = sesiones._AlmacenMemoria()
    monkeypatch.setattr(sesiones, "_almacen", alm)
    s = sesiones.crear(1)
    escrituras = []
    original = alm.set
    monkeypatch.setattr(alm, "set", lambda *a: (escrituras.append(a), original(*a)))
    for _ in range(50):
        sesiones.tocar(s)
    assert escrituras == []
    s.ultimo_uso -= sesiones.TOCAR_CADA_S + 1
    sesiones.tocar(s)
    assert len(escrituras) == 1


# --- Límites por IP ----------------------------------------------------------------------------------------------

@pytest.fixture()
def limites_bajos(monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "limite_ip_auth", 5)
    monkeypatch.setattr(cfg, "limite_ip_general", 20)


def test_limite_ip_inicio_de_sesion(app, limites_bajos):
    c = TestClient(app, base_url="https://testserver")
    codigos = [c.post("/api/auth/dev-login", json={"username": "no-existe"},
                      headers={"X-Real-IP": "203.0.113.7"}).status_code for _ in range(8)]
    assert codigos.count(429) >= 3
    # Otra IP no se ve afectada
    assert c.post("/api/auth/dev-login", json={"username": "no-existe"},
                  headers={"X-Real-IP": "203.0.113.8"}).status_code == 401


def test_limite_ip_general(app, limites_bajos):
    c = TestClient(app, base_url="https://testserver")
    codigos = [c.get("/api/config", headers={"X-Real-IP": "198.51.100.9"}).status_code for _ in range(30)]
    assert 429 in codigos
    r = c.get("/api/config", headers={"X-Real-IP": "198.51.100.9"})
    assert r.status_code == 429 and r.headers.get("retry-after")


def test_cuerpo_demasiado_grande_rechazado_sin_leerlo(app):
    c = TestClient(app, base_url="https://testserver")
    r = c.post("/api/auth/dev-login", content=b"{}",
               headers={"Content-Length": str(500 * 1024 * 1024), "Content-Type": "application/json"})
    assert r.status_code == 413


def test_x_real_ip_solo_desde_proxy_confiable():
    from app.security.limites import ip_real

    assert ip_real("127.0.0.1", "10.1.2.3") == "10.1.2.3"
    assert ip_real("172.18.0.5", "10.1.2.3") == "10.1.2.3"  # red interna de Docker
    assert ip_real("192.168.10.20", "10.1.2.3") == "192.168.10.20"  # cliente de la LAN no puede falsificarla
    assert ip_real("8.8.8.8", None) == "8.8.8.8"


# --- Antivirus Microsoft Defender --------------------------------------------------------------------------------

@pytest.mark.parametrize("codigo, error", [(0, None), (2, "malware"), (1, "antivirus")])
def test_defender_codigos_de_salida(monkeypatch, tmp_path, codigo, error):
    import subprocess

    from app.core import archivos

    cfg = get_settings()
    monkeypatch.setattr(cfg, "antivirus", "defender")
    monkeypatch.setattr(cfg, "antivirus_temporal", str(tmp_path))
    vistos = []

    def falso_run(args, **kw):
        vistos.append(args)
        assert kw.get("timeout") and "shell" not in kw
        return SimpleNamespace(returncode=codigo, stdout=b"")

    monkeypatch.setattr(subprocess, "run", falso_run)
    if error:
        with pytest.raises(ErrorNegocio) as e:
            archivos.escanear_antivirus(b"datos")
        assert e.value.detail["codigo"] == error
    else:
        archivos.escanear_antivirus(b"datos")
    assert vistos[0][1:4] == ["-Scan", "-ScanType", "3"]
    assert list(tmp_path.iterdir()) == []  # el temporal se borra siempre


def test_defender_ausente_rechaza_el_archivo(monkeypatch, tmp_path):
    from app.core import archivos

    cfg = get_settings()
    monkeypatch.setattr(cfg, "antivirus", "defender")
    monkeypatch.setattr(cfg, "antivirus_temporal", str(tmp_path))
    monkeypatch.setattr(cfg, "defender_exe", str(tmp_path / "no-existe.exe"))
    with pytest.raises(ErrorNegocio) as e:
        archivos.escanear_antivirus(b"datos")
    assert e.value.detail["codigo"] == "antivirus"


def test_produccion_exige_antivirus_y_almacen_compartido(monkeypatch):
    from app import config

    base = {"GT_ENTORNO": "produccion", "GT_AUTH_MODE": "oidc", "GT_SECRET_KEY": "x" * 40,
            "GT_WHATSAPP_HMAC_SECRET": "y" * 40, "GT_STORAGE_BACKEND": "local",
            "GT_STORAGE_LOCAL_DIR": "/datos/archivos" if __import__("os").name != "nt" else r"D:\\archivos"}
    for k, v in base.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("GT_ANTIVIRUS", raising=False)
    monkeypatch.delenv("GT_CLAMAV_HOST", raising=False)
    config.get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="antivirus"):
            config.get_settings()
        monkeypatch.setenv("GT_ANTIVIRUS", "defender")
        monkeypatch.setenv("GT_ALMACEN_SESIONES", "memoria")
        monkeypatch.setenv("GT_USAR_REDIS", "false")
        config.get_settings.cache_clear()
        with pytest.raises(RuntimeError, match="ALMACEN_SESIONES"):
            config.get_settings()
        monkeypatch.setenv("GT_ALMACEN_SESIONES", "archivo")
        config.get_settings.cache_clear()
        assert config.get_settings().antivirus_efectivo == "defender"
    finally:
        config.get_settings.cache_clear()
        time.sleep(0)


# --- OIDC genérico (Keycloak o AD FS) ----------------------------------------------------------------------------

def test_oidc_mfa_valores_keycloak_y_adfs():
    from app.security.oidc import mfa_valido

    assert mfa_valido(["pwd", "otp"])
    assert mfa_valido("http://schemas.microsoft.com/claims/multipleauthn")  # AD FS lo envía como texto
    assert not mfa_valido(["pwd"])
    assert not mfa_valido(None)


def test_oidc_descubrimiento_para_adfs(monkeypatch):
    from app.security import oidc

    cfg = get_settings()
    monkeypatch.setattr(cfg, "oidc_proveedor", "descubrimiento")
    monkeypatch.setattr(cfg, "oidc_issuer", "https://adfs.ejemplo.test/adfs")
    monkeypatch.setattr(oidc, "_descubierto", {"t": time.time(), "doc": {
        "authorization_endpoint": "https://adfs.ejemplo.test/adfs/oauth2/authorize/",
        "token_endpoint": "https://adfs.ejemplo.test/adfs/oauth2/token/",
        "jwks_uri": "https://adfs.ejemplo.test/adfs/discovery/keys",
        "end_session_endpoint": "https://adfs.ejemplo.test/adfs/oauth2/logout"}})
    url = oidc.url_autorizacion("st", "no", "reto")
    assert url.startswith("https://adfs.ejemplo.test/adfs/oauth2/authorize/?") and "code_challenge=reto" in url
    assert oidc._endpoint("token").endswith("/adfs/oauth2/token/")
    assert oidc.url_cierre(None).startswith("https://adfs.ejemplo.test/adfs/oauth2/logout?")


def test_oidc_keycloak_rutas_fijas():
    from app.security import oidc

    assert "/protocol/openid-connect/auth?" in oidc.url_autorizacion("st", "no", "reto")


def _martillar(ruta: str, n: int) -> str:
    from app.security.sesiones import _AlmacenArchivo

    a = _AlmacenArchivo(ruta)
    try:
        for i in range(300):
            a.incr("comun", 60)
            a.set(f"ses:{n}:{i % 20}", "x" * 300, 60)
            a.get(f"ses:{n}:{i % 20}")
        return "ok"
    except Exception as e:  # noqa: BLE001
        return repr(e)
