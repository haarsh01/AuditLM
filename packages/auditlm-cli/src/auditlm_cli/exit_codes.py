"""CLI exit codes (blueprint §19.1).

Defined in full now even though Phase 0 commands only ever return ``PASS`` or ``ERROR`` — ``WARN``,
``BLOCK``, and ``PARTIAL`` are reserved for the run/gate commands added in later phases.
"""

from __future__ import annotations

from enum import IntEnum


class ExitCode(IntEnum):
    PASS = 0
    ERROR = 1
    WARN = 2
    BLOCK = 3
    PARTIAL = 4


__all__ = ["ExitCode"]
