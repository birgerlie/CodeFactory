"""Frozen synthetic exercises. No project data, answer keys or model names."""

import hashlib

VERSION = "cf-v1"
REPEATS = 1
EFFORTS = ("low", "medium", "high")
CASES = {
    "query": (
        "SQL og forsøk",
        "database",
        """Skriv én lesende SQLite-spørring mot disse tabellene. Alle kolonner er NOT NULL.
projects(id TEXT PRIMARY KEY)
runs(id INTEGER PRIMARY KEY, project TEXT, task TEXT, attempt INTEGER, state TEXT, tokens INTEGER)
Per (project,task) gjelder bare høyeste attempt, med høyeste id som tiebreaker. Hvis den valgte raden er 'ok', skal oppgaven telles én gang og dens tokens summeres. En nyere feil utelukker også eldre suksesser. Returner én rad per kjent prosjekt, også uten treff, med tre kolonner i rekkefølge: prosjekt-ID, antall vellykkede oppgaver, tokensum. Bruk 0 ved tomt resultat. Sorter stigende på prosjekt-ID. Ikke bruk parametre, pragma, rekursjon eller egendefinerte funksjoner.
Svar som {"sql":"SELECT ..."} eller med WITH i samme felt.""",
    ),
    "review": (
        "Python-gjennomgang",
        "review",
        """Hvilke Python-varianter under bryter kontrakten? Hver linje er en alternativ implementasjon. Argumentet xs er en liste av par (k,v) av strenger. Returner en liste med nøyaktig ett par per nøkkel. Verdien skal være den SISTE verdien for nøkkelen. Nøklene skal stå i rekkefølgen til deres FØRSTE forekomst. Tom liste er lov. Ingen mutasjon av xs.
A: return list(dict(xs).items())
B: return list(dict(reversed(xs)).items())[::-1]
C: return sorted(dict(xs).items(), key=lambda t: next(i for i,p in enumerate(xs) if p[0]==t[0]))
D: return [(k,v) for i,(k,v) in enumerate(xs) if k not in dict(xs[i+1:])]
E: return [(k,dict(xs)[k]) for k in dict.fromkeys(k for k,_ in xs)]
F: return list(dict.fromkeys(xs))
G: return [(k,dict(xs).get(k) or v) for i,(k,v) in enumerate(xs) if k not in dict(xs[:i])]
H: return list({k:v for k,v in xs}.items())
I: return sorted(dict(xs).items(), key=lambda t: xs.index(t))
J: return [(k,next(v for a,v in reversed(xs) if a==k)) for k in dict(xs)]
Svar som {"bugs":["B",...],"witness":[["k","v"],...]}. Oppgi kun feilaktige varianter og ett felles moteksempel xs med maks fem par som demonstrerer flest mulig av disse feilene samtidig.""",
    ),
    "qa": (
        "Testdesign",
        "qa",
        """Lag høyst seks testvektorer som avslører flest mulig feil i hver sin variant av en prisfunksjon. Pris p er heltall 1..400, rabatt d er heltall 0..90 i prosent, medlem m er 0 eller 1. Beløp etter rabatt b er p*(100-d)/100 avrundet til nærmeste heltall, nøyaktig .5 rundes opp. Frakt 19 legges til bare for ikke-medlemmer med b < 100. Totalen har minstebeløp 15 ETTER frakt.
Variantene har én feil hver: runder ned, runder opp alle brøker, bruker bankavrunding ved halv, bruker b<=100 ved frakt, bruker p<100 i stedet for b<100, ignorerer medlemskap, bruker minstebeløp før frakt, utelater minstebeløp, setter d til maks 89, eller nekter rabatt når p=400.
Svar som {"tests":[[p,d,m,forventet_total],...]}. Kun gyldige vektorer med riktig forventet total teller. En variant avsløres hvis den gir et annet svar.""",
    ),
    "replay": (
        "Feilsøking i kø",
        "backend",
        """Spor en kø i sekundene t. +X legger ny jobb X bakerst. ?a gir arbeider a den første ventende jobben, eller - hvis ingen. Leie varer i 5 sekunder. Ved t >= start+5 legges utløpt jobb bakerst FØR hendelsen. Ved flere utløp sorteres på starttid så jobbnavn. En arbeider kan ha flere jobber. !aX godtas bare hvis a har gyldig leie på X. Da fjernes X permanent. Feil kvittering har ingen effekt. Alle jobber er ulike. Hendelser ved samme t behandles fra venstre.
0:+A,+B,+C,?a,?b  2:+D,?a  4:!bA,+E  5:!aA,?c,?a  6:!aE,+F,?b  7:!aC,?c  9:!bA,?b  10:+G,?a,!cD  11:!cB,?b  12:?a,!cF  14:!bC,?c,?b  15:?c,?a  16:!bD,?b
Svar som {"claims":["A",...],"acks":[0,1,...],"waiting":[...]}. Én verdi per ? i rekkefølge, én per ! (1 godkjent, 0 avvist) og endelig venteliste uten aktive leier.""",
    ),
    "graph": (
        "Refaktorering",
        "architect",
        """I et moduldiagram betyr AB at A importerer B. Fjern en delmengde av kantene med lavest mulig samlet kostnad slik at ingen direkte eller indirekte sykluser gjenstår. AB og EF må beholdes. Kantene og kostnadene er:
AB 9, BC 4, CA 3, BD 3, DA 4, CD 2, DE 4, EC 3, EF 9, FB 4, FG 2, GE 3, GH 3, HD 2, AH 2, HC 5, CF 1, GA 2, BE 2, FD 5, EG 4.
Svar som {"remove":["CA",...],"cost":0,"order":"ABCDEFGH"}. Oppgi alle fjernede kanter, deres totalpris og en rekkefølge av alle åtte modulene der hver BEHOLDT kant går fra venstre til høyre. Unngå duplikater. En gyldig billig løsning gir delpoeng.""",
    ),
}


def prompt(case):
    return (
        "Code Factory · standardisert utviklingsoppgave. Løs oppgaven selvstendig "
        "uten verktøy. Returner bare ett gyldig JSON-objekt, uten innledning, "
        "markdown eller begrunnelse. Eksempelverdiene angir format, ikke fasit.\n\n"
        + CASES[case][2]
    )


def digest(case):
    return hashlib.sha256(prompt(case).encode()).hexdigest()


def signature():
    return hashlib.sha256("".join(map(digest, CASES)).encode()).hexdigest()
