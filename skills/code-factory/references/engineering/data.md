# Data og transaksjoner

**Krav** Definer eier, identitet og gyldige tilstander for varige data. Beskytt entydighet i lagringen ved konkurrerende skriv. En samlet lokal tilstandsendring skal enten fullføres eller rulles tilbake.

**Anbefaling** Bruk stabile nøkler, fremmednøkler med håndheving der det passer og eksplisitte tidsenheter. Utvid skjemaet, flytt lesere og skrivere, kontroller data og fjern gammelt felt etter kompatibilitetsperioden.

**Eksempel** Et oppslag før innsetting alene kan slippe gjennom duplikater. Bruk unik nøkkel for samme forespørsel og versjon og kontroller at en eksisterende binding tilhører riktig bruker.

**Prøve** Kjør parallell innsending med to forbindelser og avbryt etter første skriv. Test oppgradering fra et gammelt syntetisk skjema. Rene avledede lesevisninger trenger ingen egen skrivemodell.
