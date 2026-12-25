# Arkitekturgjennomgang

1. Avgrens revisjon, brukerreise, eier og hva som er utelatt. Les [standardene](index.md) og prosjektets arkitekturbeslutninger.
2. Følg én handling fra inngang via regel og lagring til synlig effekt. Kartlegg avhengigheter, inkludert lokale importer. Skill direkte sykluser fra indirekte koblinger.
3. Vurder alle ti fagområder. Se etter delt regel, uklart navn, avhengighet i feil retning og utestet kontrakt. Vis også hva som bør bevares.
4. Kjør relevante tester med syntetiske data. Gjør én antakelse falsk og sjekk om testen reagerer. Merk observasjon, risiko og ukjent separat.
5. Ranger etter skade og sannsynlighet. Oppgi fil og linje, regel, utløsende vilkår, konsekvens, minste tiltak, motargument og avgjørende test. Skill kravbrudd fra forbedringsforslag.
6. Velg én ting å fullføre, én å forenkle og én å parkere. Oppgi restusikkerhet og hvordan neste gjennomgang kan måle endringen. Ren gjennomgang endrer ingen produktkode.
