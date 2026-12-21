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
    elif not read_only and db.get_bind().dialect.name == "sqlite":
        # SQLite ignores FOR UPDATE. Reserve the writer before checking revisions.
        connection = db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")
