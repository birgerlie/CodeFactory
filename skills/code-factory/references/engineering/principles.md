# Utviklingsprinsipper

**Anbefaling · SOLID** Bruk ved endring av ansvar, implementasjon eller grensesnitt.

- **S · Single Responsibility** Finn hvem som eier regelen. En endring av knappetekst bør ikke berøre aktiveringsreglene.
- **O · Open/Closed** Når flere leverandører varierer på samme måte, legg neste variant bak den eksisterende kontrakten.
- **L · Liskov Substitution** Kjør samme kontraktstest for alle varianter, også ved tomt svar, tidsavbrudd og gjentakelse.
- **I · Interface Segregation** Gi statusleseren et lesekall. Den trenger ingen operasjon for å aktivere eller slette.
- **D · Dependency Inversion** La domenet definere hva det trenger. Send inn klokke eller statusleser ved yttergrensen. En funksjon kan være nok.

**Råd** Bruk DRY på delte regler. KISS og YAGNI taler for å beholde to like uttrykk når de endres av ulike grunner. Foretrekk komposisjon fremfor arv. La kalleren spørre om en beslutning fremfor å traversere interne objekter (Law of Demeter).

**Prøve** Bytt leverandør eller flytt en frist i en test. Hvor mange uvedkommende moduler må endres? Behold en enkel lokal funksjon når variasjonen er hypotetisk.
