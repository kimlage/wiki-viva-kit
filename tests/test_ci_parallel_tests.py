"""The CI runner must execute the entire collection and fail on any failure."""
import os
from pathlib import Path
import subprocess
import sys
import time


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


def test_a_process_that_a_test_left_behind_does_not_fail_a_round(tmp_path):
    (tmp_path / 'writes.py').write_text(
        'import sys, time\n'
        'from pathlib import Path\n'
        'folder, here, end = Path(sys.argv[1]), Path(__file__).parent, time.monotonic() + 60\n'
        'number = 0\n'
        'while not (here / "stop").exists() and time.monotonic() < end:\n'
        '    number += 1\n'
        '    try:\n'
        '        folder.mkdir(parents=True, exist_ok=True)\n'
        '        (folder / str(number)).write_text("")\n'
        '    except OSError: pass\n'  # The folder was taken away in the middle.
        '(here / "stopped").write_text("")\n')
    tests = tmp_path / 'test_examples.py'
    tests.write_text(
        'import subprocess, sys, time\n'
        'from pathlib import Path\n'
        'def test_first(tmp_path):\n'
        '    writes = Path(__file__).with_name("writes.py")\n'
        '    subprocess.run(f\'"{sys.executable}" "{writes}" "{tmp_path}" &\', shell=True, check=True)\n'
        '    while len(list(tmp_path.iterdir())) < 500: time.sleep(0.01)\n')  # With only a few, the removal may win by chance.
    shared = tmp_path / 'shared'
    shared.mkdir()
    try:
        run = subprocess.run([sys.executable, str(RUNNER), '--workers', '1', tests.name], cwd=tmp_path,
                             env={**os.environ, 'TMPDIR': str(shared)}, text=True, capture_output=True)
        assert run.returncode == 0, run.stdout + run.stderr
        assert 'Process 1/1: passed' in run.stdout
        assert not (tmp_path / 'stopped').exists()  # It was still writing when the round ended.
    finally:
        (tmp_path / 'stop').write_text('')
        deadline = time.monotonic() + 10
        while not (tmp_path / 'stopped').exists() and time.monotonic() < deadline:
            time.sleep(0.02)
