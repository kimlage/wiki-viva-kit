import importlib.util
import json
import subprocess
import sys
import pytest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/wiki_session_hook.py'
spec = importlib.util.spec_from_file_location('wiki_session_hook', SCRIPT)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)
HEAD = 'a' * 40
BASE = 'b' * 40
# Issue #515: these tests prove that the hook keeps its own deadlines and never waits for a
# descendant that sleeps 60 s. On a loaded computer, starting Python alone can take seconds,
# so a bound of one or two seconds of wall clock failed without a defect. The bounds below
# stay well above the hook's budgets (5 s by default) and well below 60 s.
NOT_WAITING = 20  # seconds: the call returned without waiting for the 60 s descendant
GONE_WITHIN = 10  # seconds for a killed process to disappear, or a file to appear


def test_session_start_injects_bounded_summary(monkeypatch, tmp_path):
    monkeypatch.setattr(hook, 'check', lambda *args: {'ok': True, 'summary': 'Local tracked changes: clean; 2 open PRs.'})
    output = hook.handle({'hook_event_name': 'SessionStart'}, tmp_path, 'observe', 'unknown', {'executor'}, 10)
    assert output['hookSpecificOutput']['additionalContext'] == 'Local tracked changes: clean; 2 open PRs.'


@pytest.mark.skipif(sys.platform == 'win32', reason='synthetic gh uses a Unix shell script')
def test_session_start_large_repository_is_fast_and_makes_one_limited_query(tmp_path):
    import os
    import time
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    for i in range(1500):
        path = tmp_path / 'pages' / f'{i // 100}' / f'{i}.md'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('Synthetic page\n', encoding='utf-8')
    subprocess.run(['git', 'add', 'pages'], cwd=tmp_path, check=True)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    calls = tmp_path / 'gh-calls'
    gh = bin_dir / 'gh'
    gh.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$GH_CALLS"\nprintf "[]\\n"\n', encoding='utf-8')
    gh.chmod(0o755)
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'], GH_CALLS=str(calls))
    event = json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(tmp_path)})
    started = time.monotonic()
    proc = subprocess.run([sys.executable, str(SCRIPT)], input=event, capture_output=True, text=True, env=env, timeout=NOT_WAITING)
    elapsed = time.monotonic() - started
    assert proc.returncode == 0
    assert elapsed < NOT_WAITING, elapsed
    assert '0 open PRs' in json.loads(proc.stdout)['hookSpecificOutput']['additionalContext']
    assert calls.read_text().splitlines() == ['pr list --state open --limit 25 --json number,isDraft,statusCheckRollup']


@pytest.mark.skipif(sys.platform == 'win32', reason='synthetic executable uses a Unix shebang')
def test_session_start_kills_git_descendant_without_waiting_for_pipe(tmp_path):
    import os
    import shutil
    import time
    real_git = shutil.which('git')
    repo = tmp_path / 'repo'
    subprocess.run([real_git, 'init', '-q', str(repo)], check=True)
    bin_dir = tmp_path / 'bin'
    bin_dir.mkdir()
    fake_git = bin_dir / 'git'
    # A shell script starts at once also on a busy computer; the hook gives `rev-parse` 0.5 s (#515).
    fake_git.write_text('#!/bin/sh\n'
                        '[ "$1" = rev-parse ] && exec "$REAL_GIT" "$@"\n'
                        'sleep 60 &\n'
                        'echo $! > "$CHILD_PID"\n'
                        'sleep 60\n')
    fake_git.chmod(0o755)
    fake_gh = bin_dir / 'gh'
    fake_gh.write_text('#!/bin/sh\nprintf "[]\\n"\n')
    fake_gh.chmod(0o755)
    pidfile = tmp_path / 'pid'
    env = dict(os.environ, PATH=str(bin_dir) + os.pathsep + os.environ['PATH'],
               REAL_GIT=real_git, CHILD_PID=str(pidfile))
    started = time.monotonic()
    proc = subprocess.run([sys.executable, str(SCRIPT)],
                          input=json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(repo)}),
                          capture_output=True, text=True, env=env, timeout=NOT_WAITING)
    assert time.monotonic() - started < NOT_WAITING
    output = json.loads(proc.stdout)
    if 'Repository root unavailable' in output.get('systemMessage', '') and not pidfile.exists():
        # The hook gives `rev-parse` a fixed 0.5 s; a computer this busy never reaches the descendant.
        pytest.skip('the computer is too busy for the hook to find the repository in 0.5 s')
    # A busy computer may reach the hook's own budget first; both answers end the descendant.
    assert ('tracked changes: unknown' in output.get('hookSpecificOutput', {}).get('additionalContext', '')
            or 'timed out' in output.get('systemMessage', '')), output
    assert pidfile.exists()
    # The signal was sent, but a busy system may take a moment to remove the process.
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + GONE_WITHIN
    while _process_running(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not _process_running(pid)


def test_session_start_reports_gh_failure_as_unknown(monkeypatch, tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    monkeypatch.setenv('PATH', '')
    assert 'PR state unknown' in hook.check(tmp_path, 2)['summary']


def test_session_start_counts_failed_ci_and_drafts(monkeypatch, tmp_path):
    prs = [{'isDraft': True, 'statusCheckRollup': [{'status': 'COMPLETED', 'conclusion': 'FAILURE'}]},
           {'isDraft': False, 'statusCheckRollup': [{'status': 'IN_PROGRESS', 'conclusion': None}]},
           {'isDraft': False, 'statusCheckRollup': [{'status': 'COMPLETED', 'conclusion': 'SUCCESS'}]}]
    def fake(argv, root, timeout, env=None):
        return (0, json.dumps(prs).encode()) if argv[0] == 'gh' else (0, b'')
    monkeypatch.setattr(hook, '_bounded_output', fake)
    summary = hook.check(tmp_path, 2)['summary']
    assert '3 open PRs, 1 drafts, 1 with failed CI' in summary


def test_stop_observe_and_bounded_enforce(monkeypatch, tmp_path):
    monkeypatch.setattr(hook, 'check', lambda *args: pytest.fail('Stop must not access network'))
    monkeypatch.setattr(hook, '_worktree_dirty', lambda root: True)
    event = {'hook_event_name': 'Stop', 'stop_hook_active': False}
    observe = hook.handle(event, tmp_path, 'observe', 'running', {'executor'}, 10)
    assert 'decision' not in observe and 'uncommitted_changes' in observe['systemMessage']
    enforced = hook.handle(event, tmp_path, 'enforce', 'running', {'executor'}, 10)
    assert enforced['decision'] == 'block' and 'uncommitted_changes' in enforced['reason']
    assert 'decision' not in hook.handle(event | {'stop_hook_active': True}, tmp_path, 'enforce', 'running', {'executor'}, 10)
    for state in ('stop', 'unknown'):
        assert 'decision' not in hook.handle(event, tmp_path, 'enforce', state, {'executor'}, 10)
    assert 'decision' not in hook.handle(event | {'stop_requested': True}, tmp_path, 'enforce', 'running', {'executor'}, 10)
    assert 'decision' not in hook.handle(event | {'last_assistant_message': 'STOP requested'}, tmp_path, 'enforce', 'running', {'executor'}, 10)


def test_executor_handoff_and_non_executor(tmp_path):
    event = {'hook_event_name': 'SubagentStop', 'agent_type': 'executor', 'last_assistant_message': 'incomplete', 'stop_hook_active': False}
    result = hook.handle(event, tmp_path, 'observe', 'running', {'executor'}, 10)
    assert 'decision' not in result and 'proposal' in result['systemMessage']
    assert 'decision' not in hook.handle(event | {'stop_hook_active': True}, tmp_path, 'observe', 'running', {'executor'}, 10)
    assert hook.handle(event | {'agent_type': 'reviewer'}, tmp_path, 'enforce', 'running', {'executor'}, 10) == {}
    handoff = f'Proposal: PR 1 repo=owner/repo target=main\nHead: {HEAD}\nBase: {BASE}\nReview: https://example.test/review {HEAD}\nGates: pytest=passed\nPending: none\nResponsible-Thread: thread:sample'
    assert hook.handle(event | {'last_assistant_message': handoff}, tmp_path, 'observe', 'running', {'executor'}, 10) == {}


def test_unknown_observation_never_blocks(monkeypatch, tmp_path):
    monkeypatch.setattr(hook, 'check', lambda *args: {'ok': False})
    out = hook.handle({'hook_event_name': 'Stop', 'stop_hook_active': False}, tmp_path, 'enforce', 'running', {'executor'}, 1)
    assert 'decision' not in out


def test_protocol_json_for_both_hosts(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    state = tmp_path / 'state'
    state.write_text(json.dumps({'session_id': 'test-session', 'state': 'stop'}))
    for provider in ('Codex', 'Claude'):
        event = {'hook_event_name': 'SubagentStop', 'agent_type': 'executor', 'cwd': str(tmp_path), 'last_assistant_message': 'incomplete', 'provider': provider, 'session_id': 'test-session'}
        proc = subprocess.run([sys.executable, str(SCRIPT), '--stop-state-file', str(state)], input=json.dumps(event), capture_output=True, text=True)
        assert proc.returncode == 0 and 'decision' not in json.loads(proc.stdout)


def test_subdirectory_resolves_actual_repository_root(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    nested = tmp_path / 'nested'
    nested.mkdir()
    assert hook._repository_root(nested) == tmp_path.resolve()
    (nested / 'new.txt').write_text('synthetic')
    assert hook._worktree_dirty(hook._repository_root(nested)) is True


def test_stop_state_is_rechecked_after_observation(monkeypatch, tmp_path):
    state = tmp_path / 'stop-state'
    state.write_text(json.dumps({'session_id': 'test-session', 'state': 'running'}))
    def dirty(root):
        state.write_text(json.dumps({'session_id': 'test-session', 'state': 'stop'}))
        return True
    monkeypatch.setattr(hook, '_worktree_dirty', dirty)
    result = hook.handle({'hook_event_name': 'Stop', 'stop_hook_active': False}, tmp_path, 'enforce', lambda: hook._stop_state(state, 'test-session'), {'executor'}, 10)
    assert 'decision' not in result


def test_placeholder_handoff_is_incomplete():
    message = f'Proposal: none\nHead: {"0" * 40}\nBase: {"0" * 40}\nReview: unknown\nGates: unknown\nPending: unknown\nResponsible-Thread: unknown'
    assert not hook.complete_handoff(message)


def test_hook_accepts_filled_canonical_brief():
    brief = (SCRIPT.parents[1] / 'docs/references/templates/wiki/subagent-brief.md').read_text()
    replacements = {
        '<PR URL or PR number with repo=owner/repo, then target=branch>': 'PR #123 repo=owner/repo target=main',
        '<full final head SHA>': HEAD, '<full base SHA>': BASE,
        '<independent review reference and full head SHA>': 'https://example.test/review ' + HEAD,
        '<gate=passed, gate=pending>': 'pytest=passed', '<items and wait events, or none>': 'none',
        '<executor thread reference>': 'thread:sample',
    }
    for old, new in replacements.items():
        brief = brief.replace(old, new)
    assert hook.complete_handoff(brief)


def test_handoff_rejects_unnamed_gates_and_unbound_review():
    message = f'Proposal: PR 1 repo=owner/repo target=main\nHead: {HEAD}\nBase: {BASE}\nReview: https://example.test/review {HEAD}\nGates: not passed\nPending: none\nResponsible-Thread: thread:sample'
    assert not hook.complete_handoff(message)
    assert not hook.complete_handoff(message.replace('Gates: not passed', 'Gates: tests=passed').replace('review ' + HEAD, 'review'))


def test_handoff_rejects_partial_sha():
    short = 'a' * 41
    message = f'Proposal: PR 1 repo=owner/repo target=main\nHead: {short}\nBase: {BASE}\nReview: https://example.test/review {short}\nGates: pytest=passed\nPending: none\nResponsible-Thread: thread:sample'
    assert not hook.complete_handoff(message)


def test_stop_state_requires_fresh_matching_session(tmp_path):
    import os
    state = tmp_path / 'state'
    state.write_text(json.dumps({'session_id': 'session-one', 'state': 'running'}))
    assert hook._stop_state(state, 'session-one') == 'running'
    assert hook._stop_state(state, 'session-two') == 'unknown'
    os.utime(state, (1, 1))
    assert hook._stop_state(state, 'session-one') == 'unknown'


def test_offline_still_detects_local_dirty_worktree(monkeypatch, tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    (tmp_path / 'new.txt').write_text('synthetic')
    monkeypatch.setattr(hook, 'check', lambda *args: {'ok': False})
    result = hook.handle({'hook_event_name': 'Stop', 'stop_hook_active': False}, tmp_path, 'enforce', 'running', {'executor'}, 10)
    assert result['decision'] == 'block' and 'uncommitted_changes' in result['reason']


def test_missing_attempt_state_never_continues(monkeypatch, tmp_path):
    monkeypatch.setattr(hook, 'check', lambda *args: {'ok': True, 'hygiene': [{'status': 'fix:dirty_worktree', 'path': str(tmp_path)}]})
    for event in ({'hook_event_name': 'Stop'}, {'hook_event_name': 'Stop', 'stop_hook_active': 'false'},
                  {'hook_event_name': 'SubagentStop', 'agent_type': 'executor', 'last_assistant_message': 'incomplete'}):
        assert 'decision' not in hook.handle(event, tmp_path, 'enforce', 'running', {'executor'}, 10)


def test_failed_gate_cannot_have_no_pending_items():
    msg = f'Proposal: PR 1 repo=owner/repo target=main\nHead: {HEAD}\nBase: {BASE}\nReview: https://example.test/review {HEAD}\nGates: tests=failed\nPending: none\nResponsible-Thread: thread:sample'
    assert not hook.complete_handoff(msg)
    assert hook.complete_handoff(msg.replace('Pending: none', 'Pending: repair failed tests'))


def test_handoff_requires_destination_repository_and_branch():
    msg = f'Proposal: PR 1\nHead: {HEAD}\nBase: {BASE}\nReview: https://example.test/review {HEAD}\nGates: tests=passed\nPending: none\nResponsible-Thread: thread:sample'
    assert not hook.complete_handoff(msg)
    assert not hook.complete_handoff(msg.replace('Proposal: PR 1', 'Proposal: PR 1 repo=owner/repo'))
    assert hook.complete_handoff(msg.replace('Proposal: PR 1', 'Proposal: PR 1 repo=owner/repo target=main'))


def test_subagent_stop_always_observes_and_names_missing_fields(tmp_path):
    message = f'Proposal: PR 1 repo=owner/repo target=main\nHead: {HEAD}'
    for state in ('running', 'stop', 'unknown'):
        for mode in ('observe', 'enforce'):
            out = hook.handle({'hook_event_name': 'SubagentStop', 'agent_type': 'executor',
                               'stop_hook_active': False, 'last_assistant_message': message},
                              tmp_path, mode, state, {'executor'}, 10)
            assert 'decision' not in out
            assert 'base' in out['systemMessage'] and 'review' in out['systemMessage']
            assert 'proposal' not in out['systemMessage'] and 'head' not in out['systemMessage']


def _process_running(pid):
    import os
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = wintypes.DWORD()
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return bool(ok and code.value == 259)
    result = subprocess.run(['ps', '-p', str(pid), '-o', 'stat='], capture_output=True, text=True)
    return result.returncode == 0 and bool(result.stdout.strip()) and not result.stdout.strip().startswith('Z')


def test_timeout_kills_worker_and_sleeping_descendant(tmp_path):
    import time
    pidfile = tmp_path / 'child.pid'
    source = tmp_path / 'spawn.sh'
    # A shell script and a 5 s budget leave a busy computer time to start the descendant (#515).
    source.write_text('sleep 60 &\n'
                      'echo $! > "$1"\n'
                      'sleep 60\n')
    started = time.monotonic()
    assert hook._run_group(['/bin/sh', str(source), str(pidfile)], '', 5) is None
    assert time.monotonic() - started < NOT_WAITING
    assert pidfile.exists()
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + GONE_WITHIN
    while _process_running(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not _process_running(pid)


def test_success_still_cleans_up_detached_stdio_descendant(tmp_path):
    import time
    pidfile = tmp_path / 'child.pid'
    source = tmp_path / 'spawn_exit.py'
    source.write_text('import pathlib, subprocess, sys\n'
                      'child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n'
                      'pathlib.Path(sys.argv[1]).write_text(str(child.pid))\n'
                      'print("ok")\n')
    assert hook._run_group([sys.executable, str(source), str(pidfile)], '', NOT_WAITING).strip() == 'ok'
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + GONE_WITHIN
    while _process_running(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not _process_running(pid)


def test_event_deadline_covers_unfinished_stdin():
    import time
    started = time.monotonic()
    proc = subprocess.Popen([sys.executable, str(SCRIPT), '--timeout', '0.3'], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert proc.wait(timeout=NOT_WAITING) == 0
        assert time.monotonic() - started < NOT_WAITING
        assert 'timed out' in json.loads(proc.stdout.read())['systemMessage']
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.stdin.close()
        proc.stdout.close()
        proc.stderr.close()


def _write_synthetic_checker(tmp_path):
    import shutil
    script = tmp_path / 'wiki_session_hook.py'
    shutil.copy(SCRIPT, script)
    checker = tmp_path / 'gh'
    # A shell script, so that the grandchild exists before the hook's 1.1 s for `gh` end (#515).
    checker.write_text('#!/bin/sh\n'
                       'sleep 60 &\n'
                       'echo $! > "$SYNTHETIC_PID_PATH"\n'
                       'sleep 60\n')
    checker.chmod(0o755)
    return script


@pytest.mark.skipif(sys.platform == 'win32', reason='synthetic executable uses a Unix shebang')
def test_session_start_full_path_times_out_and_kills_grandchild(tmp_path):
    import os
    import time
    repo = tmp_path / 'repo'
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    script = _write_synthetic_checker(tmp_path)
    pidfile = tmp_path / 'session-child.pid'
    env = dict(os.environ, SYNTHETIC_PID_PATH=str(pidfile), PATH=str(tmp_path) + os.pathsep + os.environ['PATH'])
    started = time.monotonic()
    result = subprocess.run([sys.executable, str(script), '--timeout', '5'],
                            input=json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(repo)}),
                            capture_output=True, text=True, env=env, timeout=NOT_WAITING)
    assert result.returncode == 0 and time.monotonic() - started < NOT_WAITING
    output = json.loads(result.stdout)
    assert ('PR state unknown' in output.get('hookSpecificOutput', {}).get('additionalContext', '')
            or 'timed out' in output.get('systemMessage', ''))
    assert pidfile.exists()
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + GONE_WITHIN
    while _process_running(pid) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not _process_running(pid)


@pytest.mark.skipif(sys.platform == 'win32', reason='Windows TerminateProcess cannot be caught by Python')
def test_sigterm_cleans_up_session_start_tree(tmp_path):
    import os
    import signal
    import time
    repo = tmp_path / 'repo'
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    script = _write_synthetic_checker(tmp_path)
    pidfile = tmp_path / 'signal-child.pid'
    env = dict(os.environ, SYNTHETIC_PID_PATH=str(pidfile), PATH=str(tmp_path) + os.pathsep + os.environ['PATH'])
    proc = subprocess.Popen([sys.executable, str(script), '--timeout', '10'],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, env=env)
    try:
        proc.stdin.write(json.dumps({'hook_event_name': 'SessionStart', 'cwd': str(repo)}))
        proc.stdin.close()
        deadline = time.monotonic() + GONE_WITHIN
        while not pidfile.exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        assert pidfile.exists()
        pid = int(pidfile.read_text())
        os.kill(proc.pid, signal.SIGTERM)
        assert proc.wait(timeout=GONE_WITHIN) == 128 + signal.SIGTERM
        deadline = time.monotonic() + GONE_WITHIN
        while _process_running(pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not _process_running(pid)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=GONE_WITHIN)
        proc.stdout.close()
        proc.stderr.close()


def test_full_stdin_pipe_does_not_bypass_timeout(tmp_path):
    import time
    sleeper = tmp_path / 'never_read.py'
    sleeper.write_text('import time\ntime.sleep(60)\n')
    started = time.monotonic()
    assert hook._run_group([sys.executable, str(sleeper)], 'x' * 1_000_000, 0.5) is None
    assert time.monotonic() - started < NOT_WAITING


def test_remote_branch_without_tracking_does_not_imply_missing_pr(monkeypatch, tmp_path):
    bare = tmp_path / 'remote.git'
    repo = tmp_path / 'repo'
    subprocess.run(['git', 'init', '--bare', '-q', str(bare)], check=True)
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    subprocess.run(['git', 'checkout', '-qb', 'wiki/synthetic'], cwd=repo, check=True)
    (repo / 'file.txt').write_text('synthetic')
    subprocess.run(['git', 'add', 'file.txt'], cwd=repo, check=True)
    subprocess.run(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.test',
                    '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=no-hooks',
                    'commit', '-qm', 'synthetic'], cwd=repo, check=True)
    subprocess.run(['git', 'remote', 'add', 'origin', str(bare)], cwd=repo, check=True)
    subprocess.run(['git', 'push', '-q', 'origin', 'HEAD:refs/heads/wiki/synthetic'], cwd=repo, check=True)
    assert subprocess.run(['git', 'ls-remote', '--exit-code', '--heads', 'origin', 'wiki/synthetic'],
                          cwd=repo, capture_output=True).returncode == 0
    assert hook._branch_without_upstream(repo) is True
    monkeypatch.setattr(hook, 'check', lambda *args: pytest.fail('Stop must not query GitHub'))
    event = {'hook_event_name': 'Stop', 'stop_hook_active': False}
    for mode in ('observe', 'enforce'):
        result = hook.handle(event, repo, mode, 'running', {'executor'}, 5)
        message = result.get('reason') or result['systemMessage']
        assert 'local_branch_without_upstream' in message
        assert 'PR state unknown offline' in message
        assert 'without_proposal' not in message and 'without_pr' not in message


def test_utf8_pipe_protocol_under_non_utf8_locale(tmp_path):
    import os
    child = tmp_path / 'utf8_echo.py'
    child.write_text('import sys\nsys.stdin.buffer.read()\nprint("ok")\n', encoding='utf-8')
    old_locale = os.environ.get('LC_ALL')
    old_utf8 = os.environ.get('PYTHONUTF8')
    os.environ['LC_ALL'] = 'C'
    os.environ['PYTHONUTF8'] = '0'
    try:
        assert hook._run_group([sys.executable, str(child)], 'revisão 🐍', NOT_WAITING).strip() == 'ok'
    finally:
        if old_locale is None:
            os.environ.pop('LC_ALL', None)
        else:
            os.environ['LC_ALL'] = old_locale
        if old_utf8 is None:
            os.environ.pop('PYTHONUTF8', None)
        else:
            os.environ['PYTHONUTF8'] = old_utf8


@pytest.mark.skipif(sys.platform == 'win32', reason='Windows termination does not dispatch Python signal handlers')
def test_signal_during_popen_waits_until_child_is_tracked(monkeypatch, tmp_path):
    import os
    import signal
    import time
    original = subprocess.Popen
    seen = []
    def interrupted(*args, **kwargs):
        proc = original(*args, **kwargs)
        seen.append(proc.pid)
        os.kill(os.getpid(), signal.SIGTERM)
        return proc
    monkeypatch.setattr(hook.subprocess, 'Popen', interrupted)
    old = signal.getsignal(signal.SIGTERM)
    signal.signal(signal.SIGTERM, hook._terminate)
    try:
        with pytest.raises(SystemExit) as exc:
            hook._run_group([sys.executable, '-c', 'import time; time.sleep(60)'], '', 2)
        assert exc.value.code == 128 + signal.SIGTERM
    finally:
        signal.signal(signal.SIGTERM, old)
    monkeypatch.setattr(hook.subprocess, 'Popen', original)
    deadline = time.monotonic() + GONE_WITHIN
    while _process_running(seen[0]) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert not _process_running(seen[0])


def test_unicode_repository_path_with_ascii_locale(tmp_path):
    import os
    repo = tmp_path / 'revisão'
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    subprocess.run(['git', 'checkout', '-qb', 'revisão'], cwd=repo, check=True)
    (repo / 'file.txt').write_text('synthetic')
    subprocess.run(['git', 'add', 'file.txt'], cwd=repo, check=True)
    subprocess.run(['git', '-c', 'user.name=Synthetic', '-c', 'user.email=synthetic@example.test',
                    '-c', 'commit.gpgsign=false', '-c', 'core.hooksPath=no-hooks',
                    'commit', '-qm', 'synthetic'], cwd=repo, check=True)
    (repo / 'file.txt').write_text('updated')
    env = dict(os.environ, LC_ALL='C', PYTHONUTF8='0')
    result = subprocess.run([sys.executable, str(SCRIPT), '--timeout', '15'],
                            input=json.dumps({'hook_event_name': 'Stop', 'cwd': str(repo)}),
                            capture_output=True, text=True, encoding='utf-8', env=env, timeout=NOT_WAITING)
    assert result.returncode == 0
    message = json.loads(result.stdout)['systemMessage']
    assert 'uncommitted_changes' in message and 'local_branch_without_upstream' in message
