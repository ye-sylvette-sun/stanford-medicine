"""Run one judging session for the Stanford Medicine study, inside the container.

    /work          the session's cwd: the inputs, and the JSON files the session writes
    /opt/task      system_prompt.txt, task_prompt.txt, wanted.json — read-only
    /opt/review    this file, mounted read-only
    /opt/harness   isolation.py, baked into the image (contract-risk-judge)

Modelled on contract-risk/docker/judge_one.py. The image is that project's,
unchanged, so the pinned SDK and CLI are the ones this run uses. The session runs
under isolation.agent_options(): its own system prompt in place of Claude Code's,
setting_sources=[] (no user or project settings, no CLAUDE.md), skills off, no MCP,
auto-memory off, tools Read/Grep/Glob/Write only, and a hook that refuses any path
outside /work. Neither /opt path is under /work.

_session.json and _trajectory.jsonl are written after the last session ends.
"""
import argparse
import asyncio
import importlib.metadata as md
import json
import shutil
import subprocess
import sys
from dataclasses import fields, is_dataclass
from pathlib import Path

sys.path.insert(0, "/opt/harness")
import isolation  # noqa: E402

TOP_UP_ROUNDS = 2


def answered(root, prefix):
    """ids with an entry in any <prefix>_*.json, and notes on files that did not parse."""
    got, notes = {}, []
    for f in sorted(Path(root).glob(f"{prefix}_*.json")):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(rows, list):
                raise ValueError("not a JSON array")
        except Exception as e:                                   # noqa: BLE001
            notes.append(f"{f.name}: {type(e).__name__}: {str(e)[:120]}")
            continue
        for r in rows:
            if isinstance(r, dict) and r.get("id") is not None:
                if r["id"] in got:
                    notes.append(f"{f.name}: duplicate id {r['id']} (first kept)")
                else:
                    got[r["id"]] = r
    return got, notes


def fill_prompt(missing, prefix):
    return (
        f"You have not written entries for these {len(missing)} ids:\n\n" + ", ".join(missing) + "\n\n"
        f"Judge EXACTLY these and no others, to the same standard as the rest. Write them to "
        f"`{prefix}_fill_001.json` (and `_002` … if you work in batches) in the same shape as your "
        f"earlier files. Do not modify a file you have already written. Reply with the count when "
        f"every id above is written."
    )


def options_digest(options):
    """The options as JSON, callbacks named rather than dropped (after contract-risk's manifest.py)."""
    if not is_dataclass(options):
        return str(options)
    out = {}
    for f in fields(options):
        v = getattr(options, f.name)
        if v is None or isinstance(v, (str, int, float, bool)):
            out[f.name] = v
        elif isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v):
            out[f.name] = list(v)
        elif f.name == "hooks" and v:
            out[f.name] = {k: [m.matcher for m in ms] for k, ms in v.items()}
        elif isinstance(v, dict):
            out[f.name] = {k: (x if isinstance(x, (str, int, float, bool, type(None)))
                               else f"<{type(x).__name__}>") for k, x in v.items()}
        elif isinstance(v, Path):
            out[f.name] = str(v)
        elif v:
            out[f.name] = f"<{type(v).__name__}>"
        else:
            out[f.name] = v
    return out


def cli_info():
    """The CLI the SDK spawns (the one bundled in its wheel), not whatever is on PATH."""
    try:
        from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport
        path = SubprocessCLITransport.__new__(SubprocessCLITransport)._find_cli()
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=30)
        return {"cli_path": str(path), "cli_version": (out.stdout or out.stderr).strip()}
    except Exception as e:                                       # noqa: BLE001
        return {"cli_path": None, "cli_version": f"unknown: {type(e).__name__}"}


async def session(root, prompt_text, system_prompt, model, effort, max_turns, resume=None):
    from claude_agent_sdk import RateLimitEvent, ResultMessage, query

    denials = []
    options = isolation.agent_options(root, system_prompt, resume, denials, model, effort, max_turns)
    result, limits = {}, {}
    async for message in query(prompt=prompt_text, options=options):
        if isinstance(message, RateLimitEvent):
            info = message.rate_limit_info
            limits[info.rate_limit_type or "unknown"] = {
                "status": info.status, "utilization": info.utilization, "resets_at": info.resets_at}
        elif isinstance(message, ResultMessage):
            result = {
                "is_error": message.is_error, "stop_reason": message.stop_reason,
                "num_turns": message.num_turns, "duration_ms": message.duration_ms,
                "total_cost_usd": message.total_cost_usd, "usage": message.usage,
                "model_usage": message.model_usage, "session_id": message.session_id,
                "errors": message.errors, "result": (message.result or "")[:500],
            }
    result["path_denials"] = denials
    result["rate_limits"] = limits
    result["options"] = options_digest(options)
    return result


def save_trajectory(root, session_id):
    """Copy the CLI's transcript into the workspace: it lives under the container's HOME."""
    if not session_id:
        return False
    try:
        from claude_agent_sdk import project_key_for_directory
        src = (Path.home() / ".claude" / "projects"
               / project_key_for_directory(str(Path(root).resolve())) / f"{session_id}.jsonl")
        if not src.exists():
            hits = sorted((Path.home() / ".claude" / "projects").rglob(f"{session_id}.jsonl"))
            src = hits[0] if hits else None
        if src:
            shutil.copyfile(src, Path(root) / "_trajectory.jsonl")
            return True
    except Exception as e:                                       # noqa: BLE001
        print(f"    ! could not save the trajectory: {type(e).__name__}: {e}", flush=True)
    return False


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", default="/work")
    ap.add_argument("--task-dir", default="/opt/task")
    ap.add_argument("--prefix", required=True, help="output files are <prefix>_NNN.json")
    ap.add_argument("--model", required=True)
    ap.add_argument("--effort", required=True)
    ap.add_argument("--max-turns", type=int, required=True)
    args = ap.parse_args()

    root, task = Path(args.workspace), Path(args.task_dir)
    removed = isolation.env()
    system_prompt = (task / "system_prompt.txt").read_text(encoding="utf-8")
    prompt_text = (task / "task_prompt.txt").read_text(encoding="utf-8")
    wanted = json.loads((task / "wanted.json").read_text(encoding="utf-8"))

    result = await session(root, prompt_text, system_prompt, args.model, args.effort, args.max_turns)
    cost = result.get("total_cost_usd") or 0.0
    models = set((result.get("model_usage") or {}).keys())
    denials = list(result.get("path_denials") or [])
    session_id = result.get("session_id")

    # A short answer is not an answer: resume the same session and ask for what is missing.
    tops = []
    for r in range(TOP_UP_ROUNDS):
        got, _ = answered(root, args.prefix)
        missing = [i for i in wanted if i not in got]
        if not missing:
            break
        print(f"  ~ {len(missing)} unwritten, resuming (round {r + 1})", flush=True)
        try:
            extra = await session(root, fill_prompt(missing, args.prefix), system_prompt, args.model,
                                  args.effort, args.max_turns, resume=session_id)
        except Exception as e:                                   # noqa: BLE001
            print(f"  ! top-up raised {type(e).__name__}: {str(e)[:160]}", flush=True)
            break
        session_id = extra.get("session_id") or session_id
        cost += extra.get("total_cost_usd") or 0.0
        models |= set((extra.get("model_usage") or {}).keys())
        denials += list(extra.get("path_denials") or [])
        tops.append(extra)
        after, _ = answered(root, args.prefix)
        if len(after) <= len(got):
            break

    got, notes = answered(root, args.prefix)
    saved = save_trajectory(root, session_id)
    result.update({
        "session_id": session_id, "total_cost_usd": round(cost, 4), "models_seen": sorted(models),
        "path_denials": denials, "top_ups": tops,
        "n_answered": sum(i in got for i in wanted), "n_wanted": len(wanted),
        "unexpected_ids": sorted(i for i in got if i not in wanted), "parse_notes": notes,
        "trajectory_saved": saved, "env_removed": removed, "env_set": isolation.HERMETIC,
        "sdk_version": md.version("claude-agent-sdk"), **cli_info(),
        "python": sys.version.replace("\n", " "),
    })
    (root / "_session.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"  {result['n_answered']}/{len(wanted)} answered, {result.get('num_turns', '?')} turns, "
          f"${cost:.2f}, models {sorted(models)}", flush=True)
    return 0 if got else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
