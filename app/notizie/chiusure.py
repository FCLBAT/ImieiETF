"""Notizie che parlano della chiusura o della fusione di un ETF del portafoglio (dalla 1.10.0).

Una notizia conta se cita l'ETF come per le notizie in evidenza (ISIN, ticker o
nome distintivo del fondo, vedi portafoglio.py) e, NELLA STESSA FRASE oppure
nel titolo, usa una parola di chiusura, liquidazione, cancellazione dalla
quotazione o fusione, in una delle lingue delle fonti (italiano, inglese,
francese, tedesco, spagnolo).

Per non segnalare a vuoto:

* le parole di borsa che non c'entrano non contano: "prezzo di chiusura",
  "chiude in rialzo", "closing price", "cours de clôture", "Schlusskurs",
  "al cierre", "merger arbitrage", "consolidated tape";
* "chiude", "closes", "cierra" contano solo se seguiti da ETF, fondi o
  comparti ("BlackRock cierra cinco ETF");
* una notizia che parla di chiusure ma cita il fondo in un'altra frase del
  sommario (una rassegna con più argomenti) non conta, salvo che il titolo
  stesso parli di chiusura o fusione.

Il programma riconosce le parole, non il significato: l'avviso invita a
leggere la notizia.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

#: notizie considerate (l'archivio ne tiene 180 giorni; chiusure e fusioni si
#: annunciano di solito da qualche settimana a tre mesi prima)
GIORNI = 120

#: parole che dopo "chiude", "closes", "cierra" indicano l'andamento di borsa, non una
#: chiusura: "chiude in rialzo, bene gli ETF", "closes higher as ETF inflows...", "cierra
#: en positivo con los ETF"
_ANDAMENTO = (r"(?:in|al|a|at|as|on|with|after|amid|higher|lower|up|down|flat|mixed|rialzo|"
              r"ribasso|positiv\w*|negativ\w*|sopra|sotto|con|en|à|avec|après|hausse|baisse|"
              r"pour|sur|par|"
              r"im|mit|nach|plus|minus|tras|alza|baja|alzas|bajas|subidas?|ca[ií]das?)")
_OGGETTO = (r"(?:(?!" + _ANDAMENTO + r"\b)\S+\s+){0,4}?"
            r"(?:ETFs?|ETCs?|ETPs?|fund|funds|fondi|fondo|fonds|fondos|"
            r"comparti|comparto|share class(?:es)?|products?|prodotti)\b")

RE_CHIUSURA = re.compile(
    # inglese
    r"\bliquidat(?:e|es|ed|ing|ion|ions)\b|\bde-?list(?:s|ed|ing)?\b|"
    r"\bwind(?:s|ing)? (?:down|up)\b|\bwound (?:down|up)\b|\bshut(?:s|ting)? down\b|"
    r"\bclosures?\b|\bclos(?:e|es|ed|ing)\s+" + _OGGETTO + r"|"
    r"\bmerg(?:e|es|ed|er|ers|ing)\b|\bfold(?:s|ed|ing)? into\b|"
    r"\bconsolidat(?:e|es|ed|ing)\s+" + _OGGETTO + r"|\bterminat(?:e|es|ed|ing|ion)\b|"
    # italiano
    r"\bliquidazion[ei]\b|\bliquidat[oaie]\b|\bchiusur[ae]\b|"
    r"\bchiud(?:e|ono|erà|eranno)\s+" + _OGGETTO + r"|"
    r"\bfusion[ei]\b|\bincorporazion[ei]\b|\baccorpa\w*|"
    r"\brevoca\w* (?:dalla|della) quotazione\b|\bcancellazion[ei] dalla quotazione\b|"
    # francese
    # "liquidé" sì, "liquide" no (= liquido: "les ETF les plus liquides")
    r"\bliquidé(?:e|s|es)?\b|\bfermetures?\b|\bferm(?:e|ent|er|era|eront)\s+" + _OGGETTO + r"|"
    r"\bcl[ôo]tur(?:e|ent|er|era|eront)\s+" + _OGGETTO + r"|"
    r"\bfusion(?:s|ne|nent|n[ée]e?s?|ner)?\b|\babsorb(?:e|ée|é|és|ées|ent|era|ption)\b|"
    r"\bradi[ée]e?s? de la cote\b|\bradiation de la cote\b|\bdissolution\b|"
    # tedesco
    r"\bLiquidation(?:en)?\b|\bliquidiert\w*|\bSchlie(?:ß|ss)ung(?:en)?\b|"
    r"\bAufl(?:ö|oe)sung\b|\baufgel(?:ö|oe)st\b|\bFusion(?:en)?\b|\bfusioniert\w*|"
    r"\bVerschmelzung(?:en)?\b|\bverschm(?:olzen|ilzt)\b|\bzusammengelegt\b|"
    r"\bZusammenlegung(?:en)?\b|\bDelisting\b|"
    # spagnolo
    r"\bliquidaci[oó]n(?:es)?\b|\bliquidad[oa]s?\b|\bcierres?\b|"
    r"\bcierra(?:n|rá|rán)?\s+" + _OGGETTO + r"|"
    r"\bfusi[oó]n(?:es)?\b|\bfusiona(?:r|rá|rán|n|do|da|dos|das)?\b|\babsorci[oó]n\b|"
    r"\bexclusi[oó]n de (?:la )?cotizaci[oó]n\b",
    re.I)

#: modi di dire di borsa con le stesse parole, tolti prima di cercare
RE_NON_CHIUSURA = re.compile(
    r"\bmerger arbitrage\b|\bM&A\b|\bconsolidated tape\b|\bclosing (?:price|level|bell|auction)s?\b|"
    r"\b(?:market|session|trading) close\b|\bat the close\b|"
    r"\bprezz[oi] di chiusura\b|\bin chiusura\b|\bchiusura (?:di|della|delle|del|dei) "
    r"(?:seduta|sedute|giornata|settimana|mese|anno|trimestre|borsa|mercati?|contrattazioni|"
    r"esercizio)\b|\bchiusura d['’]anno\b|\basta di chiusura\b|"
    r"\bchiusura (?:settimanale|mensile|annuale|positiva|negativa|in (?:rialzo|ribasso|"
    r"positivo|negativo|calo|crescita))\b|"
    r"\bcours de cl[ôo]ture\b|\b[àa] la (?:cl[ôo]ture|fermeture)\b|\bSchlusskurs\w*|"
    r"\bfermeture (?:des|du|de la) (?:march[ée]s?|bourses?|s[ée]ance)\b|"
    r"\bal cierre\b|\bprecios? de cierre\b|\bcierre (?:de|del) (?:la )?(?:sesi[oó]n|mercado|"
    r"a[ñn]o|ejercicio|mes|semana|trimestre|jornada)\b|\bcierre (?:anual|semanal|mensual)\b",
    re.I)

_FRASE = re.compile(r"(?<=[.!?;])\s+(?=\S)|\n+")


def parla_di_chiusura(testo: str | None) -> bool:
    """True se il testo usa una parola di chiusura, liquidazione o fusione (non di borsa)."""
    if not testo:
        return False
    return bool(RE_CHIUSURA.search(RE_NON_CHIUSURA.sub(" ", testo)))


def frasi(testo: str | None) -> list[str]:
    return [f for f in _FRASE.split(testo or "") if f.strip()]


def cita_chiusura(notizia, regex_etf) -> bool:
    """True se la notizia cita l'ETF (regex_etf.search) insieme a una chiusura o fusione:
    nella stessa frase, oppure con la chiusura nel titolo."""
    titolo = getattr(notizia, "titolo", "") or ""
    sommario = getattr(notizia, "sommario", "") or ""
    if not regex_etf.search(f"{titolo}\n{sommario}"):
        return False
    if parla_di_chiusura(titolo):
        return True
    return any(regex_etf.search(f) and parla_di_chiusura(f) for f in frasi(sommario))


def notizie_su_chiusure(notizie, chiavi, ora: datetime | None = None,
                        giorni: int = GIORNI) -> dict[str, list]:
    """isin -> notizie (dalla più recente) che parlano di chiusura o fusione di quell'ETF.

    chiavi: ChiaviPortafoglio (app/notizie/portafoglio.py). Le notizie senza data
    o più vecchie di ``giorni`` non contano."""
    out: dict[str, list] = {}
    if not chiavi or not getattr(chiavi, "etf", None):
        return out
    ora = ora or datetime.now(timezone.utc)
    soglia = ora - timedelta(days=giorni)
    recenti = [n for n in notizie if n.data is not None and n.data >= soglia]
    for k in chiavi.etf:
        trovate = [n for n in recenti if cita_chiusura(n, k.regex)]
        if trovate:
            trovate.sort(key=lambda n: n.data, reverse=True)
            out[k.isin] = trovate
    return out
