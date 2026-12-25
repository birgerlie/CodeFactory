# Navn og domenespråk

**Krav** Følg prosjektets språk og publiserte kontrakter. I Code Factory bruker Python-moduler og funksjoner `snake_case` og klasser `PascalCase`. Bevar eksternt definerte navn i adapteren.

**Anbefaling** Bruk engelske kodenavn og brukerens språk i grensesnittet. Velg ett begrep per betydning. Bruk substantiv for data, verb for handling, `is_`, `has_` eller `can_` for sannhetsverdier og eksplisitt enhet for mengder.

| Område | Uklart | Mer presist |
|---|---|---|
| Python | `process(i, v)` | `activate_pilot(request_id, candidate)` |
| TypeScript og JavaScript | `flag`, `getData` | `isPilotActive`, `fetchPilotStatus` |
| Typer og komponenter | `Manager` | `PilotSummary` i PascalCase |
| Konstanter | `LIMIT` | `RETRY_DELAY_SECONDS` |
| SQL | `ref`, `time` | `request_id`, `created_at` i `pilot_trials` |

**Prøve** Les signaturen uten implementasjon. Kan man skille forespørsel, kandidat og pilotforsøk? Behold korte lokale navn i små løkker og rammeverksnavn ved overstyring. Bruk kompatibel overgang ved API-endringer.
