"""Entry point for the Dev release's standalone job check."""
import argparse
import json
import os
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description="Check one recorded job in an existing Bactologix Dev workspace.")
    parser.add_argument('job_id')
    parser.add_argument('--home', type=Path, help='Existing Dev workspace')
    args = parser.parse_args()
    os.environ['BACTOLOGIX_CHANNEL'] = 'dev'
    import bactologix
    from bactologix.channels import MARKER
    from bactologix.store import Store, workspace

    home = workspace(args.home)
    marker = home / MARKER
    if not (home / 'workspace.sqlite3').is_file() or not marker.is_file() or json.loads(marker.read_text()).get('channel') != 'dev':
        parser.error('Select an existing Bactologix Dev workspace.')
    if not args.job_id.startswith('job-') or not args.job_id[4:].isalnum():
        parser.error('Supply the job ID shown in Activity.')

    # Only the two checked recovery modules come from this archive. All other
    # dependencies and data files come from the installed app, in this process.
    bactologix.__path__.insert(0, str(Path(sys.argv[0]).resolve()) + '/recovery')
    from bactologix.queue import recheck_job
    store = Store(home)
    print(recheck_job(store, args.job_id))
    job = store.job(args.job_id)
    queue = store.queue_snapshot()
    print(f"Job {job['id']}: {job['status']}. Queue paused: {queue['paused']}. Waiting jobs: {len(queue['waiting'])}.")


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        raise SystemExit(str(exc))
