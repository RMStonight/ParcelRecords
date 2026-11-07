"""Exercise the documented first-start command in isolated project copies."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent


@unittest.skipUnless(shutil.which('docker'), 'Docker Compose CLI required (daemon not needed)')
class PrepareTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='parcel-prepare-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        (self.root / 'scripts').mkdir()
        for name in ('.env.example', 'compose.yaml', 'scripts/prepare.py'):
            shutil.copyfile(PROJECT / name, self.root / name)
        self.environment = {k: v for k, v in os.environ.items()
                            if not k.startswith(('APP_', 'COMPOSE_'))
                            and k not in {'DATA_DIR', 'PHOTO_DIR', 'BACKUP_DIR', 'RUNTIME_TAG'}}

    def prepare(self):
        return subprocess.run([sys.executable, str(self.root / 'scripts/prepare.py')],
                              env=self.environment, capture_output=True, text=True)

    def test_first_run_creates_configuration_and_persistent_directories(self):
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / '.env').stat().st_mode & 0o777, 0o600)
        for name in ('data', 'photos', 'backups'):
            self.assertTrue((self.root / 'var' / name).is_dir())
        original = (self.root / '.env').read_bytes()
        self.assertEqual(self.prepare().returncode, 0)
        self.assertEqual((self.root / '.env').read_bytes(), original)

    def test_custom_paths_are_used_without_rewriting_configuration(self):
        content = (self.root / '.env.example').read_text()
        uid = os.getuid() or 10001
        content = content.replace('APP_UID=10001', f'APP_UID={uid}')
        content = content.replace('PHOTO_DIR=./var/photos', 'PHOTO_DIR=./custom-photos')
        (self.root / '.env').write_text(content)
        result = self.prepare()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.root / 'custom-photos').is_dir())
        self.assertFalse((self.root / 'var/photos').exists())
        self.assertEqual((self.root / '.env').read_text(), content)

    def test_nested_mounts_are_rejected_before_creation(self):
        self.environment.update(DATA_DIR='./unsafe', PHOTO_DIR='./unsafe/photos')
        result = self.prepare()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('non-nested', result.stderr)
        self.assertFalse((self.root / 'unsafe').exists())


if __name__ == '__main__':
    unittest.main()
