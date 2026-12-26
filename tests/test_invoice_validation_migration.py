import io

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql

from backend.app.core.config import settings
from backend.app.db.database import Base
from backend.app.models import InvoiceValidationEvent


REVISION = "0957f1ca8158"
PARENT = "30fcb9a394b0"
TABLE = "invoice_validation_events"
INDEX = "ix_invoice_validation_events_invoice_id"


def test_migration_matches_model_and_only_introduces_its_own_objects(monkeypatch):
    script = ScriptDirectory.from_config(Config("alembic.ini"))
    # A2 ajoute une révision enfant : 0957f1ca8158 reste dans l'unique lignée, sans branche.
    heads = script.get_heads()
    assert len(heads) == 1
    assert REVISION in {r.revision for r in script.iterate_revisions(heads[0], "base")}
    revision = script.get_revision(REVISION)
    assert revision.down_revision == PARENT
    metadata = sa.MetaData()
    for table in Base.metadata.sorted_tables:
        if table.name != TABLE:
            table.to_metadata(metadata)
    operations = []
    class Recorder:
        def create_table(self, name, *args, **kwargs):
            operations.append(("create_table", name))
            return sa.Table(name, metadata, *args, **kwargs)
        def create_index(self, name, table, columns, **kwargs):
            operations.append(("create_index", name, table))
            return sa.Index(name, *[metadata.tables[table].c[c] for c in columns], **kwargs)
        def drop_index(self, name, *, table_name):
            operations.append(("drop_index", name, table_name))
        def drop_table(self, name):
            operations.append(("drop_table", name))
    monkeypatch.setattr(revision.module, "op", Recorder())
    revision.module.upgrade()
    revision.module.downgrade()
    assert operations == [("create_table", TABLE), ("create_index", INDEX, TABLE),
                          ("drop_index", INDEX, TABLE), ("drop_table", TABLE)]

    def schema(table):
        return {
            "columns": [(c.name, str(c.type.compile(dialect=postgresql.dialect())), c.nullable,
                         c.primary_key, c.autoincrement, str(c.server_default)) for c in table.c],
            "foreign_keys": [(fk.parent.name, fk.target_fullname, fk.ondelete) for fk in table.foreign_keys],
            "indexes": [(idx.name, tuple(c.name for c in idx.columns), idx.unique) for idx in table.indexes],
            "checks": sorted((check.name, str(check.sqltext)) for check in table.constraints if isinstance(check, sa.CheckConstraint)),
        }
    assert schema(metadata.tables[TABLE]) == schema(InvoiceValidationEvent.__table__)


def test_postgresql_sql_generation_is_strictly_offline(monkeypatch):
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+psycopg://offline.invalid/audit")
    def forbid_connect(*args, **kwargs):
        raise AssertionError("Une génération SQL hors ligne ne doit pas ouvrir de connexion.")
    monkeypatch.setattr(sa.engine.Engine, "connect", forbid_connect)
    for action, revision_range in (("upgrade", f"{PARENT}:{REVISION}"), ("downgrade", f"{REVISION}:{PARENT}")):
        buffer = io.StringIO()
        config = Config("alembic.ini", output_buffer=buffer)
        getattr(command, action)(config, revision_range, sql=True)
        sql = buffer.getvalue()
        for existing in ("documents", "invoices", "invoice_items", "extraction_results", "invoice_corrections"):
            assert f"ALTER TABLE {existing} " not in sql
            assert f"DROP TABLE {existing};" not in sql
            assert f"CREATE TABLE {existing} (" not in sql
        if action == "upgrade":
            assert sql.count("CREATE TABLE ") == 1
            assert sql.count("CREATE INDEX ") == 1
            assert "DROP " not in sql
            assert "id BIGSERIAL NOT NULL" in sql
            assert "FOREIGN KEY(invoice_id) REFERENCES invoices (id)" in sql
            assert "decided_at TIMESTAMP WITH TIME ZONE NOT NULL" in sql
            assert "previous_status = 'pending'" in sql
            assert "new_status IN ('approved', 'rejected')" in sql
        else:
            assert sql.count("DROP TABLE ") == 1
            assert sql.count("DROP INDEX ") == 1
            assert sql.index(f"DROP INDEX {INDEX}") < sql.index(f"DROP TABLE {TABLE}")
