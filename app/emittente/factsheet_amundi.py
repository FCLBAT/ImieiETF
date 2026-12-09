"""Lettura del 'Report mensile' di Amundi (PDF).

VERIFICATO REALMENTE IL 18/09/2026 su
  https://www.amundietf.it/pdfDocuments/monthly-factsheet/LU0908500753/ITA/ITA/RETAIL/ETF/20260831
  (2.029.997 byte, PDF 1.4, dati al 31/08/2026)

Il documento contiene due grafici a barre, "Ripartizione geografica" e
"Ripartizione settoriale". Entrambi stanno sotto il titolo di sezione
**"Dati dell'indice"** e hanno come legenda **"Indice"**: descrivono cioè il
BENCHMARK, non il portafoglio del fondo. Questa distinzione non viene dedotta,
viene letta dalla legenda del grafico; se manca, il riferimento resta
"non dichiarato dal documento".

Prova che i due oggetti sono diversi, dentro lo stesso emittente e quasi alla
stessa data: i "Primi dieci titoli dell'indice" del report (ASML 4,28 %,
HSBC 2,26 %, Roche 1,98 %, Novartis 1,85 %, Shell 1,62 %) non coincidono con i
"Primi 10 titoli del fondo" pubblicati sulla pagina di prodotto (ASML 4,09 %,
HSBC 2,28 %, Roche 2,03 %, Shell 1,77 %, Novartis 1,74 %) — ordine diverso e
valori diversi.

Il testo viene estratto con pdfminer.six usando le COORDINATE: il testo
"piatto" del PDF perde l'abbinamento fra l'etichetta e il valore in fondo alla
barra. Ogni etichetta viene appaiata al primo numero alla sua destra sulla
stessa linea di base.

Controllo di accettazione (requisito #26, fail closed): una tabella viene
restituita solo se ha almeno cinque voci e somma fra 95 e 105. Altrimenti si
dichiara che il documento non è leggibile.

NUOVO FORMATO (dal report del 30/09/2026, verificato il 26/10/2026): Amundi
genera i PDF con un altro programma ("FPDF 1.86" invece del precedente). Il
testo di ogni pagina sta tutto dentro un "Form XObject", che pdfminer presenta
come una figura (LTFigure): con le impostazioni predefinite il testo delle
figure non viene raggruppato in righe, quindi il lettore non trovava nulla e il
programma ripiegava sul report del mese prima. Ora l'analisi del testo è
attiva anche dentro le figure (LAParams(all_texts=True)) e le righe si cercano
ricorsivamente. Sui report nel vecchio formato il risultato è identico.

DUE SERIE NELLO STESSO GRAFICO (verificato il 26/10/2026 su 85 report reali):
per gli ETF che replicano una variante (ESG, PAB...) il grafico ha due barre
per voce, "Indice" e "Indice tradizionale" (es. MSCI World), e l'etichetta sta
a metà fra le due cifre (circa 2 punti sopra e 2 sotto). Prima si prendeva la
cifra più vicina in orizzontale, mescolando le due serie. Ora le due serie
si riconoscono dalla forma (due cifre per voce, una sopra e una sotto) e si
usa quella in alto, che è la prima della legenda ("Indice" = l'indice del
fondo); quella dell'indice tradizionale viene solo citata in una nota.

ETF SETTORIALI O DI UN SOLO PAESE: una tabella con meno di cinque voci (es.
"Finanziari 100 %", "Stati Uniti 100 %") era scartata e con lei tutto il
documento. Ora è accettata se somma a 100 (fra 99,5 e 100,5): con poche voci
la tolleranza è stretta, così una lettura parziale resta esclusa.

CIFRE DEL GRAFICO ACCANTO (verificato il 26/10/2026): i due grafici stanno
affiancati alla stessa altezza. Una voce senza barra, come "Altro" vuoto nel
grafico dei paesi, veniva appaiata alla cifra del grafico dei settori sulla
stessa riga (es. "Telecomunicazioni 2,19 %"), aggiungendo ai paesi una voce
inesistente (FR0007054358, FR0012399806, LU1681041627, LU2089238112 al
31/08/2026). Ora le cifre si cercano solo dentro lo stesso grafico.

OGNI TABELLA SI VALUTA DA SOLA: se una delle due non supera il controllo non
viene mostrata (con una nota), l'altra sì. Se non ne supera nessuna il
documento è dichiarato non leggibile, come prima.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime

from app.emittente.modelli import (
    RIF_FONDO, RIF_INDICE, RIF_SCONOSCIUTO, RipartizionePubblicata, VocePubblicata,
)
from app.i18n import N_

log = logging.getLogger(__name__)

_PCT = re.compile(r"^(\d{1,3}),(\d{1,2})\s*%$")
_ASSE = re.compile(r"^\d{1,3}\s*%$")
_DATA = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")

_LEGENDA_INDICE = {"indice", "index", "benchmark"}
_LEGENDA_FONDO = {"portafoglio", "portfolio", "fondo", "fund"}

#: soglie di accettazione della tabella letta
VOCI_MINIME = 5
SOMMA_MIN, SOMMA_MAX = 95.0, 105.0
#: tabelle con meno di VOCI_MINIME voci (ETF settoriali o di un solo paese)
SOMMA_STRETTA_MIN, SOMMA_STRETTA_MAX = 99.5, 100.5
#: distanza verticale massima fra etichetta e cifra (punti PDF)
TOLLERANZA_Y = 4.0


def _linee(contenitore):
    """Righe di testo (x0, x1, y centrale, testo), anche dentro le figure."""
    from pdfminer.layout import LTFigure, LTTextContainer
    for e in contenitore:
        if isinstance(e, LTTextContainer):
            for ln in e:
                t = " ".join(ln.get_text().split())
                if t:
                    yield (ln.x0, ln.x1, (ln.y0 + ln.y1) / 2, t)
        elif isinstance(e, LTFigure):
            # nuovo formato: tutta la pagina e' un Form XObject (vedi sopra)
            yield from _linee(e)


def _e_legenda(t: str) -> bool:
    t = t.strip().lower()
    return (t in _LEGENDA_INDICE | _LEGENDA_FONDO or t.startswith("indice tradizionale")
            or t.startswith("indice originario"))


def _riferimento(linee, dentro) -> str:
    voci = {t.strip().lower() for x0, x1, y, t in linee if dentro(x0)}
    if voci & _LEGENDA_INDICE:
        return RIF_INDICE
    if voci & _LEGENDA_FONDO:
        return RIF_FONDO
    return RIF_SCONOSCIUTO


def _candidati(linee, dentro):
    """Per ogni etichetta, le cifre alla sua destra quasi alla stessa altezza.

    Solo cifre dello STESSO grafico (paesi a sinistra, settori a destra): una
    voce dei paesi non deve vedere le cifre del grafico dei settori.
    """
    perc = [(x0, y, float(m.group(1) + "." + m.group(2)))
            for x0, x1, y, t in linee if (m := _PCT.match(t)) and dentro(x0)]
    out = []
    # dall'alto in basso: lo stesso ordine delle barre nel grafico
    for x0, x1, y, t in sorted(linee, key=lambda r: (-r[2], r[0])):
        if not dentro(x0) or _PCT.match(t) or _ASSE.match(t) or _e_legenda(t):
            continue
        if "Ripartizione" in t:
            continue
        cand = [(px - x1, py - y, v) for px, py, v in perc
                if abs(py - y) <= TOLLERANZA_Y and px > x1]
        if cand:
            out.append((t, cand))
    return out


def _due_serie(candidati) -> bool:
    """Grafico a due barre per voce: almeno due voci con una cifra sopra e una sotto."""
    n = sum(1 for _t, c in candidati
            if any(dy > 0.5 for _dx, dy, _v in c) and any(dy < -0.5 for _dx, dy, _v in c))
    return n >= 2


def _tabella(linee, dentro) -> list[VocePubblicata]:
    candidati = _candidati(linee, dentro)
    due = _due_serie(candidati)
    voci: list[VocePubblicata] = []
    for t, cand in candidati:
        if due:
            # barra in alto = prima serie della legenda ("Indice")
            sopra = [c for c in cand if c[1] > 0.5]
            if not sopra:
                continue
            scelta = min(sopra)[2]
        else:
            # il valore sta in fondo alla barra: primo numero a destra dell'etichetta
            scelta = min(cand)[2]
        voci.append(VocePubblicata(etichetta_fonte=t, percentuale=scelta))
    return voci


def _accettabile(voci: list[VocePubblicata]) -> bool:
    if not voci:
        return False
    s = sum(v.percentuale for v in voci)
    if len(voci) < VOCI_MINIME:
        return SOMMA_STRETTA_MIN <= s <= SOMMA_STRETTA_MAX
    return SOMMA_MIN <= s <= SOMMA_MAX


def leggi(pdf_path, etf_isin: str, fonte_url: str) -> RipartizionePubblicata | None:
    """Estrae le due ripartizioni dal report mensile. None se non leggibile."""
    try:
        from pdfminer.high_level import extract_pages
        from pdfminer.layout import LAParams
    except ImportError:                                   # pragma: no cover
        log.warning("pdfminer.six non installato: report mensile non leggibile.")
        return None

    try:
        # all_texts=True: righe di testo anche dentro le figure (nuovo formato)
        pagine = list(extract_pages(str(pdf_path), laparams=LAParams(all_texts=True)))
    except Exception as exc:                              # pragma: no cover
        log.warning("Report mensile Amundi non apribile: %s", exc)
        return None

    for pagina in pagine:
        L = list(_linee(pagina))
        if not any("Ripartizione geografica" in t for *_, t in L):
            continue
        hg = next((x0, y) for x0, x1, y, t in L if "Ripartizione geografica" in t)
        hs = next((x0, y) for x0, x1, y, t in L if "Ripartizione settoriale" in t)
        sotto_i_titoli = [r for r in L if r[2] < min(hg[1], hs[1])]
        taglio = hs[0] - 5.0

        paesi = _tabella(sotto_i_titoli, lambda x: x < taglio)
        settori = _tabella(sotto_i_titoli, lambda x: x >= taglio)
        ok_p, ok_s = _accettabile(paesi), _accettabile(settori)
        if not (ok_p or ok_s):
            log.warning("Report mensile Amundi %s: tabelle non attendibili "
                        "(paesi=%d somma=%.2f, settori=%d somma=%.2f).",
                        etf_isin, len(paesi), sum(v.percentuale for v in paesi),
                        len(settori), sum(v.percentuale for v in settori))
            return None
        # Ogni tabella si valuta da sola (fail closed per tabella): quella che non
        # supera il controllo non si mostra, l'altra si'. Prima un solo grafico
        # illeggibile (es. un ETF di un solo paese con due serie) faceva perdere
        # anche quello buono.
        scartate = []
        if not ok_p:
            scartate.append("geografica")
            paesi = []
        if not ok_s:
            scartate.append("settoriale")
            settori = []

        rif_p = _riferimento(sotto_i_titoli, lambda x: x < taglio)
        rif_s = _riferimento(sotto_i_titoli, lambda x: x >= taglio)
        # una frase intera per tabella: l'aggettivo cambia con la lingua
        note = [N_("Ripartizione geografica del documento non letta in modo affidabile: "
                   "non riportata.") if nome == "geografica" else
                N_("Ripartizione settoriale del documento non letta in modo affidabile: "
                   "non riportata.")
                for nome in scartate]
        tradizionale = next((t.strip() for x0, x1, y, t in sotto_i_titoli
                             if t.strip().lower().startswith("indice tradizionale")
                             and ":" in t), None)
        if tradizionale or _due_serie(_candidati(sotto_i_titoli, lambda x: x < taglio)):
            note.append(N_("Il grafico del documento ha due serie: si usa la prima, «Indice» "
                           "(l'indice del fondo); non si usa l'altra ({tradizionale}).").format(
                               tradizionale=tradizionale)
                        if tradizionale else
                        N_("Il grafico del documento ha due serie: si usa la prima, «Indice» "
                           "(l'indice del fondo)."))
        if rif_p != rif_s:
            note.append(N_("Il documento dichiara riferimenti diversi per le due "
                           "tabelle: paesi «{paesi}», settori «{settori}».").format(
                               paesi=rif_p, settori=rif_s))

        # la data e' stampata nel riquadro "REPORT MENSILE" in testa a ogni pagina
        d = None
        for x0, x1, y, t in L:
            m = _DATA.search(t)
            if m:
                try:
                    d = datetime.strptime(m.group(0), "%d/%m/%Y").date()
                except ValueError:
                    d = None
                if d:
                    break

        rip = RipartizionePubblicata(
            etf_isin=etf_isin, documento=N_("Report mensile"), fonte_url=fonte_url,
            data=d, riferimento=rif_p, paesi=paesi, settori=settori, note=note)
        rip.calcola_decimali()
        return rip
    return None
