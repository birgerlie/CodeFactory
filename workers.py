"""Bounded local jobs. Only the CLI can launch the bundled tests or invoke gh."""

import argparse
import hashlib
import subprocess
import sys
from pathlib import Path

import factory as f

BASE = Path(__file__).resolve().parent


def assess(project: str, task_id: str, phase: str = "standup") -> dict:
    """Run local value review and standup or retro. Reads graph and records reports, never invokes shell or remote services."""
    if phase not in ("standup", "retro"):
        raise ValueError("Velg standup eller retro")
    edges = f.graph(project, task_id, 1)
    goal = next(
        e["object"]
        for e in edges
        if e["subject"] == task_id and e["relation"] == "contributesTo"
    )
    values = f.graph(project, goal, 1)
    outcome = next(
        e for e in values if e["subject"] == goal and e["relation"] == "improves"
    )
    task = next(
        e for e in edges if e["subject"] == task_id and e["relation"] == "contributesTo"
    )
    gaps = [e for e in f.graph(project, mode="gaps") if e["subject"] == goal]
    dissent = [e for e in f.graph(project, mode="dissent") if e["object"] == task_id]
    metrics = {
        r["object"]
        for r in values
        if r["subject"] == goal and r["relation"] == "measuredBy"
    }
    contrary = [
        r
        for r in f.graph(project)
        if r["relation"] == "contradicts" and r["object"] in metrics
    ]
    tests = [e for e in edges if e["relation"] == "tests" and e["object"] == task_id]
    qa = tests[-1] if tests else None
    evidence = f"#{qa['event']} · {qa['body'][:400]}" if qa else "Ingen koblet test."
    flags = []
    if dissent:
        flags.append("Åpne innvendinger " + ", ".join(e["subject"] for e in dissent))
    if contrary:
        flags.append("Motbevis " + ", ".join(e["subject"] for e in contrary))
    if not qa or qa["body"].startswith("FEIL"):
        flags.append("Teknisk verifisering mangler eller feilet.")
    for gap in gaps:
        flags.append("Ingen effektdata for " + gap["object"].split(" ", 1)[-1])
    if dissent or contrary:
        action = "Avklar uenighet og belegg med Birger før utvidelse."
    elif not qa or qa["body"].startswith("FEIL"):
        action = "Kontroller ferdigkriteriet og kjør en avgrenset test."
    elif gaps:
        action = "Observer neste forsøk uten hjelp. Noter både vellykkede og avbrutte forsøk."
    else:
        action = "Gå gjennom kildekvalitet og usikkerhet før anbefaling."
    summary = " · ".join(flags) or "Det finnes rapporter. Effekten må vurderes."
    review = f.post(
        project, "value-review", "facilitator", task_id, "note", summary, task_id
    )
    with f.database() as db:
        previous = (
            db.execute(
                "SELECT max(id) FROM events WHERE project=? AND topic=? AND kind=?",
                (project, task_id, phase),
            ).fetchone()[0]
            or 0
        )
        received = db.execute(
            "SELECT count(*) FROM events WHERE project=? AND kind='feedback' AND id>?",
            (project, previous),
        ).fetchone()[0]
    body = f"{task['topic']} → {outcome['object'][8:]}. Hvorfor: {outcome['body']}. Siste test: {evidence}. Nye innspill i prosjektet: {received}. Vurdering #{review}: {summary}. Neste steg: {action}"
    if phase == "retro":
        body += f" Siden forrige retro: {sum(e['event'] > previous for e in tests)} testrapporter. Sammenlign neste forsøk med denne statusen."
    report = f.post(project, "facilitator", "birger", task_id, phase, body, task_id)
    return {"report": report, "summary": body, "review": review}


def verify_game(project, task_id):
    if not any(
        e["relation"] == "contributesTo" and e["subject"] == task_id
        for e in f.graph(project, task_id, 1)
    ):
        raise ValueError("Ukjent oppgave")
    digest = hashlib.sha256()
    for path in sorted((BASE / "game").iterdir()):
        if path.is_file():
            digest.update(path.read_bytes())
    revision = digest.hexdigest()[:16]
    try:
        proc = subprocess.run(
            ["npm", "test"], cwd=BASE / "game", timeout=60, check=False
        )
        status = proc.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        print(exc, file=sys.stderr)
        status = 1
    body = (
        "OK" if status == 0 else "FEIL"
    ) + f" · game/npm test · {revision} · exit {status}"
    f.relate(
        project, "game-qa", "test:" + revision, "tests", task_id, "game/test.cjs", body
    )
    if status:
        f.post(
            project,
            "game-qa",
            "birger",
            task_id,
            "dissent",
            body + ". Ikke utvid før feilen er forklart og testen består.",
            task_id,
        )
    return status


if __name__ == "__main__":
    import overview

    p = argparse.ArgumentParser()
    p.add_argument("project")
    p.add_argument("task")
    p.add_argument("--github", metavar="OWNER/REPO")
    p.add_argument("--game-test", action="store_true")
    p.add_argument("--retro", action="store_true")
    args = p.parse_args()
    if args.github:
        print(f.sync(args.github, args.project))
    status = verify_game(args.project, args.task) if args.game_test else 0
    print(
        assess(args.project, args.task, "retro" if args.retro else "standup")["summary"]
    )
    dest = f.HOME / "oversikt.html"
    dest.write_text(overview.page())
    print(dest)
    sys.exit(status)
