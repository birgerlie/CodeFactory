"""Deterministic P1 scoring. Candidate rules and manifests are data, never executable code."""

from itertools import product

NEEDS = {
    "browse": "glf",
    "edit": "gfas",
    "sync": "glasp",
    "purge": "gld",
    "rebuild": "flas",
    "resend": "gfpr",
    "ingest": "gasp",
    "archive": "gfsd",
    "replay": "glpr",
}
PORTS = {
    **{s: (s, 1) for s in "glfasdpr"},
    **dict(
        zip(
            "ABCDEFGHIJKLMNOPQR",
            zip(
                [
                    "gl",
                    "gf",
                    "lf",
                    "as",
                    "gs",
                    "sp",
                    "pr",
                    "gd",
                    "fa",
                    "ap",
                    "glf",
                    "gas",
                    "gfp",
                    "fs",
                    "lp",
                    "gsd",
                    "la",
                    "gr",
                ],
                (2, 2, 1, 3, 2, 1, 3, 1, 2, 1, 3, 2, 2, 1, 1, 2, 1, 1),
                strict=True,
            ),
            strict=True,
        )
    ),
}


def legacy(closed, paid, manual, stale, vip, held, retry, local):
    if closed:
        if stale and not paid and retry:
            return "audit"
        return "drop"
    if held and not manual:
        if paid and local and not stale:
            return "ship"
        return "wait"
    if stale:
        if not retry:
            return "audit" if paid else "drop"
        if not (manual and vip):
            return "retry"
    if paid:
        if local or vip or manual:
            return "ship"
        return "wait"
    if manual and not local:
        return "audit"
    if retry and not vip:
        return "retry"
    return "wait"


ORACLE = {
    "".join(bits): legacy(*(b == "1" for b in bits)) for bits in product("01", repeat=8)
}


def matches(mask, bits):
    return all(c == "-" or c == b for c, b in zip(mask, bits, strict=True))


def routing(answer):
    rules = answer["rules"]
    tests = answer.get("tests", [])
    if not isinstance(rules, list) or not 1 <= len(rules) <= 18:
        raise ValueError
    for pair in rules:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError
        mask, action = pair
        if (
            not isinstance(mask, str)
            or len(mask) != 8
            or set(mask) - set("01-")
            or action not in ORACLE.values()
        ):
            raise ValueError
    if rules[-1][0] != "--------":
        raise ValueError
    if (
        not isinstance(tests, list)
        or len(tests) >= len(rules)
        or any(not isinstance(t, str) or t not in ORACLE for t in tests)
    ):
        tests = []
    covered = set()
    checks = {}
    for bits, expected in ORACLE.items():
        hits = (i for i, (mask, _) in enumerate(rules) if matches(mask, bits))
        i = next(hits)
        checks[bits] = rules[i][1] == expected
        if (
            bits in tests
            and checks[bits]
            and i < len(rules) - 1
            and rules[next(hits)][1] != expected
        ):
            covered.add(i)
    # 256 equally weighted input vectors + 32 points for compactness and 32 for mutation tests.
    # Structural bonuses require complete behavioural equivalence.
    equivalent = all(checks.values())
    if equivalent:
        bonus = (32 if len(rules) <= 13 else 0) + round(
            32 * len(covered) / (len(rules) - 1)
        )
    else:
        bonus = 0
    missed = [k for k, v in checks.items() if not v]
    if missed:
        missed = [f"{len(missed)} regresjoner, blant annet {', '.join(missed[:4])}"]
    if len(rules) > 13:
        missed.append("mer enn 13 regler")
    missed += [
        f"test av regel {i + 1}" for i in range(len(rules) - 1) if i not in covered
    ]
    return {
        "score": round(100 * (sum(checks.values()) + bonus) / 320, 2),
        "missed": missed,
    }


def ports(answer):
    bindings = answer["bindings"]
    if not isinstance(bindings, dict) or bindings.keys() != NEEDS.keys():
        raise ValueError
    checks = {}
    used = ""
    for client, need in NEEDS.items():
        ids = bindings[client]
        if not isinstance(ids, str) or len(ids) > 8:
            raise ValueError
        checks[client] = sorted("".join(PORTS[i][0] for i in ids)) == sorted(need)
        used += ids
    valid = all(checks.values())
    cost = 2 * len(used) + sum(PORTS[i][1] for i in set(used))
    checks["kostnad"] = (
        valid and type(answer.get("cost")) is int and cost == answer["cost"]
    )
    for threshold in (65, 60, 57, 55, 53, 52, 51, 50, 49):
        checks[f"gyldig ≤ {threshold}"] = valid and cost <= threshold
    checks["modulgrenser"] = answer.get("modules") == [
        "app.ports",
        "app.services",
        "infra.store",
        "bootstrap",
    ]
    checks["navn"] = answer.get("adapter") == ["DeltaStoreAdapter", "delta_store.py"]
    values = answer.get("contract")
    for i, want in enumerate([0, "Unavailable", None, "", "Unavailable", False]):
        checks[f"get {i + 1}"] = (
            isinstance(values, list)
            and len(values) == 6
            and type(values[i]) is type(want)
            and values[i] == want
        )
    return checks
