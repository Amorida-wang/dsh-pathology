---
name: git-workflow
description: Team git workflow for the dsh-pathology repo (3 people, no CI). Use when creating branches, committing, syncing, merging, resolving conflicts, or coordinating parallel work on frontend/algorithm/data layers.
---

# Team git workflow

Three people, one repository, no CI. The goal is boring merges: keep branches
short, keep file ownership clear, sync before every push.

## Branch model

```
main                     always runnable
├── feature/chat-panel        frontend (directions 1 + 4, one branch)
├── feature/fast-segment      algorithm (direction 2)
└── feature/report-analysis   data (direction 3)
```

- One branch per direction, never per person.
- A branch lives at most two days; merge it or drop it.
- `main` is merged into every branch at least once a day.

## Before starting work

```bash
git switch main
git pull
git switch -c feature/<name>
```

Never start from an old clone. If `git status` shows uncommitted changes,
stash or commit them first.

## Commit

- One commit = one intention. Do not mix formatting with behaviour.
- Message: `type(scope): what changed`
  - `feat(frontend): chat-style task panel`
  - `perf(segment): cache StarDist model between runs`
  - `feat(report): agent-written analysis section`
  - `fix(backend): utf-8 for tool subprocesses`
- Contract changes must say so: `contract: docs/tool-contract.md`.

## Sync and push

```bash
git add -A
git commit -m "feat(scope): ..."
git pull --rebase origin main     # eat other people's work first
git push -u origin feature/<name>
```

`push rejected (fetch first)` means `main` moved. Run `git pull --rebase`
and push again. Never `push --force` on `main`.

## Merge

Preferred: pull request on GitHub, `feature/* -> main`, reviewer = the person
who owns the touched files.

Local alternative:

```bash
git switch main
git pull
git merge feature/<name>
git push
```

Use merge, not rebase, for integrating into `main`: history stays recoverable
and nobody has to reason about rewritten hashes.

## Ownership boundaries

| Path | Owner | Everyone else |
|---|---|---|
| `frontend/` | frontend | read only |
| `backend/` | data (integration) | propose a patch, do not edit |
| `pathology_tools/` | algorithm | read only |
| `scripts/`, `tests/`, `docs/`, `agent/` | data | read only |
| `data/` | data | read only, never rewrite |
| `runs/`, `models/` | nobody | gitignored, never commit |

Two known hotspots:

1. `frontend/index.html`, `app.js`, `style.css`, `viewer.js` — directions 1
   (chat panel) and 4 (visual polish) both live here. Do them **sequentially on
   the same branch**, never in two parallel branches.
2. `backend/pipeline.py` — direction 2 (segmentation parameters) and direction 3
   (agent analysis step) both touch it. Algorithm edits only the parameter
   block at the top; data appends a new step function. Do not reformat the
   other person's section.

## Conflict resolution

1. `git status` lists conflicted files.
2. Open each file, look for `<<<<<<<`, `=======`, `>>>>>>>`.
3. Decide per hunk, delete the markers.
4. `git add <file>` then continue (`git merge --continue` or `git rebase --continue`).
5. If unsure, ask the owner of that path before choosing.

Do not "resolve" a conflict by deleting the other side's feature. If both
sides add real work, keep both and reorder.

## Team-specific pitfalls

| Symptom | Cause | Fix |
|---|---|---|
| `SSL certificate ... self-signed` | local proxy rewrites github.com TLS | add a direct rule for `github.com`, or `git -c http.sslVerify=false push` (only on a trusted machine) |
| `push rejected (fetch first)` | `main` moved | `git pull --rebase origin main` |
| data images missing after clone | `data/images/` and `data/masks/` are gitignored | copy the data pack manually, then `python scripts/build_manifest.py` |
| `UnicodeEncodeError: cp932` | tool subprocess printing Chinese on a non-UTF-8 console | run with `PYTHONIOENCODING=utf-8`, or use the backend which sets it |
| page shows old JS | browser cache | hard refresh; script tags carry `?v=N` |

## Definition of done for a branch

- [ ] `python tests/smoke_test.py` passes
- [ ] `python tests/test_contracts.py` passes
- [ ] `python tests/check_integration.py` passes
- [ ] no secrets, no `runs/`, no `models/`, no `.venv*/` staged
- [ ] pushed, and `main` merged in once