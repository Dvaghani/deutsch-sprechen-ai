"""Value types shared by every schema module, kept apart so the block catalog (``blocks``) and
the lesson schemas (``schemas``) can both use them without importing each other."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

Text = Annotated[str, StringConstraints(min_length=1)]

# A picture is named by the snake_case folder name of its Fluent Emoji ("Red apple" ->
# "red_apple"). Whether the picture exists is checked against the picture manifest by the
# content validator, not by this type.
PictureId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(?:_[a-z0-9]+)*$")]


class DomainModel(BaseModel):
    """Base for all schema models: immutable, no unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")
