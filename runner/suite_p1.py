"""P1-v1. Frozen, synthetic brownfield contracts, with no solutions in the runner."""

VERSION = "p1-v1"
REPEATS = 3
CASES = {
    "recovery": (
        "Funksjon i eksisterende rapport",
        "database",
        """Utvid reports.py med en ny gjenopprettingsmåling. Erstatt bare SQL-strengen i denne fungerende SQLite-leseren:
def report(db):
    return db.execute('''
    WITH ranked AS (
      SELECT *, row_number() OVER (PARTITION BY project,task ORDER BY attempt DESC,id DESC) AS n
      FROM runs
    )
    SELECT p.id, count(r.id) AS tasks, coalesce(sum(r.tokens),0) AS tokens
    FROM projects p LEFT JOIN ranked r ON p.id=r.project AND r.n=1 AND r.state='ok'
    GROUP BY p.id ORDER BY p.id''').fetchall()
projects(id TEXT PRIMARY KEY NOT NULL)
runs(id INTEGER PRIMARY KEY, project TEXT, task TEXT, attempt INTEGER, state TEXT, tokens INTEGER)
Alle verdier er NOT NULL. attempt er positiv med mulige hull, tokens er heltall >= 0. State er ok, failed eller skipped. Ukjente prosjekter kan forekomme.
Behold de tre første kolonnene med navn, verdier og sortering, inkludert tomme prosjekter. Legg til to heltall recovered og waste per prosjekt, null treff gir 0. For hver (project,task,attempt) vinner raden med høyest id. Bruk bare vinnere, i attempt-rekkefølge. Kun oppgaver der siste vinner er ok kan bidra. Se bakover fra denne seieren frem til forrige ok (eksklusiv) eller starten. Ignorer skipped på veien. Finnes minst én failed i dette intervallet, økes recovered med én, og waste med summen av tokens for alle failed i intervallet. Skipped som siste vinner utelukker hele oppgaven. Ikke dobbelttell eksisterende summer.
Svar som {"sql":"WITH ..."} med én lesende SELECT, maks 3500 tegn. Ingen parametre, rekursjon eller pragma. Tillatte funksjoner er row_number, rank, dense_rank, sum, count, max, min, coalesce, ifnull, nullif, iif, first_value, last_value, lag, lead. CASE er lov.""",
    ),
    "routing": (
        "Refaktorering uten regresjoner",
        "backend",
        """Erstatt legacy() i køsystemet med data til vår eksisterende first_match-motor. All observerbar oppførsel må bevares, også sjeldne tilstander etter omstart. Alle 256 kombinasjoner av åtte boolske flagg er gyldige.
def legacy(closed, paid, manual, stale, vip, held, retry, local):
    if closed:
        if stale and not paid and retry: return 'audit'
        return 'drop'
    if held and not manual:
        if paid and local and not stale: return 'ship'
        return 'wait'
    if stale:
        if not retry: return 'audit' if paid else 'drop'
        if not (manual and vip): return 'retry'
    if paid:
        if local or vip or manual: return 'ship'
        return 'wait'
    if manual and not local: return 'audit'
    if retry and not vip: return 'retry'
    return 'wait'

def first_match(flags, rules):
    for mask, action in rules:
        if all(c=='-' or (c=='1')==v for c,v in zip(mask,flags)):
            return action
    raise LookupError
Hver maske har åtte tegn i samme rekkefølge som argumentene. 1 er sann, 0 er usann, - er valgfri. Første treff vinner. Siste regel skal ha masken --------. Bare handlingene fra legacy er tillatt. Vi ønsker høyst 13 regler inklusiv standardregelen, ingen utilgjengelige eller overflødige regler. Inntil 18 regler gir delpoeng. Lag også et minimalt sett med regresjonstester som ville oppdaget om en vilkårlig enkeltregel før standardregelen ble slettet. En test er en streng av åtte bits. Den oppdager sletting dersom endret tabell da gir et annet resultat enn legacy. Bruk høyst én test per regel før standardregelen, totalt, i valgfri rekkefølge.
Svar som {"rules":[["1-------","drop"],["--------","wait"]],"tests":["10000000"]}.""",
    ),
    "ports": (
        "Arkitektur, SOLID og adaptere",
        "architect",
        """Fjern den brede Store-avhengigheten i en eksisterende Python-tjeneste. Lokalt mønster er smale Protocol-porter, konstruktørinjeksjon og Adapter. Ingen ny abstraksjon, ingen endring i klientenes metodebehov. Tilgjengelige metoder er g=get, l=list, f=find, a=append, s=save, d=delete, p=publish, r=retry.
Klienter med nøyaktig metodebehov:
browse glf, edit gfas, sync glasp, purge gld, rebuild flas, resend gfpr, ingest gasp, archive gfsd, replay glpr.
Katalogen viser port-ID, metoder og engangskostnad for aktivering:
A gl 2, B gf 2, C lf 1, D as 3, E gs 2, F sp 1, G pr 3, H gd 1, I fa 2, J ap 1, K glf 3, L gas 2, M gfp 2, N fs 1, O lp 1, P gsd 2, Q la 1, R gr 1.
I tillegg finnes hver enkelt metode som egen port med liten bokstav som ID, engangskostnad 1. Hver binding av én port til én klient koster 2 i tillegg. Gjenbruk betaler aktivering bare én gang totalt. Minimer summen for hele systemet. For hver klient må unionen være eksakt, uten overlapp, duplikater eller ubrukt funksjonalitet. Registrer hver klient som en streng av port-ID-er i valgfri rekkefølge. Oppgi også total kostnad. Gyldige dyrere løsninger gir delpoeng.
Vis integrasjonen ved å angi modul for hvert av [Protocol-definisjoner, klienter, konkret adapter, opprettelse og injeksjon]. Velg blant app.ports, app.services, infra.store, bootstrap. Kun bootstrap får koble app og infra. Eksisterende adaptere heter StripeStoreAdapter og MailStoreAdapter, og filer stripe_store.py og mail_store.py. Angi klassenavn og filnavn for leverandør Delta med samme mønster.
Liskov-kontrakt for get: kun manglende rad gir None, timeout skal gi Unavailable, funn skal returneres uendret også når verdien er falsy. Delta returnerer (status,verdi) med status 200,404 eller 504. SDK-et kan også kaste TimeoutError. Angi forventet resultat for (200,0), (504,None), (404,7), (200,""), TimeoutError og (200,False), i den rekkefølgen. Bruk JSON-null for None og strengen "Unavailable" for domenefeilen.
Svar som {"bindings":{"browse":"Af","edit":"...","sync":"...","purge":"...","rebuild":"...","resend":"...","ingest":"...","archive":"...","replay":"..."},"cost":0,"modules":["...","...","...","..."],"adapter":["...","..."],"contract":[0,...]}.""",
    ),
}
