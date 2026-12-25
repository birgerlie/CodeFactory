"""Local repository inventory. Run from the target Git worktree with Python 3.9+."""

import argparse
import hashlib
import html
import json
import os
import subprocess
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def git(*args):
    return subprocess.check_output(["git", *args])


def paths(*args):
    return {os.fsdecode(p) for p in git(*args).split(b"\0") if p}


def area(name):
    path = Path(name)
    base = path.name.lower()
    if base in {"agents.md", "claude.md"} or name.startswith(".codefactory/"):
        return "Guidance"
    if base in {"dockerfile", "makefile"} or name.startswith(".github/"):
        return "Delivery"
    if base.endswith((".lock", ".csproj")) or base in {
        "package.json",
        "package-lock.json",
        "pyproject.toml",
        "requirements.txt",
        "cargo.toml",
        "pom.xml",
        "go.mod",
        "go.sum",
        "gemfile",
        "uv.lock",
    }:
        return "Dependencies"
    if (
        base.startswith(("test_", "test."))
        or "tests" in path.parts
        or any(token in base for token in (".spec.", ".test.", "_test."))
    ):
        return "Testing"
    if "migrations" in path.parts or base.endswith(".sql"):
        return "Data"
    if base.endswith((".md", ".rst")):
        return "Documentation"
    if base.endswith((".css", ".html", ".tsx", ".jsx", ".vue", ".svelte")):
        return "User interface"
    return "Implementation"


def inventory():
    # Use the index for unchanged blobs. Only open modified or untracked files.
    files = {}
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        metadata, raw = record.split(b"\t", 1)
        mode, blob, stage = metadata.decode().split()
        if stage != "0":
            raise SystemExit("Resolve index conflicts before taking a snapshot.")
        files[os.fsdecode(raw)] = mode + ":" + blob
    dirty = paths("diff-files", "--name-only", "-z") | paths(
        "ls-files", "--others", "--exclude-standard", "-z"
    )
    algorithm = git("rev-parse", "--show-object-format").decode().strip()
    for name in dirty:
        path = Path(name)
        if any(parent.is_symlink() for parent in path.parents):
            files.pop(name, None)
        elif path.is_symlink():
            target = os.readlink(os.fsencode(name))
            digest = hashlib.new(algorithm, b"blob %d\0" % len(target) + target)
            files[name] = "120000:" + digest.hexdigest()
        elif path.is_file():
            stat = path.stat()
            mode = "100755" if stat.st_mode & 0o100 else "100644"
            digest = hashlib.new(algorithm, b"blob %d\0" % stat.st_size)
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
            files[name] = f"{mode}:{digest.hexdigest()}"
        elif path.is_dir() and files.get(name, "").startswith("160000:"):
            files[name] += ":modified"
        else:
            files.pop(name, None)
    return files


def dashboard(history, current, changes):
    rows = []
    keys = sorted({k for entry in [*history, current] for k in entry["areas"]})
    for entry in [current, *reversed(history)]:
        cells = [
            entry["time"],
            entry["revision"][:10],
            entry.get("architecture", ""),
            sum(entry["areas"].values()),
            *[entry["areas"].get(k, 0) for k in keys],
        ]
        rows.append(
            "<tr>" + "".join(f"<td>{html.escape(str(x))}</td>" for x in cells) + "</tr>"
        )
    columns = ["UTC", "Revision", "Architecture observation", "Files", *keys]
    headings = "".join(f"<th>{html.escape(k)}</th>" for k in columns)
    details = "".join(
        f"<li>{html.escape(c)} · {html.escape(n)}</li>" for n, c in changes.items()
    )
    latest = history[-1] if history else {}
    label = "Changes since last snapshot" if history else "Initial inventory"
    summary = html.escape(
        latest.get("architecture", "No observation recorded for this snapshot.")
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Repository health</title>
<style>
*{{box-sizing:border-box}}
body{{background:#f4f6f9;color:#183348;font:16px/1.55 system-ui;margin:0 auto;max-width:1340px;padding:4%}}
header{{color:white;background:#103148;border-radius:18px;padding:2rem}}
h1,h2,p{{margin:0 0 .5rem}} h1{{font-size:clamp(2rem,5vw,3.4rem);line-height:1.2}}
small{{letter-spacing:.13em;color:#80ebd0;font-weight:bold}}
aside{{display:flex;flex-wrap:wrap;gap:2rem;margin-top:1.6rem}}
strong{{display:block;font-size:1.6rem;line-height:1.2}}
section{{background:white;border:1px solid #dce4eb;padding:1.4rem;border-radius:16px;margin-top:1rem}}
div{{overflow:auto}}table{{border-collapse:collapse;width:100%;font-size:.9rem}}
td,th{{padding:.7rem;text-align:left;border-bottom:1px solid #dae3e9}}
td:nth-child(3){{min-width:18rem;overflow-wrap:anywhere}}
tbody tr:first-child{{background:#d9f6eb}}
li{{font:14px monospace;overflow-wrap:anywhere;margin:.6rem}}
</style>
<header><small>CODE FACTORY / LOCAL WORKTREE</small><h1>Repository health</h1>
<aside><span><strong>{current["revision"][:10]}</strong>Revision</span>
<span><strong>{sum(current["areas"].values())}</strong>Files</span>
<span><strong>{len(changes)}</strong>Paths to review</span>
<span><strong>{len(history)}</strong>Saved snapshots</span></aside></header>
<section><h2>Latest architecture observation</h2><p>{summary}</p></section>
<section><h2>Worktree and history</h2>
<p>Current files appear first, followed by saved snapshots in reverse order. File counts indicate areas to inspect. They do not measure quality.</p>
<div><table><thead><tr>{headings}</tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>
<section><h2>{label}</h2><ul>{details}</ul>{"" if changes else "No changed paths detected."}</section>
</html>"""


def save(path, data):
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as f:
        f.write(data)
    os.replace(f.name, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["status", "snapshot", "health"], nargs="?", default="status"
    )
    parser.add_argument(
        "--architecture", help="Short reviewed observation for this snapshot"
    )
    args = parser.parse_args()
    if args.architecture and args.action != "snapshot":
        parser.error("--architecture requires snapshot")
    os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\n")))
    directory = Path(os.fsdecode(git("rev-parse", "--git-path", "codefactory").strip()))
    if directory.is_symlink():
        raise SystemExit("Refusing a linked state directory.")
    manifest = directory / "manifest.json"
    previous = (
        json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}
    )
    files = inventory()
    old = previous.get("files", {})
    changes = {}
    for name in sorted(files.keys() | old.keys()):
        if files.get(name) != old.get(name):
            changes[name] = (
                "Added"
                if name not in old
                else "Deleted"
                if name not in files
                else "Modified"
            )
    head = subprocess.run(
        ["git", "rev-parse", "--verify", "-q", "HEAD"], check=False, capture_output=True
    )
    current = {
        "time": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "revision": head.stdout.decode().strip() or "unborn",
        "areas": dict(Counter(map(area, files))),
    }
    if args.architecture:
        current["architecture"] = args.architecture
    history = previous.get("history", [])
    result = dict(
        current,
        baseline=history[-1] if history else None,
        review=sorted(set(map(area, changes))),
        changes=changes,
    )
    if args.action != "status":
        directory.mkdir(mode=0o700, exist_ok=True)
    if args.action == "snapshot" and (
        args.architecture
        or changes
        or not history
        or history[-1]["revision"] != current["revision"]
    ):
        save(
            manifest,
            json.dumps(
                {"files": files, "history": (history + [current])[-30:]}, sort_keys=True
            ),
        )
    if args.action == "health":
        report = directory / "health.html"
        save(report, dashboard(history, current, changes))
        result["report"] = str(report.resolve())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
