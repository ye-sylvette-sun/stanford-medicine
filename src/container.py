"""Run an AI-judged step as clean, containerised Claude Code sessions, and record what ran.

Every step that needs a model's judgment goes through run_step(); no other code in
this project calls a model. The pattern is contract-risk's (docker/judge_one.py,
risk_detect/isolation.py, risk_detect/manifest.py):

  image       stanford-medicine-judge (docker/Dockerfile): a pinned Ubuntu, a pinned
              claude-agent-sdk and the Claude Code CLI bundled in it. It holds no
              ~/.claude/settings.json, no CLAUDE.md, no skills, no MCP, no memory.
  mounts      one workspace (read-write), one task directory with the prompts
              (read-only), the entrypoint docker/classify_one.py (read-only). Nothing
              else of the host is visible.
  credential  the subscription: CLAUDE_CODE_OAUTH_TOKEN, or failing that the single
              file ~/.claude/.credentials.json. Never an API key, never ~/.claude.

  output/llm_ws/<step>/<id>/          what the session saw and what it wrote
  output/llm_ws/<step>/_task/<id>/    its prompts and the ids it had to answer
  output/llm_logs/<step>/<id>.trajectory.jsonl   the full transcript
  output/llm_logs/<step>/<id>.json               model seen, turns, cost, options,
                                                 environment swept, paths refused,
                                                 SDK and CLI versions
  output/llm_logs/<step>/<id>.container.log      the container's own output
  output/llm_logs/<step>/run_manifest_<UTC>.json written before the first session and
                                                 after the last
  output/llm_logs/<step>/source/                 the code and prompts as run (this
                                                 folder is not a git repository)
"""
import ast
import asyncio
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from common import LLM_LOGS, LLM_WS, ROOT

IMAGE = "stanford-medicine-judge:0.2.199"     # claude-opus-5-5 needs Claude Code 2.1.280 or newer
MODEL = "claude-opus-5-5"
EFFORT = "high"
MAX_TURNS = 120
DOCKER = ROOT / "docker"
ENTRYPOINT = DOCKER / "classify_one.py"
CONTRACT_RISK = ROOT.parent / "contract-risk"
TOKEN = "CLAUDE_CODE_OAUTH_TOKEN"
CONTAINER_TIMEOUT = 5400


def sha256(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def hashes(folder):
    return {p.relative_to(folder).as_posix(): sha256(p) for p in sorted(Path(folder).rglob("*")) if p.is_file()}


def auth():
    """(how, extra docker arguments). The token's value is never printed or recorded.

    Only the one variable is passed into the container, so an ANTHROPIC_API_KEY on the
    host or in a .env file never reaches a session; the prefix check guards against
    the wrong kind of secret being stored under the token's name.
    """
    where = "environment"
    if not os.environ.get(TOKEN):
        for env_file in (ROOT / ".env", CONTRACT_RISK / ".env"):
            lines = env_file.read_text(encoding="utf-8").splitlines() if env_file.is_file() else []
            for line in lines:
                if line.strip().startswith(TOKEN + "="):
                    os.environ[TOKEN] = line.split("=", 1)[1].strip().strip("'\"")
                    where = f"{env_file.parent.name}/.env"
            if os.environ.get(TOKEN):
                break
    if os.environ.get(TOKEN):
        if not os.environ[TOKEN].startswith("sk-ant-oat"):
            sys.exit(f"{TOKEN} is not a subscription OAuth token (sk-ant-oat…). Runs go on the "
                     f"subscription only; create one with `claude setup-token`.")
        return f"subscription OAuth token ({where})", ["-e", TOKEN]
    cred = Path.home() / ".claude" / ".credentials.json"
    if cred.exists():
        return "subscription login (credentials file)", [
            "-v", f"{cred.resolve().as_posix()}:/home/judge/.claude/.credentials.json:ro"]
    sys.exit("No subscription credential: set CLAUDE_CODE_OAUTH_TOKEN (`claude setup-token`) or log in with `claude`.")


def _same_code(source_bytes, path):
    """True if the two Python sources parse to the same syntax tree (comments and line endings aside)."""
    try:
        return ast.dump(ast.parse(source_bytes)) == ast.dump(ast.parse(Path(path).read_bytes()))
    except Exception:                                            # noqa: BLE001
        return None


def image_facts():
    """The image's id, its recipe's hashes, and whether the isolation code baked into it is the source's."""
    out = subprocess.run(["docker", "image", "inspect", IMAGE, "--format", "{{.Id}}"], capture_output=True, text=True)
    if out.returncode:
        sys.exit(f"image {IMAGE} not found. Build it:  docker build -t {IMAGE} docker")
    baked = subprocess.run(["docker", "run", "--rm", "--entrypoint", "cat", IMAGE, "/opt/harness/isolation.py"],
                           capture_output=True).stdout
    version = subprocess.run(["docker", "version", "--format", "{{.Server.Version}}"], capture_output=True, text=True)
    return {
        "image": IMAGE, "image_id": out.stdout.strip(),
        "dockerfile_sha256": sha256(DOCKER / "Dockerfile"),
        "requirements_lock_sha256": sha256(DOCKER / "requirements.lock.txt"),
        "isolation_sha256_in_image": hashlib.sha256(baked).hexdigest() if baked else None,
        "isolation_code_same_as_source": _same_code(baked, DOCKER / "isolation.py"),
        "isolation_code_same_as_contract_risk": _same_code(
            baked, CONTRACT_RISK / "src" / "experiments" / "risk_detect" / "isolation.py"),
        "entrypoint": "docker/classify_one.py (mounted read-only at /opt/review)",
        "entrypoint_sha256": sha256(ENTRYPOINT),
        "docker_version": version.stdout.strip() or None,
    }


# ---------------------------------------------------------------- one step's folders

def ws_dir(step, sid):
    return LLM_WS / step / sid


def log_file(step, sid, kind="json"):
    return LLM_LOGS / step / f"{sid}.{kind}"


def stage(step, sid, prompts, fills, ids):
    """Empty workspace and task directory for one session; the caller fills the workspace."""
    ws, task = ws_dir(step, sid), LLM_WS / step / "_task" / sid
    for d in (ws, task):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)
    for name in ("system_prompt", "task_prompt"):
        text = (prompts / f"{name}.md").read_text(encoding="utf-8")
        for key, value in fills.items():
            text = text.replace("{" + key + "}", str(value))
        (task / f"{name}.txt").write_text(text, encoding="utf-8", newline="\n")
    (task / "wanted.json").write_text(json.dumps(ids), encoding="utf-8")
    return ws


def check_lines(ws, limit=2000):
    """The Read tool cuts a line off at 2,000 characters without saying so: refuse to stage one."""
    long = [f.name for f in ws.rglob("*.*") for line in f.read_text(encoding="utf-8").split("\n") if len(line) > limit]
    assert not long, f"{ws.name}: lines the Read tool would cut, in {sorted(set(long))[:5]}"


def answers(step, sid, prefix):
    """{id: row} from the <prefix>_*.json files a session wrote; the first entry for an id is kept."""
    got = {}
    for f in sorted(ws_dir(step, sid).glob(f"{prefix}_*.json")):
        try:
            rows = json.loads(f.read_text(encoding="utf-8"))
        except Exception:                                        # noqa: BLE001
            continue
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and "id" in r:
                got.setdefault(r["id"], r)
    return got


def finished(step, sid, prefix, ids):
    return log_file(step, sid).is_file() and all(i in answers(step, sid, prefix) for i in ids)


# ---------------------------------------------------------------- running

async def _run_session(step, sid, auth_extra, prefix, sem):
    ws, task = ws_dir(step, sid), LLM_WS / step / "_task" / sid
    cmd = ["docker", "run", "--rm",
           "--name", f"smed-{step}-{sid}-{int(time.time())}".lower(),
           "--entrypoint", "python",
           "-v", f"{ws.resolve().as_posix()}:/work",
           "-v", f"{task.resolve().as_posix()}:/opt/task:ro",
           "-v", f"{ENTRYPOINT.resolve().as_posix()}:/opt/review/classify_one.py:ro",
           *auth_extra, "--memory", "4g", "--cpus", "2",
           IMAGE, "/opt/review/classify_one.py", "--prefix", prefix,
           "--model", MODEL, "--effort", EFFORT, "--max-turns", str(MAX_TURNS)]
    async with sem:
        print(f"> {step} {sid}", flush=True)
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            data, _ = await asyncio.wait_for(proc.communicate(), CONTAINER_TIMEOUT)
            rc = proc.returncode
        except asyncio.TimeoutError:
            proc.kill()
            data, rc = f"timed out after {CONTAINER_TIMEOUT}s".encode(), 124
    text = (data or b"").decode("utf-8", "replace")
    log_file(step, sid, "container.log").write_text(text, encoding="utf-8")
    # The container leaves its record and transcript in the workspace; they belong with the logs.
    for name, kind in (("_session.json", "json"), ("_trajectory.jsonl", "trajectory.jsonl")):
        if (ws / name).is_file():
            shutil.move(ws / name, log_file(step, sid, kind))
    print(f"< {step} {sid} (rc {rc}): {text.strip().splitlines()[-1] if text.strip() else ''}", flush=True)
    return rc


def _summary(step, sid, rc):
    f = log_file(step, sid)
    if not f.is_file():
        return {"container_rc": rc, "session_recorded": False}
    s = json.loads(f.read_text(encoding="utf-8"))
    return {"container_rc": rc, "session_recorded": True,
            **{k: s.get(k) for k in ("session_id", "is_error", "stop_reason", "num_turns", "n_answered", "n_wanted",
                                     "total_cost_usd", "models_seen", "trajectory_saved", "sdk_version", "cli_version")},
            "top_ups": len(s.get("top_ups") or []), "path_denials": len(s.get("path_denials") or []),
            # a subscription reports its usage windows (five_hour, seven_day, …); an API key has none
            "rate_limit_windows": sorted(s.get("rate_limits") or {}),
            "api_key_in_container": any(n.startswith("ANTHROPIC_API") or n == "ANTHROPIC_AUTH_TOKEN"
                                        for n in s.get("env_removed") or []),
            "trajectory_sha256": sha256(log_file(step, sid, "trajectory.jsonl"))}


def run_step(step, prefix, prompts, inputs, sids, parallel=3, kept=()):
    """Run the staged sessions `sids` of `step`, with a manifest written before and after.

    Environment VALUES are never recorded. The code is identified by file hashes and
    copied beside the manifest, since this folder is not a git repository.
    """
    how, auth_extra = auth()
    logs = LLM_LOGS / step
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / f"run_manifest_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}.json"
    source = [*(ROOT / "src").glob("*.py"), *(f for f in DOCKER.iterdir() if f.is_file()), *(ROOT / "prompts").rglob("*.md")]
    for f in source:
        dst = logs / "source" / f.relative_to(ROOT)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(f.read_bytes())
    now = lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")      # noqa: E731
    man = {
        "run": step, "started_utc": now(), "finished_utc": None,
        "host_python": sys.version.replace("\n", " "), "host_platform": platform.platform(),
        "billing": "subscription", "auth": how, "model": MODEL, "effort": EFFORT, "max_turns": MAX_TURNS,
        "output_prefix": prefix, "parallel": parallel, "container": image_facts(),
        "isolation": "see each session's <id>.json: options, env_removed, env_set, path_denials",
        "source_sha256": {f.relative_to(ROOT).as_posix(): sha256(f) for f in sorted(source)},
        "prompt_sha256": hashes(prompts),
        "input_sha256": {Path(p).relative_to(ROOT).as_posix(): sha256(p) for p in inputs},
        "sessions_to_run": list(sids), "kept_from_earlier_runs": list(kept),
        "staged": {sid: {"workspace_sha256": hashes(ws_dir(step, sid)),
                         "task_sha256": hashes(LLM_WS / step / "_task" / sid)} for sid in sids},
    }
    write = lambda: path.write_text(json.dumps(man, ensure_ascii=False, indent=2, default=str), encoding="utf-8")  # noqa: E731
    write()
    print(f"{step}: {len(sids)} session(s) to run, {len(kept)} kept; {MODEL}, effort {EFFORT}, {how}\n"
          f"image {IMAGE} {man['container']['image_id'][:19]}", flush=True)

    async def go():
        sem = asyncio.Semaphore(parallel)
        return await asyncio.gather(*(_run_session(step, sid, auth_extra, prefix, sem) for sid in sids))

    rcs = asyncio.run(go())
    man["sessions"] = {sid: _summary(step, sid, rc) for sid, rc in zip(sids, rcs)}
    man["finished_utc"] = now()
    write()
    print(f"manifest: {path.relative_to(ROOT)}")


def run_meta(step):
    """What a step's own records say: model, versions, cost. Read from the logs, not assumed."""
    logs = LLM_LOGS / step
    sessions = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(logs.glob("*.json"))
                if not p.name.startswith("run_manifest_")]
    manifests = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(logs.glob("run_manifest_*.json"))]
    return dict(
        step=step, sessions=len(sessions),
        images=sorted({f"{m['container'].get('image')} ({(m['container'].get('image_id') or '')[:19]})" for m in manifests}),
        models=sorted({m for s in sessions for m in s.get("models_seen") or []}),
        cli=sorted({s["cli_version"] for s in sessions if s.get("cli_version")}),
        effort=sorted({str(s.get("options", {}).get("effort")) for s in sessions}),
        turns=sum(s.get("num_turns") or 0 for s in sessions),
        top_ups=sum(len(s.get("top_ups") or []) for s in sessions),
        path_denials=sum(len(s.get("path_denials") or []) for s in sessions),
        list_price_usd=round(sum(s.get("total_cost_usd") or 0 for s in sessions), 2))
