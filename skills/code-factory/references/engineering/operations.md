# Drift og gjenoppretting

**Krav** Beskriv stoppsignal, ansvarlig og trygg tilbakevei før utrulling. Skill deploy, eksponering og faktisk bruk. Knytt målinger til riktig versjon.

**Anbefaling** Bruk avgrensede tidsfrister og forsøk. Gjenta sideeffekter bare ved sikker idempotens. Logg korrelasjons-ID, utfall og varighet uten brukerinnhold. Observer feilrate og ventetid.

**Eksempel** Et tapt svar etter vellykket aktivering skal gi samme forsøk ved nytt kall. Et nytt forsøk må ikke forlenge pilotfristen.

**Prøve** Simuler brudd etter lagring og sjekk både antall rader og frist. En ren lesefeil kan vises som ukjent status. Vurder circuit breaker først ved gjentatte avhengighetsfeil.
