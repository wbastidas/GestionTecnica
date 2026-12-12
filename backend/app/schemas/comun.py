from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_serializer

T = TypeVar("T")


class Esquema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid", str_strip_whitespace=True)


class Salida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @field_serializer("*", when_used="json")
    def _decimal(self, v: Any):
        if isinstance(v, Decimal):
            return float(v)
        return v


class Pagina(BaseModel, Generic[T]):
    total: int
    items: list[T]


class Coordenadas(Esquema):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    precision_m: float | None = Field(default=None, ge=0, le=10000)


class Decision(Esquema):
    decision: str = Field(pattern="^(APROBADO|RECHAZADO|DEVUELTO)$")
    comentario: str | None = Field(default=None, max_length=600)


class FotoRef(Esquema):
    archivo_id: int
    tipo: str = Field(pattern="^(PLACA|ESTRUCTURA_ANTES|ESTRUCTURA_DESPUES|PUESTA_TIERRA|OTRA)$")


class Ok(BaseModel):
    ok: bool = True
    mensaje: str | None = None
    id: int | None = None
    fecha: datetime | None = None
