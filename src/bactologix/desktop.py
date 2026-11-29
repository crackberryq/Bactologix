"""Local desktop supervisor protocol. Never terminate a WSL distribution.

The Windows owner controls a dedicated browser profile. Jobs carry the session
identity in SQLite; shared workers use the existing cooperative cancellation.
"""
from contextlib import contextmanager
import errno
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import uuid

import psutil

from .desktop_reconnect import confirm as confirm_windows_owner
from .store import CONTROL_BACKOFF, CONTROL_TIMEOUT, transient_lock
from .supervision import MonitoringInterrupted


ENV = 'BACTOLOGIX_DESKTOP_SESSION'
STORAGE_SESSION_DIR = 'BACTOLOGIX_WINDOWS_STORAGE_SESSION_DIR'
LEASE_SECONDS = 30
HOST_CLOCK_TOLERANCE = 2.0
HEARTBEAT_EXPIRED = 'The owning desktop session heartbeat expired.'


class _RecheckOutsideTransaction(Exception):
    """WSL missed a lease while a launcher transaction was in progress."""


def atomic(path, value):
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value), encoding='utf-8')
    os.replace(temporary, path)


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {}


@contextmanager
def job_stop_channel(store, job):
    """Only the live worker holds this lock, on a descriptor never passed to children."""
    if job['kind'] == 'app_update':
        yield
        return
    import fcntl
    with store.log_path(job['id']).open('rb') as channel:
        fcntl.flock(channel, fcntl.LOCK_EX)
        yield


def request_live_job_stop(store, jid):
    """Deliver Stop without the workspace database, only for this live attempt."""
    if os.name != 'posix':
        return False
    import fcntl
    from .supervision import save
    try:
        channel = store.log_path(jid).open('rb')
    except FileNotFoundError:
        return False
    with channel:
        try:
            fcntl.flock(channel, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            save(store, jid, {'id': jid, 'stop': True}, 'stop')
            return True
    return False


def job_stop_reason(store, jid):
    from .supervision import snapshot
    try:
        request = snapshot(store, jid, 'stop')
    except (OSError, ValueError, TypeError) as exc:
        raise MonitoringInterrupted('Cannot read the stop request for this job.') from exc
    if request is None:
        return None
    if request.get('id') != jid or request.get('stop') is not True:
        raise MonitoringInterrupted('Invalid stop request for this job.')
    return 'A stop request was recorded for this job.'


def owner_cancelled(store, jid):
    state = store.control_state(jid)
    return bool(state['owner']) and session_value_stopped(state['session'], store=store, owner=state['owner'])


def session_stopped(store, owner):
    if not owner:
        return False
    def read(db):
        row = db.execute("SELECT body FROM items WHERE kind='desktop_sessions' AND id=?", (owner,)).fetchone()
        return json.loads(row[0]) if row else None
    session = store.control_read(read)
    return session_value_stopped(session, store=store, owner=owner)


def _timestamp(value):
    return type(value) in (float, int) and math.isfinite(value)


def _lease_path(store, owner):
    if not re.fullmatch(r'[a-f0-9]{32}', owner or ''):
        raise MonitoringInterrupted('Desktop session identity is invalid.')
    return store.home / 'logs' / ('desktop-' + owner + '.lease.json')


def workspace_reconnecting(store):
    owner = os.environ.get(ENV, '')
    return bool(re.fullmatch(r'[a-f0-9]{32}', owner)
                and _lease_path(store, owner).with_suffix('.reconnecting').is_file())


def recorded_session_stop(session):
    if not session or not (session.get('cancelled') is True or session.get('phase') in {'stopping', 'stopped'}):
        return None
    return _desktop_stop_text(session.get('reason'))


def _desktop_stop_text(reason):
    if isinstance(reason, str) and reason.strip():
        return 'The owning desktop session requested a stop (' + ' '.join(reason.split())[:300] + ').'
    return 'The owning desktop session signalled a stop.'


def _owner_record(path, owner):
    try:
        record = json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise MonitoringInterrupted('Desktop control recovery record is unreadable.') from exc
    if not isinstance(record, dict) or (record and record.get('session') != owner):
        raise MonitoringInterrupted('Desktop control recovery record is invalid.')
    return record


def displayed_launcher_pulse(store, job_id):
    """Read the running job's owner observation in one nonblocking local snapshot."""
    try:
        with store.connect(timeout=0) as db:
            row = db.execute(
                "SELECT s.body FROM jobs j JOIN items o ON o.kind='job_owners' AND o.id=j.id "
                "JOIN items s ON s.kind='desktop_sessions' AND s.id=json_extract(o.body,'$') "
                "WHERE j.id=? AND j.status='running' AND j.cancel=0", (job_id,)
            ).fetchone()
        session = json.loads(row[0]) if row else None
        if not isinstance(session, dict) or session.get('phase') != 'ready' or session.get('cancelled'):
            return None
        stamp = session.get('launcher_heartbeat')
        if _timestamp(stamp) and 0 <= time.time() - stamp < LEASE_SECONDS:
            return {'observed_at': stamp, 'expires_at': stamp + LEASE_SECONDS}
    except (sqlite3.Error, OSError, ValueError, TypeError):
        # Optional display data must never delay or change supervision.
        return None
    return None


def _pulse_covers(pulse, recorded):
    # The observer either sampled the continuous lease or re-established
    # the same owner independently after an interruption to local polling.
    anchor, beat, observed = (pulse.get(k) for k in ('anchor', 'heartbeat', 'monotonic'))
    return (pulse.get('stopping') is not True and all(_timestamp(t) for t in (anchor, recorded, beat, observed))
            and anchor <= recorded and 0 <= time.time() - beat < LEASE_SECONDS
            and 0 <= time.monotonic() - observed < LEASE_SECONDS)


def _lease_records(store, owner):
    path = _lease_path(store, owner)
    proof = _owner_record(path, owner)
    return proof, {} if proof.get('stopping') is True else _owner_record(path.with_suffix('.pulse.json'), owner)


def _session_lease_reason(session, *, store=None, owner=None, job_id=None, check_host=True, confirmed=None,
                        lease_records=None):
    if session is not None and (not isinstance(session, dict) or not _timestamp(session.get('last_seen', 0))):
        raise MonitoringInterrupted('Desktop session control metadata is invalid.')
    if not session:
        return 'The owning desktop session record was missing.'
    recorded_stop = recorded_session_stop(session)
    if recorded_stop:
        return recorded_stop
    recorded = session.get('last_seen', 0)
    proof, pulse = {}, {}
    if store is not None and owner is not None:
        # Only the owning launcher publishes a live proof during contention or
        # a stop on close. Jobs still check their own durable cancellation flag.
        proof, pulse = lease_records if lease_records is not None else _lease_records(store, owner)
        if proof.get('stopping') is True:
            return _desktop_stop_text(proof.get('reason'))
        if pulse.get('stopping') is True:
            return _desktop_stop_text(pulse.get('reason'))
        if pulse.get('expired') is True:
            if not check_host:
                return HEARTBEAT_EXPIRED
    current = time.time()
    if current - recorded <= LEASE_SECONDS:
        return None
    heartbeat = proof.get('heartbeat')
    if (proof.get('recorded') == recorded and _timestamp(heartbeat)
            and 0 <= current - heartbeat < LEASE_SECONDS):
        return None
    if _pulse_covers(pulse, recorded):
        return None
    if check_host and store is not None and owner is not None and session.get('supervisor'):
        confirmed = confirm_windows_owner(session.get('supervisor'), owner, recorded, time.time, LEASE_SECONDS)
        if confirmed == 'close':
            return _desktop_stop_text('Window closed')
        # The launcher or a user can change the durable state during either
        # a successful or an unsuccessful host probe. Use the latest decision.
        if job_id is not None:
            state = store.control_state(job_id)
            if state['cancel'] or state['owner'] != owner:
                return 'A stop request was recorded for this job.'
            latest = state['session']
        else:
            latest = store.get('desktop_sessions', owner)
        if not latest or latest.get('supervisor') != session.get('supervisor'):
            confirmed = None
        return _session_lease_reason(latest, store=store, owner=owner, check_host=False, confirmed=confirmed)
    if _timestamp(confirmed) and confirmed > recorded and -HOST_CLOCK_TOLERANCE <= current - confirmed < LEASE_SECONDS:
        return None
    return HEARTBEAT_EXPIRED


def session_stop_reason(session, **options):
    reason = _session_lease_reason(session, **options)
    return None if reason == HEARTBEAT_EXPIRED else reason


def cached_session_stop_reason(store, owner, session):
    """Verify this previously identified owner while the jobs table is locked."""
    reason = _session_lease_reason(session, store=store, owner=owner, check_host=False)
    if reason != HEARTBEAT_EXPIRED:
        return reason
    if not session.get('supervisor'):
        return None
    # A delayed worker may wake before the WSL launcher next samples Windows.
    evidence = confirm_windows_owner(session['supervisor'], owner, session['last_seen'], time.time, LEASE_SECONDS)
    if evidence == 'close':
        return _desktop_stop_text('Window closed')
    return session_stop_reason(session, store=store, owner=owner, check_host=False, confirmed=evidence)


def session_value_stopped(session, *, store=None, owner=None):
    return session_stop_reason(session, store=store, owner=owner) is not None


def request_browser(store):
    key = os.environ.get(ENV)
    if not key:
        return False
    state = store.get('desktop_sessions', key)
    if not state or state.get('phase') != 'ready':
        raise ValueError('The desktop session is stopping or unavailable.')
    store.put('desktop_browser', key, uuid.uuid4().hex)
    return True


def close_directory():
    """Use the control directory passed to this UI by its desktop supervisor."""
    key = os.environ.get(ENV, '')
    directory = Path(os.environ.get(STORAGE_SESSION_DIR, ''))
    if re.fullmatch(r'[a-f0-9]{32}', key) and directory.is_absolute() and directory.name == key:
        return directory
    return None


def request_close():
    directory = close_directory()
    if directory is None:
        raise ValueError('Open Bactologix from its Windows desktop shortcut to close a desktop session.')
    status = read(directory / 'status.json')
    if not isinstance(status, dict) or status.get('session') != directory.name or status.get('phase') not in {'ready', 'stopping'}:
        raise ValueError('The desktop session could not be verified. Check the desktop window and try again.')
    nonce = uuid.uuid4().hex
    temporary = directory / ('close-' + nonce + '.writing')
    try:
        temporary.write_text(json.dumps({'session': directory.name, 'action': 'confirm_close', 'nonce': nonce}),
                             encoding='utf-8')
        os.replace(temporary, directory / 'request.json')
    finally:
        temporary.unlink(missing_ok=True)


def _workspace_has_jobs(db):
    return bool(db.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running') LIMIT 1").fetchone())


def disk_maintenance(store, *, request=False):
    """Offer local Windows maintenance only from a capable, idle desktop."""
    distribution = os.environ.get('WSL_DISTRO_NAME', '')
    if not distribution:
        raise ValueError('Windows disk maintenance requires a WSL workspace.')
    directory = close_directory()
    marker = read(directory / 'capabilities.json') if directory else None
    capable = (isinstance(marker, dict) and marker.get('session') == directory.name
               and type(marker.get('compact_workspace_disk')) is int and marker['compact_workspace_disk'] == 1)
    if not request:
        return {'distribution': distribution, 'available': capable, 'busy': store.control_read(_workspace_has_jobs)}
    if not capable:
        raise ValueError('This desktop launcher does not provide Windows disk maintenance.')
    status = read(directory / 'status.json')
    if (not isinstance(status, dict) or status.get('session') != directory.name or status.get('phase') != 'ready'
            or status.get('installing_update') is not False):
        raise ValueError('The desktop session is updating, closing or disconnected.')
    nonce = uuid.uuid4().hex
    staged = directory / ('reclaim-' + nonce + '.writing')
    try:
        staged.write_text(json.dumps({'session': directory.name, 'action': 'compact_workspace_disk', 'nonce': nonce}),
                          encoding='utf-8')
        with store.connect(timeout=CONTROL_TIMEOUT) as db:
            db.execute('BEGIN IMMEDIATE')
            if _workspace_has_jobs(db):
                raise ValueError('Finish or cancel queued and running jobs before Windows disk maintenance.')
            row = db.execute("SELECT body FROM items WHERE kind='desktop_sessions' AND id=?", (directory.name,)).fetchone()
            state = json.loads(row[0]) if row else {}
            if (state.get('phase') != 'ready' or state.get('cancelled') or
                    time.time() - state.get('last_seen', 0) > LEASE_SECONDS):
                raise ValueError('The desktop session is closing or disconnected.')
            state.update(phase='stopping', cancelled=True, reason='Windows disk maintenance requested',
                         reclaim_nonce=nonce)
            db.execute("UPDATE items SET body=? WHERE kind='desktop_sessions' AND id=?",
                       (json.dumps(state), directory.name))
            # A matching terminal nonce is also required. A rolled-back request
            # or an interrupted launch can never authorize the host helper.
            os.replace(staged, directory / 'reclaim-request.json')
    finally:
        staged.unlink(missing_ok=True)
    return {'requested': True}


class Session:
    def __init__(self, store, directory, key):
        if not re.fullmatch(r'[a-f0-9]{32}', key or ''):
            raise ValueError('Invalid desktop session identity')
        self.store, self.key, self.root = store, key, Path(directory).resolve()
        if not self.root.is_dir():
            raise ValueError('Desktop control directory is missing')
        self.supervisor = None
        if self.root.name == key:
            process = psutil.Process()
            self.supervisor = {'directory': str(self.root), 'pid': process.pid, 'created': process.create_time(),
                               'distribution': os.environ.get('WSL_DISTRO_NAME')}
        self.started = time.monotonic()
        self.last_poll = self.started
        self.last_poll_wall = time.time()
        self.confirmed = None
        self.last_host_heartbeat = None
        self.heartbeat_observed = None
        self.heartbeat_wall = None
        self.disconnect_detail = ''
        self.nonce = None
        self.phase = 'starting'
        self.reason = ''
        self.pending_stop_reason = None
        self.last_committed = None
        self.proven_until = 0
        self.proof_path = _lease_path(store, key)
        self.pulse_path = self.proof_path.with_suffix('.pulse.json')
        self.stop_recorded = False
        self.recovery_jobs = []
        self.reclaim_nonce = None
        self.status_blocked_since = None
        self.publish('')

    def jobs(self):
        def query(db):
            rows = db.execute("SELECT j.* FROM jobs j JOIN items i ON i.kind='job_owners' AND i.id=j.id "
                              "WHERE i.body=? AND j.status IN ('queued','running')", (json.dumps(self.key),)).fetchall()
            return [dict(row) for row in rows]
        return self.store.control_read(query)

    def gate(self, phase, *, heartbeat=False, recheck=True):
        # This session-specific transaction is idempotent. Retry only after a
        # failed transaction has rolled back; never republish a cached lease row.
        for attempt in range(len(CONTROL_BACKOFF) + 1):
            try:
                # A delayed file read must not hold SQLite's only writer lock.
                # Each retry rereads the evidence; a terminal SQLite row always wins.
                evidence_error = None
                records = ({}, {})
                if not self.pending_stop_reason:
                    try:
                        records = _lease_records(self.store, self.key)
                    except MonitoringInterrupted as exc:
                        evidence_error = exc
                with self.store.connect(timeout=CONTROL_TIMEOUT) as db:
                    db.execute('BEGIN IMMEDIATE')
                    row = db.execute("SELECT body FROM items WHERE kind='desktop_sessions' AND id=?", (self.key,)).fetchone()
                    previous = json.loads(row[0]) if row else {}
                    if not isinstance(previous, dict):
                        raise ValueError('Desktop session control metadata is invalid.')
                    terminal = previous.get('cancelled') is True or previous.get('phase') in {'stopping', 'stopped'}
                    if row and not terminal and not self.pending_stop_reason and evidence_error is not None:
                        raise evidence_error
                    expired = (_session_lease_reason(previous, store=self.store, owner=self.key, check_host=False,
                                                   confirmed=self.confirmed, lease_records=records) if row else None)
                    if (expired == HEARTBEAT_EXPIRED and recheck and not self.pending_stop_reason
                            and self.supervisor and self.poll_delayed()):
                        raise _RecheckOutsideTransaction()
                    selected = previous.get('phase', phase) if heartbeat else phase
                    reason = self.pending_stop_reason or previous.get('reason') or self.reason
                    if terminal:
                        selected = 'stopped' if previous.get('phase') == 'stopped' or phase == 'stopped' else 'stopping'
                        reason = previous.get('reason') or reason
                    elif self.pending_stop_reason or (expired and expired != HEARTBEAT_EXPIRED):
                        selected = 'stopping'
                        reason = reason or expired
                    cancelled = terminal or selected in {'stopping', 'stopped'}
                    value = dict(previous, phase=selected, last_seen=time.time(), reason=reason,
                                 cancelled=cancelled, supervisor=self.supervisor,
                                 launcher_heartbeat=self.heartbeat_wall)
                    db.execute("INSERT INTO items VALUES ('desktop_sessions',?,?) ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body",
                               (self.key, json.dumps(value)))
                    if cancelled and not value.get('reclaim_nonce'):
                        # Gate new submissions and stop this session's work at the
                        # same write boundary. A running app update must finish.
                        db.execute("UPDATE jobs SET cancel=1,status=CASE WHEN status='queued' THEN 'cancelled' ELSE status END "
                                   "WHERE status IN ('queued','running') AND NOT(kind='app_update' AND status='running') "
                                   "AND id IN (SELECT id FROM items WHERE kind='job_owners' AND body=?)", (json.dumps(self.key),))
                self.last_committed = value['last_seen']
                self.proven_until = self.last_committed + LEASE_SECONDS
                self.phase, self.reason = value['phase'], value['reason']
                self.reclaim_nonce = value.get('reclaim_nonce')
                if cancelled:
                    self.pending_stop_reason = self.reason
                return
            except _RecheckOutsideTransaction:
                self.reconnect()
                return self.gate(phase, heartbeat=heartbeat, recheck=False)
            except sqlite3.Error as exc:
                if not transient_lock(exc) or attempt >= len(CONTROL_BACKOFF):
                    raise
                time.sleep(CONTROL_BACKOFF[attempt])

    def record_stop(self):
        if not self.stop_recorded:
            try:
                atomic(self.proof_path, {'session': self.key, 'stopping': True, 'reason': self.pending_stop_reason})
            except OSError:
                return  # Still try the durable stop. Any older proof expires.
            self.stop_recorded = True

    def stop(self, reason='Window closed'):
        # Same SQLite write boundary used by submit: after gating, a racing UI
        # cannot sneak in another job between cancellation and server shutdown.
        self.pending_stop_reason = self.pending_stop_reason or self.reason or reason
        self.record_stop()
        self.gate('stopping')

    def write_status(self, value):
        # A Windows scanner can hold the previous file open across os.replace.
        # Live polls can publish the newest snapshot on the next tick. At exit
        # there is no next tick, so allow a short final retry before reporting it.
        final = value['phase'] in {'stopped', 'error', 'recovery_required'}
        final_deadline = time.monotonic() + 2.0 if final else None
        while True:
            try:
                atomic(self.root / 'status.json', value)
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EPERM, errno.EBUSY}:
                    raise
                current = time.monotonic()
                if self.status_blocked_since is None:
                    self.status_blocked_since = current
                if current - self.status_blocked_since >= LEASE_SECONDS:
                    raise
                if not final:
                    return
                if current >= final_deadline:
                    raise
                time.sleep(min(.1, final_deadline - current))
            else:
                self.status_blocked_since = None
                return

    def publish(self, url, *, finished=False):
        self.gate(self.phase, heartbeat=True)
        jobs = self.jobs()
        terminal = {}
        if (finished and self.phase == 'stopped' and not jobs and re.fullmatch(r'[a-f0-9]{32}', self.reclaim_nonce or '')
                and not self.store.control_read(_workspace_has_jobs)):
            terminal['reclaim_nonce'] = self.reclaim_nonce
        self.write_status({'session': self.key, 'phase': self.phase, 'url': url, **terminal,
            'jobs': len(jobs), 'reason': self.reason or self.disconnect_detail,
            'desktop_connected': not bool(self.disconnect_detail),
            'installing_update': any(j['kind'] == 'app_update' and j['status'] == 'running' for j in jobs),
            'browser_request': self.store.get('desktop_browser', self.key)})

    @contextmanager
    def watch_heartbeats(self):
        """Keep observing the owning Windows process during blocking launcher calls."""
        done = threading.Event()
        thread = threading.Thread(target=self._watch_heartbeats,
                                  args=(done, self.last_committed), name='desktop-heartbeat', daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            # A disconnected Windows mount can stall a read. Such a reader is
            # a daemon and checks done again before publishing any observation.
            thread.join(timeout=1)
            if not thread.is_alive():
                try:
                    pulse = _owner_record(self.pulse_path, self.key)
                    if self.phase == 'stopped' or not (pulse.get('stopping') or pulse.get('expired')):
                        self.pulse_path.unlink(missing_ok=True)
                except (OSError, MonitoringInterrupted):
                    # A leftover observation expires; never mask a launcher
                    # failure or discard an unreadable potential stop record.
                    pass

    def _watch_heartbeats(self, done, anchor):
        observed = self.started if self.heartbeat_observed is None else self.heartbeat_observed
        observed_wall = anchor if self.heartbeat_wall is None else self.heartbeat_wall
        previous, published = self.last_host_heartbeat, None
        last_poll, last_poll_wall = self.started, anchor
        pulse = _owner_record(self.pulse_path, self.key)
        if self.pending_stop_reason or pulse.get('expired') or pulse.get('stopping'):
            return
        while not done.is_set():
            request = read(self.root / 'request.json')
            closing = (isinstance(request, dict) and request.get('session') == self.key
                       and request.get('action') in {'close', 'confirm_close'})
            beat = {} if closing else read(self.root / 'heartbeat.json')
            mono, wall = time.monotonic(), time.time()
            if done.is_set():
                return
            if closing:
                try:
                    atomic(self.pulse_path, {'session': self.key, 'stopping': True, 'reason': 'Window closed'})
                except OSError:
                    pass  # Existing proofs expire; never renew past a close.
                return
            if (mono - observed >= LEASE_SECONDS
                    or not -HOST_CLOCK_TOLERANCE <= wall - observed_wall < LEASE_SECONDS):
                verified = None
                delayed = mono - last_poll >= LEASE_SECONDS or wall - last_poll_wall >= LEASE_SECONDS
                if delayed:
                    verified = confirm_windows_owner(self.supervisor, self.key, observed_wall, time.time, LEASE_SECONDS)
                if done.is_set():
                    return
                if not _timestamp(verified):
                    # Repeated observations of an absent owner are terminal.
                    if not delayed or verified == 'close':
                        terminal = ({'stopping': True, 'reason': 'Window closed'} if verified == 'close'
                                    else {'expired': True})
                        try:
                            atomic(self.pulse_path, dict(terminal, session=self.key))
                        except OSError:
                            pass
                    return
                beat = {'session': self.key, 'time': verified}
                mono, wall = time.monotonic(), time.time()
                published = None
            last_poll, last_poll_wall = mono, wall
            if isinstance(beat, dict) and beat.get('session') == self.key:
                stamp = beat.get('time')
                if (_timestamp(stamp) and (previous is None or stamp > previous)
                        and -HOST_CLOCK_TOLERANCE <= wall - stamp < LEASE_SECONDS):
                    previous = stamp
                    observed = mono - max(0, wall - stamp)
                    observed_wall = min(stamp, wall)
                    if published is None or mono - published >= min(5., LEASE_SECONDS / 4):
                        try:
                            atomic(self.pulse_path, {'session': self.key, 'anchor': anchor,
                                   'heartbeat': observed_wall, 'monotonic': observed})
                        except OSError:
                            pass  # The main loop still owns its normal lease.
                        else:
                            published = mono
            done.wait(min(1., LEASE_SECONDS / 6))

    def poll_delayed(self):
        return time.monotonic() - self.last_poll >= LEASE_SECONDS or time.time() - self.last_poll_wall >= LEASE_SECONDS

    def reconnect(self):
        """Re-establish this same desktop outside all SQLite transactions."""
        confirmed = confirm_windows_owner(self.supervisor, self.key, self.last_committed, time.time, LEASE_SECONDS)
        if confirmed == 'close':
            self.pending_stop_reason = 'Window closed'
            self.record_stop()
        if not _timestamp(confirmed):
            return False
        self.confirmed = self.last_host_heartbeat = confirmed
        mono, wall = time.monotonic(), time.time()
        self.heartbeat_observed = mono - max(0., wall - confirmed)
        self.heartbeat_wall = min(wall, confirmed)
        self.last_poll, self.last_poll_wall = mono, wall
        try:
            print('Reconnected to the same Windows launcher after a delayed WSL check.', flush=True)
        except OSError:
            pass
        return True

    def observe_heartbeat(self):
        """Only an advancing host pulse renews the local lease."""
        heartbeat = read(self.root / 'heartbeat.json')
        monotonic_now, wall_now = time.monotonic(), time.time()
        observed = self.started if self.heartbeat_observed is None else self.heartbeat_observed
        if isinstance(heartbeat, dict) and heartbeat.get('session') == self.key:
            seen = heartbeat.get('time')
            if _timestamp(seen) and (self.last_host_heartbeat is None or seen > self.last_host_heartbeat):
                age = wall_now - seen
                if -HOST_CLOCK_TOLERANCE <= age < LEASE_SECONDS:
                    self.last_host_heartbeat = seen
                    self.heartbeat_observed = monotonic_now - max(age, 0)
                    self.heartbeat_wall = min(seen, wall_now)
                    self.last_poll, self.last_poll_wall = monotonic_now, wall_now
                    return True
        delayed = self.poll_delayed()
        self.last_poll, self.last_poll_wall = monotonic_now, wall_now
        if (monotonic_now - observed >= LEASE_SECONDS
                or (self.heartbeat_wall is not None and wall_now - self.heartbeat_wall >= LEASE_SECONDS)):
            pulse = _owner_record(self.pulse_path, self.key)
            if not _pulse_covers(pulse, self.last_committed) and not pulse.get('expired') and not pulse.get('stopping'):
                if delayed and not self.pending_stop_reason:
                    if self.reconnect():
                        return True
            if not _pulse_covers(pulse, self.last_committed):
                stamp = heartbeat.get('time') if isinstance(heartbeat, dict) and heartbeat.get('session') == self.key else None
                host_age = f'{wall_now - stamp:.1f}s' if _timestamp(stamp) else 'unavailable'
                last = 'last accepted pulse' if self.heartbeat_observed is not None else 'startup'
                self.disconnect_detail = (f'At disconnect, {monotonic_now - observed:.1f}s had passed since {last}. '
                                          f'Latest matching Windows heartbeat age was {host_age}. Jobs continue.')
                return False
            self.heartbeat_observed = pulse['monotonic']
            self.heartbeat_wall = pulse['heartbeat']
            self.last_host_heartbeat = max(self.last_host_heartbeat or 0, self.heartbeat_wall)
        return True

    def tick(self, url, ready):
        alive = self.observe_heartbeat()
        request = read(self.root / 'request.json')
        if not isinstance(request, dict):
            request = {}
        if not alive:
            self.disconnect_detail = self.disconnect_detail or 'Desktop heartbeat unavailable. Jobs continue.'
        else:
            self.disconnect_detail = ''
        if request.get('session') == self.key and request.get('nonce') != self.nonce:
            action = request.get('action')
            if action in {'close', 'confirm_close'}:
                self.stop()
            self.nonce = request.get('nonce')
        if self.phase == 'starting' and ready:
            self.gate('ready')
        if self.phase == 'stopping':
            self.stop(self.reason)
        self.publish(url)
        return self.phase in {'stopping', 'stopped'} and self.ready_to_exit()

    def ready_to_exit(self):
        jobs = self.jobs()
        self.recovery_jobs = []
        if not jobs:
            return True
        if self.phase != 'stopping':
            return False
        request = read(self.root / 'request.json')
        if (not isinstance(request, dict) or request.get('session') != self.key
                or request.get('action') not in {'close', 'confirm_close'} or not request.get('nonce')):
            return False
        from .queue import fence_reviewed_restart
        self.recovery_jobs = fence_reviewed_restart(self.store, self.key, jobs)
        return bool(self.recovery_jobs)

    def record_contended_lease(self):
        """Bridge an observed, continuous Windows owner across a failed SQLite poll."""
        request = read(self.root / 'request.json')
        if isinstance(request, dict) and request.get('session') == self.key and request.get('action') in {'close', 'confirm_close'}:
            self.pending_stop_reason = self.pending_stop_reason or 'Window closed'
        if self.pending_stop_reason or self.phase in {'stopping', 'stopped'}:
            self.record_stop()
            return False
        current = time.time()
        if self.last_committed is None or not _timestamp(current):
            return False
        if current >= self.proven_until:
            pulse = _owner_record(self.pulse_path, self.key)
            if pulse.get('expired') or pulse.get('stopping'):
                return False
            if _pulse_covers(pulse, self.last_committed):
                return True
            if (_timestamp(self.confirmed) and self.confirmed > self.last_committed
                    and -HOST_CLOCK_TOLERANCE <= current - self.confirmed < LEASE_SECONDS):
                return True
            return self.poll_delayed() and self.reconnect()
        if not self.observe_heartbeat() or self.heartbeat_observed is None or time.time() >= self.proven_until:
            return False
        # Publish the pulse's local age. A small Windows clock offset cannot
        # future-date the proof. Rereading the same pulse cannot renew it.
        seen = self.heartbeat_wall
        try:
            atomic(self.proof_path, {'session': self.key, 'recorded': self.last_committed, 'heartbeat': seen})
        except OSError:
            return False
        self.proven_until = seen + LEASE_SECONDS
        return True

    def poll(self, url, ready):
        """Keep the Windows session alive across brief control-database contention."""
        started = time.monotonic()
        deadline = started + LEASE_SECONDS
        closing = False
        reconnecting = False
        marker = self.proof_path.with_suffix('.reconnecting')
        while True:
            try:
                if reconnecting and not self.pending_stop_reason:
                    request = read(self.root / 'request.json')
                    if (isinstance(request, dict) and request.get('session') == self.key
                            and request.get('action') in {'close', 'confirm_close'}):
                        self.stop()
                    elif not self.observe_heartbeat() and not self.pending_stop_reason:
                        time.sleep(.3)
                        continue
                stopped = self.tick(url, ready)
                if reconnecting:
                    marker.unlink(missing_ok=True)
                    print(f'Desktop control available again after {time.monotonic() - started:.1f}s.', flush=True)
                return stopped
            except (sqlite3.Error, MonitoringInterrupted) as exc:
                # Retain the launcher only while we can independently observe
                # the matching Windows owner or the initial retry window lasts.
                cause = exc.__cause__ if isinstance(exc, MonitoringInterrupted) else exc
                if not isinstance(cause, sqlite3.Error) or not transient_lock(cause):
                    raise
                ongoing = self.record_contended_lease()
                if self.pending_stop_reason and not closing:
                    # A close received during a long hold gets its own bounded
                    # polling window to commit the stop already signalled locally.
                    deadline = time.monotonic() + LEASE_SECONDS
                    closing = True
                remaining = deadline - time.monotonic()
                if remaining <= 0 and not ongoing:
                    if closing or self.phase != 'ready':
                        raise
                    if not reconnecting:
                        reconnecting = True
                        age = (f'{time.time() - self.heartbeat_wall:.1f}s'
                               if self.heartbeat_wall is not None else 'unknown')
                        reason = (f'Workspace database locked for {time.monotonic() - started:.1f}s. '
                                  f'Current desktop ownership unconfirmed. Last accepted pulse age: {age}.')
                        print('Reconnecting to workspace. ' + reason, flush=True)
                        marker.touch()
                        self.write_status({'session': self.key, 'phase': 'reconnecting', 'url': url,
                                           'jobs': None, 'desktop_connected': False, 'reason': reason})
                    time.sleep(.3)
                    continue
                time.sleep(.3 if ongoing else min(.3, remaining))

    def finish(self, url):
        if not self.ready_to_exit():
            raise RuntimeError('Desktop shutdown cannot be confirmed while owned jobs remain active.')
        if self.recovery_jobs:
            from .supervision import restart_instructions
            reason = ('The desktop has closed. The listed attempts require a restart to verify native cleanup. '
                      + restart_instructions())
            self.write_status({'session': self.key, 'phase': 'recovery_required', 'url': url,
                               'jobs': len(self.recovery_jobs), 'recovery_jobs': self.recovery_jobs,
                               'shutdown_confirmed': False, 'reason': reason})
            # Keep the stopped lease and durable submission fence in place. The
            # next ownership check decides the attempts' outcome after reboot.
            return
        self.gate('stopped')
        self.publish(url, finished=True)
        self.proof_path.unlink(missing_ok=True)

    def control_failure(self, url, error):
        # Do not claim zero jobs, a refreshed lease, or completed shutdown when
        # SQLite could not confirm it. This file does not control native workers.
        self.write_status({'session': self.key, 'phase': 'error', 'url': url,
            'jobs': None, 'shutdown_confirmed': False, 'control_error': str(error),
            'reason': self.pending_stop_reason or self.reason or 'Desktop control unavailable'})
