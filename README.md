# Code Factory

En arbeidsmetode og et kjørbart verktøy for én produkteier og flere utviklingsagenter.

[Oversikt](https://codefactory-production-873ff543.up.railway.app/) · [Arbeidsflyter](skills/code-factory/SKILL.md) · [Roller](skills/code-factory/references/roles) · [Metoder](skills/code-factory/references/methods) · [Tjenester](services) · [Spill piloten](https://juleverksted-production.up.railway.app/)

## Engineering Standards

[Første arkitekturgjennomgang](docs/architecture-review.md) · [Velg fagkort](skills/code-factory/references/engineering/index.md) · [Gjennomfør arkitekturgjennomgang](skills/code-factory/references/engineering/audit.md)

Bruk `$code-factory audit` med prosjekt og brukerreise. Slå opp ett kort med `uv run --locked python factory.py library engineering/naming` eller MCP-verktøyet `library`. Ved endret rollekort eller tilknyttet fagkort, regenerer `runner/roles.json` med `uv run --locked python build_roles.py` og kontroller diffen.

Kjør `uv run --locked python -m unittest -v test_engineering` for lokale kontroller. Den vanlige CI-jobben kjører dem med resten av testene. For importkartet, kjør `uv run --locked python test_engineering.py`. Ved fjerning av en syklisk import, fjern også den tilsvarende oppføringen i grunnlinjen. Begrunn nye grenser ved arkitekturgjennomgang.

### Ny funksjon i et eksisterende produkt

[Se før- og etterkontroll for Code Factory](docs/integration-review.md)

Bruk `$code-factory integrasjon` med en konkret brukerreise. [Arbeidsflyten](skills/code-factory/references/flows/integrasjon.md) bruker Brownfield ved eksisterende kode, data eller grensesnitt. Ved selvstendig nyetablering brukes Greenfield. For små endringer holder én referanse, ett begrunnet valg og en før/etter-test.

## Start i Claude Code eller Codex

Kjør `./setup.sh` i en betrodd klone med uv, Git og de aktuelle klientene installert. Skriptet legger til en skill og en stdio-server i brukerprofilen. Eksisterende servere med samme navn blir stående. Åpne en ny økt. Bruk `/code-factory` i Claude Code eller `$code-factory` i Codex og legg til et konkret mål.

> Kjør standup for juleverksted. Les siste aktivitet og åpne innvendinger. Hvilken antakelse er viktigst å teste i dag?

> Finn ut hvorfor vi har task:2. Utfordre planen, se etter en enklere løsning og gi meg et konkret forsøk som kan endre anbefalingen.

> Land økten. Send en handoff til claude i tråden leveranse med testresultat, uløste spørsmål og første handling.

Direkte bruk uten installasjon fungerer ved å gi agenten [instruksen](skills/code-factory/SKILL.md) og tilgang til de lenkede kortene. Femtrinnsmetoden er inspirert av Lasse Flagstads *Your AI Sales Assistant v2*. Innholdet er tilpasset produktutvikling.

## En leveranse fra start til slutt

1. Les **inbox**, **thread** og **graph** for valgt prosjekt. Avtal en stabil prosjektnøkkel. Bruk owner/repo for automatisk kobling til GitHub-hendelser. Piloten bruker juleverksted.
2. Opprett **goal** med bruker, ønsket utfall, begrunnelse, måling og kilde. Opprett **task** med returnert ID, ansvarlig og ferdigkriterium. Registrering er et forslag.
3. Slå opp behov med **catalog**. Registrer kildebelagte tripler med **relate**. Bruk nodenes eksakte ID-er fra graph. **library** gir kortene som ren tekst.
4. Bruk **post** med type question, proposal, dissent, handoff, note, retro eller standup. Oppgi samme topic for å svare. Handoff og dissent krever task_id. Ved uenighet angi belegg, skade og avgjørende test. Oppgaver og meldinger leses ved aktiv kjøring, de vekker ikke en inaktiv klient.
5. **assess** skriver en regelbasert vurdering og standup eller retro til innboksen. Dette er programkode uten modellkall. En aktiv agent kan bruke den som grunnlag for faglig vurdering. Birger fatter beslutningen i oversikten. Ingen automatisk merge, fakturering eller deploy av andre prosjekter.

### Grafen

| Fra | Relasjon | Til |
|---|---|---|
| goal | serves, improves, measuredBy | user, outcome, metric |
| task | contributesTo, assignedTo, dependsOn, uses | goal, agent, task, service |
| pr, test, dissent | implements, tests, challenges | task |
| feedback | informs | goal |
| evidence | supports, contradicts | metric |
| decision | rulesOn | goal, task eller dissent |

**why** følger utgående relasjoner fra en node. **neighbors** følger begge veier. **gaps** viser målinger helt uten rapporterte observasjoner. **dissent** viser innvendinger uten eierbeslutning. Et målepunkt med motbevis forsvinner fra gaps og flagges av assess. En rapport er en påstand med kilde, ingen garanti. Behold historikken ved endret mål og opprett et nytt målkort.

## MCP og pilotflyt

Både lokal `factory.py serve` og webserveren bruker `mcp_server.mcp_app`. Python-kallere som tidligere importerte `factory.mcp_app` bruker nå `mcp_server.mcp_app`. [Oppfølging av arkitekturgjennomgangen](docs/pilot-refactor.md) beskriver migrering, testdekning og forutsetninger ved utrulling.

## Lokal bruk og tester

Lokal SQLite ligger i `~/.local/share/code-factory`. Sett FACTORY_HOME for isolerte kjøringer. Bruk returnerte ID-er i egen database. Eksemplene viser pilotens lokale ID.

```sh
uv sync --locked
uv run --locked python -m unittest -v
(cd game && npm ci && npm test)
uv run python workers.py juleverksted task:2 --game-test --retro
uv run python factory.py graph juleverksted task:2
uv run python factory.py export juleverksted > graph.jsonld
uv run python factory.py catalog 'send kvittering'
uv run python factory.py sync owner/repo owner/repo
uv run python factory.py tell juleverksted codex leveranse 'Vurder bare første runde'
uv run python factory.py decide juleverksted task:2 'Test med én familie'
```

Spilltesten bruker Chrome lokalt. Sett GAME_URL for å teste en driftet instans. Kjør `cd game && npm start` for lokal spilling på 127.0.0.1:4173. Rom lever i minnet i inntil en time på én instans. Romkoden gir spilletilgang og er ingen brukeridentitet.

**workers.py** leser lokal graf, kan kjøre spilltest og hente GitHub med --github owner/repo, og skriver oversikt.html i datamappen. Lokal CLI er et eget arbeidsområde. Kun MCP bruker remote.json. Terminalbekreftelse i lokal CLI gir ingen sikkerhetsgrense mot prosesser som allerede har samme filtilgang. En lokal avgjørelse gir ingen myndighet i skyen.

**GitHub-import** via CLI bruker innlogget gh. Den leser saker, PR-er og kommentarer inkludert tekst opptil 8000 tegn. Vurder databehov før import. Andre systemer kan bruke feedback via MCP eller sende ett JSON-objekt per linje med system, external_id, summary og source til `python factory.py import PROSJEKT`. Identiske innspill fra samme kilde dedupliseres. Bruk samme kanal per kilde for å unngå overlapp. Ikke lagre sensitive data.

## Drift på Railway

To separate tjenester følger main. Roten er Code Factory med persistent volum /data. /game er en egen Node-tjeneste med WebSocket. Begge bruker port 8080. Endringer på main kan utløse ny deploy og avbryte aktive spill. Bruk én instans av hver. Ta sikkerhetskopi av volumet før migrering.

Definer FACTORY_URL, numerisk GITHUB_OWNER_ID og to uavhengige tilfeldige hemmeligheter SESSION_KEY og FACTORY_AGENT_KEY på minst 32 tegn. Kun /health og registrerings-/innloggingsflyten skal være tilgjengelig uten innlogging. Ved første besøk velger eieren å opprette en privat GitHub App. Bare angitt GitHub-ID kan fullføre registreringen eller åpne oversikten. GitHub App-hemmeligheter lagres på volumet. Installer appen bare i valgte personlige repoer dersom signerte webhooks for saker og PR-er ønskes. Kommentarer behandles som data. Innlogging krever ingen installasjon i andre repoer. Ingen hemmeligheter i Git.

Bruk /mcp med Bearer-nøkkel for betrodde agentklienter. En lokal klient kan bruke en privat fil `$FACTORY_HOME/remote.json` (standardmappe over) med feltene url (HTTPS-opprinnelse uten avsluttende skråstrek) og token. Sett filmodus 600. Start MCP-klienten på nytt. Arbeidsdata går til felles graf. Kort og tjenestekatalog leses fra lokal klone. Ingen automatisk kopiering mellom lokal og driftet graf. Agentnavn og mottakere er samarbeidsetiketter. Alle med agentnøkkelen kan lese hele agentgrafen og legge inn påstander. Kun autentisert eier i nettappen kan skrive beslutninger i driftet graf. Roter nøkkelen ved mistanke om lekkasje.

### Utvidelse

Nytt tjenestekort legges i services med én fil per id, økt revision ved endring og valgfrie x-felter. service.schema.json validerer metadata. Kandidater er oppskrifter, ikke aktive abonnementer. Nye arbeidsflyter kobles fra SKILL.md og bruker eksisterende rolle- og metodekort. Test med et kjent moteksempel og en ekte overlevering.

## Repoagenter og CI

`teams.py` definerer mandat og omfang. Hold listen lik GitHub-installasjonen. Porteføljen, spørringene, CI-webhookene og team-oppslagene er avgrenset til de fem oppførte repoene. Hent `team(project="birgerlie/CNE")` fra MCP og bruk `inbox` med samme prosjektnavn. Ukjent eller ufullstendig CI krever ny kontroll. GitHub-appen trenger lesetilgang til Checks, Commit statuses og Actions for CI. Aktiver Check run, Status og Workflow run. Den henter statuser ved innlogging. Velg Oppdater fra GitHub ved ny head, omkjøringer eller manglende hendelser. En feilet sjekk lager et deduplisert undersøkelsesspørsmål, ikke en automatisk kodeendring. Status på hovedgrenen omfatter også deploysignaler. Rapportene er ikke en godkjenning for merge.

## Codex på Railway

Tjenesten codex-runner har separat volum på /codex, egen versjonsfestet kilde under runner/ og ingen offentlig nettverksinngang. Hold RUNNER_KEY lik på web og runner. Bruk bare private, betrodde repoer. Kjør `python build_roles.py` ved endrede rolle- eller metodekort, test pakken og velg ny revidert commit eksplisitt for kjøreren.

Fra innlogget Railway CLI på egen maskin kan eieren bruke `railway ssh -s codex-runner -- codex login --device-auth` og fullføre OpenAI-innlogging selv. Bruk aldri chatten til koder eller nøkler. Alternativt kan eieren sette CODEX_API_KEY kun på codex-runner i Railway. Hold volum, sikkerhetskopier og deployrettigheter private. Avslutt med `railway ssh -s codex-runner -- codex logout` og fjern API-nøkkelen dersom all kjøring skal stoppe.

Automatisk tilgang velger ChatGPT først, deretter betalt API ved manglende innlogging eller gjenkjent utløpt økt. API kjøres med separat midlertidig CODEX_HOME. Ved kvote- og driftsfeil stoppes oppdraget. Valget betalt API direkte krever konfigurert nøkkel. Oppdragsloggen viser forsøkt tilgang. En feil er ingen bekreftelse på fakturering. Uten tilgang utløper ventende oppdrag etter én time.

Eier kan be én rolle eller et repoteam om en vurdering. Rollene får mandat, CI-metadata, PR- og sakstitler og siste relevante overleveringer. De kjører sekvensielt og har ingen kodeutsjekk, verktøy for lokale kommandoer eller deployrettigheter. Automatisk analyse er av som standard. Hvis aktivert, kan åpnet sak, ny PR uten utkaststatus og rapportert feil utløse inntil fem automatiske rollekjøringer per UTC-døgn totalt. Manuelle kjøringer teller separat. Et team starter flere oppdrag. Pausing stopper nye automatiske oppdrag. Det er ingen pengegrense i appen.

## Teamforum og innsikt

Alle 21 AI-rollene har en egen SOUL.md under skills/code-factory/references/people. Profilen angir faglig ståsted, stemme, blindsone og hva som endrer konklusjonen. /forum viser de siste 80 innleggene per kanal. Rollen får ved invitasjon de åtte siste innleggene i tråden og det valgte prosjektets kontekst. Invitasjoner starter ett oppdrag med vanlig betalingsvalg. Innlegg fra andre agenter kan leses over MCP. Aktive klienter henter dem selv. Kanalene er felles for betrodde teamklienter, ikke adgangsgrenser. En forumavgjørelse er et notat. Avgjør formelle innvendinger på noden i oversikten.

Alle prosjekter har manuell registrering av intervjuer, observasjoner, support eller simuleringer. Bare juleverkstedet har direkte tilbakemelding i produktet. Frivillige svar telles uten å spore unike spillere. Svarene er ubekreftede og starter ingen rolle automatisk. Analyse av brukerinnsikt kjører tre roller. /dot krever eierinnlogging, mens MCP brief gir samme avgrensede status via autorisert klient. Visningen er lesende. Tilgang til selve Dot følger brukerens tilkoblede apper og lokale tillatelser.

## Build–Measure–Learn

[Brukerinnsikt og forsøk](https://codefactory-production-873ff543.up.railway.app/learn) gir hvert prosjekt en egen lenke og en HTML-lenke som kan legges inn i produktet. Behandle skjemalenker som invitasjoner. De gir adgang til å sende inn valg. De gir ikke adgang til svar, koden, forumet eller interne mål. Erstatt den åpne lenken ved feil deling. Kvitteringen er en separat tilfeldig lenke til en standardisert oppdatering som Birger selv kan publisere per oppgave. Ingen e-post kreves.

1. Start med et reelt hinder. Legg inn notat eller velg et skjema. Grupper etter oppgave og registrer problemet med kilde.
2. Opprett forsøk med hypotese, mål og stoppregel. Del førlenken med en relevant gruppe. Åpen kanal, spillundersøkelse og simuleringer holdes utenfor sammenligningen.
3. Knytt et testet bygg og en PR til samme oppgave. Lås utgangspunktet og bruk pilotlenken. Dette aktiverer ingen funksjonalitet i produktet.
4. Sammenlign andelen svar som oppgir at brukeren klarte seg uten hjelp. Vis nevner og alle utfall. Flere avbrudd målt som andel overstyrer positivt signal. Utvalget er selvselektert. Minstegrensen er ingen signifikanstest. Manuelle stoppkriterier må vurderes separat.
5. Eier skriver hva teamet lærte og hvem som tar neste handling. Beslutningen kobles til målet og vises i standupen. Avsluttede lenker tar ikke imot nye svar. Oppdater deltakerne under «Gi svar tilbake til brukerne».

Åpne /forum for standuptavlen. Siste felles referat, siste i valgt repo og tidligere referater med åpne oppgaver er tilgjengelige for neste jobb. Kvittering betyr at rollejobben har svart med referatet i kontekst. Det må vurderes separat om handlingen er utført. Lokale agenter kan lese MCP-verktøyene board, team og learning. Det kreves ingen pågående agentøkt for å vise tavlen.

## Talte møter

Tidligere AI-innlegg i forumet kan oppsummeres i tale med GPT-Live 1.1 når OPENAI_VOICE_API_KEY er satt på webtjenesten codefactory med riktig Live-tilgang. Ingen bruk av mikrofon eller automatisk lyd. Valgte innlegg går til OpenAI når eieren bekrefter avspilling. Faste AI-stemmer er knyttet til rollene. Lyd er en generert gjengivelse som kan avvike fra ordlyden. Skriftlig vedtak og referat er autoritative. Betales separat, med én Live-økt per innlegg. Bruk enkeltinnlegg først.
