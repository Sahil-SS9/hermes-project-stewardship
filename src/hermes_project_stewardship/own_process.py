"""One command, run as the Hermes home it names.

Hermes finds its home and the shared Kanban board from variables that belong to the whole process. So a command that
names another home is started once more with that home. Nothing here writes this process's environment.
"""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Dict, Mapping, Optional, Sequence


def started_with(**wanted: str) -> bool:
    """Whether this process was started with these variables."""
    return all(os.environ.get(name) == value for name, value in wanted.items())


def run_again(module: str, argv: Optional[Sequence[str]], **wanted: str) -> int:
    """The exit code of this same command, started with these variables. Hermes loads the plugin from a folder it adds
    to ``sys.path``, which a new process would not know, so the second one is given the whole of it."""
    command = [sys.executable, "-P", "-m", module, *(sys.argv[1:] if argv is None else argv)]
    wanted = {"PYTHONPATH": os.pathsep.join(folder for folder in sys.path if folder), **wanted}
    return subprocess.run(command, env=_environment(wanted), check=False).returncode


def _environment(wanted: Mapping[str, str]) -> Dict[str, str]:
    """It is the person's own command and this very program, so it keeps everything else it was started with."""
    return {**os.environ, **wanted}
