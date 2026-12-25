# Modulgrenser og avhengigheter

**Krav** Navngi eieren av regelen som endres. Hold nye sirkulære avhengigheter ute. Lokale importer teller også. En domeneregel skal kunne testes uten nettverk og webserver.

**Anbefaling** Start samlet med én modul per sammenhengende ansvarsområde. La HTTP og MCP kalle samme brukstilfelle. La applikasjonen styre transaksjonen og koble inn adaptere ved oppstart. Bruk domenets språk innen hver grense. Skjul rekkefølge, sjekker og lagring bak et lite grensesnitt med beskrevet feiloppførsel (deep module).

**Eksempel** To innganger som selv sjekker pilotfrist og setter status kan komme ut av takt. La begge bruke én operasjon som kontrollerer fristen og returnerer et definert utfall. Behold separate regler for ulike pilottyper.

**Råd** Bruk porter og adaptere ved utskiftbare tjenester. Vurder hendelser ved tidsmessig frikobling, egne tjenester ved dokumentert behov for isolasjon eller uavhengig deploy og CQRS ved vesentlig ulike lese- og skrivekrav.

**Prøve** Tegn avhengighetene og test begge inngangene ved nøyaktig utløpstid. Sammenlign med lokal forenkling. Dokumenter kostbare grensevalg i en arkitekturbeslutning.
