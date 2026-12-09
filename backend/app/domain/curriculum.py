"""Curriculum item model. Content files arrive in Phase 4; the planner takes a sequence of these."""

from typing import Annotated

from pydantic import Field

from app.domain.schemas import CefrLevel, DomainModel, IdStr, Text


class SkillItem(DomainModel):
    """One curriculum item (grammar point, vocabulary set, sound, chunk)."""

    skill_id: IdStr
    level: CefrLevel
    order: Annotated[int, Field(ge=0)]
    prerequisites: tuple[IdStr, ...] = ()
    title: Text
