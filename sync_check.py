"""Opt-in, revision-bound check of the normal scheduled sync. No HTTP trigger."""
import os
import time
from pathlib import Path


def requested_check():
    # The service owner may set SYNC_CHECK_ONCE to <commit SHA>:<Unix deadline>.
    # Late starts, build tests, another release and a cleared flag must do nothing.
    revision, _, deadline = os.getenv('SYNC_CHECK_ONCE', '').partition(':')
    if len(revision) != 40 or revision != os.getenv('RAILWAY_GIT_COMMIT_SHA'):
        return None
    try:
        remaining = int(deadline) - int(time.time())
    except ValueError:
        return None
    if 0 < remaining <= 900:
        return str(int(deadline))
    return None


def memory():
    """Container totals in bytes, including file cache. No application data."""
    group = Path('/sys/fs/cgroup')
    values = {}
    for name in ('current', 'peak'):
        try:
            values[name] = int((group / ('memory.' + name)).read_text())
        except (OSError, ValueError):
            pass
    try:
        for line in (group / 'memory.stat').read_text().splitlines():
            key, value = line.split()
            if key in ('anon', 'file', 'kernel'):
                values[key] = int(value)
    except (OSError, ValueError):
        pass
    return values
