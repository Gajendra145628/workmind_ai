"""Rebuild FAISS indexes from the chunk text stored in PostgreSQL.

Use after changing EMBEDDING_MODEL, after restoring a database backup, or if index files were
lost or corrupted. PostgreSQL is the source of truth, so this is always safe to run.

Usage (from the repo root):
    PYTHONPATH=backend python -m app.scripts.rebuild_index              # every project
    PYTHONPATH=backend python -m app.scripts.rebuild_index --project-id 3
"""

import argparse

from sqlalchemy import select

from app.db.session import get_sessionmaker
from app.kb.runtime import get_knowledge_base
from app.models.project import Project
from app.services.document_service import rebuild_index_from_database


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-id", type=int, help="Only rebuild this project's index")
    args = parser.parse_args()

    kb = get_knowledge_base()
    with get_sessionmaker()() as db:
        project_ids = [args.project_id] if args.project_id else list(db.scalars(select(Project.id)))
        for project_id in project_ids:
            count = rebuild_index_from_database(db, kb, project_id)
            print(f"project {project_id}: indexed {count} chunks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
