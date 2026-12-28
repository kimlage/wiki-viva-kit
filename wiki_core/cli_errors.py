"""Bounded CLI diagnostics that do not echo operator-supplied values."""
from __future__ import annotations

import argparse
import sys

# These messages are authored by the CLI, not built from argument values.
_STATIC_ARGUMENT_ERRORS = frozenset({
    '--event-file requires --profile, --action-id, --action-path and --expected-sha256',
    'write options require --event-file',
    '--action-id requires --profile',
    'event file exceeds limit',
    'event coordinator must equal selected profile',
})

class SafeArgumentParser(argparse.ArgumentParser):
    """Keep usage while preventing parser errors from echoing values."""

    def error(self, message: str) -> None:
        self.print_usage(sys.stderr)
        detail = message if message in _STATIC_ARGUMENT_ERRORS else 'invalid arguments; use --help'
        self.exit(2, f'{self.prog}: error: {detail}\n')
