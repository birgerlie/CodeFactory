# Code Factory

Code Factory samler brukerbehov, utviklingsoppgaver, tester og eierbeslutninger på tvers av GitHub-prosjekter. Claude Code og Codex kan lese samme historikk gjennom MCP. Produkteieren følger opp saker, vurderer piloter og tar beslutninger i nettappen.

[Kom i gang](#start-i-claude-code-eller-codex) · [Utviklingsstandarder](#engineering-standards) · [Pilotering](PILOTS.md) · [Produksjonskontroll](#kontroll-etter-utrulling) · [Apache 2.0](LICENSE)

[Oversikt](https://codefactory-production-873ff543.up.railway.app/) · [Arbeidsflyter](skills/code-factory/SKILL.md) · [Roller](skills/code-factory/references/roles) · [Metoder](skills/code-factory/references/methods) · [Tjenester](services) · [Spill piloten](https://juleverksted-production.up.railway.app/)

## Start i Claude Code eller Codex

Kjør `./setup.sh` i en betrodd klone med uv, Git og de aktuelle klientene installert. Skriptet legger til en skill og en stdio-server i brukerprofilen. Eksisterende servere med samme navn blir stående. Åpne en ny økt. Bruk `/code-factory` i Claude Code eller `$code-factory` i Codex og legg til et konkret mål.

> $code-factory standup for birgerlie/CodeFactory. Hva trenger meg, og hvilke funn er fortsatt uavklarte?

> $code-factory integrasjon for birgerlie/CodeFactory. Jeg vil filtrere standuptavlen på rolle. Finn en tilsvarende funksjon, vis hva vi kan gjenbruke og foreslå en test av dagens oppførsel før du endrer kode.

> Finn ut hvorfor vi har task:2. Utfordre planen, se etter en enklere løsning og gi meg et konkret forsøk som kan endre anbefalingen.

> Land økten. Send en handoff til claude i tråden leveranse med testresultat, uløste spørsmål og første handling.

Direkte bruk uten installasjon fungerer ved å gi agenten [instruksen](skills/code-factory/SKILL.md) og tilgang til de lenkede kortene. Femtrinnsmetoden er inspirert av Lasse Flagstads *Your AI Sales Assistant v2*. Innholdet er tilpasset produktutvikling.

## Start i et eksisterende repo

Bruk `$code-factory onboard` i Codex eller `/code-factory onboard` i Claude Code. Angi én brukerreise. Første gjennomgang er skrivefri. Se [prosjektkartet for Code Factory](.codefactory/PROJECT.md) og [regler for lokal historikk](skills/code-factory/references/repository.md).

- Bruk `understand`, `conventions`, `patterns` og `references` for å finne regelens eier, godkjente unntak og en tilsvarende implementasjon.
- Bruk `impact` før endring og `consistency` ved gjennomgang. Be om en førprøve og en prøve av feil eller avslag.
- Be om å lagre kartet i eksisterende dokumentasjon eller `.codefactory/PROJECT.md` og ta et lokalt øyeblikksbilde. Bruk `refresh` ved neste økt og `health` for å følge arkitekturen over tid.

Etter `./setup.sh` kan du kjøre hjelperen fra et betrodd målrepo. Bytt til `~/.claude` ved ren Claude-installasjon.

```sh
helper="$HOME/.agents/skills/code-factory/scripts/repository.py"
python3 "$helper" status
# Etter gjennomgang av alle berørte filer
python3 "$helper" snapshot
python3 "$helper" health
```

`status` leser filendringer. Bare `snapshot` flytter sammenligningsgrunnlaget. `health` skriver en lokal HTML-rapport og viser filstien. Rapport og manifest ligger i arbeidskopiens Git-mappe. Agenten vurderer betydningen av endringer. Filantall alene sier lite om kvalitet.

## Engineering Standards

[Første arkitekturgjennomgang](docs/architecture-review.md) · [Velg fagkort](skills/code-factory/references/engineering/index.md) · [Gjennomfør arkitekturgjennomgang](skills/code-factory/references/engineering/audit.md)

Bruk `$code-factory audit` med prosjekt og brukerreise. Slå opp ett kort med `uv run --locked python factory.py library engineering/naming` eller MCP-verktøyet `library`. Ved endret rollekort eller tilknyttet fagkort, regenerer `runner/roles.json` med `uv run --locked python build_roles.py` og kontroller diffen.

Kjør `uv run --locked python -m unittest -v test_engineering` for lokale kontroller. Den vanlige CI-jobben kjører dem med resten av testene. For importkartet, kjør `uv run --locked python test_engineering.py`. Ved fjerning av en syklisk import, fjern også den tilsvarende oppføringen i grunnlinjen. Begrunn nye grenser ved arkitekturgjennomgang.

### Ny funksjon i et eksisterende produkt

[Se før- og etterkontroll for Code Factory](docs/integration-review.md)

Bruk `$code-factory integrasjon` med en konkret brukerreise. [Arbeidsflyten](skills/code-factory/references/flows/integrasjon.md) bruker Brownfield ved eksisterende kode, data eller grensesnitt. Ved selvstendig nyetablering brukes Greenfield. For små endringer holder én referanse, ett begrunnet valg og en før/etter-test.

## En leveranse fra start til slutt

1. Les **inbox**, **thread** og **graph** for valgt prosjekt. Avtal en stabil prosjektnøkkel. Bruk owner/repo for automatisk kobling til GitHub-hendelser. Bruk for eksempel `birgerlie/CodeFactory`. Eksemplene med `juleverksted` nedenfor gjelder en lokal øvingsgraf.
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

### Fra bestilling til pilot

1. Velg **Foreslå en ny oversikt** på forsiden. Velg åpne standupoppgaver, aktive piloter eller røde CI-sjekker. Beskriv hva du trenger.
2. Tre roller vurderer bestillingen. Ved enstemmig anbefaling om bygging med lav risiko får teamet en oppgave. I MCP-verktøyet `build_queue` ligger hvert akseptansekriterium med ID, rolle og tekst i `acceptance_criteria`.
3. Den lokale pilotarbeideren lager en avgrenset XML-mal. Både arbeideren og serveren sjekker at datakilden stemmer med valget. En separat gjennomgang vurderer om innholdet løser behovet.
4. GitHub Actions tester kandidatgrenen. Ved levering kontrollerer serveren revisjon, mal og kilde på nytt. Innlevering, visning og tilbakemelding er forskjellige hendelser. Følg saken i [Produktstyret](https://codefactory-production-873ff543.up.railway.app/requests).

Les [pilotreglene](PILOTS.md) for stoppvilkår, gruppeforsøk og nye versjoner. Bestillinger fra før kildevalget ble innført kan kreve avklaring.

### Hvor ligger reglene?

| Ansvar | Kilde |
|---|---|
| Prosjektliste, roller og mandat | [project_config.py](project_config.py) |
| GitHub-status per revisjon | [ci_status.py](ci_status.py) |
| Oppgaver og bevarte kriterier | [buildqueue.py](buildqueue.py) |
| Vurderinger og felles pilotstart | [requestflow.py](requestflow.py) |
| Tilgang, pause og utløp | [pilotgate.py](pilotgate.py) |
| Automatisk oversikt og malregler | [autodev.py](autodev.py) og [viewspec.py](viewspec.py) |
| MCP-registrering og lokal formidling | [mcp_server.py](mcp_server.py) og [bridge.py](bridge.py) |

## Lokal bruk og tester

Lokal SQLite ligger i `~/.local/share/code-factory`. Sett FACTORY_HOME for isolerte kjøringer. Bruk returnerte ID-er i egen database. Eksemplene viser pilotens lokale ID.

```sh
uv sync --locked
uv run --locked python -m unittest -v
uv run --locked python -m docs.audit_pilots
uv run --locked python test_engineering.py
(cd game && npm ci && npm test)
```

Følgende eksempler bruker en lokal graf og kan skrive data. Erstatt prosjekt og oppgave-ID med egne verdier. Eierbeslutninger registreres av eieren selv.

```sh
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

| Tjeneste | Kilde og oppdatering | Drift |
|---|---|---|
| `codefactory` | Roten av repoet, følger `main` | Nettapp og MCP på port 8080. SQLite ligger på volumet `/data`. |
| `codex-runner` | [runner/](runner/), festet til valgt commit | Kjører rolleoppdrag uten offentlig inngang. Eget volum på `/codex`. |
| `claude-runner` | [Claude-adapter](runner/claude_worker.py) og samme rollepakke | Ingen offentlig inngang. Separat Claude-innlogging på `/claude`. |
| `juleverksted` | [game/](game/), egen utrulling ved spillendringer | Node og WebSocket. Omstart avbryter aktive spillrom. |
| Lokal pilotarbeider | [devworker.py](devworker.py), [viewspec.py](viewspec.py) og [rollepakken](runner/roles.json) | Egen installasjon på Mac. Oppdater de tre filene samlet og behold privat konfigurasjon. |

Bruk én instans av hver tjeneste. Ta sikkerhetskopi av datavolumet før migrering. Ved endrede fagkort må rollepakken bygges og testes før utrulling. Oppdater den versjonsfestede kjøreren når innholdet i `runner/` endres.

Definer FACTORY_URL, numerisk GITHUB_OWNER_ID og to uavhengige tilfeldige hemmeligheter SESSION_KEY og FACTORY_AGENT_KEY på minst 32 tegn. Bruk `/health` for offentlig helsesjekk. Eierfunksjoner krever innlogging. MCP, webhooks, spørreskjemaer og pilotklienter har egne tilgangsregler. Ved første besøk velger eieren å opprette en privat GitHub App. Bare angitt GitHub-ID kan fullføre registreringen eller åpne oversikten. GitHub App-hemmeligheter lagres på volumet. Installer appen bare i valgte personlige repoer dersom signerte webhooks for saker og PR-er ønskes. Kommentarer behandles som data. Innlogging krever ingen installasjon i andre repoer. Ingen hemmeligheter i Git.

Bruk /mcp med Bearer-nøkkel for betrodde agentklienter. En lokal klient kan bruke en privat fil `$FACTORY_HOME/remote.json` (standardmappe over) med feltene url (HTTPS-opprinnelse uten avsluttende skråstrek) og token. Sett filmodus 600. Start MCP-klienten på nytt. Arbeidsdata går til felles graf. Kort og tjenestekatalog leses fra lokal klone. Ingen automatisk kopiering mellom lokal og driftet graf. Agentnavn og mottakere er samarbeidsetiketter. Alle med agentnøkkelen kan lese hele agentgrafen og legge inn påstander. Kun autentisert eier i nettappen kan skrive beslutninger i driftet graf. Roter nøkkelen ved mistanke om lekkasje.

### Kontroll etter utrulling

1. Sammenlign `git rev-parse HEAD` med commit i GitHub Actions og aktiv Railway-deploy. Bekreft at riktig prosess kjører på forventet volum.
2. Kjør `curl -fsS https://codefactory-production-873ff543.up.railway.app/health`. Forvent `ok`. Sjekk at anonyme forespørsler til `/requests` og `/mcp` avvises.
3. Les `board` og `build_queue` for riktig prosjekt gjennom den tilkoblede klienten. Et lokalt oppslag i `library` alene bekrefter ikke kontakt med produksjon.
4. Sjekk den lokale pilotarbeiderens siste kjøring og ferskt livstegn på serveren. For Railway-kjøreren må du kontrollere både rollepakken og modelltilgangen. En prosess kan være online uten innlogging.
5. Verifiser faktisk pilottilgang separat. En grønn CI-jobb kan bety at leveringen ble behandlet uten at piloten ble aktivert. Endret kode for beslutningslisten krever ny vurdering og sak.

Ved feil, stans nye bestillinger og sammenlign med siste fungerende revisjon før tilbakeføring. Se [migrering og tilbakevei](docs/pilot-refactor.md).

### Utvidelse

Nytt tjenestekort legges i services med én fil per id, økt revision ved endring og valgfrie x-felter. service.schema.json validerer metadata. Kandidater er oppskrifter, ikke aktive abonnementer. Nye arbeidsflyter kobles fra SKILL.md og bruker eksisterende rolle- og metodekort. Test med et kjent moteksempel og en ekte overlevering.

## Repoagenter og CI

`project_config.py` definerer mandat og omfang. `teams.py` samler prosjektstatus og ruter GitHub-hendelser. Hold listen lik GitHub-installasjonen. Porteføljen, spørringene, CI-webhookene og team-oppslagene er avgrenset til de fem oppførte repoene. Hent `team(project="birgerlie/CNE")` fra MCP og bruk `inbox` med samme prosjektnavn. Ukjent eller ufullstendig CI krever ny kontroll. GitHub-appen trenger lesetilgang til Checks, Commit statuses og Actions for CI. Aktiver Check run, Status og Workflow run. Den henter statuser ved innlogging. Velg Oppdater fra GitHub ved ny head, omkjøringer eller manglende hendelser. En feilet sjekk lager et deduplisert undersøkelsesspørsmål, ikke en automatisk kodeendring. Status på hovedgrenen omfatter også deploysignaler. Rapportene er ikke en godkjenning for merge.

## Codex og Claude på Railway

Velg repo, rolle, tema og leverandør på forsiden. I forumet kan du invitere samme rolle fra hver leverandør. Hver bestilling går til én leverandør. Samme repo og rolle kan ha ett aktivt oppdrag per leverandør. Svar viser hvem som utførte oppdraget. Sjekk både tilgang, ferdigstatus og selve svaret.

Tabellen `codex_jobs` beholder navnet av hensyn til eksisterende data og pilotintegrasjoner. Kolonnen `provider` styrer fordeling og kvittering. Eldre rader, automatiske analyser og pilotvurderinger bruker fortsatt Codex. En køplass bytter aldri leverandør automatisk. Før tilbakeføring til eldre serverkode må Claude-køen være tom og Claude-kjøreren stoppet.

### Testbibliotek

Velg **Testbibliotek** på forsiden. Velg CF-v1 for den opprinnelige serien. En enkelt serie med low, medium eller high sender 15 oppdrag. Alle nivåer sender 45. Bruk dette for å sammenligne Opus, Fable og Astra på identiske syntetiske oppgaver. Kjøringene bruker abonnementskvote. Ingen serie starter automatisk.

[Oppgavetekster](runner/suite_v1.py) · [Poengregler](benchmarks/grading.py) · [Tester og referansesvar](test_benchmarks.py)

| Oppgave | Hva får poeng? |
| --- | --- |
| SQL | Ti datasett med blant annet nye forsøk, lik rang og tomme prosjekter. Kun lesing i separat prosess mot en syntetisk minnedatabase. |
| Python-gjennomgang | Ti klassifiseringer og fem mulige feil vist med ett felles moteksempel. |
| Testdesign | Antall av ti prisfeil som avsløres med inntil seks korrekte testvektorer. |
| Feilsøking i kø | 16 tildelinger, ti kvitteringer og sluttkø etter tidsavbrudd. |
| Refaktorering | Gyldig rekkefølge kreves. Ett poeng for gyldighet, ett for korrekt oppgitt pris og åtte terskler ned til optimal kostnad 17. |

Hver oppgave gir 0–100 poeng. Ugyldig svarformat gir 0. Tekniske feil, ulik oppgavetekst, avvikende modell eller manglende målinger utelater hele oppgaven fra sammenligningen. Se detaljer for enkeltsvar. Inn og ut summeres uten dobbelttelling av cache eller resonnering. Tid er summen av målt kjørertid uten kø. Samme nivånavn kan gi ulik beregningsinnsats hos leverandørene.

Kjørerne godtar bare kjente oppgaver fra samme versjon og sender ingen tidligere svar, prosjekthistorikk eller fasit til modellene. Vanlige oppdrag får prioritet. Resultatene inngår i samlet forbruk og holdes utenfor innboks og rollevalg basert på nyttevurderinger. Stopp avslutter ventende prøver. Påbegynte forsøk får gå ferdig. Visningen viser de tre siste seriene.

#### P1-v1 · endring av eksisterende kode

P1-v1 har tre syntetiske oppgaver med eksisterende kode eller kontrakter i teksten. Modellene får ingen verktøy eller arbeidskopi. Hvert nivå (low, medium, high) koster 27 kjøringer, alle nivåer 81. Hver kombinasjon av oppgave, modell og nivå kjøres tre ganger i nye prosesser. Rekkefølgen roteres. Fast er av, og cache kan gjenbrukes av leverandøren. Testserier endrer ingen rolleprofiler. Komplette målinger kan brukes ved neste automatiske modellvalg.

| Oppgave | Vurdering |
| --- | --- |
| Ny funksjon i SQL-rapport | 20 datasett, 5 poeng per korrekt resultat med gamle og nye kolonner, typer og sortering. |
| Refaktorering av køregler | 80 poeng fordelt på 256 tilstander. Kun ved full ekvivalens gis 10 for høyst 13 regler og inntil 10 for tester som oppdager slettede regler. Råpoeng for testdekning avrundes til nærmeste heltall av 32. |
| Arkitektur og SOLID | 27 like vekter. Ni eksakte grensesnitt, korrekt kostnad, ni kostnadsgrenser ned til verifisert minimum 49, modulplassering, navn og seks adaptertilfeller. Kostnadspoeng krever gyldige bindinger. |

Spenn er gjennomsnittlig forskjell mellom høyeste og laveste poengsum over tre forsøk per oppgave. Null betyr lik poengsum, også ved tre like feil. Tabellen viser i tillegg hvor mange oppgaver som fikk 100 i alle tre forsøkene. Tid, input og output summeres over alle inkluderte forsøk. Teknisk mangelfulle forsøk tar hele oppgaven ut av sammenligningen på tvers av alle nivåer og modeller. Et feil svar teller fortsatt. Tre forsøk er en indikasjon på variasjon, ikke grunnlag for en generell rangering.

[Oppgavetekster](runner/suite_p1.py) · [Poengregler](benchmarks/p1.py) · [SQL-data](benchmarks/sql_fixture.py) · [Fasit og tester](test_benchmarks_p1.py)

Ved endring av oppgaver eller fasit, opprett en ny versjon. Kjør `uv run --locked python -m unittest -v test_benchmarks test_benchmarks_p1` lokalt uten modellkall. Rull ut kjørere og nettapp fra samme revisjon med registeret `runner/suites.py` og begge oppgavesettene. Signaturen må stemme før start. Ved feil stopper eier ventende prøver og lar aktive forsøk fullføre før eventuell tilbakeføring av alle tre tjenester. Den nye kolonnen `trial` er bakoverkompatibel og gir gamle rader forsøk nummer 1.

### Modellvalg og forbruk

Åpne **Modellvalg og forbruk** på forsiden. Velg repo, én rolle og modell. Valgene bygger på en godkjent liste og siste livstegn fra kjørerne. Modellkatalogen fornyes hvert kvarter. Tilgang kan fortsatt stoppe på kvote eller abonnementsvilkår. Eksisterende køplasser og piloter beholder sine tidligere valg.

- **Etter oppgave og rolle** bruker høyt nivå ved blant annet migrering, samtidig skriving og tilgangskontroll. Enkle navneendringer får lavt nivå. Ellers avgjør rollen. Manuelt nivå har prioritet. Reglene er nøkkelordbaserte og står i [modellpolicyen](model_management.py).
- **Rolleprofil** velger Opus for blant annet arkitektur og backend, Fable for produkt og design og Astra for blant annet QA. Dette er startverdier. Fast på Astra er et eget valg som kan bruke mer kvote. Max gir høyeste individuelle innsats. Automatisk delegering er deaktivert.
- **Dobbeltvurdering** bruker rollemodellen og en annen leverandør. **Sammenlign alle tre** bruker samme nivå, rollekort og tekst uten tidligere svar. Oppgi hele oppgaven på inntil 500 tegn. Kjørerne sammenligner ingen kode på disk. Svar med samme gruppe-ID får en kontroll av teksten som ble sendt til CLI-ene. Leverandørenes egne systeminstruksjoner og tokenisering varierer.
- Gi hvert svar en nyttevurdering fra 1 til 5. **Historikk** velger høyeste gjennomsnitt etter minst tre fullt vurderte grupper med identisk tekst innad i hver gruppe, samme prosjekt, rolle, nivå og modellversjoner. Ved likhet eller manglende data gjelder rolleprofilen.

Input inkluderer både cachetreff og eventuell innskriving i cache. Output inkluderer eventuelle resonneringstokens. Disse delmengdene skal ikke legges til en gang til. Oversikten summerer oppdrag med rapportert forbruk. Manglende data betyr ukjent. Klientens eget USD-estimat vises separat der det finnes. Codex oppgir ikke alltid modellversjonen i JSON. Da vises den eksplisitte CLI-versjonen med egen merking. Varigheten utelater ventetid i køen.

Ved endring av [modellregisteret](runner/model_runtime.py) må begge kjørerne og nettappen få samme fil. Codex-tjenesten forventer en arkivrot med underkatalogen `runner/`. Claude bruker `./runner/deploy-claude.sh`. Behold produksjonsvolumene ved oppgradering.

#### Automatisk valg av modell og resonneringsnivå

**Automatisk · modell og nivå** er forhåndsvalgt for nye oppdrag i eierens to skjemaer når en kjører tilbyr et ordinært nivå. Åpne **Modellvalg og forbruk → Forhåndsvis automatisk valg**, velg rolle eller team og trykk **Vis anbefaling**. Ingen oppdrag startes. Siste forhåndsvisning vises øverst i to minutter. Kun prosjektnavn og strukturerte anbefalinger eller en statusmelding lagres midlertidig, uten oppgavetekst. Innsending beregner valget på nytt. Begrunnelsen lagres i oppdragets `reason`. Åpne det i oppdragslisten for å se hvilke målinger eller hvilken reserve som ble brukt.

1. [Velgeren](model_selection.py) gjenkjenner oppgavetyper på norsk og engelsk. For tekniske roller sjekkes kodegjennomgang, testdesign, feilsøking, arkitektur, refaktorering og SQL i den rekkefølgen. Første treff velger én relevant oppgave. Arkitekt, refaktoreringsansvarlig, QA og kodegransker kan bruke sin fagoppgave ved manglende treff. Små tekstendringer og roller uten en relevant prøve starter med rolleprofilen.
2. Kun nivåene low, medium og high som er meldt tilgjengelige de siste to minuttene, kan velges. Risikotreff, sikkerhet og lansering krever high. Arkitekt, principal og database krever minst medium med unntak for små tekstendringer. Risiko går foran enkle endringer.
3. [Testbiblioteket](benchmarks/library.py) ser etter de tre nyeste gyldige seriene blant inntil tolv med alle modeller og nivåer for denne oppgaven. Det kreves minst tre forsøk per kombinasjon med riktig tekstsignatur, leverandør, modellversjon, målinger og prisgrunnlag. Alle modellene må ha fått samme prøve. P1-v1 trenger én full serie. CF-v1 trenger tre. Disse målingene danner utgangspunktet for alle prosjekter. Velgeren leser aldri svartekst.
4. Modell og nivå må ha minst 95 poeng i snitt, full pott på minst to tredeler av forsøkene og være innenfor to poeng av høyeste kvalifiserte snitt. Velgeren rangerer disse etter tabellen under. Ved likhet prioriteres rolleprofilen og dens nivå.
5. [Læring fra oppdrag](#læring-fra-oppdrag) kan endre valget innenfor de kvalifiserte alternativene. Uten tilstrekkelige data fra tester eller prosjektet brukes rolleprofilen og nærmeste tilgjengelige nivå innenfor minstekravet. Finnes ingen trygg kombinasjon, får eieren en melding. Ingen oppdrag i den forespørselen legges da i køen.

| Kriterium | Vekt | Beregning på skala 0–100 |
| --- | ---: | --- |
| Kvalitet | 45 % | Gjennomsnittlig poengsum |
| Stabilitet | 25 % | Gjennomsnittet av prosent fulltreff og 100 minus spennet mellom beste og svakeste forsøk |
| Tid | 15 % | 100 ganger korteste snittid delt på kandidatens snittid, uten kø |
| Kostnad | 15 % | 100 ganger laveste USD per fulltreff delt på kandidatens USD per fulltreff |

Dette er startverdier for beslutningsregelen. Testene måler små, syntetiske oppgaver. Valgpoeng er en relativ rangering og sier ikke hvor sannsynlig det er at et reelt oppdrag lykkes.

Ruten `model/auto/auto` velger separat for hver rolle i teamet eller brukerinnsiktsgruppen. Den bestiller aldri Fast, xhigh, max eller betalt API som reserve. Eksplisitte modeller, nivåer, sammenligninger, leverandørvalg og eksisterende `auto` for Codex har uendret betydning. GitHub-utløsere og pilotvurderinger er fortsatt knyttet til Codex. Valget låses ved kølegging.

Ved uventede valg kan eieren straks bruke manuell modell eller rolleprofil. Nettappen kan tilbakeføres alene. Forhåndsvisningen bruker en egen tabell med høyst én rad, som eldre versjoner ignorerer. Kjørepakker og pågående oppdrag er uendret. [Testene](test_model_selection.py) bruker syntetiske målinger.

#### Læring fra oppdrag

Åpne **Modellvalg og forbruk → Læring fra oppdrag**. Finn et av de 12 siste vanlige enkeltoppdragene og vurder svaret etter at du har prøvd det. Du kan endre karakteren eller velge **Fjern vurdering**. **Forhåndsvis automatisk valg** viser hvordan erfaringene påvirker neste oppdrag. Oppdrag som allerede er lagt i kø, beholder modell, nivå og begrunnelse.

| Karakter | Erfaring med svaret |
| --- | --- |
| 1 | Kunne ikke brukes |
| 2 | Krevde mye omarbeiding |
| 3 | Krevde noe omarbeiding |
| 4 | Kunne brukes med små justeringer |
| 5 | Kunne brukes direkte |

[Erfaringsgrunnlaget](model_learning.py) beregnes på nytt fra køen. Bare eierens karakter gir informasjon om nytte. Kjøreren måler tid og tokenbruk. En teknisk fullføring, en grønn CI-sjekk eller modellens egen vurdering gir ingen karakter. En karakter på 4 eller 5 betyr at svaret var nyttig for eieren. Det sier ingenting om en endring er godkjent eller satt i produksjon.

- **Avgrensning.** Samme prosjekt, fagrolle, oppgavetype, risiko, modellversjon og resonneringsnivå. Oppgavetypen bestemmes med gjeldende regler for både gamle og nye oppdrag. For hver kombinasjon brukes de 20 siste ulike vurderte enkeltoppdragene startet de siste 90 dagene. Ved lik tekstsignatur eller lik oppgavebeskrivelse etter normalisering av mellomrom og bokstaver teller det nyeste vurderte oppdraget. Tom beskrivelse bruker tekstsignaturen alene.
- **Kilder.** Både manuelle og automatiske modellvalg på abonnement teller. Bare fullførte enkeltoppdrag med kjent modellversjon og ordinært nivå inngår. Tester, sammenligninger, Fast, API, tekniske feil og eldre oppdrag uten modellversjon holdes utenfor. **Historikk** bruker fortsatt de separate sammenligningsgruppene. Læringen kaller ingen ekstra modeller og lagrer ingen kopi av oppgaven eller svaret.
- **Minstekrav.** Fra tre ulike vurderte oppdrag per kombinasjon nedprioriteres alternativer med snitt under 4 eller færre enn to tredeler nyttige svar. Hvis alle aktuelle valg har lav nytte, beholdes utgangspunktet med en advarsel. Manglende pris eller tid hindrer opprykk. Svake vurderinger teller fortsatt.
- **Valg.** Uten tilstrekkelig testgrunnlag kan et godt vurdert alternativ erstatte rolleprofilen. Når det finnes en testvinner, må den selv ha nok lokale vurderinger før den kan erstattes. Bare alternativer som har bestått samme kvalitetskrav kan overta. Hvis alle målte alternativer stryker, beholdes rolleprofilen eller tilgjengelig reserve. Krav til minste nivå og tilgjengelighet gjelder alltid.
- **Rangering.** Blant godkjente lokale alternativer innenfor 0,25 av beste nyttesnitt brukes vektene over. Karakter og spenn ganges med 20. Andel nyttige svar erstatter andel fulltreff. Estimert USD per nyttig svar er kostnaden for alle de vurderte oppdragene i utvalget delt på antall nyttige svar. Null nyttige svar gir ukjent stykkpris.

**Eksempel.** Astra low vinner refaktoreringstesten. For backend i ett prosjekt har Astra low fått 4, 4 og 4. Opus medium har fått 5, 5 og 5 og er innenfor testens kvalitetskrav. Med komplette målinger velges Opus medium i det prosjektet. Et annet prosjekt uten egne vurderinger beholder Astra low. Dette er et konstruert eksempel. Ulike reelle oppdrag kan ha ulik vanskelighetsgrad, og frivillige karakterer kan gi et skjevt utvalg.

Kontroller effekten i [testene](test_model_learning.py) og [eierflyten](test_web.py). Bruk manuelt valg ved uventet oppførsel. Læringen krever ingen skjemamigrering eller ny kjører. Forrige nettapp kan fortsatt lese forhåndsvisningen og ser bort fra de nye erfaringsdataene. Karakterene ligger i det eksisterende feltet `codex_jobs.rating`.

#### Kostnad per oppdrag og per vellykket resultat

**Modellvalg og forbruk** viser estimert sum, snitt per oppdrag, prisdekning og datert prisliste. **Testbibliotek** bruker samme beregning for hver kombinasjon av modell og resonneringsnivå. Åpne et svar for å se fordelingen.

- **USD per oppdrag** er summen for alle sammenlignbare forsøk delt på antall forsøk.
- **USD per vellykket resultat** bruker den samme summen, inkludert svar som fikk delpoeng eller null. Del på antall svar med 100 poeng. Ved null fulltreff er verdien ukjent. Hvis ni forsøk koster USD 0,36 og seks får full pott, blir snittet USD 0,04 per forsøk og USD 0,06 per fulltreff.
- Bare komplette oppgaver inngår i benchmark-tabellen, på samme grunnlag som kvalitet. Et manglende prisgrunnlag skjuler kostnaden for hele gruppen, uten å fjerne kvalitetstallene. Øvrige målte kjøringer inngår i den samlede forbruksoversikten. Ingen eierkarakterer brukes til å definere fulltreff.

[Prismodellen](model_costs.py) velger siste registrerte pris på oppdragets startdato i UTC, med opprettelsesdato som reserve. Den første listen dekker fra 25. desember 2026. Legg til en ny datert liste ved prisendringer og bevar tidligere satser. Ingen historiske målinger endres. Beregningen bruker standard API-priser fra [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing) og [OpenAI](https://developers.openai.com/api/docs/models/gpt-6.3-astra). Abonnementsbetaling, kreditter, rabatter og gjenstående kvote kan ikke utledes av disse estimatene.

Vi trekker både cachetreff og skriving fra input før vanlig input prises. Deretter legger vi til de to cachepostene og output til egne satser. Ved skriving forutsettes én time for Claude og 30 minutter for Astra. Kjørerne registrerer ingen egen levetid. For Astra antar vi én kontekst per oppdrag, bruker lang kontekst over 272 000 inputtokens og dobler satsene når Fast er valgt. Modellvalget påvirkes ikke av beregningen.

Oppdater en arkivert CF-v1- eller P1-v1-rapport lokalt uten nye modellkall. Bruk en egen utfil for å bevare originalen.

```sh
uv run --locked python -m benchmarks.report < resultater.json > med-priser.json
uv run --locked python -m benchmarks.report --csv < resultater.json > kostnader.csv
```

JSON inneholder de opprinnelige svarene og målingene, med `pricing` per kjøring, `summary` per modell og nivå og `by_exercise` per oppgave. CSV viser gruppetallene. Ved avvik etter en oppdatering kan nettappen tilbakeføres alene. Ingen databaseskjemaer eller kjørere må migreres.

### Claude

Bruk et eget privat volum på `/claude`. Sett en separat tilfeldig nøkkel på minst 32 tegn som `CLAUDE_RUNNER_KEY` i nettappen og `RUNNER_KEY` på claude-runner. Den må være forskjellig fra Codex-nøkkelen. Send aldri disse nøklene til modellen. Kjør `./runner/deploy-claude.sh` fra en gjennomgått revisjon med Railway CLI koblet til riktig prosjekt. Skriptet laster bare opp Dockerfile, rollepakken og de to kjørerfilene.

Logg inn via `railway ssh -s claude-runner -- claude auth login --claudeai`. Bruk Claude-abonnementet og fullfør bekreftelsen i egen terminal. Logg ut med `railway ssh -s claude-runner -- claude auth logout`. Claude kjører i en midlertidig mappe uten verktøy, MCP eller lagret samtale. Oppdrag kan inneholde privat prosjektkontekst. Velg bare leverandører som kan behandle prosjektets data.

### Codex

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


## Lisens

Code Factory er lisensiert under [Apache License 2.0](LICENSE) (`Apache-2.0`). Tredjepartsavhengigheter har egne lisenser.
