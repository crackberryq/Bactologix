"""Offer freed Ubuntu blocks to Windows after managed storage cleanup."""
from __future__ import annotations

import os
from pathlib import Path
import platform
import shutil
import subprocess

from .disk_capacity import _drvfs_mounts, _windows_query


def _backing_volume(distribution):
    """Read the currently registered backing volume directly, bypassing cached readings."""
    try:
        reply = _windows_query({'operation': 'discover', 'distribution': distribution,
                                'backing_only': True}, _drvfs_mounts())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    volumes = reply['volumes']
    if (not reply['errors'] and len(volumes) == 1 and volumes[0]['role'] == 'wsl_backing'
            and volumes[0].get('kind') == 'windows_host'):
        return volumes[0]
    return None


def prepare(inventories):
    """Measure Windows before deletion only for real data on this WSL root."""
    distribution = os.environ.get('WSL_DISTRO_NAME')
    if not distribution:
        return None
    release = platform.release().lower()
    if 'microsoft' not in release and 'wsl' not in release and not Path('/proc/sys/fs/binfmt_misc/WSLInterop').is_file():
        return None
    try:
        root = os.stat('/')
    except OSError:
        return None
    if not any(row['allocated_bytes'] > 0 and row['parent_stamp'][0] == root.st_dev for row in inventories):
        return None
    return distribution, f'{root.st_dev}:{root.st_ino}', _backing_volume(distribution)


def _trim(distribution, root_identity):
    # Bound the guest process as well as the outer interop client. Only the current
    # distro root is eligible. Never elevate Windows, start a shell or prompt.
    args = ['/usr/bin/timeout', '--kill-after=5s', '120s', '/usr/sbin/fstrim', '/']
    io = {'stdin': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL, 'check': False}
    try:
        if os.geteuid() != 0:
            client = shutil.which('wsl.exe')
            if not client:
                client = next((str(p) for _, mount in _drvfs_mounts()
                               if (p := Path(mount) / 'Windows/System32/wsl.exe').is_file()), None)
            if not client:
                return 'unavailable'
            command = [client, '--distribution', distribution]
            probe = subprocess.run([*command, '--exec', '/usr/bin/stat', '-c', '%d:%i', '/'],
                                   timeout=5, stdout=subprocess.PIPE, **io)
            if probe.returncode or probe.stdout.strip() != root_identity.encode('ascii'):
                return 'unavailable'
            args = [*command, '--user', 'root', '--exec', *args]
        result = subprocess.run(args, timeout=135, stdout=subprocess.DEVNULL, **io)
    except subprocess.TimeoutExpired:
        return 'timeout'
    except OSError:
        return 'unavailable'
    if result.returncode in (124, 137):
        return 'timeout'
    return 'completed' if result.returncode == 0 else 'unavailable'


def finish(prepared):
    distribution, root_identity, before = prepared
    status = _trim(distribution, root_identity)
    after = _backing_volume(distribution)
    if before and after and (before['id'].casefold(), before['path'].casefold()) != (
            after['id'].casefold(), after['path'].casefold()):
        # Only show measurements that belong to the displayed backing directory.
        before = None
    return {'distribution': distribution, 'trim_status': status,
            'host_label': (after or before or {}).get('path'),
            'host_before_bytes': before['available_bytes'] if before else None,
            'host_after_bytes': after['available_bytes'] if after else None,
            'host_change_bytes': after['available_bytes'] - before['available_bytes'] if before and after else None}
