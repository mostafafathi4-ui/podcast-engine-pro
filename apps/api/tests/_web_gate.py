"""Run one web gate at a time.

``svelte-check`` and ``vite build`` each take about a gigabyte. Under
``pytest -n 4`` three of them can start together and the machine runs out of
memory (Node dies with an allocation failure, and other processes get
``WinError 1455``). This lock serialises them across processes.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
import time
from pathlib import Path

LOCK_PATH = Path(tempfile.gettempdir()) / "vozonda-web-gate.lock"


@contextlib.contextmanager
def web_gate_lock(timeout: float = 900.0):
    """Hold an exclusive lock for the duration of one web gate."""
    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_PATH.open("a+b") as handle:
        try:
            deadline = time.time() + timeout
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt

                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl

                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.time() > deadline:
                        raise TimeoutError(f"web gate lock not free after {timeout}s") from None
                    time.sleep(2)
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
