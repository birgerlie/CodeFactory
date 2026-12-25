"""Read GitHub checks and present their status for a specific revision."""

import asyncio
from urllib.parse import quote

import httpx


def classify(jobs, partial=False):
    bad = [
        k
        for k, v in jobs.items()
        if v in ("failure", "error", "timed_out", "action_required", "startup_failure")
    ]
    if bad:
        return "Feil"
    if partial:
        return "Ufullstendig"
    if any(
        v in ("pending", "queued", "in_progress", "requested", "waiting", "expected")
        for v in jobs.values()
    ):
        return "Pågår"
    if any(v not in ("success", "neutral", "skipped") for v in jobs.values()):
        return "Avbrutt eller ukjent"
    return "Bestått" if "success" in jobs.values() else "Ingen resultat"


async def fetch(client, name, ref, gate):
    jobs = {}
    partial = False
    sha = None
    async with gate:
        for path, key in [("check-runs", "check_runs"), ("status", "statuses")]:
            try:
                response = await client.get(
                    f"https://api.github.com/repos/{name}/commits/{quote(sha or ref, safe='')}/{path}?per_page=100"
                )
                response.raise_for_status()
                data = response.json()
                partial |= data["total_count"] > len(data[key])
                for row in data[key]:
                    if path == "status":
                        sha = data.get("sha") or sha
                        jobs.setdefault("status · " + row["context"], row["state"])
                    else:
                        sha = row["head_sha"]
                        jobs["check · " + str(row["id"]) + " · " + row["name"]] = (
                            row.get("conclusion") or row["status"]
                        )
            except (httpx.HTTPError, KeyError, ValueError):
                partial = True
    return {
        "state": classify(jobs, partial),
        "jobs": jobs,
        "partial": partial,
        "sha": sha or ref,
    }


async def enrich(client, repos):
    gate = asyncio.Semaphore(5)

    async def one(name, obj, ref):
        if ref:
            obj["ci"] = await fetch(client, name, ref, gate)

    jobs = []
    for name, repo in repos.items():
        jobs.append(one(name, repo, repo.get("branch")))
        jobs.extend(one(name, x, x.get("sha")) for x in repo["items"] if x["pr"])
    await asyncio.gather(*jobs)


def badge(obj):
    ci = obj.get("ci", {})
    failed = [
        name.split(" · ")[-1]
        for name, status in ci.get("jobs", {}).items()
        if classify({name: status}) == "Feil"
    ]
    return (
        "CI · "
        + ci.get("state", "Ukjent")
        + (" · " + ", ".join(failed[:4]) if failed else "")
    )
