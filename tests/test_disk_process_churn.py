"""A long-running workflow can use many more PIDs than it has live processes."""
import os
import signal
from types import SimpleNamespace

import psutil
import pytest

from bactologix import disk_process, engine, supervision


class Process:
    def __init__(self, pid, created):
        self.pid = pid
        self.created = created
        self.state = psutil.STATUS_RUNNING
        self.children_now = []
        self.signals = []

    def create_time(self):
        return self.created

    def is_running(self):
        return self.state != 'exited'

    def status(self):
        return self.state

    def children(self, recursive):
        return self.children_now

    def send_signal(self, sig):
        self.signals.append(sig)
        if sig == signal.SIGSTOP:
            self.state = psutil.STATUS_STOPPED


@pytest.fixture
def owned(monkeypatch):
    root = Process(100, 1.0)
    by_pid = {root.pid: root}

    def resolve(pid):
        if pid not in by_pid:
            raise psutil.NoSuchProcess(pid)
        return by_pid[pid]

    monkeypatch.setattr(disk_process.psutil, 'Process', resolve)
    monkeypatch.setattr(disk_process, 'MAX_MEMBERS', 3)
    return root, by_pid, disk_process.OwnedTree(root.pid)


def test_churn_releases_exited_members_and_watcher_retains_orphans_on_eof(owned):
    root, by_pid, tree = owned
    orphan = Process(101, 2.0)
    by_pid[101] = orphan
    root.children_now = [orphan]
    tree.refresh()
    watch = object.__new__(disk_process.OwnerWatch)
    read_fd, watch.write_fd = os.pipe()
    watch.tree, watch.sent = tree, set()
    watch.process = SimpleNamespace(poll=lambda: None)
    # Replay the real pipe records on abrupt worker exit. The test uses only
    # fake OS identities, including an unrelated process that reuses a PID.
    try:
        watch.publish()
        for generation in range(30):
            child = Process(102, 3.0 + generation)
            by_pid[102] = child
            root.children_now = [child]  # the orphan is no longer discoverable here
            tree.refresh()
            watch.publish()
            assert set(tree.members) == watch.sent == {(100, 1.0), (101, 2.0), (102, child.created)}
            tree.stopped_by_us.add((child.pid, child.created))
            child.state = 'exited'
        late = Process(103, 40.0)
        by_pid[late.pid] = late
        root.children_now = [late]
        tree.refresh()
        watch.publish()
        root.state = 'exited'
        root.children_now = []
        tree.refresh()
        watch.publish()
        assert watch.sent == {(101, 2.0), (103, 40.0)}
        assert not tree.stopped_by_us
        by_pid[100], by_pid[102] = Process(100, 8.0), Process(102, 55.0)
    finally:
        os.close(watch.write_fd)
    disk_process.watch(read_fd)
    assert signal.SIGKILL in orphan.signals
    assert signal.SIGKILL in late.signals
    assert not by_pid[100].signals and not by_pid[102].signals


def test_live_cap_and_identity_inspection_errors_remain_blocking(owned, monkeypatch):
    root, by_pid, tree = owned
    root.children_now = [Process(pid, float(pid)) for pid in (101, 102, 103)]
    with pytest.raises(disk_process.SuspensionError, match='live workflow process tree'):
        tree.refresh()
    assert tree.inspection_failed
    assert len(tree.members) == 3
    blocked = tree.members[(102, 102.0)]

    def denied():
        raise psutil.AccessDenied(blocked.pid)

    monkeypatch.setattr(blocked, 'status', denied)
    with pytest.raises(psutil.AccessDenied):
        tree.refresh()
    assert (102, 102.0) in tree.members


def test_unconfirmed_journal_preserves_original_root_after_every_process_exits(tmp_path, owned):
    root, by_pid, tree = owned
    root.state = 'exited'
    assert not tree.refresh()
    ctx = SimpleNamespace(native_record={'pid': 100, 'created': 1.0, 'cleanup_confirmed': False},
                          store=SimpleNamespace(log_path=lambda jid: tmp_path / (jid + '.log')),
                          job={'id': 'job-123'})
    engine.Context.remember_processes(ctx, None, [], SimpleNamespace(tree=tree))
    assert supervision.snapshot(ctx.store, 'job-123', 'process')['identities'] == [{'pid': 100, 'created': 1.0}]
