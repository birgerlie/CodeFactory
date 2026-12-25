"""Project briefs and routing of incoming GitHub events."""

import factory as f
from ci_status import badge as badge, classify, enrich as enrich, fetch as fetch
from project_config import TEAMS


def team(project: str) -> dict:
    """Return the selected repo's brief, actionable CI findings and inbox routing."""
    from portfolio import portfolio

    cfg = TEAMS[project]
    import board

    repo = portfolio().get(project, {})
    return dict(
        project=project,
        **cfg,
        standup_board=board.board(project),
        branch_ci=repo.get("ci"),
        open_prs=[x for x in repo.get("items", []) if x["pr"]],
        inbox=project,
        limits="Analyse, isolert test og forslag. Ingen merge, unntak fra tester, ekstern deling eller produksjonsendring.",
    )


def route(project, sha, job, status, url):
    """Queue one investigation per failed CI job. No repository write permissions."""
    if project not in TEAMS or classify({job: status}) != "Feil":
        return
    cfg = TEAMS[project]
    with f.database() as db:
        f.record(
            db,
            project,
            "ci/" + sha,
            "ci-monitor",
            cfg["roles"][0],
            "question",
            f"{job} · {status} · {sha[:10]}. {cfg['work']} Kontroller at revisjonen fortsatt er aktuell før tiltak.",
            url,
            "ci:" + project + ":" + sha + ":" + job,
        )


def receive(data):
    import json

    import portfolio

    repo = data["repository"]
    name = repo["full_name"]
    if name not in TEAMS:
        return
    check = data.get("check_run")
    if check:
        job = "check · " + str(check["id"]) + " · " + check["name"]
        status = check.get("conclusion") or check["status"]
        sha = check["head_sha"]
        url = check.get("html_url", "")
    elif data.get("context") and data.get("sha"):
        job = "status · " + data["context"]
        status = data["state"]
        sha = data["sha"]
        url = data.get("target_url") or ""
    elif data.get("workflow_run"):
        w = data["workflow_run"]
        if w["event"] != "push" or w["head_branch"] != repo["default_branch"]:
            return
        sha = w["head_sha"]
        status = w.get("conclusion") or w["status"]
        job = "workflow · " + w["name"]
        url = w["html_url"]
    else:
        return
    with f.database() as db:
        portfolio.storage(db)
        row = db.execute("SELECT data FROM portfolio WHERE name=?", (name,)).fetchone()
        if row:
            r = json.loads(row[0])

            def merge(obj):
                ci = obj.get("ci", {})
                if (obj.get("sha") or ci.get("sha")) != sha:
                    return
                ci = obj.setdefault("ci", {"sha": sha, "jobs": {}, "partial": True})
                ci["jobs"][job] = status
                ci["state"] = classify(ci["jobs"], ci["partial"])

            if data.get("workflow_run"):
                date = w["created_at"]
                if date >= r.get("latest_push", r.get("pushed") or ""):
                    r["latest_push"] = date
                    if r.get("ci", {}).get("sha") != sha:
                        r["ci"] = {"sha": sha, "jobs": {}, "partial": True}
            merge(r)
            for x in r["items"]:
                merge(x)
            db.execute(
                "UPDATE portfolio SET data=? WHERE name=?", (json.dumps(r), name)
            )
            for num, blob in db.execute(
                "SELECT num,data FROM portfolio_events WHERE repo=?", (name,)
            ).fetchall():
                x = json.loads(blob)
                merge(x)
                db.execute(
                    "UPDATE portfolio_events SET data=? WHERE repo=? AND num=?",
                    (json.dumps(x), name, num),
                )
    route(name, sha, job, status, url)
    if repo.get("private") and classify({job: status}) == "Feil":
        import dispatch

        dispatch.automatic(name, "qa", "failure:" + sha, f"{job} · {status} · {sha}")
