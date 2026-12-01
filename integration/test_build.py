import tempfile
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import build


def git(cwd, *args):
    return subprocess.check_output(['git', '-C', str(cwd), *args], text=True).strip()


def init(path):
    path.mkdir(parents=True)
    git(path, 'init', '-q')
    git(path, 'config', 'user.name', 'Test')
    git(path, 'config', 'user.email', 'test@example.invalid')
    (path / 'README').write_text('fixture')
    git(path, 'add', 'README')
    git(path, 'commit', '-qm', 'fixture')


class BuildTests(unittest.TestCase):
    def test_pin_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, source = Path(tmp) / 'root', Path(tmp) / 'source'
            init(root)
            init(source)
            rel = build.COMPONENTS['native']
            git(root, '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', str(source), rel)
            git(root, 'commit', '-qam', 'pin')
            with patch.object(build, 'ROOT', root):
                self.assertEqual(build.verify('native'), root / rel)
                with self.assertRaisesRegex(RuntimeError, 'Missing committed gitlink'):
                    build.verify('mcp')
                dirty = root / rel / 'untracked'
                dirty.write_text('dirty')
                with self.assertRaisesRegex(RuntimeError, 'not clean'):
                    build.verify('native')
                dirty.unlink()
                git(root / rel, 'config', 'user.name', 'Test')
                git(root / rel, 'config', 'user.email', 'test@example.invalid')
                git(root / rel, 'commit', '--allow-empty', '-qm', 'drift')
                with self.assertRaisesRegex(RuntimeError, 'expected'):
                    build.verify('native')

    def test_native_commands(self):
        with patch.object(build, 'verify', return_value=Path('/fixture')), patch.object(build, 'run') as run, patch.object(build.platform, 'machine', return_value='x86_64'), patch.object(build.sys, 'argv', ['build.py', 'native']):
            self.assertEqual(build.main(), 0)
            self.assertEqual(run.call_count, 3)
            self.assertIn('-DCMAKE_BUILD_TYPE=Debug', run.call_args_list[0].args)
            self.assertEqual(run.call_args_list[2].args[0], 'ctest')

    def test_dashboard_commands(self):
        with patch.object(build, 'verify', return_value=Path('/fixture')), patch.object(build, 'run') as run, patch.object(build.shutil, 'which', return_value='npm'), patch.object(build.sys, 'argv', ['build.py', 'dashboard']):
            self.assertEqual(build.main(), 0)
            self.assertEqual([c.args for c in run.call_args_list], [('npm', 'ci'), ('npm', 'run', 'lint'), ('npm', 'run', 'build')])


if __name__ == '__main__':
    unittest.main()
