# Innspill og utrulling

CodeFactory spør etter fullført tavleoppgave. Det er én eierkonto i dette produktet. En pilot med tre andre krever et produkt med flere brukere. Ingen simulerte deltakere i produksjon.

## Tilkobling per produkt

Bruk JSON over HTTPS mellom tjenestene. Sett `CF_FEEDBACK_KEY_CNE` og separat `CF_BUILD_KEY_CNE` i CodeFactory for eksempelvis CNE. Bruk minst 32 tilfeldige tegn per nøkkel. Erstatt suffikset med reponavnet i store bokstaver. Send den aktuelle nøkkelen som Bearer. Bare betrodd CI får byggnøkkelen. Ingen nøkler i klienten.

Produktets server kontrollerer alltid rettigheter først, også ved bred utrulling. Hent stabil ugjennomsiktig bruker-ID fra innlogget økt. Velg én sammenligning per funksjon, enten rolle eller profil i hierarkiet. Lag en stabil kohort-ID på serveren fra organisasjon, hierarkinivå og valgt rolle eller profil. Bruk aldri nettleserens egne påstander om identitet eller rolle. Unngå persondata. Bruk samme ID-er ved alle kall.

1. Etter bruk, send `POST /ask/offer` med eksempeldataene under. Vis eventuell relativ `path` som frivillig lenke bare i riktig økt. Lenken er hemmelig, gyldig én gang i 48 timer. Ingen ny invitasjon til samme bruker i samme produkt på sju dager.
2. Svar blir en sak i /requests. Med automatikk aktivert og tre ledige jobber av fem per UTC-døgn vurderer feedback, research og product uavhengig. Ellers kan eier be om vurdering når runneren er tilkoblet. Enstemmig lavrisikoanbefaling gir enten avslag eller oppdrag via MCP-verktøyet `build_queue`. Uenighet går til eier. Teamet må levere kode gjennom produktets egen utviklingsflyt. Køen har ingen skrivetilgang til GitHub.
3. Etter testet og installert kandidat bak avslått flagg sender betrodd CI `POST /pilot/ready` med byggnøkkelen og eksempel 2. Bruk faktisk saksnummer og full commit-SHA. Dette er en attestasjon fra CI. CodeFactory verifiserer ikke jobbloggen selv.
4. Bytt ut event_id i første eksempel med version fra installert bygg. Send `POST /pilot/check` med feedbacknøkkelen ved behov. Kun eksplisitt enabled=true gir ny løsning. Bruk gammel løsning ved feil eller tidsavbrudd. Ikke mellomlagre på tvers av økter. Behold attempt fra svaret. Kallet reserverer en plass, det teller ikke som bruk.
5. Ved faktisk utført handling, send samme felt pluss attempt til `POST /pilot/used`. Etter frivillig svar send også outcome (better, same eller worse) til `POST /pilot/feedback`. Kun ett svar per deltaker. Etter innsenders positive svar får de første tre andre i samme kohort plass. Ingen utskifting ved taushet. Hver fase har sju dager, inkludert styrets avgjørelse i gruppefasen. Uendret eller verre stopper forsøket. Alle fire må bekrefte bedring før eier kan åpne versjonen for alle ordinært autoriserte brukere. Stans i /requests slår av flagget ved neste sjekk.

```json
{"project":"birgerlie/CNE","feature":"catalog","user_ref":"u-347","cohort_ref":"org1-level2-editor","event_id":"save-238"}
```

```json
{"project":"birgerlie/CNE","feature":"catalog","request_id":12,"version":"0123456789abcdef0123456789abcdef01234567","ci":true,"review":true,"isolated":true,"rollback":true}
```

Kjør `uv run --locked python -m unittest test_requestflow test_pilotgate test_outreach test_cycle` lokalt med midlertidige testdata.

## Automatisk levering i CodeFactory

Den første interne piloten gjelder beslutningslisten. Bygget kobles til forespørsel og oppgave i pilot_release.json. Utvikleren leverer kode, tester og manifest i repoet. Arbeidsflyten kjører på main. Railway bygger fra samme gren. Etter bestått verify henter en separat jobb et kortlivet GitHub OIDC-bevis uten hemmelig deploy-nøkkel eller skrivetilgang til repoet. Kun rett repo, arbeidsflyt, hendelse og aktiv Railway-revisjon kan åpne den innmeldte piloten. Forsøket har ingen generell rett til å skrive kode eller slå sammen PR-er.

Ved senere grønne bygg beholdes samme forsøk og opprinnelig frist hvis pilotfilene er uendret. Endret pilotkode krever ny vurdering og sak. En stanset pilot starter ikke igjen ved omlevering. Kontroller aktiv status i Produktstyret. Stans der slår av visning og direktelenker neste gang de åpnes. Tidligere beslutninger beholdes.

Mål åpning fra forsiden ved brukerstyrt navigasjon i samme origin, eller når eier sender inn en vurdering eller beslutning etter å ha åpnet saken. En sidevisning av forsiden alene teller ikke. Egen vurdering av forbedring lagres separat. Den eneste eierkontoen kan ikke fylle tre plasser i gruppefasen.

## Automatisk utvikling av oversikter

Velg **Foreslå en ny oversikt** på forsiden og velg datakilde. Den lokale utvikleren og serveren sammenligner malen med valget før innlevering. Serveren kontrollerer den også ved aktivering. Eldre uferdige bestillinger uten kilde går til avklaring. Bestill på nytt med valgt kilde. Lever oppdatert `devworker.py`, `viewspec.py` og rollepakken sammen med serverendringen.

Hvert byggekriterium har ID, rolle og tekst i `build_queue` under `acceptance_criteria`. En lang oppgave kan vise bare referansene i hendelsesloggen. Eldre vurderinger uten separat kriterium er merket `legacy` ved ny opprettelse av oppgaven. Historisk avkortet tekst kan ikke rekonstrueres.

Kun innlogget eier kan bestille. Denne køen er separat fra eksterne spørreskjemaer. En bestilling reserverer fem kjøringer innenfor den delte dagsgrensen ved første ledige UTC-døgn. Tre roller vurderer nytte og risiko hver for seg. Bare enstemmig bygg med lav risiko går til utvikling. Ved tvil eller teknisk stopp kan eier velge manuell oppfølging i Produktstyret.

Den lokale tjenesten no.codefactory.pilot ser etter nye bestillinger hvert 75. sekund mens Mac-en er på og brukeren er innlogget. Den bruker lokal ChatGPT-innlogging i Codex og GitHub CLI. Railway har en separat nøkkel CF_DEV_KEY til denne køen. Ingen lokal tilgang deles med modellen. Modellen får kun rollekort, feltkontrakt, bestilling og relevante vurderinger. Den har ingen verktøy. Den uavhengige kontrollen vurderer ferdig kildekode.

Kun en ny candidate.xml på en egen gren cf-pilot/nummer kan leveres. Den begrensede malmotoren støtter grupper og rader med interne data fra standup, aktive piloter eller feil i CI. Malen er privat i repoet, men kan leses av alle med repotilgang. Hemmeligheter skal aldri inngå i brukerinnspill. CI tester grenen og bekrefter eksakt innhold, gren og commit til Railway. En feil eller manglende godkjenning innen 30 minutter gir eieravklaring. Ingen automatisk merge. Agenten gjør ingen endringer i andre repoer.

Etter levering kan innsender åpne visningen på forsiden og gi en egen vurdering. Stans i Produktstyret fjerner den ved neste oppslag. Én automatisk oversikt om gangen. Når bare eieren har tilgang kan gruppetesten ikke fullføres.

Den lokale tjenesten er lastet i gjeldende innloggingsøkt. Kjør fra CodeFactory-mappen ved behov etter ny innlogging. Filene i .pilot-worker er en separat lokal kopi av den gjennomgåtte agenten og oppdateres ikke ved git pull.

```sh
launchctl bootstrap gui/$(id -u) "$PWD/.pilot-worker/agent.plist"
launchctl print gui/$(id -u)/no.codefactory.pilot
# Stopp lokal agent
launchctl bootout gui/$(id -u)/no.codefactory.pilot
```

## Beslutningslisten · ny vurdering 25. desember 2026

Sak 3 og `task:178` erstatter forsøk 1 på ny kode. Den tidligere visningen hadde ingen registrert åpning eller vurdering. Det finnes derfor ingen førmåling av nytten. På direkte bestilling fra eieren gjennomførte Codex en egenkontroll og anbefalte ny, avgrenset utprøving. Ingen nye uavhengige rolleavstemninger er registrert.

- **Oppgave** · Finn en kjent, åpen eieravklaring eller innvending fra forsiden og åpne riktig sak med ett klikk. Personlige forespørsler om PR-gjennomgang er fortsatt utenfor. Innvending 68 beholdes åpen.
- **Måling** · Én eier og maksimalt ett svar i første fase. Registrer åpning og svar separat. Spør «Var det enklere å finne saken fra forsiden?». Første klikk og behov for hjelp må observeres separat. Ingen svar gir ukjent effekt.
- **Stopp** · Uendret eller verre stanser forsøket. Ved manglende svar stenger første fase etter sju dager. Stans manuelt i Produktstyret ved feil sak, manglende tilgangskontroll eller utilsiktet registrering av bruk.
- **Avgrensning** · Et positivt svar gjelder bare innsender. En eventuell gruppefase kan ikke fullføres med én eierkonto. Ingen simulerte svar eller bred utrulling.
