"""Mensajes FICTICIOS de grupos de WhatsApp para demostración y pruebas del lector.

Mezcla mensajes con la plantilla de campos en negrita, mensajes libres y conversación que no es reporte."""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from app.connectors.simulado.mundo import Mundo

GRUPOS = ["Reclamos Milagro (demo)", "Guardias UN Milagro (demo)", "Operadores zona sur (demo)"]
LIBRES = [
    ("SIN_ENERGIA_INDIVIDUAL", "Buenas noches, en {direccion} sector {sector} no hay luz desde hace 2 horas"),
    ("SIN_ENERGIA_INDIVIDUAL", "Se fue la luz en mi casa, {direccion}, {ciudad}. Código {codigo}"),
    ("CABLE_CAIDO", "Urgente cable caído en la calle frente a {direccion}, {sector}, hay niños cerca"),
    ("BAJO_VOLTAJE", "Tenemos bajo voltaje en {sector}, los focos están bajos, {direccion}"),
    ("ALUMBRADO_PUBLICO", "La luminaria del poste en {direccion} está apagada hace días, calle oscura"),
    ("CHISPORROTEO_INCENDIO", "Chisporroteo en el poste de {direccion} {sector}, sale humo"),
    ("TRANSFORMADOR_DANADO", "Explotó el transformador en {direccion}, {sector}, todo el sector sin luz"),
    ("CONEXION_ILEGAL", "Hay conexiones ilegales colgados del poste en {direccion}"),
]
CONVERSACION = ["Buenos días compañeros", "Gracias, ya se atendió", "👍", "Ok recibido", "¿Alguien de turno en Naranjito?",
                "La cuadrilla ya va en camino", "Buen trabajo equipo"]


def plantilla(tipo: str, c, r: random.Random) -> str:
    return "\n".join([
        f"*NOMBRES:* {c.nombre}",
        f"*CELULAR:* {c.telefono}",
        f"*DIRECCION:* {c.direccion}",
        f"*REFERENCIA:* {r.choice(['frente a la tienda', 'junto a la iglesia', 'diagonal al parque', 'cerca de la escuela'])}",
        f"*SECTOR:* {c.sector}",
        f"*CIUDAD:* {c.ciudad}",
        f"*CODIGO UNICO:* {c.codigo_unico if r.random() < 0.8 else 'ninguno'}",
        f"*DESCRIPCION:* {r.choice(['sin energía', 'cable caído', 'bajo voltaje', 'luminaria apagada', 'transformador sonando'])}",
    ])


def mensajes(m: Mundo, desde: datetime, hasta: datetime, n: int, semilla: int = 7) -> list[dict]:
    """Devuelve mensajes ordenados por fecha: {grupo, remitente, fecha, texto}."""
    r = random.Random(semilla)  # nosec B311 — datos ficticios reproducibles, no es criptografía
    seg = max(1, int((hasta - desde).total_seconds()))
    res = []
    # Un evento sectorial: varios reclamos del mismo transformador en minutos (posible falla mayor)
    t_evento = desde + timedelta(seconds=int(seg * 0.8))
    trafo = r.choice(m.trafos).codigo_sig
    vecinos = [c for c in m.clientes if c.trafo == trafo][:4]
    for i, c in enumerate(vecinos):
        res.append({"grupo": GRUPOS[0], "remitente": c.telefono, "fecha": t_evento + timedelta(minutes=3 * i),
                    "texto": f"No hay luz en {c.direccion}, {c.sector}. Código {c.codigo_unico}"})
    for _ in range(n):
        c = r.choice(m.clientes)
        fecha = desde + timedelta(seconds=r.randint(0, seg))
        x = r.random()
        if x < 0.15:
            texto = r.choice(CONVERSACION)
        elif x < 0.55:
            texto = plantilla("", c, r)
        else:
            texto = r.choice(LIBRES)[1].format(direccion=c.direccion, sector=c.sector, ciudad=c.ciudad, codigo=c.codigo_unico)
        res.append({"grupo": r.choice(GRUPOS), "remitente": c.telefono if r.random() < 0.7 else f"Guardia {r.randint(1, 9)}",
                    "fecha": fecha, "texto": texto})
    return sorted(res, key=lambda x: x["fecha"])
