"""Compare every public case with a freshly reconstructed, tracked baseline."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
BASE = '9461788bc52349f0271e474125df7cdfa4aaf7c5'
# Public pass counts measured with tests/score.py at commit
# db01d1a4ac292f500144bc87d5323789066ec710, before modules were added.
FLOOR_PASSED = 1419
FLOOR_STDERR = 1419


class PublicRegressionTests(unittest.TestCase):
    def test_public_baseline(self):
        def git(*args):
            return subprocess.run(['git', *args], cwd=ROOT, capture_output=True,
                                  check=True).stdout

        # This copy is published without its git history. Skip when the baseline
        # commit is absent, or when this folder is not a git repository.
        try:
            present = subprocess.run(['git', 'cat-file', '-e', BASE + '^{commit}'], cwd=ROOT,
                                     capture_output=True).returncode == 0
        except OSError:
            present = False
        if not present:
            self.skipTest('baseline commit ' + BASE[:12] + ' is not in this repository; '
                          'the published copy has no git history')

        names = git('ls-tree', '-r', '--name-only', BASE, '--', 'jqclone',
                    'tests/score.py', 'tests/cases/public.jsonl').decode().splitlines()
        sources = [name for name in names if name.endswith('.py') or name == 'tests/cases/public.jsonl']
        self.assertIn('jqclone/__main__.py', sources)
        self.assertIn('tests/score.py', sources)
        self.assertIn('tests/cases/public.jsonl', sources)
        with tempfile.TemporaryDirectory(prefix='jqclone-public-') as directory:
            baseline = Path(directory)
            for name in sources:
                target = baseline / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(git('show', f'{BASE}:{name}'))
            spec = importlib.util.spec_from_file_location('baseline_scorer', baseline / 'tests/score.py')
            scorer = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(scorer)
            items = [json.loads(line) for line in (baseline / 'tests/cases/public.jsonl').read_text().splitlines() if line.strip()]
            self.assertTrue(items, 'Baseline public evidence is unavailable')
            self.assertEqual((ROOT / 'tests/cases/public.jsonl').read_bytes(),
                             (baseline / 'tests/cases/public.jsonl').read_bytes())
            # -I ignores ambient PYTHONPATH. Explicit insertion selects the exact
            # reconstructed sources even though the scorer runs from this cwd.
            def command(path):
                return [sys.executable, '-I', '-c',
                        'import runpy,sys; sys.path.insert(0, ' + repr(str(path)) +
                        '); runpy.run_module("jqclone", run_name="__main__")']

            for path in (baseline, ROOT):
                subprocess.run([sys.executable, '-I', '-c',
                                'import sys; sys.path.insert(0, ' + repr(str(path)) +
                                '); import jqclone.cli, jqclone.runtime, jqclone.builtins'],
                               capture_output=True, check=True, timeout=10)
            passed = stderr_passed = now_passed = now_stderr = 0
            for number, item in enumerate(items, 1):
                before = scorer.check(command(baseline), item, 10)
                self.assertNotEqual(before['why'], 'timeout', f'Baseline execution timed out: {number}')
                if isinstance(before['why'], dict):
                    self.assertNotIn('Traceback (most recent call last)', before['why']['stderr'],
                                     f'Baseline execution failed: {number}')
                after = scorer.check(command(ROOT), item, 10)
                now_passed += after['pass']
                now_stderr += after['stderr_match']
                if before['pass']:
                    passed += 1
                    self.assertTrue(after['pass'], f'Public stdout/exit regression at case {number}: {item["program"]}: {after}')
                if before['stderr_match']:
                    stderr_passed += 1
                    self.assertTrue(after['stderr_match'], f'Public stderr regression at case {number}: {item["program"]}: {after}')
                if number % 250 == 0:
                    print(f'\nCompared {number}/{len(items)} public cases', flush=True)
            self.assertGreater(passed, 0, 'No passing baseline stdout/exit evidence')
            self.assertGreater(stderr_passed, 0, 'No passing baseline stderr evidence')
            self.assertGreaterEqual(now_passed, FLOOR_PASSED, 'Public pass count fell below the recorded floor')
            self.assertGreaterEqual(now_stderr, FLOOR_STDERR, 'Public stderr matches fell below the recorded floor')
            print(f'\nPreserved {passed} stdout/exit and {stderr_passed} stderr baseline matches', flush=True)
