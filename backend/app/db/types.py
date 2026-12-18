import enum

from sqlalchemy import Enum

ENUM_COLUMN_LENGTH = 20


def string_enum(enum_class: type[enum.StrEnum], constraint_name: str) -> Enum:
    """Store a StrEnum as VARCHAR + CHECK constraint.

    Avoids native PostgreSQL enum types, which need extra migration steps to change.
    `constraint_name` must be unique per table (it names the CHECK constraint).
    """
    return Enum(
        enum_class,
        native_enum=False,
        create_constraint=True,
        length=ENUM_COLUMN_LENGTH,
        name=constraint_name,
        validate_strings=True,
    )
