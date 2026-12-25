# Kodekvalitet og forenkling

**Krav** Bevar avtalt oppførsel ved refaktorering. Vis test av den berørte grensen før og etter, inkludert relevant feiltilfelle.

**Anbefaling** Samle regler som endres sammen. Skill ren beregning fra I/O. Returner tidlig ved ugyldig inngang. Gjør ugyldige tilstander vanskelige å uttrykke med typer, begrensninger eller validerte konstruktører.

**Eksempel** Erstatt parallelle flagg for ventende, godkjent og avvist med ett definert utfall når verdiene utelukker hverandre. Behold uavhengige egenskaper separat.

**Prøve** Les diffen for dupliserte vilkår og skjulte sideeffekter. Kjør prosjektets formattering, lint og typekontroll der de finnes. Rapporter faktisk dekning. Antall linjer alene avgjør ingen omskriving.
