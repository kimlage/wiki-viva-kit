"""The CI runner must execute the entire collection and fail on any failure."""
import os
from pathlib import Path
import subprocess
import sys


RUNNER = Path(__file__).resolve().parents[1] / '.github/scripts/run_python_tests.py'


def test_parallel_runner_preserves_coverage_and_failure(tmp_path):
    tests = tmp_path / 'test_examples.py'
    tests.write_text('def test_first(): pass\ndef test_second(): pass\ndef test_third(): assert False\n')
    command = [sys.executable, str(RUNNER), '--workers', '2', tests.name]
    failed = subprocess.run(command, cwd=tmp_path, text=True, capture_output=True)
    assert failed.returncode != 0
    assert 'Running 3 tests in 2 processes.' in failed.stdout
    assert 'test_third' in failed.stdout
    tests.write_text(tests.read_text().replace('assert False', 'pass'))
    passed = subprocess.run(command, cwd=tmp_path, text=True, capture_output=True)
    assert passed.returncode == 0, passed.stdout + passed.stderr
    assert 'Running 3 tests in 2 processes.' in passed.stdout


def test_each_process_has_its_own_temporary_folder(tmp_path):
    # Two processes in the folder that pytest shares fail by chance, with every test right.
    shared = tmp_path / 'shared'
    shared.mkdir()
    tests = tmp_path / 'test_examples.py'
    tests.write_text(
        'from pathlib import Path\n'
        'HERE = Path(__file__).parent\n'
        'def test_first(tmp_path): (HERE / "first").write_text(str(tmp_path.parent))\n'
        'def test_second(tmp_path): (HERE / "second").write_text(str(tmp_path.parent))\n')
    env = {key: value for key, value in os.environ.items() if key != 'PYTEST_DEBUG_TEMPROOT'}
    run = subprocess.run([sys.executable, str(RUNNER), '--workers', '2', tests.name], cwd=tmp_path,
                         env={**env, 'TMPDIR': str(shared)}, text=True, capture_output=True)
    assert run.returncode == 0, run.stdout + run.stderr
    first, second = (Path((tmp_path / name).read_text()) for name in ('first', 'second'))
    assert first != second
    assert first.parent == second.parent
    assert first.parent.name.startswith('wiki-pytest-')
    # Nothing in the shared folder, and nothing left behind.
    assert list(shared.iterdir()) == []
