# Code Factory · Oppfølging av arkitekturgjennomgangen

**Lokal egenkontroll** på arbeidskopien etter første Brownfield-runde, med utgangspunkt i `832a400`. Endringene er ikke rullet ut.

## Hva er endret?

| Prioritet | Integrasjonsvalg | Bevis |
|---|---|---|
| 1 · Datakilde | Utvid eksisterende skjema med obligatorisk valg. Lagre valget før vurdering. Bruk samme `viewspec.validate_for` hos utvikler, ved kandidatmottak og ved aktivering. | Tre riktige kombinasjoner godtatt. Seks feil avvist både ved mottak og ved simulert aktivering. |
| 2 · Akseptanse | Bevar full tekst på vurderingen. Legg en kopi med ID og rolle i byggekøen. Behold korte overleveringer og vis kriteriene i Produktstyret. | 599 og 600 tegn i behovet, lange kriterier, repetert oppdrag og overskridelse av hendelsesgrensen. Alle tre kriterier kan leses i køen. |
| 3 · MCP | Flytt registreringen til mcp_server.py. Behold klientens kommando og webserverens konfigurasjon. | Alle 18 verktøybeskrivelser og skjemaer matchet tidligere måling. Lokal stdio-prosess ble startet i test. Formidling til ekstern MCP ble simulert. |
| 4 · Pilot | Gjenbruk requestflow.start_pilot for beslutningslisten, automatisk oversikt og prosjektleveranser. Behold egne kontroller av bygg og identitet per inngang. Bruk pilotgate.trial_status for frist og pause. | To samtidige leveringer ga ett forsøk. Avbrudd midt i registrering rullet tilbake deltaker og forsøk. Frist, pause og gjentakelse ble kontrollert. |
| 5 · Navn | Rydd opp i berørte funksjoner. Eksempelvis request_id, candidate, request og job_id. | Eksterne feltnavn består. build_queue har et nytt felt for akseptansekriterier. |

## Kontroll av helheten

Referansen var eierens eksisterende skjema «Foreslå en ny oversikt». Det nye kildevalget bruker samme skjema og innsendingsrute. Chrome med bredde 375 og 1280 piksler avviste tomt valg og produserte riktig skjemaverdi uten horisontalt overløp i skjemaet. Innsending ble testet separat med lokal webklient og simulert pålogging. Et gyldig kildevalg kan fremdeles være i konflikt med friteksten. Den faglige vurderingen må fange slik tvil.

Med samme statiske opptelling som i forrige runde falt antallet sykliske importforbindelser fra 67 til 51. Når oppstart under `__main__` regnes som egne innganger, gjenstår 13 forbindelser i sykluser. Dette er to forskjellige målinger. De gjenværende modulavhengighetene er synlige i `test_engineering.py`.

## Migrering og tilbakevei

- Databasen utvides med valgfrie kolonner i requests, assessments og build_assignments. Gamle rader beholdes. Avkortet historikk kan ikke gjenskapes. Tidligere uferdige automatiske bestillinger uten datakilde går til avklaring. En allerede aktivert visning endres ikke av denne migreringen.
- Python-kallere av `factory.mcp_app` og `factory.serve` må bruke `mcp_server`. CLI og MCP-navn er uendret.
- Før utrulling må server og separat installert pilotarbeider koordineres. Den installerte kopien under .pilot-worker og kjørende tjenester er urørt. Serveren håndhever kildevalget også om en eldre arbeider leverer en mal.
- Endret innhold i pilotfilene gjør at tidligere attestasjon for beslutningslisten ikke gjelder nytt bygg. Følg PILOTS.md med ny vurdering og sak før ny eksponering. Ingen eksisterende frist forlenges.
- Ved problemer, stopp nye bestillinger, hold berørte piloter tilbake og gjenopprett tidligere godkjente server- og arbeiderversjoner samlet. Behold de nye kolonnene. Unngå at eldre kode behandler ventende bestillinger uten de nye kontrollene.

## Gjenta lokalt

```sh
uv run --locked python -m unittest -v
uv run --locked python -m docs.audit_pilots
uv run --locked python test_engineering.py
(cd game && npm test)
```

Testene bruker syntetiske data. Ingen reelle GitHub-leveringer, utrulling til Railway, produksjonsdata eller brukerundersøkelser inngår.
