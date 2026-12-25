# Arkitekturgjennomgang av Code Factory

25. desember 2026 · Utgangspunkt `832a400` · Lokal arbeidskopi med Engineering Standards

**Prioriter overføringen fra brukerbehov til verifisert pilot.** En godkjent mal kan vise feil informasjon. En lang bestilling kan miste et akseptansekriterium i overleveringen. Begge ble demonstrert med syntetiske data. Det er ukjent om de har rammet en virkelig bruker.

## Omfang og belegg

Målet er at innsenderen skal se den bestilte oversikten og at et nytt forsøk på samme levering skal gi samme pilot. Gjennomgangen følger én reise i den modulære Python-applikasjonen. Importkartet dekker 23 Python-moduler i roten uten testfiler. Det inkluderer verktøy og utsatte importer. Det dekker ikke dynamisk innlasting, underpakker, JavaScript eller eksterne tjenester. Spillets tester inngikk som regresjonskontroll.

| Steg | Ansvar i dag | Kontroll |
|---|---|---|
| Behov og vurdering | `autodev.submit` og `requestflow.evaluate` | Tre vurderinger, ved usikkerhet avklaring |
| Overlevering | `requestflow.build` og `buildqueue.enqueue` | Oppgave, rollefordeling og tekst med kriterier |
| Kandidat | `devworker.develop` og `viewspec.validate` | XML-regler og egen modellgjennomgang |
| Aktivering | `autodev.activate` og `pilotgate.arm` | Kilde, revisjon, frist, deltaker og transaksjon |
| Visning og svar | `autodev.live`, `panel` og `action` | Eksponering til innsender og tilbakemelding etter åpning |

Testene bruker en midlertidig SQLite-database. Gjennomgangssvar og CI-opplysninger er simulert direkte ved applikasjonsgrensen. Ingen ekte modell, signert GitHub-hendelse, produksjonsdatabase eller Railway-instans ble brukt. Den tilkoblede MCP-tjenesten svarte med feil på team, board, learning og graph. Lokal MCP kunne hente fagkortet for navn. Ingen ekstern agent har gjennomgått funnene.

## Funn i prioritert rekkefølge

### 1 · Høy konsekvens · Feil datakilde kan nå en pilot

**Test, API og domeneansvar.** [Valideringen](../viewspec.py#L131) kontrollerer malstruktur og syntetiske rader. [Kandidatmottaket](../autodev.py#L150) og [aktiveringen](../autodev.py#L173) kjenner tillatte datakilder, men mangler et separat forventet kildevalg fra bestillingen.

**Observasjon.** Med behovet «Vis aktive piloter» og samme overskrift ble både `pilots` og `ci` aktive i hver sin isolerte kjøring. En bruker kan dermed se CI-feil merket som piloter. Den eksisterende [modellgjennomgangen](../devworker.py#L136) er bedt om å avvise feil kilde. Demonstrasjonen forutsetter at den tar feil. Frekvensen er ukjent.

**Minste tiltak.** Lagre forventet kilde på forespørselen før generering. Avklar tvetydige behov. Sammenlign feltet med resultatet fra `viewspec.validate` før lagring og før aktivering gjennom én delt regel. Unngå en ny klassifikator som gjetter ut fra tittelen.

**Avgjørende prøve.** Velg hver av de tre kildene som forventning. For hver skal én samsvarende kandidat nå piloten og begge avvik gi null nye forsøk. Kontroller faktisk radinnhold i visningen. Behold testen for feil SHA.

### 2 · Middels konsekvens · Et akseptansekriterium kan forsvinne

**Data og kontrakter.** [requestflow.py, linje 151–182](../requestflow.py#L151) setter sammen begrunnelse og akseptanse, avgrenser til 270 tegn per svar og deretter 1 200 tegn samlet med behovet. [buildqueue.py](../buildqueue.py#L91) viderefører en avgrenset tekst.

**Observasjon.** Med 600 tegn i behovet og tre forskjellige korte kriterier etter begrunnelsene fikk oppgaven to av tre fullstendige kriterier. Den lokale generatoren mottar også stemmene direkte. Funnet gjelder overleveringen til teamet. Det viser ikke at generatoren manglet samme informasjon.

**Minste tiltak.** Lagre hvert kriterium med rolle og stabil ID. Bruk lengdegrensen på sammendraget, og la mottakeren hente alle kriterier via oppgaven. Det bevarer en kort melding. Test 599 og 600 tegn, ulike rekkefølger og gjentatt innsending. Tre kriterier skal være tilgjengelige én gang hver.

### 3 · Middels vedlikeholdsrisiko · Felles lagring og MCP-registrering trekker i hverandre

**Arkitektur og SOLID.** [factory.py](../factory.py#L448) registrerer verktøy som selv bruker lagring i samme modul. [board.py](../board.py#L103) henter rollene fra [dispatch.py](../dispatch.py#L7), som importerer tavlen. Av 94 unike rettede lokale importforbindelser inngår 74 i minst én syklus. 17 moduler er berørt, og 19 par importerer hverandre direkte i begge retninger. Blant direkte importer på modulnivå er det ingen sykluser. Dette er kobling i kildekoden, ikke en observert oppstartsfeil.

**Minste tiltak.** Skill registrering av MCP-verktøy fra den delte lagringsmodulen ved neste relevante endring. Sørg for at oppstarten kobler dem sammen uten en returimport. I en statisk prøve der importene i `mcp_app` ble tatt ut av grafen, falt antallet sykliske forbindelser fra 74 til 46. Dette er et anslag for valg av grense. En reell flytting må måles på nytt.

**Motargument og prøve.** Lokale importer gjør dagens oppstart enkel. Bevar verktøynavn, lokal og ekstern registrering, CLI og prompt. Sammenlign verktøylisten og test både lokal og formidlet lesing før flytting. Første mindre alternativ er å flytte rolleetiketter ut av dispatch.

### 4 · Middels vedlikeholdsrisiko · To aktiveringsløp deler regler

**Mønstre, data og drift.** [delivery.activate](../delivery.py#L80) og [autodev.activate](../autodev.py#L173) sjekker aktive forsøk, registrerer deltaker og flytter forespørselen. [pilotgate.arm](../pilotgate.py#L31) håndterer eksisterende binding og pausing. [autodev.live](../autodev.py#L326) har egne vilkår for eksponering. En ny fristregel kan derfor kreve flere endringer.

**Tiltak og motargument.** Behold forskjellige beviskrav for Railway-bygg og genererte maler. Samle først regelen for hva et aktivt forsøk er, med eksplisitt tidspunkt. Test før, ved og etter fristen, etter pause og ved to samtidige kall. Gjentatt aktivering i den syntetiske prøven ga ett forsøk. Samtidighet er ikke demonstrert av denne prøven.

### 5 · Lav konsekvens · Navn skjuler hvilken identitet som kontrolleres

**Navn og kvalitet.** I [autodev.activate](../autodev.py#L173) brukes `i`, `v`, `r` og `t` om forespørsels-ID, kandidat, forespørsel og forsøks-ID. De består formkontrollen, men krever at leseren holder flere identiteter i minnet. Ved neste endring bruk `request_id`, `candidate_view`, `feature_request` og `attempt_id`. Behold feltnavn i lagring og API. Test samme binding, feil SHA og gjentakelse. En bred navneopprydding gir unødvendig stor diff.

## Hva vi bør bevare

- **Tilgang og sikkerhet.** [Den eksisterende pilottesten](../test_autodev.py#L91) kontrollerer blant annet annen eier, feil revisjon, pause og svar før åpning. Den avgrensede malen har ingen lokale applikasjonsimporter. Viderefør dette skillet. Ingen full sikkerhetsrevisjon er utført.
- **Drift.** Behold skillet mellom registrert bygg, tilgjengelig pilot og målt brukerverdi. [delivery.footprint](../delivery.py#L62) inkluderer blant annet factory.py. En flytting der krever kontroll av kompatibilitet for eksisterende piloter.
- **Enkelhet.** Behold én applikasjon. Ingen målte driftsproblemer i utvalget tilsier en egen tjeneste per modul.

## Neste gjennomgang

Fullfør koblingen mellom behov og målbar kilde. Forenkle overleveringen ved å skille kriterier fra sammendrag. Parker omfattende oppdeling av applikasjonen. Følg antall feilaktig godkjente kildekombinasjoner, manglende kriterier og sykliske importforbindelser separat.

Kjør fra prosjektroten med syntetiske data.

```sh
uv run --locked python -m unittest -v
uv run --locked python test_engineering.py
uv run --locked python -m docs.audit_pilots
(cd game && npm test)
```

Ved gjennomgangen bestod 65 Python-tester, inkludert seks nye standardkontroller, og spillets nettleser- og logikktester. Stjerne i importkartet markerer en forbindelse som inngår i en syklus. Pilotdemonstrasjonen skriver ut observasjoner og er separat fra godkjenningskontrollene. Ved retting bør ønsket oppførsel legges i vanlige regresjonstester.
