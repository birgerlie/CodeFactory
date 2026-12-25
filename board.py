"""A standup is an event. Receipts never imply the reported task was completed."""

import json
from html import escape as h

import factory as f
from build_roles import role_labels
from project_config import TEAMS


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS followup(
      event INTEGER,role TEXT,received TEXT,detail TEXT,completed TEXT,PRIMARY KEY(event,role))""")
    db.execute("""CREATE TABLE IF NOT EXISTS delivered(
      job INTEGER,event INTEGER,role TEXT,PRIMARY KEY(job,event,role))""")

    db.execute("""CREATE TABLE IF NOT EXISTS delivery_snapshot(
      job INTEGER,event INTEGER,role TEXT,revision INTEGER NOT NULL, PRIMARY KEY(job,event,role))""")
    if "revision" not in {r[1] for r in db.execute("PRAGMA table_info(followup)")}:
        db.execute(
            "ALTER TABLE followup ADD COLUMN revision INTEGER NOT NULL DEFAULT 0"
        )


def is_open(step):
    return bool(step["detail"]) and not step["completed"]


def board(project: str = "Felles") -> list[dict]:
    """Latest standup per channel and open followups. Felles includes all five repos."""
    if project not in (*TEAMS, "Felles"):
        raise ValueError()
    channels = ["Felles", *(TEAMS if project == "Felles" else [project])]
    with f.database() as db:
        init(db)
        rows = []
        for c in channels:
            for row in db.execute(
                """SELECT id,project,topic,actor,body,created FROM events WHERE project=? AND kind='standup'
              AND (id=(SELECT max(id) FROM events WHERE project=? AND kind='standup') OR EXISTS(SELECT 1 FROM followup WHERE event=events.id AND detail IS NOT NULL AND completed IS NULL)) ORDER BY id DESC""",
                (c, c),
            ):
                steps = [
                    dict(x)
                    for x in db.execute(
                        "SELECT * FROM followup WHERE event=?", (row["id"],)
                    )
                ]
                rows.append(dict(row, steps=steps))
        return sorted(rows, key=lambda r: r["id"], reverse=True)


def context(job):
    rows = board(job["project"])
    with f.database() as db:
        init(db)
        selected = []
        # The runner truncates JSON after 24,000 characters. Never receipt an omitted item.
        for r in sorted(
            rows,
            key=lambda row: (
                not any(is_open(x) and x["role"] == job["mode"] for x in row["steps"])
            ),
        ):
            relevant = [
                x for x in r["steps"] if x["role"] == job["mode"] and not x["completed"]
            ]
            selected.append(
                {
                    "id": r["id"],
                    "channel": r["project"],
                    "body": r["body"][:1200],
                    "followup": [x["detail"] for x in relevant if x["detail"]],
                }
            )
            if len(json.dumps(selected, ensure_ascii=False)) > 14000:
                selected.pop()
                continue
            db.execute(
                "INSERT OR IGNORE INTO delivery_snapshot(job,event,role,revision) VALUES(?,?,?,?)",
                (
                    job["id"],
                    r["id"],
                    job["mode"],
                    relevant[0]["revision"] if relevant else 0,
                ),
            )
    return selected


def received(db, job):
    init(db)
    db.execute(
        """INSERT INTO followup(event,role,received)
     SELECT d.event,d.role,CURRENT_TIMESTAMP FROM delivery_snapshot d
     LEFT JOIN followup current ON current.event=d.event AND current.role=d.role
     WHERE d.job=? AND current.completed IS NULL AND d.revision=coalesce(current.revision,0)
     ON CONFLICT(event,role) DO UPDATE SET received=CURRENT_TIMESTAMP""",
        (job,),
    )


def update(form):
    labels = role_labels()

    role = form["role"]
    event = int(form["event"])
    if role not in labels:
        raise ValueError()
    with f.database() as db:
        init(db)
        row = db.execute(
            "SELECT project,topic FROM events WHERE id=? AND kind='standup'", (event,)
        ).fetchone()
        if not row:
            raise ValueError()
        if form["action"] == "assign":
            text = form["body"].strip()
            if not text or len(text) > 350:
                raise ValueError()
            db.execute(
                """INSERT INTO followup(event,role,detail,revision) VALUES(?,?,?,1)
             ON CONFLICT(event,role) DO UPDATE SET detail=excluded.detail,received=NULL,completed=NULL,revision=followup.revision+1""",
                (event, role, text),
            )
            msg = f"Oppfølging av #{event} til {labels[role]} · {text}"
        elif form["action"] == "complete":
            if not db.execute(
                "UPDATE followup SET completed=CURRENT_TIMESTAMP WHERE event=? AND role=? AND detail IS NOT NULL AND completed IS NULL AND revision=?",
                (event, role, int(form["revision"])),
            ).rowcount:
                raise ValueError()
            msg = (
                f"Birger markerte oppfølging av #{event} for {labels[role]} som utført."
            )
        else:
            raise ValueError()
        f.record(db, row["project"], row["topic"], "birger", role, "note", msg)


def pending():
    labels = role_labels()

    items = [(r, x) for r in board() for x in r["steps"] if is_open(x)]
    out = [
        '<section aria-label="Åpne oppfølginger" id="followups">',
        f"<b>Åpne oppfølginger · {len(items)}</b>",
    ]
    if not items:
        out.append(
            '<p>Ingen tildelte oppgaver står åpne. <a href="/forum">Se standuptavlen</a></p>'
        )
    for r, x in sorted(
        items,
        key=lambda pair: (bool(pair[1]["received"]), pair[0]["id"], pair[1]["role"]),
    ):
        e = r["id"]
        status = "Mottatt · fortsatt åpen" if x["received"] else "Venter på mottak"
        out.append(
            f"""<p><strong>{h(x["detail"])}</strong><br><small>{h(r["project"])} · {h(labels.get(x["role"], x["role"]))} · {status}</small> · <a href="/forum?event={e}#standup-{e}">Vis referat #{e}</a></p>"""
        )
    return "".join(out) + "</section>"


def render(csrf, selected=None):
    labels = role_labels()

    out = [
        "<section><h2>Standuptavle</h2><p>Siste referat per kanal og tidligere åpne oppgaver. Felles går til alle roller. Repoets referat følger oppdrag i det repoet.</p>"
    ]
    for r in board():
        event = r["id"]
        form = f'<form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}"><input type="hidden" name="kind" value="followup"><input type="hidden" name="event" value="{event}">'
        opened = sum(bool(is_open(x)) for x in r["steps"])
        out.append(
            f"""<details id="standup-{event}" {"open" if selected == str(event) else ""}><summary>#{event} · {h(r["project"])} · {opened} åpne · {sum(bool(x["received"]) for x in r["steps"])} bekreftede rolleleveranser</summary><p>{h(r["body"])}</p><small>Tilgjengelig · {h(r["created"])} UTC. Mottatt betyr at rollen svarte med den aktuelle tildelingen i konteksten. Du markerer selv når oppgaven er fulgt opp.</small>"""
        )
        for x in r["steps"]:
            role = x["role"]
            state = (
                "Fulgt opp"
                if x["completed"]
                else "Mottatt"
                if x["received"]
                else "Venter"
            )
            out.append(
                f"<p><b>{h(labels[role])}</b> · {state} · {h(x['detail'] or 'Referat')}</p>"
            )
            if is_open(x):
                out.append(
                    form
                    + f'<input type="hidden" name="revision" value="{x["revision"]}"><input type="hidden" name="role" value="{h(role)}"><button name="action" value="complete">Marker fulgt opp</button></form>'
                )
        out.append(
            form
            + '<select name="role" aria-label="Ansvarlig">'
            + "".join(f'<option value="{k}">{h(v)}</option>' for k, v in labels.items())
            + '</select><input name="body" required maxlength="350" placeholder="Neste handling"><button name="action" value="assign">Tildel oppfølging</button></form><small>Tildeling starter ingen betalt jobb. Én aktiv oppfølging per rolle og referat.</small></details>'
        )
    return "".join(out) + "</section>"
