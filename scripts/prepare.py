#!/usr/bin/env python3
"""Prepare host mount directories from resolved Compose configuration."""
import json
import os
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parent.parent
os.chdir(root)
target = root / '.env'
if not target.exists():
    uid = os.getuid() if hasattr(os, 'getuid') else 10001
    gid = os.getgid() if hasattr(os, 'getgid') else 10001
    uid, gid = (uid, gid) if uid else (10001, 10001)
    template = (root / '.env.example').read_text()
    template = template.replace('APP_UID=10001', f'APP_UID={uid}').replace('APP_GID=10001', f'APP_GID={gid}')
    target.write_text(template)
    target.chmod(0o600)
try:
    result = subprocess.run(['docker', 'compose', 'config', '--format', 'json'], check=True, text=True, capture_output=True)
except (FileNotFoundError, subprocess.CalledProcessError) as error:
    raise SystemExit('Docker Compose v2 is required. Install/start Docker, then rerun scripts/prepare.py.') from error
app = json.loads(result.stdout)['services']['app']
uid, gid = (int(n) for n in app['user'].split(':'))
paths = [Path(mount['source']).resolve() for mount in app['volumes']
         if mount['type'] == 'bind' and mount['target'] in {'/data', '/photos', '/backups'}]
for i, path in enumerate(paths):
    for other in paths[i+1:]:
        if path == other or path in other.parents or other in path.parents:
            raise SystemExit('DATA_DIR, PHOTO_DIR and BACKUP_DIR must be separate, non-nested directories.')
for directory in paths:
    directory.mkdir(parents=True, exist_ok=True)
    if hasattr(os, 'getuid') and os.getuid() == 0:
        os.chown(directory, uid, gid)
    if hasattr(os, 'getuid') and os.getuid() not in (0, uid):
        raise SystemExit(f'APP_UID={uid} differs from your UID. Adjust .env or set ownership on {directory}.')
    print(f'Ready: {directory}')
print('Edit APP_ALLOWED_HOSTS in .env. Build/import the runtime image once, then run: docker compose up -d --wait')
