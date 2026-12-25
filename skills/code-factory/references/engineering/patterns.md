# Valg av designmønster

**Råd** Vis konkret variasjon eller feil før du innfører et mønster. Foretrekk en funksjon eller tabell når den dekker tilfellet.

| Problem | Kandidat | Prøve og kostnad |
|---|---|---|
| Samme leverandørvalg i flere kall | Strategy for oppførsel, Factory for opprettelse | Bytt variant i en kontraktstest. Unngå ekstra fabrikk for én konstruktør. |
| Ulike eksterne formater | Adapter | Prøv ukjent status. Bevar feildetaljer som kalleren trenger. |
| Flere kall må alltid skje i rekkefølge | Facade og Unit of Work | Avbryt mellom to skriv. Hold eksterne kall utenfor lange transaksjoner. |
| Uklare overganger | State Machine med eksplisitt hendelse og vilkår | Prøv ulovlig overgang og gjentatt hendelse. Unngå egne klasser per status uten behov. |
| Varierende lagring eller spørringer | Repository | Test mot reell lokal lagring. Unngå én metode per SQL-setning uten felles regel. |
| Flere mottakere av én hendelse | Observer eller meldingskø | Test duplikat og forsinket levering. Hold direkte kall ved én synkron mottaker. |
| Gjentatte bakgrunnsoppdrag | Command med stabil ID | Spill av samme jobb to ganger. Oppgi hvem som eier historikken. |

**Eksempel** Erstatt spredte sjekker av status med én overgangsfunksjon dersom de uttrykker samme regel. Behold en lokal betingelse for enkel visning.
