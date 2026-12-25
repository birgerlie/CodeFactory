# Integrasjonsgjennomgang av Code Factory

25. desember 2026 · Brownfield · Egenkontroll i lokal arbeidskopi basert på `832a400` med Engineering Standards

**Resultat.** Tavlen kan vise roller og velge prosjekt uten å importere jobbfordelingen eller teamenes GitHub-behandling. Porteføljen kan hente og vise CI-status uten å importere teamenes webhook-logikk. Brukergrensesnittet og datalagringen er bevart i testutvalget.

## Før endring

Referansen var en standup i Felles med én åpen QA-oppgave. Den skal kunne leses i alle fem prosjekter. Ukjent prosjekt og rolle skal fortsatt avvises. Manglende svar fra en CI-kilde skal ikke gi grønn status. Eksisterende brukere av `dispatch.MODES`, `teams.TEAMS` og CI-funksjonene i `teams` skal fortsette å virke.

| Mønster og grunnlag | Status i gjennomgangen | Valg |
|---|---|---|
| Rollekort og personkort, allerede koblet i build_roles.py | Preferred | Utvid samme innlesing med rollenavn. Tavle og jobbvelger deler resultatet. |
| Prosjektliste brukt for tilgang, sortering og roller | Preferred | Gjenbruk ordrett i project_config.py. Egen modul fordi teamarbeid og GitHub-hendelser tidligere fulgte med ved oppslag. |
| CI-lesing, klassifisering og visning i teams.py | Delt ansvar | Flytt eksisterende funksjoner samlet til ci_status.py. Behold hendelseshåndteringen i teams.py. |
| Tidligere importveier i teams og dispatch | Kompatibilitet | Behold navnene for eksisterende kallere. Ingen vedtatt utfasing. |

Alternativet var å flytte MCP-registreringen fra factory.py først. Det kunne redusert flere sykluser, men endrer filgrunnlaget i delivery.footprint. Dagens endring bevarer denne kontrollen. En senere flytting krever egen plan for eksisterende pilotbindinger.

## Etter endring

| Statisk importkart | Før | Etter |
|---|---:|---:|
| Python-moduler i roten uten tester | 23 | 25 |
| Lokale rettede importforbindelser | 94 | 98 |
| Forbindelser som inngår i sykluser | 74 | 67 |
| Gjensidige modulpar | 19 | 16 |
| Moduler berørt av sykluser | 17 | 17 |
| Sykluser blant direkte toppnivåimporter | 0 | 0 |

De tre brutte parene var board/dispatch, board/teams og portfolio/teams. De to nye modulene har ingen lokale importer. Totalt antall forbindelser økte. Gevinsten er tydeligere avhengighetsretning. Importkartet inkluderer importer i funksjoner, men dekker ikke dynamiske importer eller underpakker.

### Bevaringsprøver

En syntetisk før/etter-kjøring med fast tidsstempel og isolert SQLite ga identisk serialisert resultat for åtte kontroller.

- 21 rollebetegnelser og fem prosjektkonfigurasjoner.
- Rendret HTML for tavlen og listen over åpne oppgaver.
- GitHub-spørringen og teamoppslag for alle fem prosjektene.
- Kontraktene til 18 lokale MCP-verktøy og verdien fra delivery.footprint.

Den lokale MCP-prompten kunne laste integrasjonsflyten og hente metodekort. Den tilsiktede endringen i arbeidsinstrukser er ikke del av den identiske sammenligningen. Den private rollepakken er regenerert. Nye oppdrag i byggekøen ber om eksisterende referanser, gjenbruk og regresjonskontroll.

69 Python-tester bestod. Simulert GitHub-feil ga ufullstendig status på riktig revisjon. Spillets nettleserprøver bestod. Tavlen ble kontrollert med HTML, uten visuell sammenligning i nettleser. Ingen ekstern CI, produksjonstest eller uavhengig agentgjennomgang ble kjørt.

### Gjenta kontrollen

Kjør fra roten av Code Factory.

```sh
uv run --locked python build_roles.py
uv run --locked python -m unittest -v
uv run --locked python test_engineering.py
uv run --locked python -m docs.audit_pilots
(cd game && npm test)
```

Testene håndhever de nye modulgrensene og sjekker at rollepakken samsvarer med kortene. Metodevalget og vurderingen av visuell kontinuitet er faglige vurderinger. Den opprinnelige engangssammenligningen brukte arbeidskopien før kodeflyttingen.

### Avvik og tilbakevei

Pilotdemonstrasjonen viser fortsatt at et akseptansekriterium kan falle ut og at feil kilde kan nå pilot ved simulert godkjenning. Dette krever egne oppførselsendringer og regresjonstester.

Ved behov for tilbakeføring, flytt CI-funksjonene og prosjektlisten samlet tilbake til teams.py og gjenopprett importene, rolleoppslaget og den tidligere grensen for sykliske importer. Ingen skjemaendring eller datamigrering inngår. Behold metodekortene og regenerer rollepakken etter endring i rolleinnlesing.
