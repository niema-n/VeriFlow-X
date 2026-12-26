"""P1.1 tests. PostgreSQL cases require an explicitly authorized temporary cluster.

To opt in, supply VERIFLOW_P11_TEST_POSTGRES_URL and
VERIFLOW_P11_TEST_POSTGRES_CLUSTER_ID. Use a loopback postgresql+psycopg URL
(with an explicit role/port, without a password or query) for a disposable
database named veriflow_p11_test. The role must be able to inspect the cluster
identity and create a temporary test schema. Use libpq's private passfile
mechanism if authentication requires it.
For Docker port forwarding, VERIFLOW_P11_TEST_POSTGRES_SERVER may specify
the expected address:port inside the attested container.
"""

import io
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from backend.app.core.config import settings
from backend.app.db.database import Base
from backend.app.models import Document, IngestionJob, Invoice, InvoiceValidationEvent
from backend.app.models.ingestion_job import JobStatus
from backend.app.services import ingestion_job_service as jobs


REVISION = "be3e1f7c2a10"
PARENT = "7c2a91d4e5b3"
PROTECTED_PORTS = {5432, 45434, 55432, 55433}
PROTECTED_CLUSTERS = {"7713975692207310828", "7717006409320213000", "7717077683738413364"}


@pytest.fixture
def sessions(isolated_app):
    return isolated_app["sessions"]


@pytest.fixture
def time(monkeypatch):
    timestamp = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def advance(seconds):
        nonlocal timestamp
        timestamp += timedelta(seconds=seconds)
        return timestamp

    monkeypatch.setattr(jobs, "_now", lambda db: timestamp)
    return advance


def utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


def create(db, key="request-1", **overrides):
    values = {"source": "manual", "document_type": "invoice", "object_ref": "objects/example.pdf"}
    return jobs.create_job(db, idempotency_key=key, **{**values, **overrides})


def test_create_and_idempotent_replay_after_claim(sessions, time):
    with sessions() as db:
        assert jobs.get_job(db, 100) is None
        first = create(db, content_sha256="A" * 64)
        assert sa.inspect(first).detached and not db.in_transaction()
        assert first.status == JobStatus.PENDING and first.attempts == 0
        assert first.content_sha256 == "a" * 64
        claimed = jobs.claim_job(db, "worker")
        replayed = create(db, content_sha256="a" * 64)
        assert (replayed.id, replayed.attempts, replayed.lease_token) == (first.id, 1, claimed.lease_token)
        assert jobs.get_job(db, first.id).status == JobStatus.RUNNING
        assert create(db, key="request-2").id != first.id
        assert db.scalar(sa.select(sa.func.count()).select_from(IngestionJob)) == 2


@pytest.mark.parametrize("changed", [
    {"source": "stream"}, {"document_type": "receipt"}, {"object_ref": "other.pdf"},
    {"content_sha256": "b" * 64}, {"max_attempts": 2},
])
def test_same_key_different_input_conflicts(sessions, changed):
    with sessions() as db:
        original = create(db)
        with pytest.raises(jobs.IdempotencyConflict):
            create(db, **changed)
        assert jobs.get_job(db, original.id).object_ref == original.object_ref
        assert db.scalar(sa.select(sa.func.count()).select_from(IngestionJob)) == 1


@pytest.mark.parametrize("invalid", [
    {"object_ref": None}, {"object_ref": " "}, {"source": ""},
    {"document_id": True}, {"max_attempts": 0}, {"content_sha256": "z" * 64},
])
def test_invalid_input_does_not_enqueue(sessions, invalid):
    with sessions() as db:
        with pytest.raises(ValueError):
            create(db, **invalid)
        assert db.scalar(sa.select(sa.func.count()).select_from(IngestionJob)) == 0


@pytest.mark.parametrize("change", [
    {"idempotency_key": "request-2"}, {"object_ref": None}, {"status": "unknown"},
    {"attempts": -1}, {"max_attempts": 0}, {"next_attempt_at": None},
    {"worker_id": "worker"}, {"result": {"not": "completed"}},
])
def test_postgres_compatible_database_constraints_in_sqlite(sessions, change):
    with sessions() as db:
        job = create(db)
        create(db, key="request-2")
        with pytest.raises(IntegrityError), db.begin():
            db.execute(sa.update(IngestionJob).where(IngestionJob.id == job.id).values(**change))
        assert jobs.get_job(db, job.id).status == JobStatus.PENDING


def test_missing_document_violates_foreign_key(sessions):
    with sessions() as db:
        with pytest.raises(IntegrityError):
            create(db, object_ref=None, document_id=987)
        assert db.scalar(sa.select(sa.func.count()).select_from(IngestionJob)) == 0


def test_heartbeat_and_valid_completion(sessions, time):
    with sessions() as db:
        job = create(db)
        with pytest.raises(jobs.InvalidJobTransition):
            jobs.complete_job(db, job.id, "worker", uuid4())
        claimed = jobs.claim_job(db, "worker", lease_seconds=30)
        assert claimed.id == job.id
        assert jobs.claim_job(db, "another") is None
        time(5)
        short = jobs.renew_lease(db, job.id, "worker", claimed.lease_token, lease_seconds=1)
        assert utc(short.lease_expires_at) == utc(claimed.lease_expires_at)
        renewed = jobs.renew_lease(db, job.id, "worker", claimed.lease_token, lease_seconds=60)
        assert renewed.lease_token == claimed.lease_token
        assert utc(renewed.lease_expires_at) > utc(claimed.lease_expires_at)
        with pytest.raises(jobs.InvalidJobTransition):
            jobs.fail_job(db, job.id, "wrong-worker", renewed.lease_token, error="failed")
        with pytest.raises(ValueError):
            jobs.complete_job(db, job.id, "worker", renewed.lease_token, result={"value": float("nan")})
        succeeded = jobs.complete_job(db, job.id, "worker", renewed.lease_token, result={"pages": 3})
        assert succeeded.status == JobStatus.SUCCEEDED and not db.in_transaction()
        assert succeeded.result == {"pages": 3} and succeeded.error is None
        assert succeeded.lease_expires_at is succeeded.next_attempt_at is succeeded.lease_token is None
        with pytest.raises(jobs.InvalidJobTransition):
            jobs.complete_job(db, job.id, "worker", renewed.lease_token)


def test_retry_backoff_and_exhausted_budget(sessions, time):
    with sessions() as db:
        first = create(db)
        for attempt, delay in ((1, 30), (2, 60), (3, None)):
            reserved = jobs.claim_job(db, "worker")
            assert reserved.attempts == attempt
            retry = jobs.fail_job(db, first.id, "worker", reserved.lease_token, error="transient")
            assert retry.error == "transient" and retry.lease_token is None
            if delay:
                assert retry.status == JobStatus.PENDING
                assert utc(retry.next_attempt_at) == time(0) + timedelta(seconds=delay)
                time(delay - 1)
                assert jobs.claim_job(db, "worker") is None
                time(1)
            else:
                assert retry.status == JobStatus.FAILED and retry.next_attempt_at is None
        assert jobs.claim_job(db, "worker") is None


def test_explicit_terminal_failure(sessions):
    with sessions() as db:
        create(db, max_attempts=10)
        reserved = jobs.claim_job(db, "worker")
        failed = jobs.fail_job(db, reserved.id, "worker", reserved.lease_token, error="permanent", retryable=False)
        assert failed.status == JobStatus.FAILED and failed.attempts == 1
        assert jobs.recover_expired_jobs(db) == 0


def test_recovery_expires_and_fences_old_token_even_for_same_worker(sessions, time):
    seen = []
    with sessions() as db:
        create(db, max_attempts=2)
        create(db, key="other", max_attempts=1)
        first = jobs.claim_job(db, "worker", lease_seconds=5)
        second = jobs.claim_job(db, "worker", lease_seconds=5)
        assert jobs.recover_expired_jobs(db) == 0
        time(5)
        with pytest.raises(jobs.InvalidJobTransition, match="expiré"):
            jobs.renew_lease(db, first.id, "worker", first.lease_token)
        with pytest.raises(jobs.InvalidJobTransition, match="expiré"):
            jobs.complete_job(db, first.id, "worker", first.lease_token, persist=lambda work: seen.append(work))
        assert jobs.recover_expired_jobs(db, limit=1) == 1
        assert jobs.get_job(db, first.id).status == JobStatus.PENDING
        assert jobs.get_job(db, second.id).status == JobStatus.RUNNING
        assert jobs.recover_expired_jobs(db) == 1
        assert jobs.get_job(db, second.id).status == JobStatus.FAILED
        assert jobs.recover_expired_jobs(db) == 0
        time(30)
        fresh = jobs.claim_job(db, "worker")
        assert fresh.id == first.id and fresh.lease_token != first.lease_token
        with pytest.raises(jobs.InvalidJobTransition):
            jobs.complete_job(db, first.id, "worker", first.lease_token, persist=lambda work: seen.append(work))
        assert not seen


def new_document(filename):
    return Document(filename=filename, document_type="invoice", supplier="Synthetic")


def test_business_writes_and_job_commit_atomically(sessions):
    def write(work):
        work.add(new_document("synthetic.pdf"))
        work.commit()  # The service that owns this write may commit its own session.

    def write_then_fail(work):
        write(work)
        raise RuntimeError("synthetic persistence failure")

    with sessions() as db:
        create(db)
        assigned = jobs.claim_job(db, "worker")
        with pytest.raises(RuntimeError, match="synthetic persistence failure"):
            jobs.complete_job(db, assigned.id, "worker", assigned.lease_token, persist=write_then_fail)
        assert jobs.get_job(db, assigned.id).status == JobStatus.RUNNING
        with sessions() as observer:
            assert observer.scalar(sa.select(sa.func.count()).select_from(Document)) == 0
        jobs.complete_job(db, assigned.id, "worker", assigned.lease_token, persist=write)
        with pytest.raises(jobs.InvalidJobTransition):
            jobs.complete_job(db, assigned.id, "worker", assigned.lease_token, persist=write)
    with sessions() as observer:
        assert observer.scalar(sa.select(sa.func.count()).select_from(Document)) == 1
        assert observer.get(IngestionJob, assigned.id).status == JobStatus.SUCCEEDED


@pytest.mark.parametrize("status", ["pending", "approved", "rejected"])
def test_success_keeps_document_and_financial_states(sessions, status):
    with sessions() as db:
        with db.begin():
            doc = new_document("synthetic.pdf")
            db.add(doc)
            db.flush()
            invoice = Invoice(document_id=doc.id, requires_review=True, validation_status=status)
            db.add(invoice)
            db.flush()
            doc_id, invoice_id = doc.id, invoice.id
        create(db, document_id=doc_id, object_ref=None)
        assigned = jobs.claim_job(db, "worker")
        jobs.complete_job(db, assigned.id, "worker", assigned.lease_token, result={"processed": True})
        assert db.get(Document, doc_id).status == "registered"
        invoice = db.get(Invoice, invoice_id)
        assert (invoice.validation_status, invoice.requires_review) == (status, True)
        assert db.scalar(sa.select(sa.func.count()).select_from(InvoiceValidationEvent)) == 0


def test_postgresql_claim_sql_locks_and_skips_busy_rows(time):
    query = jobs._claim_query(time(0)).compile(dialect=postgresql.dialect())
    sql = " ".join(str(query).split())
    assert "WHERE ingestion_jobs.status =" in sql
    assert "ORDER BY ingestion_jobs.next_attempt_at, ingestion_jobs.id" in sql
    assert "LIMIT" in sql and sql.endswith("FOR UPDATE SKIP LOCKED")


def test_migration_model_parity_and_offline_upgrade_downgrade(monkeypatch):
    config = Config("alembic.ini")
    directory = ScriptDirectory.from_config(config)
    heads = directory.get_heads()
    assert len(heads) == 1
    assert REVISION in {step.revision for step in directory.iterate_revisions(heads[0], "base")}
    migration = directory.get_revision(REVISION)
    assert migration.down_revision == PARENT
    model = Base.metadata.tables["ingestion_jobs"]
    metadata = sa.MetaData()
    Document.__table__.to_metadata(metadata)

    class Recorder:
        def create_table(self, name, *args, **kwargs):
            return sa.Table(name, metadata, *args, **kwargs)

        def create_index(self, name, table, columns):
            return sa.Index(name, *(metadata.tables[table].c[column] for column in columns))

    monkeypatch.setattr(migration.module, "op", Recorder())
    migration.module.upgrade()
    reflected = metadata.tables[model.name]
    dialect = postgresql.dialect()

    # P1.3 adds nullable batch metadata to this same table in a later revision.
    batch_columns = {"batch_id", "batch_position"}
    batch_constraints = {"uq_ingestion_jobs_batch_position", "ck_ingestion_jobs_batch_position",
                         "fk_ingestion_jobs_batch_id"}

    def shape(table):
        return (
            [str(sa.schema.CreateColumn(c).compile(dialect=dialect)) for c in table.c if c.name not in batch_columns],
            {str(sa.schema.AddConstraint(c).compile(dialect=dialect)) for c in table.constraints
             if c.name not in batch_constraints},
            {str(sa.schema.CreateIndex(i).compile(dialect=dialect)) for i in table.indexes},
            table.c.result.type.none_as_null,
        )

    assert shape(reflected) == shape(model)
    monkeypatch.setattr(settings, "DATABASE_URL", "postgresql+psycopg://offline.invalid/verification")

    def forbid_connection(*args, **kwargs):
        pytest.fail("La migration hors ligne ne doit ouvrir aucune connexion")

    monkeypatch.setattr(sa.engine.Engine, "connect", forbid_connection)
    for action, interval in (("upgrade", f"{PARENT}:{REVISION}"), ("downgrade", f"{REVISION}:{PARENT}")):
        output = io.StringIO()
        offline = Config("alembic.ini", output_buffer=output)
        getattr(command, action)(offline, interval, sql=True)
        sql = output.getvalue()
        assert "ALTER TABLE" not in sql
        if action == "upgrade":
            assert sql.count("CREATE TABLE ") == 1 and "CREATE TABLE ingestion_jobs (" in sql
            assert sql.count("CREATE INDEX ") == 2 and "DROP " not in sql
        else:
            assert sql.count("DROP TABLE ") == 1 and "DROP TABLE ingestion_jobs;" in sql
            assert sql.count("DROP INDEX ") == 2


def isolated_postgres_target(raw_url, cluster):
    try:
        url = sa.engine.make_url(raw_url)
    except (ValueError, sa.exc.ArgumentError):
        raise ValueError("URL de test PostgreSQL invalide.") from None
    if (url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or url.port is None or url.port in PROTECTED_PORTS or not url.username
            or url.database != "veriflow_p11_test" or url.password is not None or url.query
            or not cluster or not cluster.isascii() or not cluster.isdecimal() or cluster in PROTECTED_CLUSTERS):
        raise ValueError("La cible doit être un PostgreSQL temporaire explicitement autorisé.")
    return url


@pytest.mark.parametrize("port", [None, *sorted(PROTECTED_PORTS)])
def test_opt_in_guard_refuses_protected_ports(port):
    suffix = f":{port}" if port is not None else ""
    with pytest.raises(ValueError, match="temporaire"):
        isolated_postgres_target(f"postgresql+psycopg://runner@127.0.0.1{suffix}/veriflow_p11_test", "1234")


@pytest.mark.parametrize("cluster", sorted(PROTECTED_CLUSTERS))
def test_opt_in_guard_refuses_known_cluster_even_on_alternate_port(cluster):
    with pytest.raises(ValueError, match="temporaire"):
        isolated_postgres_target("postgresql+psycopg://runner@127.0.0.1:55435/veriflow_p11_test", cluster)


@pytest.fixture
def postgres_sessions():
    address = os.environ.get("VERIFLOW_P11_TEST_POSTGRES_URL")
    cluster = os.environ.get("VERIFLOW_P11_TEST_POSTGRES_CLUSTER_ID")
    if not address and not cluster:
        pytest.skip("PostgreSQL isolé P1.1 non autorisé/configuré.")
    url = isolated_postgres_target(address or "", cluster)
    host, port = os.environ.get("VERIFLOW_P11_TEST_POSTGRES_SERVER", f"127.0.0.1:{url.port}").rsplit(":", 1)
    expected_identity = (cluster, host, int(port), url.database, url.username, url.username)
    schema = "p11_" + uuid4().hex
    engine = sa.create_engine(url, poolclass=NullPool, hide_parameters=True, connect_args={
        "hostaddr": "127.0.0.1", "connect_timeout": 5,
        "options": f"-c search_path={schema},pg_catalog -c statement_timeout=8000 -c lock_timeout=5000",
    })

    @sa.event.listens_for(engine, "connect")
    def verify_cluster(raw, _record):
        try:
            with raw.cursor() as cursor:
                cursor.execute("""
                    SELECT system_identifier::text, host(inet_server_addr()), inet_server_port(),
                           current_database(), session_user, current_user
                    FROM pg_catalog.pg_control_system()
                """)
                if cursor.fetchone() != expected_identity:
                    raise RuntimeError("Identité du PostgreSQL de test inattendue.")
            raw.rollback()
        except BaseException:
            raw.close()
            raise

    created = False
    try:
        with engine.begin() as connection:
            connection.execute(sa.schema.CreateSchema(schema))
            assert connection.scalar(sa.text("SELECT current_schema()")) == schema
            revisions = ScriptDirectory.from_config(Config("alembic.ini")).walk_revisions()
            with Operations.context(MigrationContext.configure(connection)):
                for revision in reversed(list(revisions)):
                    revision.module.upgrade()
        created = True
        yield sessionmaker(engine)
    finally:
        try:
            if created:
                with engine.begin() as connection:
                    connection.execute(sa.schema.DropSchema(schema, cascade=True))
        finally:
            engine.dispose()


def test_postgres_two_workers_and_concurrent_idempotence(postgres_sessions):
    barrier = Barrier(2)

    def compete(worker):
        with postgres_sessions.kw["bind"].connect() as connection, postgres_sessions(bind=connection) as db:
            pid = connection.scalar(sa.text("SELECT pg_backend_pid()"))
            connection.rollback()
            barrier.wait(timeout=8)
            created = create(db)
            barrier.wait(timeout=8)
            claimed = jobs.claim_job(db, worker)
            return pid, created.id, claimed

    with ThreadPoolExecutor(max_workers=2) as workers:
        futures = [workers.submit(compete, worker) for worker in ("worker-a", "worker-b")]
        first, second = (future.result(timeout=20) for future in futures)
    assert first[0] != second[0]
    assert first[1] == second[1]
    claimed = [row[2] for row in (first, second) if row[2] is not None]
    assert len(claimed) == 1 and claimed[0].attempts == 1
    with postgres_sessions() as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(IngestionJob)) == 1


def test_postgres_skip_locked_and_fenced_completion(postgres_sessions):
    with postgres_sessions() as db:
        first = create(db)
        second = create(db, key="other")
    with postgres_sessions() as blocker, blocker.begin():
        lock_pid = blocker.scalar(sa.text("SELECT pg_backend_pid()"))
        blocker.execute(sa.select(IngestionJob).where(IngestionJob.id == first.id).with_for_update())
        with postgres_sessions.kw["bind"].connect() as connection, postgres_sessions(bind=connection) as worker:
            worker_pid = connection.scalar(sa.text("SELECT pg_backend_pid()"))
            connection.rollback()
            assert worker_pid != lock_pid
            claimed = jobs.claim_job(worker, "worker")
            assert claimed.id == second.id

    with postgres_sessions() as db:
        pending = jobs.claim_job(db, "worker")
        assert pending.id == first.id
        with db.begin():
            db.execute(sa.update(IngestionJob).where(IngestionJob.id == first.id).values(
                lease_expires_at=sa.func.clock_timestamp() - sa.text("interval '1 second'"),
            ))
        assert jobs.recover_expired_jobs(db) == 1
        with db.begin():
            db.execute(sa.update(IngestionJob).where(IngestionJob.id == first.id).values(
                next_attempt_at=sa.func.clock_timestamp(),
            ))
        fresh = jobs.claim_job(db, "worker")
        assert fresh.id == pending.id and fresh.lease_token != pending.lease_token
        with pytest.raises(jobs.InvalidJobTransition):
            jobs.complete_job(db, first.id, "worker", pending.lease_token,
                              persist=lambda work: pytest.fail("bail obsolète accepté"))

        def interrupt(work):
            work.add(new_document("rolled-back.pdf"))
            work.commit()
            raise RuntimeError("interruption synthétique")

        with pytest.raises(RuntimeError, match="interruption synthétique"):
            jobs.complete_job(db, first.id, "worker", fresh.lease_token, persist=interrupt)
        with postgres_sessions() as observer:
            assert observer.get(IngestionJob, first.id).status == JobStatus.RUNNING
            assert observer.scalar(sa.select(sa.func.count()).select_from(Document)) == 0
        result = jobs.complete_job(db, first.id, "worker", fresh.lease_token,
                                   persist=lambda work: work.add(new_document("synthetic.pdf")))
        assert result.status == JobStatus.SUCCEEDED
        assert db.scalar(sa.select(sa.func.count()).select_from(Document)) == 1

