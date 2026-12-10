"""Run one agent turn over this repository through the DSH Python SDK.

The agent works in the repository root and may only use the shell to call
``pathology_tools/*.py``. Every run gets an explicit session id, a harness
home, and a ``runs/<sessionId>/`` evidence directory.

Usage:
    python agent/run_agent.py                      # uses agent/prompts/task.md
    python agent/run_agent.py "对 golden 样本做质控" --session-id demo-001
    python agent/run_agent.py --task-file my_task.md

Environment:
    DEEPSEEK_API_KEY   required by the sdk-minimal profile
    DSH_HOME           optional, defaults to <repo>/.dsh-home
    DSH_MODEL          optional, defaults to deepseek-flash
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
DEFAULT_TASK = ROOT / "agent" / "prompts" / "task.md"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def build_prompt(task: str, session_id: str) -> str:
    header = "\n".join([
        "## 本次会话",
        f"- session id: `{session_id}`",
        f"- 产物根目录: `runs/{session_id}/`",
        f"- 第一轮产物写到 `runs/{session_id}/analysis-1/<tool>/`，",
        f"  第二轮复用第一轮产物写到 `runs/{session_id}/analysis-2/`。",
        f"- 工作目录就是仓库根目录：{ROOT}",
        "",
        "---",
        "",
    ])
    return header + task


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("task", nargs="?")
    parser.add_argument("--task-file")
    parser.add_argument("--session-id")
    parser.add_argument("--dsh-home")
    parser.add_argument("--provider", default="deepseek-official")
    parser.add_argument("--model", default=os.environ.get("DSH_MODEL", "deepseek-flash"))
    parser.add_argument("--profile", default="sdk-minimal")
    parser.add_argument("--dry-run", action="store_true",
                        help="only write the composed prompt, do not call the model")
    args = parser.parse_args()

    if args.task_file:
        task = Path(args.task_file).read_text(encoding="utf-8")
    elif args.task:
        task = args.task
    else:
        task = DEFAULT_TASK.read_text(encoding="utf-8")

    session_id = args.session_id or f"session-{uuid.uuid4().hex[:8]}"
    dsh_home = args.dsh_home or os.environ.get("DSH_HOME") or str(ROOT / ".dsh-home")

    # The packaged runtime unpackages native modules into $HOME/.cache/pkg.
    # On this machine that path is not writable, so point HOME at the repo.
    home = Path(os.environ.get("DSH_RUN_HOME") or (ROOT / ".home"))
    home.mkdir(parents=True, exist_ok=True)
    os.environ["USERPROFILE"] = str(home)
    os.environ["HOME"] = str(home)
    os.environ["XDG_CACHE_HOME"] = str(home / ".cache")
    os.environ.setdefault("TMP", str(home / "tmp"))
    os.environ.setdefault("TEMP", os.environ["TMP"])
    (home / "tmp").mkdir(parents=True, exist_ok=True)

    session_dir = RUNS / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    prompt = build_prompt(task, session_id)

    if args.dry_run:
        target = session_dir / "prompt.md"
        target.write_text(prompt, encoding="utf-8")
        print(f"dry run: wrote {target}")
        return 0

    if not os.environ.get("DEEPSEEK_API_KEY"):
        print("DEEPSEEK_API_KEY is not set", file=sys.stderr)
        return 2

    from deepseek_harness import DeepSeekHarness

    # The SDK may be injected via PYTHONPATH (base interpreter + venv site-packages).
    # Drop it before the agent runs tools, or the tool interpreter inherits a
    # foreign site-packages and crashes on a numpy ABI mismatch.
    os.environ.pop("PYTHONPATH", None)

    started = now()
    with DeepSeekHarness(
        provider=args.provider,
        model=args.model,
        cwd=str(ROOT),
        dsh_home=dsh_home,
        profile=args.profile,
    ) as harness:
        result = harness.run(prompt, session_id=session_id)
    finished = now()

    meta = {
        "schemaVersion": "1.0",
        "sessionId": session_id,
        "provider": args.provider,
        "model": args.model,
        "profile": args.profile,
        "dshHome": dsh_home,
        "startedAt": started,
        "finishedAt": finished,
        "finishReason": result.finish_reason,
        "finalResponse": result.final_response,
    }
    (session_dir / "session.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(result.final_response)
    if result.finish_reason not in (None, "completed"):
        print(f"session ended with {result.finish_reason}", file=sys.stderr)
        return 1
    print(f"\n[evidence] runs/{session_id}/", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())