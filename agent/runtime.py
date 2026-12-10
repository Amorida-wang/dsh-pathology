"""Shared helpers for the two agent entry points.

``agent/run_agent.py`` (interactive task) and ``scripts/agent_report.py``
(analysis prose) must configure the runtime identically: a project-local HOME
for the packaged runtime cache, a project-local DSH_HOME, and no leaked
PYTHONPATH once the SDK has been imported.
"""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prepare_environment(home: Path | None = None) -> Path:
    """Point HOME / XDG cache / DSH_HOME at the repository."""
    target = Path(home or os.environ.get("DSH_RUN_HOME") or (ROOT / ".home"))
    target.mkdir(parents=True, exist_ok=True)
    os.environ["USERPROFILE"] = str(target)
    os.environ["HOME"] = str(target)
    os.environ["XDG_CACHE_HOME"] = str(target / ".cache")
    os.environ["DSH_HOME"] = os.environ.get("DSH_AGENT_HOME") or str(ROOT / ".dsh-home")
    return target


def drop_pythonpath() -> None:
    """Call after importing the SDK: tool subprocesses must not inherit it."""
    os.environ.pop("PYTHONPATH", None)


@contextmanager
def open_harness(model: str, provider: str = "deepseek-official",
                 profile: str = "sdk-minimal", dsh_home: Path | str | None = None):
    """Open a DSH harness with the shared environment applied."""
    from deepseek_harness import DeepSeekHarness

    prepare_environment()
    drop_pythonpath()
    home = Path(dsh_home) if dsh_home else Path(os.environ["DSH_HOME"])
    with DeepSeekHarness(
        provider=provider,
        model=model,
        cwd=str(ROOT),
        dsh_home=str(home),
        profile=profile,
    ) as harness:
        yield harness