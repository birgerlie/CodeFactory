# Velg integrasjonsstrategi

Vurder alternativene mot samme brukerbehov, endringskostnad og risiko for eksisterende brukere.

1. **Reuse** når eksisterende operasjon eller komponent dekker behovet.
2. **Extend** når dagens eier kan utvides uten å endre løfter til gamle kallere.
3. **Refactor before extending** når dagens struktur tvinger frem duplisering. Lås oppførselen med en test og verifiser omleggingen separat før utvidelsen.
4. **Create new** når ansvaret er selvstendig. Navngi grensen, eieren og hvorfor eksisterende løsning ikke passer.

**Lever** Valg per berørt del, sterkeste alternativ, kompatibilitet og tilbakevei. Foretrekk minste sammenhengende endring. Ved ren refaktorering avsluttes arbeidet etter bevaringsprøven.
