"""Claude Code adapter for owner-selected, read-only role jobs."""

import json
import os
import subprocess
import tempfile
import time

if __package__:
    from . import worker
else:
    import worker


def environment():
    return {
        key: os.environ[key]
        for key in (
            "HOME",
            "LANG",
            "PATH",
            "CLAUDE_CONFIG_DIR",
            "DISABLE_AUTOUPDATER",
        )
        if key in os.environ
    }


def signed_in():
    p = subprocess.run(
        ["claude", "auth", "status", "--json"],
        env=environment(),
        capture_output=True,
        timeout=20,
        check=False,
    )
    if p.returncode:
        return False
    status = json.loads(p.stdout)
    return status.get("loggedIn") is True and status.get("authMethod") == "claude.ai"


def analyze(job):
    prompt = worker.build_prompt(job)
    with tempfile.TemporaryDirectory() as cwd:
        process = subprocess.run(
            [
                "claude",
                "-p",
                "--safe-mode",
                *worker.models.flags(job, "claude"),
                "--tools",
                "",
                "--strict-mcp-config",
                "--disable-slash-commands",
                "--no-session-persistence",
                "--max-turns",
                "1",
                "--output-format",
                "json",
            ],
            cwd=cwd,
            env=environment(),
            input=prompt.encode(),
            capture_output=True,
            timeout=300,
            check=True,
        )
    response = json.loads(process.stdout)
    if (
        response.get("type") != "result"
        or response.get("subtype") != "success"
        or response.get("is_error") is not False
        or not isinstance(response.get("result"), str)
        or not response["result"].strip()
    ):
        raise ValueError("Incomplete Claude response")
    job["metrics"] = worker.models.claude_report(prompt, response)
    return response["result"].strip()[:5000]


def cycle():
    chat = signed_in()
    job = worker.rpc(
        op="claim",
        suite=worker.suite_v1.signature(),
        provider="claude",
        chat=chat,
        api=False,
        models=worker.models.catalog("claude", environment(), chat),
    )
    if not job:
        return
    if job.get("provider") != "claude" or job["preference"] != "auto":
        raise ValueError("Unexpected routing")
    start = time.monotonic()
    try:
        body, ok = analyze(job), True
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        subprocess.SubprocessError,
    ) as ex:
        print("Claude error", type(ex).__name__)
        body, ok = (
            "Claude kunne ikke fullføre analysen. Kontroller innlogging og kvote.",
            False,
        )
    worker.rpc(
        op="finish",
        provider="claude",
        id=job["id"],
        ticket=job["ticket"],
        body=body,
        ok=ok,
        used="Claude",
        metrics=worker.metrics(job, start),
    )
    print("job", job["id"], "finished", ok)
    return bool(job.get("exercise"))


if __name__ == "__main__":
    os.umask(0o077)
    os.chmod(os.environ["CLAUDE_CONFIG_DIR"], 0o700)
    print("Claude worker ready", len(worker.ROLES), "roles")
    while True:
        try:
            if cycle():
                time.sleep(1)
                continue
        except Exception as ex:  # noqa: BLE001
            print("worker retry", type(ex).__name__)
        time.sleep(20)
