# Code Factory · prosjektkart

**Pilot 1 · 25. desember 2026**. Utgangspunkt `a1c0de1` og lokale endringer for repoarbeid. Kartet følger én brukerreise fra forespørsel om en arbeidsflyt til en kontrollert endring i en arbeidskopi. Les [prosjektreglene](../AGENTS.md) og [felles instruks](../skills/code-factory/SKILL.md) først.

## Arkitektur og ansvar

- [setup.sh](../setup.sh) kobler Claude Code og Codex til samme lokale skill. Begge leser SKILL.md og følger lenker til relevante kort. Språket i svaret følger brukeren.
- [mcp_server.mcp_app](../mcp_server.py) registrerer prompten `factory`. Ved `workflow=onboard` kombineres SKILL med `flows/onboard`. [factory.library](../factory.py) eier oppslaget og bygger en liste av Markdown-filer relativt til skill-mappen. Ugyldige navn faller utenfor listen. Broen beholder biblioteket lokalt.
- [Repository-hjelperen](../skills/code-factory/scripts/repository.py) er en separat lokal prosess med Python-standardbiblioteket og Git. Den kjører i målrepoet. Ingen server leser klientens disk. Bare `snapshot` flytter sammenligningsgrunnlaget, mens `health` skriver en lokal rapport. Ingen av disse filene skal versjoneres.
- [build_roles.bundle](../build_roles.py) lager en annen leveranse til pilotarbeideren fra roller, fagkort og personkort. Endringer i flytkort alene krever ingen ny rollepakke. [CI](../.github/workflows/ci.yml) skiller verifisering og aktivering. Piloten her er lokal.

## Konvensjoner og referanser

| Oppgave | Status og kilde | Hva skal bevares |
| --- | --- | --- |
| Legge til arbeidsflyt | Preferred · [integrasjon](../skills/code-factory/references/flows/integrasjon.md) og [review](../skills/code-factory/references/flows/review.md) | Ett kort per flyt, relativ lenke fra SKILL og ingen parallell kommandoliste i serveren |
| Gjøre oppslag via CLI | Accepted · [factory.py](../factory.py) og [test_factory.py](../test_factory.py) | Samme identifikator og avvisning av ukjente stier |
| Kontrollere modulgrenser | Preferred · [test_engineering.py](../test_engineering.py) | snake_case for Python-funksjoner og moduler, ingen nye sykliske kanter |
| Beholde eldre importveier | Legacy · [integrasjonsgjennomgang](../docs/integration-review.md) | Bevar kompatibilitet uten å anta en utfasing |
| Utvide nettbasert tilgang til arbeidskopier | Unknown · ingen slik kontrakt i [MCP-registreringen](../mcp_server.py) | Hold prosjektdata i målrepoet |

## Konsekvensanalyse og egenkontroll

**Oppgave**. Gjør prosjektkartlegging tilgjengelig i begge klienter. Utvid kortbiblioteket og gjenbruk den eksisterende registreringen. En ny serveroperasjon ville kreve en egen kontrakt for tilgang til lokale filer. En generell analyse av hele produksjonssystemet ligger utenfor piloten.

**Bevaringsprøve**. Før endring besto 87 tester. Den eksisterende stdio-prøven for integrasjon, avvisning av ugyldig oppslag og den lokale broen skal fortsatt virke. [Registreringstestene](../test_mcp_server.py) kontrollerer nå alle ni nye prompter. [Arbeidskopitestene](../test_repository.py) dekker blant annet ucommittede endringer, filflytting og at rapporten ikke flytter grunnlinjen.

**Tilbakeføring**. Fjern den nye navigasjonen, flytkortene og det lokale verktøyet samlet. Eldre flyter og rollenavn består. Det er ingen migrering av tjenestedata.

## Verifisering og utvikling over tid

| Kontroll | Observasjon under piloten |
| --- | --- |
| `uv run --locked python -m unittest -v` | 93 lokale tester besto etter utvidelsen |
| `uv run --locked python test_engineering.py` | Før og etter var det 26 moduler i roten pluss CLI, 100 importkanter, 13 sykliske kanter |
| `cd game && npm test` | Lokal spilltest besto, inkludert mobil og gjenoppkobling |
| `python3 skills/code-factory/scripts/repository.py status` | Gjennomgå endringer siden siste lokale måling, også på samme revisjon |

Importmålingen utelater underkataloger, JavaScript og dynamisk lasting. Hjelperen testes separat. Les [tidligere arkitekturgjennomgang](../docs/architecture-review.md) med dens egen revisjon og avgrensning.

**Neste kontroll**. Når en ny funksjon berører enten discovery eller learning, følg avhengigheten i begge retninger og vurder om én kant kan fjernes med en bevaringsprøve. Ved endring av flytkort, kontroller at de to distribusjonene fortsatt gir samme oppførsel. Kartet dekker ikke driftstilstand eller selvstendig brukerutprøving.
