"""Online upgrade for Celery's independent results database."""
from sqlalchemy import text


def ensure_task_id_index(engine):
    # create_all only adds indexes when it creates a table. Existing installations
    # have a separate iris_tasks bind, outside the main Alembic migrations.
    if engine.dialect.name != 'postgresql':
        return
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
        # Celery may already have created a unique index under a different name.
        has_index = text("""
            SELECT EXISTS (
                SELECT FROM pg_index i
                JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = i.indkey[0]
                JOIN pg_class c ON c.oid = i.indexrelid
                JOIN pg_am am ON am.oid = c.relam
                WHERE i.indrelid = 'public.celery_taskmeta'::regclass
                  AND i.indisvalid AND i.indisready AND i.indpred IS NULL
                  AND a.attname = 'task_id' AND am.amname = 'btree'
            )
        """)
        if conn.scalar(has_index):
            return
        conn.execute(text("""
            CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_celery_taskmeta_task_id
            ON public.celery_taskmeta (task_id)
        """))
        if not conn.scalar(has_index):
            raise RuntimeError("Check invalid or conflicting ix_celery_taskmeta_task_id in iris_tasks")
