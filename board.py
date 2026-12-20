"""A standup is an event. Receipts never imply the reported task was completed."""

from html import escape as h

import factory as f
import teams


def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS followup(
      event INTEGER,role TEXT,received TEXT,detail TEXT,completed TEXT,PRIMARY KEY(event,role))""")
    db.execute("""CREATE TABLE IF NOT EXISTS delivered(
      job INTEGER,event INTEGER,role TEXT,PRIMARY KEY(job,event,role))""")


def board(project: str = "Felles") -> list[dict]:
    """Latest standup per channel and open followups. Felles includes all five repos."""
    if project not in (*teams.TEAMS, "Felles"):
        raise ValueError()
    channels = ["Felles", *(teams.TEAMS if project == "Felles" else [project])]
    with f.database() as db:
        init(db)
        rows = []
        for c in channels:
            for row in db.execute(
                """SELECT id,project,topic,actor,body,created FROM events WHERE project=? AND kind='standup'
              AND (id=(SELECT max(id) FROM events WHERE project=? AND kind='standup') OR EXISTS(SELECT 1 FROM followup WHERE event=events.id AND completed IS NULL)) ORDER BY id DESC""",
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
        for r in rows:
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
            db.execute(
                "INSERT OR IGNORE INTO delivered VALUES(?,?,?)",
                (job["id"], r["id"], job["mode"]),
            )
    return selected


def received(db, job):
    init(db)
    db.execute(
        """INSERT INTO followup(event,role,received)
     SELECT event,role,CURRENT_TIMESTAMP FROM delivered WHERE job=?
     ON CONFLICT(event,role) DO UPDATE SET received=CURRENT_TIMESTAMP""",
        (job,),
    )


def update(form):
    from dispatch import MODES

    role = form["role"]
    event = int(form["event"])
    if role not in MODES:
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
                """INSERT INTO followup(event,role,detail) VALUES(?,?,?)
             ON CONFLICT(event,role) DO UPDATE SET detail=excluded.detail,received=NULL,completed=NULL""",
                (event, role, text),
            )
            msg = f"Oppfølging av #{event} til {MODES[role]} · {text}"
        elif form["action"] == "complete":
            if not db.execute(
                "UPDATE followup SET completed=CURRENT_TIMESTAMP WHERE event=? AND role=? AND detail IS NOT NULL AND completed IS NULL",
                (event, role),
            ).rowcount:
                raise ValueError()
            msg = (
                f"Birger markerte oppfølging av #{event} for {MODES[role]} som utført."
            )
        else:
            raise ValueError()
        f.record(db, row["project"], row["topic"], "birger", role, "note", msg)


def render(csrf):
    from dispatch import MODES

    out = [
        "<section><h2>Standuptavle</h2><p>Siste referat per kanal og tidligere åpne oppgaver. Felles går til alle roller. Repoets referat følger oppdrag i det repoet.</p>"
    ]
    for r in board():
        event = r["id"]
        form = f'<form method="post" action="/owner"><input type="hidden" name="csrf" value="{h(csrf)}"><input type="hidden" name="kind" value="followup"><input type="hidden" name="event" value="{event}">'
        opened = sum(bool(x["detail"] and not x["completed"]) for x in r["steps"])
        out.append(
            f"""<details><summary>#{event} · {h(r["project"])} · {opened} åpne · {sum(bool(x["received"]) for x in r["steps"])} bekreftede rolleleveranser</summary><p>{h(r["body"])}</p><small>Tilgjengelig · {h(r["created"])} UTC. Mottatt betyr at rollen svarte etter at referatet ble gitt som kontekst.</small>"""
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
                f"<p><b>{h(MODES[role])}</b> · {state} · {h(x['detail'] or 'Referat')}</p>"
            )
            if x["detail"] and not x["completed"]:
                out.append(
                    form
                    + f'<input type="hidden" name="role" value="{h(role)}"><button name="action" value="complete">Marker fulgt opp</button></form>'
                )
        out.append(
            form
            + '<select name="role" aria-label="Ansvarlig">'
            + "".join(f'<option value="{k}">{h(v)}</option>' for k, v in MODES.items())
            + '</select><input name="body" required maxlength="350" placeholder="Neste handling"><button name="action" value="assign">Tildel oppfølging</button></form><small>Tildeling starter ingen betalt jobb. Én aktiv oppfølging per rolle og referat.</small></details>'
        )
    return "".join(out) + "</section>"
