"""Single exercise registry shared by both CLIs and the server."""

import hashlib

if __package__:
    from . import suite_p1, suite_v1
else:
    import suite_p1
    import suite_v1

EFFORTS = suite_v1.EFFORTS
SUITES = {s.VERSION: s for s in (suite_v1, suite_p1)}
CASES = {**suite_v1.CASES, **suite_p1.CASES}


def prompt(case):
    if case in suite_v1.CASES:
        return suite_v1.prompt(case)
    return (
        "Code Factory · P1. Løs oppgaven selvstendig uten verktøy. Returner bare ett "
        "gyldig JSON-objekt uten markdown eller begrunnelse. Eksempelverdier viser "
        "format, ikke fasit.\n\n" + suite_p1.CASES[case][2]
    )


def digest(case):
    return hashlib.sha256(prompt(case).encode()).hexdigest()


def signature():
    return hashlib.sha256("".join(map(digest, CASES)).encode()).hexdigest()
