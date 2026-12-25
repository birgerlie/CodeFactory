# API- og MCP-kontrakter

**Krav** Beskriv inngang, svar, feil, tilgang og sideeffekter. Bevar kjente klienter eller avtal migrering. Skill ukjent resultat fra et bekreftet tomt svar.

**Anbefaling** Bruk ressursnavn i HTTP, eksplisitte verb for handlinger og navngitte MCP-parametere. Definer datoformat, tidsenhet, nullverdier og stabil sortering ved paginering. Dokumenter hva en gjentatt forespørsel gjør.

**Eksempel** Ved timeout fra GitHub skal svaret angi ukjent CI-status. En tom liste over feil kan feilaktig tolkes som bestått.

**Prøve** Kjør kontraktstest med gammel klient og ny produsent, deretter motsatt ved blandet utrulling. Prøv manglende felt og ugyldig ID. En intern funksjon med én kjent kaller kan endres atomisk med kalleren.
