from typing import ClassVar, Self

from pydantic import BaseModel, model_validator


class PatchModel(BaseModel):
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
