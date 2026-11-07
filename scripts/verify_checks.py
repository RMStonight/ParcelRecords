"""Run engineering checks without creating files in deployment mount directories."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent


def main():
    commands = [
        ['app/manage.py', 'check'],
        ['app/manage.py', 'makemigrations', '--check', '--dry-run'],
        ['app/manage.py', 'test', 'records', '--verbosity', '1'],
        ['scripts/test_migration.py'],
        ['scripts/test_runtime.py'],
        ['scripts/test_backup.py'],
        ['scripts/verify_integration.py'],
        ['-m', 'pip', 'check'],
    ]
    with tempfile.TemporaryDirectory(prefix='parcel-checks-') as temporary:
        env = dict(os.environ, APP_DATA_DIR=temporary + '/data',
                   APP_PHOTO_DIR=temporary + '/photos', APP_SECRET_KEY='',
                   APP_STATIC_ROOT=temporary + '/static',
                   PIP_NO_CACHE_DIR='1')
        for args in commands:
            print('$ python ' + ' '.join(args), flush=True)
            result = subprocess.run([sys.executable, *args], cwd=PROJECT, env=env,
                                    text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            print(result.stdout, end='', flush=True)
            if result.returncode:
                return result.returncode
    return 0


if __name__ == '__main__':
    sys.exit(main())
