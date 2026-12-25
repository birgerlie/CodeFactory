"""Shared project scope, responsibilities and checks for Code Factory."""

TEAMS = {
    "birgerlie/BrandInUse": {
        "goal": "Verifiser metadataflyten og faktisk søkekvalitet før publisering.",
        "roles": ["design", "frontend", "qa"],
        "checks": ["npm run typecheck", "npm test", "pilot · npm run check"],
        "work": "Reproduser CI-feil og mål hvor mange av et avtalt sett bilder som blir funnet. Foreslå regresjonstest.",
        "owner": "Velg publiseringskonto og godkjenn utrulling.",
    },
    "birgerlie/CNE": {
        "goal": "Gjennomfør en stabil samtale med riktig katalog og én behandling per utsagn.",
        "roles": ["backend", "qa", "security"],
        "checks": ["pytest -q tests/test_arc_world.py", "pytest -q"],
        "work": "Reproduser kontraktbrudd og duplikate kall med syntetiske data. Kontroller avhengige grener mot SiliconDB.",
        "owner": "Godkjenn databaseovergang, kostnadsgrense og reell brukertest.",
    },
    "birgerlie/SiliconDB": {
        "goal": "Bevar korrekte oppslag og dokumenter ventetid på støttede plattformer.",
        "roles": ["database", "principal", "qa"],
        "checks": ["swift test --no-parallel --skip ANNBenchmarkTests"],
        "work": "Sammenlign Linux-jobber med hovedgrenen og mål ventetid i et isolert miljø. Kontroller kontrakten mot CNE.",
        "owner": "Velg plattformstøtte og godkjenn endring av lagrede data.",
    },
    "birgerlie/Day2": {
        "goal": "Verifiser Meta-tilkobling og gjenoppretting uten tap av tilgang.",
        "roles": ["security", "backend", "qa"],
        "checks": ["uv run ruff check backend scripts e2e ops", "uv run pytest -q"],
        "work": "Reproduser avhengighetskontrollen og test minste trygge rettelse på begge grener. Bruk simulerte kontoer.",
        "owner": "Godkjenn ekstern pilot, tilgangsendring og eventuell risikoaksept.",
    },
    "birgerlie/CodeFactory": {
        "goal": "Gi Birger én etterprøvbar prioritering per prosjekt.",
        "roles": ["manager", "review", "ops"],
        "checks": ["uv run --locked python -m unittest -v", "cd game && npm test"],
        "work": "Kontroller prosjektskillet, duplikater, rettigheter og ferske CI-resultater.",
        "owner": "Bestem hvilke repoer og fullmakter teamene skal ha.",
    },
}
