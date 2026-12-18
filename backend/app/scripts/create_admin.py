"""Bootstrap the first administrator (self-registration only ever creates EMPLOYEE accounts).

Usage (from the repo root):
    PYTHONPATH=backend python -m app.scripts.create_admin --email admin@example.com --name "Admin"
The password is read interactively, or from WORKMIND_ADMIN_PASSWORD for non-interactive setups.
"""

import argparse
import getpass
import os
import sys

from app.core.errors import ConflictError
from app.db.session import get_sessionmaker
from app.models.user import Role
from app.schemas.user import UserCreate
from app.services import user_service


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()

    password = os.environ.get("WORKMIND_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    data = UserCreate(email=args.email, full_name=args.name, password=password)

    with get_sessionmaker()() as db:
        try:
            user = user_service.register(db, data, role=Role.ADMIN)
        except ConflictError as exc:
            print(f"error: {exc.message}", file=sys.stderr)
            return 1
    print(f"Created admin user id={user.id} email={user.email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
