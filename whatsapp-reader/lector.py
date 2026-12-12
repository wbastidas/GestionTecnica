"""Lector de grupos de WhatsApp (SOLO LECTURA) para el Centro de Incidentes.

- Modo "real": WhatsApp Web en un navegador Chromium con perfil persistente (la sesión se vincula una vez con el
  código QR desde el teléfono corporativo). Lee los mensajes nuevos de los grupos configurados y los envía a la API.
  Nunca escribe, responde ni reenvía: no usa el cuadro de texto ni el teclado dentro de los chats.
- Modo "simulado": genera mensajes FICTICIOS para demostración y pruebas.

Cada envío va firmado con HMAC-SHA256 ("marca_de_tiempo." + cuerpo) con el secreto compartido con la API.
Si la sesión pide QR o se desconecta, informa el estado para que el sistema alerte a operadores y administradores."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import random
import signal
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

log = logging.getLogger("lector")

API = os.environ.get("LECTOR_API_URL", "http://api:8000/api/internal/whatsapp")
SECRETO = os.environ.get("GT_WHATSAPP_HMAC_SECRET", "")
MODO = os.environ.get("LECTOR_MODO", "simulado")
FUENTE = os.environ.get("GT_WHATSAPP_MODO", "web")  # web, business o ambos
GRUPOS = [g.strip() for g in os.environ.get("LECTOR_GRUPOS", "").split(",") if g.strip()]
INTERVALO = int(os.environ.get("LECTOR_INTERVALO_SEG", "60"))
DATOS = Path(os.environ.get("LECTOR_DATOS", "/datos"))
TZ = timezone(timedelta(hours=-5))  # America/Guayaquil (sin horario de verano)

_parar = False


def _senal(*_):
    global _parar
    _parar = True


# ---------------- Envío firmado ----------------
def firmar(cuerpo: bytes, marca: int | None = None) -> dict[str, str]:
    marca = marca or int(time.time())
    firma = hmac.new(SECRETO.encode(), f"{marca}.".encode() + cuerpo, hashlib.sha256).hexdigest()
    return {"X-Marca-Tiempo": str(marca), "X-Firma": firma, "Content-Type": "application/json"}


def enviar(ruta: str, datos: dict, cliente: httpx.Client) -> dict | None:
    cuerpo = json.dumps(datos, ensure_ascii=False, default=str).encode()
    for intento in range(4):
        try:
            r = cliente.post(f"{API}{ruta}", content=cuerpo, headers=firmar(cuerpo), timeout=30)
            if r.status_code < 500:
                if r.status_code >= 400:
                    log.error("La API rechazó %s: %s %s", ruta, r.status_code, r.text[:300])
                    return None
                return r.json()
        except httpx.HTTPError as e:
            log.warning("API no disponible (%s), reintento %s", e, intento + 1)
        time.sleep(2 ** intento)
    return None


def estado(cliente: httpx.Client, valor: str, detalle: str = "") -> None:
    enviar("/estado", {"estado": valor, "detalle": detalle[:1000]}, cliente)


def enviar_lote(cliente: httpx.Client, mensajes: list[dict]) -> None:
    for i in range(0, len(mensajes), 500):
        r = enviar("/mensajes", {"mensajes": mensajes[i:i + 500]}, cliente)
        if r:
            log.info("Lote enviado: %s", r)


# ---------------- Modo simulado (datos ficticios) ----------------
SECTORES = ["La Lolita", "Las Piñas", "Los Pinos", "Centro", "Bellavista", "San Miguel", "Chirijo", "Valdez"]
CALLES = ["calle 21 de Agosto", "Av. Chirijos", "calle García Moreno", "calle Bolívar", "calle 9 de Octubre",
          "calle Juan Montalvo", "calle Pedro Carbo", "calle Rocafuerte"]
FRASES = [
    "No hay luz en {calle} #{n}, sector {sector}",
    "Urgente cable caído frente a {calle} #{n}, {sector}",
    "Bajo voltaje en {sector}, los focos están bajos, {calle}",
    "La luminaria del poste en {calle} #{n} está apagada",
    "Chisporroteo en el poste de {calle} {sector}, sale humo",
    "Buenas tardes compañeros",
    "Ok, recibido 👍",
]


def simulados(r: random.Random) -> list[dict]:
    ahora = datetime.now(TZ)
    res = []
    for _ in range(r.randint(0, 3)):
        texto = r.choice(FRASES).format(calle=r.choice(CALLES), n=r.randint(100, 2500), sector=r.choice(SECTORES))
        res.append({"grupo": r.choice(GRUPOS or ["Reclamos Milagro (demo)"]), "remitente": f"09{r.randint(10**7, 10**8 - 1)}",
                    "fecha": (ahora - timedelta(seconds=r.randint(0, INTERVALO))).isoformat(), "texto": texto})
    return res


def bucle_simulado(cliente: httpx.Client) -> None:
    r = random.Random()
    while not _parar:
        estado(cliente, "CONECTADO", "Modo simulado (mensajes ficticios)")
        m = simulados(r)
        if m:
            enviar_lote(cliente, m)
        _esperar(INTERVALO)


# ---------------- Modo real (WhatsApp Web, solo lectura) ----------------
# Los selectores de WhatsApp Web cambian con el tiempo: se pueden ajustar por variables de entorno sin recompilar.
SEL = {
    "qr": os.environ.get("SEL_QR", "canvas[aria-label], div[data-ref]"),
    "lista_chats": os.environ.get("SEL_LISTA", "#pane-side"),
    "buscar": os.environ.get("SEL_BUSCAR", "div[contenteditable='true'][data-tab='3']"),
    "chat_titulo": os.environ.get("SEL_CHAT", "span[title='{grupo}']"),
    "mensaje": os.environ.get("SEL_MENSAJE", "div.message-in, div.message-out"),
    "meta": os.environ.get("SEL_META", "div.copyable-text"),
    "texto": os.environ.get("SEL_TEXTO", "span.selectable-text"),
}


def _vistos() -> dict[str, list[str]]:
    f = DATOS / "vistos.json"
    return json.loads(f.read_text()) if f.exists() else {}


def _guardar_vistos(v: dict[str, list[str]]) -> None:
    (DATOS / "vistos.json").write_text(json.dumps({k: x[-2000:] for k, x in v.items()}))


def _fecha_meta(meta: str) -> tuple[datetime, str | None]:
    """data-pre-plain-text: "[14:05, 12/11/2026] Nombre o número: " """
    try:
        dentro, resto = meta.split("]", 1)
        hora, dia = [x.strip() for x in dentro.strip("[").split(",")]
        f = datetime.strptime(f"{dia} {hora}", "%d/%m/%Y %H:%M").replace(tzinfo=TZ)
        return f, resto.strip().rstrip(":").strip() or None
    except (ValueError, IndexError):
        return datetime.now(TZ), None


def leer_grupo(pagina, grupo: str, vistos: set[str]) -> list[dict]:
    pagina.click(SEL["chat_titulo"].format(grupo=grupo.replace("'", "\\'")), timeout=15000)
    pagina.wait_for_timeout(1500)
    res = []
    for burbuja in pagina.query_selector_all(SEL["mensaje"])[-80:]:
        meta_el = burbuja.query_selector(SEL["meta"])
        texto_el = burbuja.query_selector(SEL["texto"])
        if not meta_el or not texto_el:
            continue
        meta = meta_el.get_attribute("data-pre-plain-text") or ""
        texto = texto_el.inner_text().strip()
        clave = hashlib.sha256(f"{grupo}|{meta}|{texto}".encode()).hexdigest()
        if clave in vistos or not texto:
            continue
        vistos.add(clave)
        fecha, remitente = _fecha_meta(meta)
        res.append({"grupo": grupo, "remitente": remitente, "fecha": fecha.isoformat(), "texto": texto})
    return res


def bucle_real(cliente: httpx.Client) -> None:
    from playwright.sync_api import TimeoutError as Agotado
    from playwright.sync_api import sync_playwright

    if not GRUPOS:
        log.error("Configure LECTOR_GRUPOS con los nombres exactos de los grupos a leer")
        estado(cliente, "ERROR", "Sin grupos configurados")
        return
    DATOS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(str(DATOS / "perfil"), headless=True, locale="es-EC",
                                                    timezone_id="America/Guayaquil")
        pagina = ctx.pages[0] if ctx.pages else ctx.new_page()
        pagina.goto("https://web.whatsapp.com", wait_until="domcontentloaded")
        vistos_todos = _vistos()
        while not _parar:
            try:
                pagina.wait_for_selector(f"{SEL['lista_chats']}, {SEL['qr']}", timeout=60000)
                if pagina.query_selector(SEL["qr"]) and not pagina.query_selector(SEL["lista_chats"]):
                    pagina.screenshot(path=str(DATOS / "qr.png"))
                    estado(cliente, "REQUIERE_QR", "Escanee el código QR (archivo qr.png en el volumen del lector)")
                    _esperar(30)
                    continue
                nuevos = []
                for g in GRUPOS:
                    vistos = set(vistos_todos.get(g, []))
                    nuevos += leer_grupo(pagina, g, vistos)
                    vistos_todos[g] = list(vistos)
                _guardar_vistos(vistos_todos)
                estado(cliente, "CONECTADO", f"{len(GRUPOS)} grupos leídos")
                if nuevos:
                    enviar_lote(cliente, nuevos)
            except Agotado:
                estado(cliente, "DESCONECTADO", "WhatsApp Web no respondió")
                pagina.reload()
            except Exception as e:  # noqa: BLE001
                log.exception("Error del lector")
                estado(cliente, "ERROR", str(e))
            _esperar(INTERVALO)
        ctx.close()


def _esperar(seg: int) -> None:
    for _ in range(seg):
        if _parar:
            return
        time.sleep(1)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    if len(SECRETO) < 32:
        log.error("GT_WHATSAPP_HMAC_SECRET debe tener al menos 32 caracteres")
        return 2
    signal.signal(signal.SIGTERM, _senal)
    signal.signal(signal.SIGINT, _senal)
    if FUENTE == "business":
        # Los mensajes llegan por el webhook oficial de WhatsApp Business: este lector queda en reposo
        log.info("GT_WHATSAPP_MODO=business: el lector de WhatsApp Web no se usa; queda en reposo")
        while not _parar:
            time.sleep(5)
        return 0
    with httpx.Client() as cliente:
        log.info("Lector de WhatsApp en modo %s", MODO)
        (bucle_real if MODO == "real" else bucle_simulado)(cliente)
        estado(cliente, "DESCONECTADO", "Lector detenido")
    return 0


if __name__ == "__main__":
    sys.exit(main())
