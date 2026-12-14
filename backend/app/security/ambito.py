"""Control de acceso por ámbito (unidad, zona, subestación, alimentador)."""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Alimentador, Ambito, Subestacion


@dataclass
class AmbitoUsuario:
    todo: bool = False
    zonas_completas: set[int] = field(default_factory=set)
    zonas_parciales: set[int] = field(default_factory=set)  # zonas con al menos parte del ámbito
    subestaciones: set[int] = field(default_factory=set)
    alimentadores: set[int] = field(default_factory=set)

    def permite(self, zona_id: int | None = None, alimentador_id: int | None = None) -> bool:
        if self.todo:
            return True
        if alimentador_id is not None:
            return alimentador_id in self.alimentadores
        if zona_id is not None:
            return zona_id in self.zonas_parciales
        return False

    def permite_zona_completa(self, zona_id: int | None) -> bool:
        return self.todo or (zona_id is not None and zona_id in self.zonas_completas)

    def filtro(self, col_zona=None, col_alimentador=None, permitir_sin_ubicacion: bool = False):
        """Condición SQL para filtrar consultas por ámbito."""
        if self.todo:
            return None
        conds = []
        if col_alimentador is not None and self.alimentadores:
            conds.append(col_alimentador.in_(self.alimentadores))
        if col_zona is not None:
            zonas = self.zonas_completas if col_alimentador is not None else self.zonas_parciales
            if zonas:
                if col_alimentador is not None:
                    conds.append((col_alimentador.is_(None)) & col_zona.in_(zonas))
                else:
                    conds.append(col_zona.in_(zonas))
        if permitir_sin_ubicacion:
            sin = []
            if col_zona is not None:
                sin.append(col_zona.is_(None))
            if col_alimentador is not None:
                sin.append(col_alimentador.is_(None))
            if sin:
                from sqlalchemy import and_
                conds.append(and_(*sin))
        if not conds:
            from sqlalchemy import false
            return false()
        return or_(*conds)


def resolver_ambito(db: Session, usuario_id: int) -> AmbitoUsuario:
    amb = AmbitoUsuario()
    for a in db.scalars(select(Ambito).where(Ambito.usuario_id == usuario_id)):
        if a.nivel == "UN":
            amb.todo = True
        elif a.nivel == "ZONA" and a.ref_id is not None:
            amb.zonas_completas.add(a.ref_id)
            amb.zonas_parciales.add(a.ref_id)
            for al_id, se_id in db.execute(
                select(Alimentador.id, Alimentador.subestacion_id).where(Alimentador.zona_id == a.ref_id)
            ):
                amb.alimentadores.add(al_id)
                amb.subestaciones.add(se_id)
        elif a.nivel == "SUBESTACION" and a.ref_id is not None:
            se = db.get(Subestacion, a.ref_id)
            if se:
                amb.subestaciones.add(se.id)
                amb.zonas_parciales.add(se.zona_id)
                amb.alimentadores.update(
                    db.scalars(select(Alimentador.id).where(Alimentador.subestacion_id == se.id))
                )
        elif a.nivel == "ALIMENTADOR" and a.ref_id is not None:
            al = db.get(Alimentador, a.ref_id)
            if al:
                amb.alimentadores.add(al.id)
                amb.subestaciones.add(al.subestacion_id)
                amb.zonas_parciales.add(al.zona_id)
    return amb
