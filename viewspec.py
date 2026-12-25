"""Small, non-executable HTML template language shared by generator, CI and production."""

import re
from html import escape
from xml.etree import ElementTree as ET

CONTRACT = """Skriv én norsk, gyldig XML-mal for et skrivebeskyttet HTML-kort på forsiden. Returner KUN XML.
Rot <section source="standup"> (velg én kilde: standup, pilots eller ci). Bruk én h2-tittel og <p> med antall {count}.
Under roten kreves én <groups> som gjentas per prosjekt og én <empty> med konkret tomtilstand. I groups, vis <h3>{project}</h3> og én <rows> som gjentas per sak. I rows vis {title}, {status} og én <a href="{url}">beskrivende lenketekst</a>. Vis også {next} der. Bruk hvert felt nøyaktig én gang.
Ellers tillatt h2 h3 p b small strong ul li details summary. Ingen andre attributter eller tagger. Ingen scripts, stil, fritekst fra bruker, navn, epost, lenker eller tallverdier i fast tekst.
standup gir åpne standupoppgaver med oppgavetekst, status, rolle og referatlenke.
pilots gir aktive forsøk med funksjonsnavn, fase, neste steg og sakslenke.
ci gir feil på hovedgren med reponavn, feilstatus, neste steg og GitHub Actions-lenke.
For behov som krever andre data, skriving eller annen logikk, svar STOP."""
SOURCES = ("standup", "pilots", "ci")
TAGS = {
    "section",
    "groups",
    "rows",
    "empty",
    "h2",
    "h3",
    "p",
    "b",
    "small",
    "strong",
    "ul",
    "li",
    "details",
    "summary",
    "a",
}


def parse(code):
    if (
        not isinstance(code, str)
        or not 40 <= len(code) <= 3200
        or any(x in code for x in ("<!", "<?", "&", "://", "@", "\\"))
    ):
        raise ValueError("Ugyldig mal")
    try:
        root = ET.fromstring(code)
    except ET.ParseError as e:
        raise ValueError("XML") from e
    if root.tag != "section" or root.get("source") not in SOURCES:
        raise ValueError("Kilde")
    tags = [n.tag for n in root.iter()]
    if len(tags) > 45 or any(
        tags.count(t) != 1 for t in ["section", "groups", "rows", "empty", "a", "h2"]
    ):
        raise ValueError("Struktur")
    if (
        root.find("groups/rows") is None
        or root.find("empty") is None
        or root.find("h2") is None
    ):
        raise ValueError("Mangler liste")
    seen = set()

    def check(text, scope):
        text = text or ""
        for name in scope:
            marker = "{" + name + "}"
            if marker in text:
                seen.add(name)
            text = text.replace(marker, "")
        if "{" in text or "}" in text:
            raise ValueError("Ukjent felt")

    def visit(n, scope, depth):
        attrs = (
            {"source": root.get("source")}
            if n is root
            else {"href": "{url}"}
            if n.tag == "a"
            else {}
        )
        if n.tag not in TAGS or n.attrib != attrs or depth > 8:
            raise ValueError("Ikke tillatt")
        if n.tag == "a" and ("title" not in scope or not "".join(n.itertext()).strip()):
            raise ValueError("Lenke")
        if n.tag == "groups":
            scope = scope | {"project"}
        if n.tag == "rows":
            scope = scope | {"title", "status", "next"}
        check(n.text, scope)
        for child in n:
            visit(child, scope, depth + 1)
            check(child.tail, scope)

    visit(root, {"count"}, 0)
    if (
        not {"title", "status", "project", "count", "next"} <= seen
        or not "".join(root.find("empty").itertext()).strip()
    ):
        raise ValueError("Mangler felt")
    return root


def render(code, groups):
    root = parse(code)

    def text(s, ctx):
        return re.sub(r"\{(\w+)\}", lambda m: escape(str(ctx[m[1]])), escape(s or ""))

    def inside(n, ctx):
        return text(n.text, ctx) + "".join(node(c, ctx) + text(c.tail, ctx) for c in n)

    def node(n, ctx):
        if n.tag == "groups":
            return "".join(inside(n, ctx | {"project": p}) for p in groups)
        if n.tag == "rows":
            return "".join(inside(n, ctx | row) for row in groups[ctx["project"]])
        if n.tag == "empty":
            return "" if groups else inside(n, ctx)
        attr = ""
        if n.tag == "a":
            url = ctx["url"]
            if not re.fullmatch(
                r"/forum\?event=\d+#standup-\d+|/requests#request-\d+|https://github.com/birgerlie/[A-Za-z0-9_-]+/actions",
                url,
            ):
                raise ValueError("Ugyldig lenke")
            attr = ' href="' + escape(url) + '"'
        return "<" + n.tag + attr + ">" + inside(n, ctx) + "</" + n.tag + ">"

    return node(root, {"count": sum(map(len, groups.values()))})


def validate_for(code, expected_source):
    if expected_source not in SOURCES or validate(code) != expected_source:
        raise ValueError("Malen må bruke valgt datakilde")


def validate(code):
    row = {
        "title": "<probe>",
        "status": "probe-status",
        "next": "step",
        "url": "/requests#request-23",
    }
    html = render(code, {"Project-A": [row, row], "Project-B": [row]})
    if (
        any(
            html.count(x) != 3
            for x in ("&lt;probe&gt;", "probe-status", 'href="/requests#request-23"')
        )
        or "Project-B" not in html
        or "<a " in render(code, {})
    ):
        raise ValueError("Testdata")
    return parse(code).get("source")
