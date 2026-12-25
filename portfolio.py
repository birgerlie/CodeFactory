"""Owner-scoped snapshot. Live issue and PR events supersede older observations."""

import json
import re
from datetime import UTC, datetime
from html import escape

import httpx

import ci_status
import factory as f
from project_config import TEAMS

QUERY = (
    "query {viewer{databaseId login} "
    + " ".join(
        f'r{i}:repository(owner:"{name.split("/")[0]}", name:"{name.split("/")[1]}"){{...Details}}'
        for i, name in enumerate(TEAMS)
    )
    + """} fragment Details on Repository {nameWithOwner pushedAt isArchived
issues(first:100,states:OPEN,orderBy:{field:UPDATED_AT,direction:DESC}){totalCount nodes{number title updatedAt assignees(first:10){nodes{login}} labels(first:10){nodes{name}}}}
pullRequests(first:100,states:OPEN,orderBy:{field:UPDATED_AT,direction:DESC}){totalCount nodes{number title updatedAt headRefOid isDraft mergeable reviewDecision reviewRequests(first:10){nodes{requestedReviewer{... on User{login}}}}}}
}"""
)


def now():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def storage(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS portfolio (name TEXT PRIMARY KEY, data TEXT, synced TEXT)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS portfolio_events (repo TEXT, num INTEGER, data TEXT, received TEXT, PRIMARY KEY(repo,num))"
    )


def normalize(repo, login):
    d = {
        "pushed": repo["pushedAt"],
        "archived": repo["isArchived"],
        "items": [],
        "missing": 0,
    }
    for key in ("pullRequests", "issues"):
        part = repo[key]
        d["missing"] += part["totalCount"] - len(part["nodes"])
        for x in part["nodes"]:
            pr = key == "pullRequests"
            names = (
                [
                    (y["requestedReviewer"] or {}).get("login")
                    for y in x["reviewRequests"]["nodes"]
                ]
                if pr
                else [y["login"] for y in x["assignees"]["nodes"]]
            )
            d["items"].append(
                {
                    "number": x["number"],
                    "title": x["title"],
                    "updated": x["updatedAt"],
                    "pr": pr,
                    "sha": x.get("headRefOid") or (x.get("head") or {}).get("sha"),
                    "draft": bool(x.get("isDraft")),
                    "conflict": x.get("mergeable") == "CONFLICTING",
                    "changes": x.get("reviewDecision") == "CHANGES_REQUESTED",
                    "mine": login in names,
                    "labels": [y["name"] for y in x.get("labels", {}).get("nodes", [])],
                }
            )
    return d


async def refresh(token, owner):
    start = now()
    repos = {}
    async with httpx.AsyncClient(
        timeout=25, headers={"Authorization": "Bearer " + token}
    ) as client:
        res = await client.post("https://api.github.com/graphql", json={"query": QUERY})
        res.raise_for_status()
        payload = res.json()
        if payload.get("errors"):
            raise ValueError("GitHub GraphQL error")
        if str(payload["data"]["viewer"]["databaseId"]) != owner:
            raise ValueError("Unexpected GitHub owner")
        for i, name in enumerate(TEAMS):
            repo = payload["data"]["r" + str(i)]
            if repo["nameWithOwner"] == name:
                repos[name] = normalize(repo, payload["data"]["viewer"]["login"])
        for name, repo in repos.items():
            info = await client.get("https://api.github.com/repos/" + name)
            info.raise_for_status()
            repo["branch"] = info.json()["default_branch"]
        await ci_status.enrich(client, repos)
    if not repos:
        raise ValueError("Empty GitHub snapshot")
    with f.database() as db:
        storage(db)
        db.execute("DELETE FROM portfolio")
        db.executemany(
            "INSERT INTO portfolio VALUES (?,?,?)",
            [(k, json.dumps(v), start) for k, v in repos.items()],
        )
        db.execute("DELETE FROM portfolio_events WHERE received<?", (start,))


def update(data):
    repo = data["repository"]
    pr = bool(data.get("pull_request"))
    x = data.get("pull_request") or data.get("issue")
    if not x or not x.get("number") or not x.get("updated_at"):
        return
    people = x.get("requested_reviewers" if pr else "assignees") or []
    d = {
        "number": x["number"],
        "title": x["title"],
        "updated": x["updated_at"],
        "closed": x.get("state") == "closed",
        "pr": pr,
        "sha": x.get("headRefOid") or (x.get("head") or {}).get("sha"),
        "draft": bool(x.get("draft")),
        "conflict": x.get("mergeable") is False,
        "changes": False,
        "mine": any(p["id"] == repo["owner"]["id"] for p in people),
        "labels": [label["name"] for label in x.get("labels", [])],
    }
    with f.database() as db:
        storage(db)
        db.execute(
            """INSERT INTO portfolio_events VALUES(?,?,?,?) ON CONFLICT(repo,num)
        DO UPDATE SET data=excluded.data,received=excluded.received
        WHERE json_extract(excluded.data,'$.updated')>=json_extract(portfolio_events.data,'$.updated')""",
            (repo["full_name"], x["number"], json.dumps(d), now()),
        )


def portfolio() -> dict:
    """Current GitHub portfolio, read only. CI is scoped by SHA. Titles are untrusted data."""
    with f.database() as db:
        storage(db)
        repos = {
            name: dict(json.loads(data), synced=stamp)
            for name, data, stamp in db.execute("SELECT * FROM portfolio")
            if name in TEAMS
        }
        for name, num, raw, _ in db.execute("SELECT * FROM portfolio_events"):
            if name not in TEAMS:
                continue
            x = json.loads(raw)
            repo = repos.setdefault(
                name,
                {
                    "items": [],
                    "archived": False,
                    "pushed": None,
                    "missing": 0,
                    "synced": None,
                },
            )
            items = repo["items"]
            prev = next((i for i in items if i["number"] == num), None)
            if prev and prev["updated"] > x["updated"]:
                continue
            if prev:
                if prev.get("sha") == x.get("sha") and "ci" in prev and "ci" not in x:
                    x["ci"] = prev["ci"]
                items.remove(prev)
            if not x["closed"]:
                items.append(x)
    return repos


def advice(x):
    if x["mine"] and x["pr"]:
        return 0, "Du er bedt om å gjennomgå endringen"
    if x.get("ci", {}).get("state") == "Feil":
        return (2 if x["draft"] else 1), "Agent kan undersøke feilen"
    if x["changes"]:
        return 1, "Følg opp endringskrav"
    if x["conflict"]:
        return 2, "Avklar om konflikten skal løses eller arbeidet parkeres"
    if re.search(
        r"\b(cve|security|vulnerabilit\w*|critical|p0|sikkerhet)\b",
        x["title"] + " " + " ".join(x["labels"]),
        re.IGNORECASE,
    ):
        return 3, "Sjekk sikkerhet eller prioritet"
    if x["mine"]:
        return 4, "Tildelt deg"
    return (
        (6, "Utkast") if x["draft"] else (5, "Til vurdering" if x["pr"] else "Åpen sak")
    )


def render():
    repos = portfolio()
    if not repos:
        return '<section><a href="/login">Hent repoer fra GitHub</a></section>'
    rows = [(name, x) for name, r in repos.items() for x in r["items"]]
    rows.sort(key=lambda v: v[1]["updated"], reverse=True)
    active = sorted(
        [v for v in rows if not repos[v[0]]["archived"] and advice(v[1])[0] < 5],
        key=lambda v: advice(v[1])[0],
    )
    prs = sum(x["pr"] for _, x in rows)
    drafts = sum(x["draft"] for _, x in rows)
    missing = sum(r["missing"] for r in repos.values())
    stamp = max((r["synced"] or "" for r in repos.values()), default="")
    h = escape

    def line(name, x):
        url = (
            "https://github.com/"
            + h(name)
            + "/"
            + ("pull" if x["pr"] else "issues")
            + "/"
            + str(int(x["number"]))
        )
        why = advice(x)[1]
        if x.get("conflict") and "konflikt" not in why:
            why += " · Konflikt"
        if x["pr"]:
            why += " · " + ci_status.badge(x)
        if x["draft"] and why != "Utkast":
            why = "Utkast · " + why
        return f"""<div class="ghrow"><a href="{url}">{h(name.split("/")[-1])} #{x["number"]} · {h(x["title"])}</a><br><small>{h(why)} · {h(x["updated"][:10])}</small></div>"""

    html = [
        """<style>.ghrow{padding:11px 0;border-bottom:1px solid #e8efeb}a{color:#07594f;text-underline-offset:3px} .totals{display:flex;gap:18px;flex-wrap:wrap}.totals b{font-size:27px;display:block} .totals div{flex:1;min-width:92px} .recap{background:#123d39;color:#fff}.recap b,.recap a{color:#a7f4d2}.recap small{color:#deece7}</style>""",
        '<section class="recap"><div class="totals">'
        + "".join(
            f"<div><b>{n}</b>{k}</div>"
            for n, k in [
                (len(repos), "repoer"),
                (prs - drafts, "PR-er til vurdering"),
                (drafts, "utkast"),
                (len(rows) - prs, "åpne saker"),
            ]
        )
        + "</div><p></p>",
        f'<small>Siste fulle hentetid · {h(stamp[:16].replace("T", " "))} UTC · CI for hovedgren og PR-er</small>　<a href="/login">Oppdater fra GitHub</a></section>',
    ]
    html.append("<h2>Team og CI per repo</h2><section>")
    for name, cfg in TEAMS.items():
        repo = repos.get(name, {})
        html.append(
            f"""<details><summary>{h(name.split("/")[-1])} · {h(repo.get("branch", ""))} · {h(ci_status.badge(repo))}</summary><p>{h(cfg["goal"])}</p><b>{h(" + ".join(cfg["roles"]))}</b><p>{h(cfg["work"])}</p><b>Birger</b><p>{h(cfg["owner"])}</p><a href="https://github.com/{h(name)}/actions">Se kjøringer</a></details>"""
        )
    html.append("</section>")
    if missing:
        html.append(
            f"<article>{missing} eldre oppføringer er utelatt. Grensen er 100 per type og repo.</article>"
        )
    html.append("<h2>Prioritert fra GitHub</h2><section>")
    html.extend(line(*v) for v in active[:3])
    if not active:
        html.append("Ingen flagg i tilgjengelige GitHub-data.")
    if len(active) > 3:
        html.append(
            f"<details><summary>Vis {len(active) - 3} flere flagg</summary>"
            + "".join(line(*v) for v in active[3:])
            + "</details>"
        )
    html.append(
        "</section><h2>Sist oppdatert blant åpne PR-er og saker</h2><section>"
        + "".join(line(*v) for v in rows[:4])
        + "</section><h2>Alle repoer</h2><section>"
    )
    for name, r in sorted(
        repos.items(),
        key=lambda pair: ((bool(pair[1]["items"])), pair[1]["pushed"] or ""),
        reverse=True,
    ):
        items = r["items"]
        n = sum(x["pr"] for x in items)
        label = " · Arkivert" if r["archived"] else ""
        html.append(
            f"""<details><summary>{h(name.split("/")[-1])}{label}　<small>{n} PR · {len(items) - n} saker · Siste push {h((r["pushed"] or "ukjent")[:10])}</small></summary><a href="https://github.com/{h(name)}">Åpne repo</a>"""
        )
        html.extend(
            line(name, x)
            for x in sorted(items, key=lambda i: i["updated"], reverse=True)
        )
        html.append("</details>")
    return "".join(html) + "</section>"
