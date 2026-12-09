"""Bridge between FastAPI and the DSH runtime (Python SDK).

SKELETON: the SDK call is wired but not exercised. Install the SDK with
``python -m pip install deepseek-harness-sdk`` and set DEEPSEEK_API_KEY,
then implement ``run_task`` against a temporary harness home.

Contract: ``docs/api-contract.md``. The agent must only ever call the
scripts in ``pathology_tools/``; it must not import them.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"


def new_session_id() -> str:
    return f"session-{uuid.uuid4().hex[:8]}"


def run_task(prompt: str, session_id: str) -> None:
    """Run one agent turn; artifacts land under ``runs/<session_id>/``.

    TODO: replace the body with the real SDK call::

        from deepseek_harness import DeepSeekHarness

        with DeepSeekHarness(
            provider="deepseek-official",
            model="deepseek-flash",
            cwd=str(ROOT),
            dsh_home=str(ROOT / ".dsh-home"),
            profile="sdk-minimal",
        ) as harness:
            harness.run(prompt, session_id=session_id)
    """
    raise NotImplementedError("wire DeepSeekHarness here")