from sqlalchemy import text
from sqlalchemy.orm import Session

# One transaction-scoped lock for the small shared prototype workspace.
def lock_workflow(db: Session, *, read_only: bool = False) -> None:
    if db.get_bind().dialect.name == "postgresql":
        statement = (
            "SELECT pg_advisory_xact_lock_shared(124722235, 2)"
            if read_only else "SELECT pg_advisory_xact_lock(124722235, 2)"
        )
        db.execute(text(statement))
