# Engineering Standards

Start med prosjektets egne krav og etablert språk. Velg kort etter risiko og berørte grensesnitt. Behold små endringer små.

- **Krav** må verifiseres før leveransen anbefales. Oppgi hva som mangler ved ukjent resultat.
- **Anbefaling** er normalvalget. Beskriv konkret kostnad eller gevinst ved et avvik i gjennomgangen.
- **Råd** er et alternativ som vurderes når problemet oppstår.

**Integrasjon** · Brownfield er standard for eksisterende produkter. Velg Greenfield ved nyetablering.

[Forstå eksisterende system](existing-system-first.md) · [Kartlegg etablerte mønstre](pattern-discovery.md) · [Velg integrasjonsstrategi](integration-strategy.md) · [Bevar design og brukerreise](design-continuity.md) · [Kontroller integrasjonen](integration-review.md)

| Når | Kort |
|---|---|
| Ved alle kodeendringer | [Prinsipper](principles.md), [navn](naming.md), [kvalitet](quality.md) og [test](testing.md) |
| Modulgrenser eller ny avhengighet | [Arkitektur](architecture.md) og [mønstre](patterns.md) |
| Lagring, API eller MCP | [Data](data.md) og [kontrakter](api.md) |
| Tilgang, ekstern effekt eller utrulling | [Sikkerhet](security.md) og [drift](operations.md) |
| Helhetlig gjennomgang | [Arkitekturgjennomgang](audit.md) |

Bruk `library("engineering/naming")` med tilsvarende kortnavn i MCP. Ved gjennomgang knytt hvert funn til regel, konkret konsekvens og en test. Unngå masseendringer av eksisterende kode for stil alene. Avtal en overgang for publiserte kontrakter.

I Code Factory kontrollerer `uv run --locked python -m unittest -v test_engineering` kort, navneform og modulgrenser. Øvrige regler krever vurdering og relevante produkttester. Andre prosjekter bruker egne kontroller.
