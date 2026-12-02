"""Small durable workspace. SQLite transactions coordinate the UI and worker."""
from __future__ import annotations
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import time
import uuid
from platformdirs import user_data_dir
from .storage_guard import activity, exclusive, mutation

# Render-time reads may fall back to a previous view. Never shorten a worker
# transaction or a user mutation running concurrently in another context.
_DISPLAY_READ = ContextVar('bactologix_display_read', default=False)


@contextmanager
def display_read():
    token = _DISPLAY_READ.set(True)
    try:
        yield
    finally:
        _DISPLAY_READ.reset(token)


CONTROL_TIMEOUT = .05
CONTROL_BACKOFF = (.05, .1, .2)
CONTROL_ITEMS = {'disk_safety', 'disk_safety_requests', 'job_telemetry', 'job_usage_history',
                 'desktop_sessions', 'desktop_browser', 'job_owners', 'processes'}


def transient_lock(exc):
    code = getattr(exc, 'sqlite_errorcode', None)
    if code is not None:
        return (code & 0xff) in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_PROTOCOL}
    # Exact fallback also supports Python/SQLite builds without error-code metadata.
    return str(exc).lower() in {'database is locked', 'database table is locked', 'locking protocol'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def workspace(path=None):
    from .channels import current, default_workspace
    key = "BACTOLOGIX_DEV_HOME" if current() == "dev" else "BACTOLOGIX_HOME"
    return Path(path or os.environ.get(key) or default_workspace()).expanduser().resolve()


def identifier(prefix):
    return prefix + "-" + uuid.uuid4().hex[:12]


class Store:
    def __init__(self, home=None):
        self.home = workspace(home)
        from .channels import claim
        self.channel = claim(self.home)
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        for name in ("logs", "runs", "sources", "controllers", "envs", "resources"):
            from .channels import owned
            owned(self, self.home / name, name)
            (self.home / name).mkdir(exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS items (
                  kind TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL,
                  PRIMARY KEY(kind,id));
                CREATE TABLE IF NOT EXISTS jobs (
                  id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
                  status TEXT NOT NULL, created TEXT NOT NULL, started TEXT,
                  finished TEXT, error TEXT, cancel INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS job_queue (
                  job_id TEXT PRIMARY KEY, position INTEGER NOT NULL,
                  held INTEGER NOT NULL DEFAULT 0 CHECK(held IN (0,1)));
            """)

        from .draft_edits import recover
        recover(self)

    @contextmanager
    def connect(self, *, timeout=30):
        if _DISPLAY_READ.get():
            timeout = min(.25, timeout)
        db = sqlite3.connect(self.home / "workspace.sqlite3", timeout=timeout)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @contextmanager
    def keep_wal_open(self):
        # Register one idle reader with SQLite during a workflow or installation.
        # No open cursor or transaction pins a snapshot or blocks checkpoints.
        with self.connect() as db:
            db.execute('SELECT id FROM jobs LIMIT 1').close()
            yield

    def control_read(self, reader, on_retry=None):
        """Retry a complete read transaction, never a partially committed write.

        Four short attempts keep cancellation and disk checks within their normal
        polling budget; the ordinary 30-second database timeout is unsuitable here.
        """
        from .supervision import MonitoringInterrupted
        for attempt in range(len(CONTROL_BACKOFF) + 1):
            try:
                with self.connect(timeout=CONTROL_TIMEOUT) as db:
                    db.execute('BEGIN')
                    return reader(db)
            except sqlite3.Error as exc:
                retry = transient_lock(exc) and attempt < len(CONTROL_BACKOFF)
                if on_retry is not None:
                    on_retry(exc, attempt + 1)
                if not retry:
                    raise MonitoringInterrupted('Execution monitoring lost access to workspace control data: ' + str(exc)) from exc
                time.sleep(CONTROL_BACKOFF[attempt])
            except (ValueError, TypeError) as exc:
                raise MonitoringInterrupted('Workspace control metadata could not be read: ' + str(exc)) from exc

    def control_state(self, jid, on_retry=None):
        def read(db):
            job = db.execute('SELECT kind,status,cancel FROM jobs WHERE id=?', (jid,)).fetchone()
            if job is None:
                from .supervision import MonitoringInterrupted
                raise MonitoringInterrupted('Execution monitoring cannot find its saved job.')
            if job['kind'] == 'app_update':
                return dict(job, owner=None, session=None)
            row = db.execute("SELECT body FROM items WHERE kind='job_owners' AND id=?", (jid,)).fetchone()
            owner = json.loads(row[0]) if row else None
            if row and (not isinstance(owner, str) or not owner):
                raise ValueError('Invalid desktop owner identity')
            row = db.execute("SELECT body FROM items WHERE kind='desktop_sessions' AND id=?", (owner,)).fetchone() if owner else None
            session = json.loads(row[0]) if row else None
            if row and not isinstance(session, dict):
                raise ValueError('Invalid desktop session metadata')
            return dict(job, owner=owner, session=session)
        return self.control_read(read, on_retry)

    def put_process(self, jid, value):
        """Bounded control bookkeeping; never delay the disk watchdog for 30s."""
        with self.connect(timeout=CONTROL_TIMEOUT) as db:
            db.execute("INSERT INTO items VALUES ('processes',?,?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body", (jid, json.dumps(value)))

    def put(self, kind, key, value):
        guarded = kind in {'samples', 'runs', 'installs', 'configs', 'database_locations',
                           'database_downloads', 'database_builds', 'reference_packages',
                           'reports', 'report_refreshes', 'run_visibility'} or kind == 'settings'
        if guarded:
            with activity(self):
                return self._put(kind, key, value)
        return self._put(kind, key, value)

    def _put(self, kind, key, value):
        if self.channel == 'dev':
            from .channels import owned
            if kind == 'installs':
                for field in ('source', 'controller', 'rule_cache'):
                    if value.get(field): owned(self, value[field], field)
            if kind == 'settings' and key == 'conda' and value:
                if Path(value).resolve() != (self.home / 'tools/miniforge/bin/conda').resolve():
                    raise ValueError('Dev uses only its dedicated Conda installation.')
        with self.connect(timeout=CONTROL_TIMEOUT if kind in CONTROL_ITEMS else 30) as db:
            db.execute("INSERT INTO items VALUES (?,?,?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body",
                       (kind, key, json.dumps(value)))
        return value

    def get(self, kind, key, default=None):
        if kind in CONTROL_ITEMS:
            def read(db):
                row = db.execute("SELECT body FROM items WHERE kind=? AND id=?", (kind, key)).fetchone()
                return json.loads(row[0]) if row else default
            return self.control_read(read)
        with self.connect() as db:
            row = db.execute("SELECT body FROM items WHERE kind=? AND id=?", (kind, key)).fetchone()
        return json.loads(row[0]) if row else default

    def all(self, kind):
        with self.connect() as db:
            rows = db.execute("SELECT body FROM items WHERE kind=? ORDER BY rowid DESC", (kind,)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def register_run(self, run):
        self.register_runs([run])

    @mutation
    def register_runs(self, runs, *, sources=(), receipt=None, sample=None, review_check=None):
        from .runs import register_sample_record, run_status
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            related = {source['id']: [] for source in sources}
            if related:
                placeholders = ','.join('?' for _ in related)
                jobs = db.execute("SELECT id,kind,status,payload FROM jobs WHERE kind='workflow' "
                                  f"AND json_extract(payload,'$.run_id') IN ({placeholders}) ORDER BY rowid DESC", list(related))
                for job in jobs:
                    payload = json.loads(job['payload'])
                    related[payload['run_id']].append(dict(job, payload=payload))
            for source in sources:
                sid = source['id']
                row = db.execute("SELECT body FROM items WHERE kind='runs' AND id=?", (sid,)).fetchone()
                archived = db.execute("SELECT 1 FROM items WHERE kind='run_visibility' AND id=? "
                                      "AND json_extract(body,'$.archived')=1", (sid,)).fetchone()
                if not row or json.loads(row[0]) != source or archived or run_status(source, related[sid], False) != 'completed':
                    raise ValueError('A source run changed while creating these drafts. Refresh and choose its outputs again.')
            if review_check is not None:
                for run in runs:
                    review_check(db, run)
            if sample:
                register_sample_record(db, sample)
            if receipt:
                # The acknowledgement and draft commit together. A duplicate delivery
                # rolls back the competing batch, whose caller removes its staged files.
                request_id, signature, *recovery = receipt
                record = {'signature': signature, 'run_id': runs[0]['id'],
                          'sample': runs[0]['sample']['id'], 'tool': runs[0]['tool']}
                if request_id.startswith('lucy-plan-'):
                    from .run_revisions import signature as run_signature
                    record['run_signature'] = run_signature(runs[0])
                if recovery:
                    record['recovery_digest'] = recovery[0]
                db.execute("INSERT INTO items VALUES ('lucy_draft_receipts',?,?)",
                           (request_id, json.dumps(record)))
            for run in runs:
                row = db.execute("SELECT body FROM items WHERE kind='installs' AND id=?", (run['installation'],)).fetchone()
                installed = json.loads(row[0]) if row else {}
                if not installed.get('ready') or installed.get('version', {}).get('commit') != run['commit']:
                    raise ValueError('The installation changed or was removed while creating this draft. Refresh and try again.')
                db.execute("INSERT INTO items VALUES ('runs',?,?)", (run['id'], json.dumps(run)))

    @mutation
    def activate_installation(self, key):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute("SELECT body FROM items WHERE kind='installs' AND id=?", (key,)).fetchone()
            item = json.loads(row[0]) if row else {}
            if not item.get('ready'):
                raise ValueError('This installation is no longer ready. Refresh the installation list.')
            db.execute("INSERT INTO items VALUES ('settings',?,?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body",
                       ('active-' + item['tool'], json.dumps(key)))

    def submit(self, kind, payload, *, expected_draft_generation=None, preflight_chain=None):
        with (exclusive(self) if kind in {'storage_cleanup', 'factory_reset'} else activity(self)):
            return self._submit(kind, payload, expected_draft_generation, preflight_chain)

    def _submit(self, kind, payload, expected_draft_generation, preflight_chain=None):
        from . import disk_stop
        jid = identifier("job")
        blocked = disk_stop.snapshot(self)
        if blocked:
            if kind != 'storage_cleanup' or not blocked.get('id'):
                raise ValueError(blocked['reason'])
            # This cleanup goes through the existing idle-workspace, preview,
            # confirmation and worker ownership checks.
            payload = {**payload, 'storage_stop_id': blocked['id']}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if preflight_chain:
                existing = db.execute("SELECT body FROM items WHERE kind='run_preflight_chains' AND id=?",
                                      (preflight_chain['id'],)).fetchone()
                if existing:
                    receipt = json.loads(existing[0])
                    if (receipt['run_id'], receipt['generation']) != (payload['run_id'], expected_draft_generation):
                        raise ValueError('This submission belongs to another run revision.')
                    return receipt['jobs'][0]
            owner = os.environ.get('BACTOLOGIX_DESKTOP_SESSION')
            if owner:
                import time
                session = db.execute("SELECT body FROM items WHERE kind='desktop_sessions' AND id=?", (owner,)).fetchone()
                state = json.loads(session[0]) if session else {}
                if state.get('phase') != 'ready' or time.time() - state.get('last_seen', 0) > 30:
                    raise ValueError('This desktop session is closing or disconnected. Reopen Bactologix before starting work.')
            if kind in {'check', 'environments', 'database_download', 'database_redownload'} and payload.get('installation'):
                if not db.execute("SELECT 1 FROM items WHERE kind='installs' AND id=?", (payload['installation'],)).fetchone():
                    raise ValueError('This installation was removed. Refresh before starting maintenance.')
            if kind == 'workflow':
                from .variants import lock_active
                if lock_active(db, payload.get('run_id')):
                    raise ValueError('A variant is copying this run. Wait for the snapshot to finish.')
                if expected_draft_generation is not None:
                    run = db.execute("SELECT body FROM items WHERE kind='runs' AND id=?",
                                     (payload['run_id'],)).fetchone()
                    if not run or json.loads(run[0]).get('draft_generation', 0) != expected_draft_generation:
                        raise ValueError('The run changed or was removed before queueing. Reopen the run and try again.')
            pending = db.execute("SELECT kind FROM jobs WHERE status IN ('queued','running')").fetchall()
            if kind == 'isolate_export' and pending:
                raise ValueError('Finish or cancel queued/running jobs before exporting an isolate snapshot.')
            if any(row[0] == 'isolate_export' for row in pending):
                raise ValueError('An isolate export is queued or running. Finish or cancel it before starting other work.')
            if kind in {'storage_cleanup', 'factory_reset'} and pending:
                raise ValueError('Finish or cancel queued/running jobs before deleting stored data.')
            if any(row[0] == "app_update" for row in pending):
                raise ValueError("A Bactologix update is queued or running. Wait for it to finish and restart the app.")
            if kind == "app_update":
                from .queue import control
                if control(db)['paused']:
                    raise ValueError('Resume the queue before installing a Bactologix update.')
            if kind == "app_update" and pending:
                raise ValueError("Finish or cancel queued/running jobs before updating Bactologix.")
            if kind == 'workstation' and any(row[0] == 'workstation' for row in pending):
                raise ValueError('A workstation check is already queued or running.')
            if kind == "workflow":
                visible = db.execute("SELECT body FROM items WHERE kind='run_visibility' AND id=?", (payload["run_id"],)).fetchone()
                if visible and json.loads(visible[0]).get("archived"):
                    raise ValueError("Restore this run from Archived before starting a job.")
                active = db.execute("SELECT payload FROM jobs WHERE kind='workflow' AND status IN ('queued','running')").fetchall()
                if any(json.loads(row[0]).get("run_id") == payload["run_id"] for row in active):
                    raise ValueError("This run already has a queued or active job")
            if kind in {"database_download", "database_redownload"}:
                active = db.execute("SELECT payload FROM jobs WHERE kind IN ('database_download','database_redownload') AND status IN ('queued','running')").fetchall()
                if any(json.loads(row[0]).get("id") == payload["id"] or
                       (json.loads(row[0]).get('tool'), json.loads(row[0]).get('resource')) ==
                       (payload.get('tool'), payload.get('resource')) for row in active):
                    raise ValueError("This database download is already queued or running")
            entries = [(jid, payload)]
            if preflight_chain:
                from .run_preflight_chain import jobs
                entries = jobs(db, preflight_chain, json.loads(run[0]), jid)
            position = max(db.execute('SELECT COALESCE(MAX(position),0) FROM job_queue').fetchone()[0],
                           db.execute('SELECT COALESCE(MAX(rowid),0) FROM jobs').fetchone()[0]) + 1
            for n, (job_id, body) in enumerate(entries):
                db.execute("INSERT INTO jobs(id,kind,payload,status,created) VALUES (?,?,?,'queued',?)",
                           (job_id, kind, json.dumps(body), now()))
                if owner:
                    db.execute("INSERT INTO items VALUES ('job_owners',?,?)", (job_id, json.dumps(owner)))
                db.execute('INSERT INTO job_queue VALUES (?,?,0)', (job_id, position+n))
        return jid

    def jobs(self):
        with self.connect() as db:
            rows = db.execute("SELECT j.*,COALESCE(q.held,0) AS held,COALESCE(q.position,j.rowid) AS queue_position FROM jobs j LEFT JOIN job_queue q ON q.job_id=j.id ORDER BY j.rowid DESC").fetchall()
        return [dict(row, payload=json.loads(row["payload"])) for row in rows]

    def job_display_records(self):
        """Read the per-job display records together for a single workspace snapshot."""
        def read(db):
            records = {kind: {} for kind in (
                'disk_safety', 'disk_safety_requests', 'job_telemetry', 'job_history_hidden')}
            rows = db.execute("SELECT kind,id,body FROM items WHERE kind IN (?,?,?,?)", tuple(records))
            for kind, jid, body in rows:
                records[kind][jid] = json.loads(body)
            return records
        return self.control_read(read)

    def cleared_job_ids(self):
        with self.connect() as db:
            return {row[0] for row in db.execute("SELECT id FROM items WHERE kind='job_history_hidden'")}

    def clear_job_history(self):
        # Select by current status in the write statement. A queued or running
        # attempt can finish later, even if it was submitted before this clear.
        with self.connect() as db:
            return db.execute("""
                INSERT INTO items(kind,id,body)
                SELECT 'job_history_hidden', id, 'true' FROM jobs
                WHERE status IN ('succeeded','failed','cancelled','interrupted')
                ON CONFLICT(kind,id) DO NOTHING
            """).rowcount

    def job(self, jid):
        with self.connect() as db:
            row = db.execute("SELECT j.*,COALESCE(q.held,0) AS held,COALESCE(q.position,j.rowid) AS queue_position FROM jobs j LEFT JOIN job_queue q ON q.job_id=j.id WHERE j.id=?", (jid,)).fetchone()
        return dict(row, payload=json.loads(row["payload"])) if row else None

    def update_job(self, jid, **fields):
        if not fields or not set(fields) <= {"status", "started", "finished", "error", "cancel"}:
            raise ValueError("Invalid job update")
        with self.connect() as db:
            db.execute("UPDATE jobs SET " + ",".join(k + "=?" for k in fields) + " WHERE id=?",
                       (*fields.values(), jid))

    def claim(self):
        from . import disk_stop
        # Production callers own worker.lock, which also serializes both trip and release.
        stop = disk_stop.snapshot(self)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            from .queue import control
            db.execute("""UPDATE jobs AS waiting SET status='cancelled',cancel=1,finished=?,
                          error='A step in this run chain failed, was interrupted or was cancelled.'
                          WHERE waiting.status='queued' AND json_extract(waiting.payload,'$.preflight_chain') IS NOT NULL
                          AND EXISTS (SELECT 1 FROM items AS chain, json_each(chain.body,'$.jobs') AS member
                                      JOIN jobs AS step ON step.id=member.value
                                      WHERE chain.kind='run_preflight_chains' AND chain.id=json_extract(waiting.payload,'$.preflight_chain')
                                        AND (step.status IN ('failed','interrupted','cancelled') OR step.cancel=1))""", (now(),))
            if stop:
                eligibility = "j.kind='storage_cleanup' AND json_extract(j.payload,'$.storage_stop_id')=?"
                parameter = stop.get('id')
            else:
                eligibility = "(?=0 OR j.kind='workflow_unlock')"
                parameter = control(db)['paused']
            row = db.execute("SELECT j.id FROM jobs j LEFT JOIN job_queue q ON q.job_id=j.id "
                             "WHERE j.status='queued' AND j.cancel=0 AND COALESCE(q.held,0)=0 "
                             "AND (json_extract(j.payload,'$.preflight_after') IS NULL OR EXISTS "
                             "(SELECT 1 FROM jobs prior WHERE prior.id=json_extract(j.payload,'$.preflight_after') "
                             "AND prior.status='succeeded' AND prior.cancel=0)) "
                             f"AND {eligibility} ORDER BY COALESCE(q.position,j.rowid),j.rowid LIMIT 1",
                             (parameter,)).fetchone()
            if not row:
                return None
            db.execute("UPDATE jobs SET status='running',started=? WHERE id=?", (now(), row[0]))
        return self.job(row[0])

    def queue_snapshot(self):
        from . import disk_stop
        from .queue import snapshot
        with self.connect() as db:
            db.execute('BEGIN')
            result = snapshot(db)
        stop = disk_stop.snapshot(self)
        if stop:
            result.update(paused=True, pause_reason='workspace_disk_stop', storage_stop=stop)
        return result

    def cancel(self, jid, *, sent_to_worker=False):
        from .desktop import request_live_job_stop
        if not sent_to_worker:
            try:
                sent_to_worker = request_live_job_stop(self, jid)
            except OSError:
                pass  # Still try the durable SQLite flag when local signalling fails.
        # This mutation is idempotent. Retry its entire short transaction only
        # after connect() has rolled back and closed the failed attempt. Re-read
        # status each time: a queued application update may now be installing.
        for attempt in range(len(CONTROL_BACKOFF) + 1):
            try:
                with self.connect(timeout=CONTROL_TIMEOUT) as db:
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute("SELECT kind,status FROM jobs WHERE id=?", (jid,)).fetchone()
                    if row and row[0] == "app_update" and row[1] == "running":
                        raise ValueError("An application update cannot be cancelled while it is installing. Wait for its result.")
                    db.execute("UPDATE jobs SET cancel=1,status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END WHERE id=? AND status IN ('queued','running')", (jid,))
                return
            except sqlite3.Error as exc:
                if not transient_lock(exc):
                    raise
                if attempt >= len(CONTROL_BACKOFF):
                    if sent_to_worker:
                        return  # The running worker has an independent, persisted Stop request.
                    raise
                time.sleep(CONTROL_BACKOFF[attempt])

    def log_path(self, jid):
        if not jid.startswith("job-") or not jid[4:].isalnum():
            raise ValueError("Invalid job ID")
        return self.home / "logs" / (jid + ".log")

