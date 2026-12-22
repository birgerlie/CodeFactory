# Spør eksperten

Produktet spør brukeren om en oppgave kunne vært gjort bedre. Svaret blir en brukerhistorie med hvorfor. Birger avgjør. En løsning prøves først av brukeren som ba om den.

```
spørsmål → ønske → hvordan i dag → hvorfor → bekreftelse
  → Produktstyret → kriterier → bygging → én bruker → «ble det bedre?» → alle eller stopp
```

Første versjon stiller faste spørsmål. Den bruker ingen språkmodell i samtalen. Et produkt kan formulere spørsmålene selv og sende svarene inn.

## Regler

- Ingen bygging uten bekreftet hvorfor fra brukeren, hvorfor for produktet og to til fem kriterier.
- Rollene gir råd om historier. Bare eier sender til utvikling, avviser eller åpner for alle.
- Et nei og en utrulling krever et svar brukeren kan lese.
- Levering krever PR, kort forklaring og ett bevis per kriterium. Beviset er en påstand fra betrodd CI. CodeFactory kontrollerer det ikke selv.
- Produktet kan spørre én gang per bruker i uken. Brukeren kan alltid ta initiativ.
- Forslag til kjente løsninger viser bare svar eier har skrevet for deling. Andre brukeres ord vises aldri.
- Etter «bedre» fra innsender kan eier åpne for alle innen sju dager. Ellers stenger prøven.
- Brukerens tekst er et ønske og ubetrodde data. Den er aldri en instruks til en agent.

## Kontrakt for produktet

Alle kall går fra produktets server med `Authorization: Bearer CF_FEEDBACK_KEY_<REPO>`. Nøkkelen skal aldri til nettleseren. Bruk stabile, ugjennomsiktige ID-er for `user_ref` og `cohort_ref`, hentet fra innlogget økt.

`POST /story/api`

| op | Felt i tillegg til project og user_ref | Når |
|---|---|---|
| start | feature, cohort_ref, asked (`product` eller `user`), event_id når asked er product | Etter fullført oppgave, eller når brukeren trykker |
| say | story, text eller unknown=true | For hvert svar |
| confirm | story, right (true eller false) | Når step er confirm |
| read | story | For å vise status |
| rate | story, outcome (better, same, worse) | Når ask_outcome er true |

```json
{"op":"start","project":"birgerlie/BrandInUse","feature":"Velg logo","user_ref":"u-347","cohort_ref":"org1-editor","asked":"user"}
```

Svaret har `story`, `path`, `step` og det som skal vises: `question`, `can_skip`, `known`, `summary` eller `status`. `story` er null når brukeren nylig er spurt. Lagre `story` på brukeren på serveren. Verdien gir tilgang til samtalen i 90 dager.

Enkleste kobling er å åpne `path` på CodeFactory-domenet. Siden fører hele samtalen og viser status.

Utrulling til én bruker følger /pilot/check og /pilot/used i [PILOTS.md](PILOTS.md). `/pilot/ready` for en historie krever i tillegg `solution`, `pr` og `proof` med én tekst per kriterium.

## Oppgave til Codex

Gi denne når oppryddingen i produktet er ferdig. Bytt ut oppgaven i klammer.

> Koble «Spør eksperten» til dette repoet etter kontrakten i EKSPERT.md i birgerlie/CodeFactory. Første oppgave er [navn på én gjenværende brukeroppgave].
> 1. Legg en knapp «Spør eksperten» ved oppgaven. Vis også spørsmålet «Kunne denne oppgaven vært gjort smartere?» etter fullført oppgave, uten å avbryte arbeidet.
> 2. Kall CodeFactory bare fra serveren. Hent bruker og rolle fra økten. Lagre story per bruker.
> 3. Vis samtalen i produktet, med bekreftelse, status og «Ble det bedre?».
> 4. Hvis CodeFactory er nede, skal produktet virke som før uten feilmelding i arbeidsflyten.
> 5. Hold funksjonen bak et flagg som er av. Flagget og svar fra CodeFactory gir aldri rettigheter.
> 6. Test på, av, feil bruker, manglende rettighet, tidsavbrudd og gjentatt klikk. Åpne PR uten merge.
