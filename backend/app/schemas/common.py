from typing import Any, ClassVar, Self

from pydantic import BaseModel, ConfigDict, field_validator, model_validator

NUL = "\x00"


class RequestModel(BaseModel):
    """Base for request bodies. Text is trimmed, so a blank value fails `min_length`, and NUL
    characters are refused because PostgreSQL can't store them."""

    model_config = ConfigDict(str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def _reject_nul(cls, value: Any) -> Any:
        if isinstance(value, str) and NUL in value:
            raise ValueError("must not contain null characters")
        return value


class PatchModel(RequestModel):
    """Base for PATCH bodies: omitted fields are untouched; explicit null is only allowed for
    fields listed in `NULLABLE_FIELDS`."""

    NULLABLE_FIELDS: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _reject_null_for_required_fields(self) -> Self:
        for field in self.model_fields_set - self.NULLABLE_FIELDS:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self

    def changes(self) -> dict[str, object]:
        """Only the fields the client actually sent."""
        return self.model_dump(exclude_unset=True)
