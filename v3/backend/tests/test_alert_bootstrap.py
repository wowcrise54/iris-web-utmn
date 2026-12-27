"""Exercise the same create_all-before-Alembic order as PostInit on a disposable DB."""
import ast
import os
from pathlib import Path
import runpy
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
import pytest
import sqlalchemy as sa


APP = Path(__file__).resolve().parents[1] / "source/app"


def create_models(conn):
    # Load the real declarations without importing the configured application.
    db = runpy.run_path(str(APP / "extensions.py"))["SQLAlchemy"]()
    db.engines[None] = conn
    env = {**vars(sa), "db": db}
    sa.Table("alerts", db.metadata, sa.Column("alert_id", sa.BigInteger, primary_key=True),
             sa.Column("alert_customer_id", sa.BigInteger), sa.Column("alert_source_content", sa.JSON))
    for filename, name in (("models", "ServerSettings"), ("alerts", "AlertAnalysis")):
        path = APP / f"models/{filename}.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        model = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == name)
        exec(compile(ast.Module(body=[model], type_ignores=[]), str(path), "exec"), env)
    db.create_all(bind_key=None)


@pytest.mark.parametrize("initial", ["fresh", "existing", "migration_only"])
def test_alert_bootstrap(initial):
    url = os.getenv("IRIS_ASSIGNMENT_TEST_URL")
    if not url:
        pytest.skip("Requires a disposable PostgreSQL database")
    engine = sa.create_engine(url)
    schema = "bootstrap_" + uuid4().hex
    try:
        # All DDL and data are rolled back when the connection closes.
        with engine.connect() as conn:
            sql = conn.exec_driver_sql
            sql(f"CREATE SCHEMA {schema}")
            sql(f"SET LOCAL search_path TO {schema}")
            if initial != "fresh":
                sql("CREATE TABLE server_settings (id int PRIMARY KEY, chatbot_enabled boolean)")
                sql("INSERT INTO server_settings VALUES (1, true)")
            if initial == "migration_only":
                sql("CREATE TABLE alerts (alert_id bigint PRIMARY KEY, alert_customer_id bigint, alert_source_content json)")
            else:
                create_models(conn)
            if initial == "fresh":
                sql("INSERT INTO server_settings (id, chatbot_enabled) VALUES (1, true)")
            revisions = [runpy.run_path(str(APP / f"alembic/versions/utmn_{key}01.py"))
                         for key in ("alert_yuki", "yuki_coverage", "alert_assignment")]
            with Operations.context(MigrationContext.configure(conn)):
                for migration in revisions:
                    migration["upgrade"]()
                assert sql("SELECT chatbot_enabled, chatbot_auto_alerts, alert_assignment_users, "
                           "alert_assignment_last_id FROM server_settings").one() == (True, False, [], None)
                sql("INSERT INTO alerts (alert_id) VALUES (1)")
                assert sql("SELECT count(*) FROM alert_analysis").scalar() == 0
                sql("UPDATE server_settings SET chatbot_auto_alerts=true, alert_assignment_users='[4,2]', "
                    "alert_assignment_last_id=4")
                sql("INSERT INTO alerts (alert_id) VALUES (2)")
                sql("UPDATE alert_analysis SET coverage='{}'")
                create_models(conn)
                for migration in revisions:
                    migration["upgrade"]()
                assert sql("SELECT alert_assignment_users, alert_assignment_last_id FROM server_settings").one() == ([4, 2], 4)
                assert sql("SELECT alert_id, state, coverage FROM alert_analysis").one() == (2, "queued", {})
                sql("INSERT INTO alerts (alert_id) VALUES (3)")
                assert sql("SELECT count(*) FROM alert_analysis WHERE alert_id=3").scalar() == 1
                indexes = {i["name"] for i in sa.inspect(conn).get_indexes("alert_analysis")}
                assert {"ix_alert_analysis_alert_id", "ix_alert_analysis_updated", "ix_alert_analysis_queue"} <= indexes
                # A same-name column with the wrong type must never be treated
                # as a valid ORM column, nor silently rewritten by a migration.
                sql("ALTER TABLE server_settings ALTER COLUMN alert_assignment_users DROP DEFAULT")
                sql("ALTER TABLE server_settings ALTER COLUMN alert_assignment_users TYPE text "
                    "USING alert_assignment_users::text")
                with pytest.raises(RuntimeError, match="alert_assignment_users"):
                    revisions[-1]["upgrade"]()
                assert sql("SELECT alert_assignment_users FROM server_settings").scalar() == "[4,2]"
    finally:
        engine.dispose()
