"""Entrypoint must reject an incompatible runtime before writing business data."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

PROJECT = Path(__file__).resolve().parent.parent


class RuntimeContractTests(unittest.TestCase):
    def test_mismatch_and_missing_dependency_fail_before_data_creation(self):
        for requirement in ('Django==0.0.0', 'parcel-nonexistent-runtime-dependency==1.0'):
            with self.subTest(requirement=requirement), tempfile.TemporaryDirectory(prefix='parcel-runtime-') as tmp:
                root = Path(tmp)
                (root / 'scripts').mkdir()
                shutil.copyfile(PROJECT / 'scripts/entrypoint.py', root / 'scripts/entrypoint.py')
                (root / 'requirements.txt').write_text(requirement + '\n')
                env = dict(os.environ, APP_DATA_DIR=str(root / 'data'), APP_PHOTO_DIR=str(root / 'photos'), APP_BACKUP_DIR=str(root / 'backups'))
                result = subprocess.run([sys.executable, str(root / 'scripts/entrypoint.py'), 'unused'], env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Runtime dependency mismatch', result.stderr)
                for name in ('data', 'photos', 'backups'):
                    self.assertFalse((root / name).exists())


if __name__ == '__main__':
    unittest.main()
