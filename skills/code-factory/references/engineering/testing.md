# Test og verifisering

**Krav** Knytt hvert berørt akseptansekriterium til forventet resultat, faktisk observasjon og testet revisjon. Oppgi hva som er manuelt, simulert eller uprøvd. Bruk syntetiske data.

**Anbefaling** Reproduser feil med en sviktende test før retting. Test domeneregler lokalt, lagring med reell testdatabase, adaptere mot kontrakt og kritiske brukerreiser gjennom faktisk grensesnitt.

**Eksempel** En mal kan ha gyldig format og feil kilde. Bestill aktive piloter. Prøv både pilotdata og CI-data med samme tittel. Kontroller hvilke rader brukeren ser.

**Prøve** Endre bevisst én forutsetning i en isolert test. Testen må kunne skille riktig fra feil. Ved ren tekstendring kan lenkekontroll og lesetest holde. En bestått teknisk test avgjør ikke målt brukerverdi.
