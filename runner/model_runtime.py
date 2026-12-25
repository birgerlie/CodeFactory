"""Allowed model versions, account discovery and bounded CLI arguments."""

import hashlib
import json
import subprocess
import time
from pathlib import Path

MODELS = {
    "opus": ("claude", "claude-opus-5-6"),
    "fable": ("claude", "claude-fable-5-2"),
    "astra": ("codex", "gpt-6.3-astra"),
}
LEVELS = ("low", "medium", "high", "xhigh", "max")
_cache = {}


def discover(provider, env):
    if provider == "codex":
        path = Path(env["CODEX_HOME"]) / "models_cache.json"
        entries = json.loads(path.read_text())["models"]
        for item in entries:
            if item["slug"] == MODELS["astra"][1] and item["visibility"] == "list":
                levels = [r["effort"] for r in item["supported_reasoning_levels"]]
                if "fast" in item.get("additional_speed_tiers", []):
                    levels.append("fast")
                return {"astra": levels}
        return {}
    # The control handshake lists models without submitting a user turn.
    query = {
        "type": "control_request",
        "request_id": "catalog",
        "request": {"subtype": "initialize"},
    }
    proc = subprocess.run(
        [
            "claude",
            "-p",
            "--safe-mode",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--tools",
            "",
        ],
        input=(json.dumps(query) + "\n").encode(),
        capture_output=True,
        timeout=18,
        check=False,
        env=env,
    )
    for line in proc.stdout.splitlines():
        msg = json.loads(line)
        if msg.get("type") == "control_response":
            entries = msg["response"]["response"]["models"]
            return {
                key: list(LEVELS)
                for key, (vendor, model) in MODELS.items()
                if vendor == "claude"
                and any(
                    entry["value"] == model
                    or (
                        entry["value"] == key
                        and "claude-"
                        + entry["displayName"]
                        .lower()
                        .replace(" ", "-")
                        .replace(".", "-")
                        == model
                    )
                    for entry in entries
                )
            }
    return {}


def catalog(provider, env, online):
    if not online:
        _cache.pop(provider, None)
        return {}
    expiry, result = _cache.get(provider, (0, {}))
    if time.monotonic() >= expiry:
        try:
            result = discover(provider, env)
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            result = {}
        _cache[provider] = (time.monotonic() + (900 if result else 60), result)
    return result


def flags(job, provider):
    model = job.get("model")
    if not model:
        return []
    vendor, version = MODELS[model]
    effort = job["effort"]
    if (
        vendor != provider
        or effort not in LEVELS
        or (job.get("fast") and vendor != "codex")
    ):
        raise ValueError("Unsupported model or effort")
    if vendor == "claude":
        return ["--model", version, "--effort", effort]
    args = ["--model", version, "-c", f'model_reasoning_effort="{effort}"']
    if job.get("fast"):
        args += ["-c", 'service_tier="fast"']
    return args


def report(prompt, version, source, counts, cost=None):
    # Codex includes cache reads in input_tokens. Claude reports them separately.
    incoming = counts.get("input_tokens")
    cached = counts.get("cached_input_tokens", counts.get("cache_read_input_tokens"))
    written = counts.get(
        "cache_creation_input_tokens", counts.get("cache_write_input_tokens")
    )
    if incoming is not None and (
        "cache_read_input_tokens" in counts or "cache_creation_input_tokens" in counts
    ):
        incoming += (cached or 0) + (written or 0)
    return {
        "version": version,
        "source": source,
        "input": incoming,
        "output": counts.get("output_tokens"),
        "cached": cached,
        "cache_write": written,
        "reasoning": counts.get("reasoning_output_tokens"),
        "cost": cost,
        "prompt": hashlib.sha256(prompt.encode()).hexdigest(),
    }


def codex_report(prompt, stdout, job):
    counts = {}
    version = None
    for line in stdout.splitlines():
        event = json.loads(line)
        if event.get("type") in ("thread.started", "turn.completed"):
            version = event.get("model") or version
        if event.get("type") == "turn.completed":
            for key, value in (event.get("usage") or {}).items():
                if type(value) is int:
                    counts[key] = counts.get(key, 0) + value
    source = "reported" if version else "unknown"
    if not version and job.get("model"):
        version = MODELS[job["model"]][1]
        source = "cli"
    return report(prompt, version, source, counts)


def claude_report(prompt, response):
    usage = response.get("modelUsage") or {}
    version = next(iter(usage)) if len(usage) == 1 else None
    return report(
        prompt,
        version,
        "reported" if version else "unknown",
        response.get("usage") or {},
        response.get("total_cost_usd"),
    )
