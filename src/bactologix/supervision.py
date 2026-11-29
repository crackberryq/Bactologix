"""Control-plane diagnostics independent of the SQLite file being monitored."""
from __future__ import annotations
import hashlib
import json
import math
import os
import time
import uuid
from pathlib import Path


class MonitoringInterrupted(RuntimeError):
    """The supervisor could not establish an execution result."""
    def __init__(self, message, *, cleanup_confirmed=True):
        super().__init__(message)
        self.cleanup_confirmed = cleanup_confirmed


def path(store, jid, kind='monitor'):
    return store.log_path(jid).with_suffix('.' + kind + '.json')


def save(store, jid, value, kind='monitor'):
    target = path(store, jid, kind)
    temporary = target.with_name(target.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            json.dump(value, stream)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def snapshot(store, jid, kind='monitor'):
    try:
        value = json.loads(path(store, jid, kind).read_text(encoding='utf-8'))
        if not isinstance(value, dict):
            raise ValueError('Invalid control record shape')
        if kind == 'process':
            if type(value.get('cleanup_confirmed')) is not bool or not isinstance(value.get('identities'), list):
                raise ValueError('Incomplete native ownership record')
            if 'ownership_complete' in value and type(value['ownership_complete']) is not bool:
                raise ValueError('Invalid native ownership inspection result')
            if value['cleanup_confirmed'] and value.get('ownership_complete') is False:
                raise ValueError('Incomplete ownership cannot establish cleanup')
            if not value['cleanup_confirmed'] and not value['identities']:
                raise ValueError('Unconfirmed ownership record has no native identities')
            for identity in value['identities']:
                if (not isinstance(identity, dict) or type(identity.get('pid')) is not int or identity['pid'] <= 0 or
                        type(identity.get('created')) not in {float, int} or identity['created'] <= 0 or
                        not math.isfinite(identity['created'])):
                    raise ValueError('Invalid native process identity')
        return value
    except FileNotFoundError:
        return None
    except (OSError, ValueError, TypeError):
        if kind != 'monitor':
            raise
        return {'id': jid, 'state': 'unavailable', 'cleanup_confirmed': False,
                'detail': 'Monitoring diagnostics are unavailable; native execution state is not established.'}


def remaining(identities):
    """Missing/reused PIDs are gone; access failure is not proof of exit."""
    import psutil
    live = []
    for identity in identities:
        try:
            process = psutil.Process(identity['pid'])
            if process.create_time() == identity['created'] and process.status() not in {psutil.STATUS_ZOMBIE, psutil.STATUS_DEAD}:
                live.append(identity)
        except psutil.NoSuchProcess:
            pass
    return live


def verify_exit(identities, timeout=3):
    deadline = time.monotonic() + timeout
    while True:
        try:
            if not remaining(identities):
                return True
        except Exception:
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(.05)


def current_boot():
    """Bind native ownership to this Linux installation and kernel lifetime."""
    try:
        machine = uuid.UUID(Path('/etc/machine-id').read_text().strip())
        boot = uuid.UUID(Path('/proc/sys/kernel/random/boot_id').read_text().strip())
    except (OSError, ValueError):
        return None
    if not machine.int or not boot.int:
        return None
    return {'installation': hashlib.sha256(machine.bytes).hexdigest(), 'boot_id': str(boot)}


def _prior_boot(previous, current):
    if not isinstance(previous, dict) or not current:
        return False
    try:
        boot = uuid.UUID(previous['boot_id'])
    except (KeyError, TypeError, ValueError, AttributeError):
        return False
    return bool(boot.int and previous.get('installation') == current['installation']
                and str(boot) != current['boot_id'])


def _recheck_receipt(jid, record, boot):
    digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    return {'job_id': jid, 'record_sha256': digest, 'boot': boot}


def reviewed_restart_required(store, jid):
    """Revalidate an explicit ownership check while the caller holds the worker lease."""
    import psutil
    try:
        receipt = snapshot(store, jid, 'ownership-recheck')
        if not receipt:
            return False
        record = snapshot(store, jid, 'process')
        current = current_boot()
        return bool(current and record and record.get('job_id') == jid
                    and record.get('ownership_complete') is False and record['cleanup_confirmed'] is False
                    and (record.get('native_boot') is None or record['native_boot'] == current)
                    and receipt == _recheck_receipt(jid, record, current)
                    and not remaining(record['identities']))
    except (OSError, ValueError, TypeError, psutil.Error):
        return False


def restart_instructions():
    from .launcher import is_wsl
    if is_wsl():
        return ('Save or finish all work in every WSL distribution. In PowerShell run wsl.exe --shutdown '
                'to stop all distributions. Reopen Bactologix and recheck job ownership in Activity.')
    return 'Save other work, restart the computer, reopen Bactologix and recheck job ownership in Activity.'


def _require_reboot_evidence(store, jid, record, enroll_legacy):
    """Known PIDs have exited, but the former worker could not enumerate every child."""
    current = current_boot()
    previous = record.get('native_boot')
    if current and record.get('job_id') == jid:
        expected = _recheck_receipt(jid, record, current)
        if previous is None:
            # Only an explicit check under the exclusive lease may establish this
            # baseline for older releases. Bind it to this exact ownership journal.
            receipt = snapshot(store, jid, 'ownership-recheck') or {}
            if receipt.get('job_id') == jid and receipt.get('record_sha256') == expected['record_sha256']:
                previous = receipt.get('boot')
            elif enroll_legacy:
                previous = current
        if _prior_boot(previous, current):
            return
        if previous == current:
            # Native jobs that already recorded their boot still need proof
            # that someone explicitly reviewed this exact attempt before exit.
            if enroll_legacy and snapshot(store, jid, 'ownership-recheck') != expected:
                save(store, jid, expected, 'ownership-recheck')
            raise MonitoringInterrupted(
                'The known processes have exited, but the native process list was incomplete. '
                'This boot is recorded. Request a Bactologix close. If its closing window remains visible, '
                'you can proceed with the restart while it is open. ' + restart_instructions(),
                cleanup_confirmed=False)
    raise MonitoringInterrupted('The worker lock is free, but the native process list was incomplete. '
                                'Exit of all native processes is unconfirmed.', cleanup_confirmed=False)


def assert_recoverable(store, ids, *, enroll_legacy=False):
    """The OS lock plus recorded native identities must both permit recovery."""
    for jid in ids:
        try:
            record = snapshot(store, jid, 'process')
            if record is None and snapshot(store, jid, 'ownership-recheck') is not None:
                raise MonitoringInterrupted('The native ownership record used for this check is missing. '
                                            'Exit of all native processes is unconfirmed.', cleanup_confirmed=False)
            if record and record.get('cleanup_confirmed') is not True:
                if remaining(record['identities']):
                    raise MonitoringInterrupted('A recorded native process is still present. The job remains active.', cleanup_confirmed=False)
                if record.get('ownership_complete') is False:
                    _require_reboot_evidence(store, jid, record, enroll_legacy)
        except MonitoringInterrupted:
            raise
        except Exception as exc:
            raise MonitoringInterrupted('Cannot verify recorded native process identities; recovery remains blocked.', cleanup_confirmed=False) from exc
