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
