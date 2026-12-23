"""Work that a copy of this process does while the rest goes on here.

The checks of a large wiki do not depend on each other, and one after the other
they left most of the processor idle. A copy starts with everything this process
already read, so nothing is read again and each one judges the same content.

This is only about time. Where a copy cannot be made, which is always so on
Windows, or when it ends without an answer, ``None`` says that the work has to be
done here.
"""

from __future__ import annotations

import contextlib
import io
import multiprocessing
import os
import signal
import sys
import threading
from collections.abc import Callable
from multiprocessing.connection import Connection
from typing import Any

PATIENCE = 10  # Seconds that a copy has to end after each way of asking for it.
# Where this process reads the answers that did not come yet. A copy is born with these ends open too.
_read_here: set[Connection] = set()


def processors() -> int:
    """How many processors this process may use."""
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def _answer(work: Callable[[], Any], pipe: Connection) -> None:
    for end in _read_here:
        end.close()  # If the first process ends, nobody reads, and writing has to fail instead of waiting.
    said = io.StringIO()
    with contextlib.suppress(KeyboardInterrupt), contextlib.redirect_stderr(said):
        answer = work()
        with contextlib.suppress(BrokenPipeError):
            pipe.send((answer, said.getvalue()))
    pipe.close()


class Apart:
    """One piece of work in a copy of this process."""

    def __init__(self, process: multiprocessing.process.BaseProcess, pipe: Connection) -> None:
        self._process = process
        self._pipe = pipe

    def answer(self) -> Any:
        """What the work returned, which is ``None`` when the copy ended before the end."""
        try:
            answer, said = self._pipe.recv()
        except (EOFError, OSError):
            answer, said = None, ""
        self._process.join()
        sys.stderr.write(said)
        return answer

    def stop(self) -> None:
        """End the copy as Ctrl-C does, so that it removes its temporary files."""
        if self._process.is_alive():
            with contextlib.suppress(OSError):
                os.kill(self._process.pid, signal.SIGINT)
            for harder in (self._process.terminate, self._process.kill):
                self._process.join(timeout=PATIENCE)
                harder()  # For the one that did not end in time on a busy computer, or that is suspended.
            self._process.join()
        _close(self._pipe)


def _close(end: Connection) -> None:
    _read_here.discard(end)
    end.close()


def start(work: Callable[[], Any]) -> Apart | None:
    """Begin the work in a copy of this process, or answer ``None`` when it cannot be made."""
    if ("fork" not in multiprocessing.get_all_start_methods() or multiprocessing.current_process().daemon
            or threading.active_count() > 1):  # A copy has one thread, and could wait for the others forever.
        return None
    context = multiprocessing.get_context("fork")
    try:
        here, there = context.Pipe(duplex=False)
    except OSError:
        return None
    process = context.Process(target=_answer, args=(work, there), daemon=True)
    _read_here.add(here)
    try:
        process.start()
    except OSError:
        _close(here)
        return None
    finally:
        there.close()
    return Apart(process, here)
