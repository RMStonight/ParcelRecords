"""Build-time only: verify and compile the pinned official SQLite amalgamation.

Hash source: https://www.sqlite.org/download.html (3.54.1, 2026-11-06).
See docs/07-validation.md for the reason and runtime verification.
"""
import hashlib
import io
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path

URL = 'https://www.sqlite.org/2026/sqlite-amalgamation-3540100.zip'
SHA3_256 = '92281c86e2957f9b9305890f9ac04204caa7b677cc868dc326d942689df28e30'


def main():
    with urllib.request.urlopen(URL, timeout=60) as response:
        source = response.read()
    if hashlib.sha3_256(source).hexdigest() != SHA3_256:
        raise SystemExit('SQLite source checksum mismatch; refusing to build.')
    destination = Path('/opt/sqlite')
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='sqlite-build-') as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(io.BytesIO(source)) as archive:
            for name in ('sqlite3.c', 'sqlite3.h'):
                (root / name).write_bytes(archive.read(f'sqlite-amalgamation-3540100/{name}'))
        subprocess.run([
            'gcc', '-O2', '-fPIC', '-shared', '-DSQLITE_THREADSAFE=1',
            '-DSQLITE_ENABLE_FTS5', '-DSQLITE_ENABLE_RTREE', '-DSQLITE_ENABLE_MATH_FUNCTIONS',
            '-Wl,-soname,libsqlite3.so.0', '-o', str(destination / 'libsqlite3.so.0'),
            str(root / 'sqlite3.c'), '-lm', '-ldl', '-lpthread',
        ], check=True)
    print('Verified official SQLite 3.54.1 source and built shared library.', flush=True)


if __name__ == '__main__':
    main()
