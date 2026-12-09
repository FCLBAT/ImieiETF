"""Deduplicazione delle società.

Ordine di preferenza dell'identificatore (come richiesto):
  1. ISIN del titolo
  2. altro identificatore globale disponibile (FIGI, SEDOL, CUSIP)
  3. ticker + exchange
  4. ticker + paese
  5. nome normalizzato (fallback)

Due livelli di aggregazione:
  * SECURITY  -> chiave per singolo titolo/share class (GOOGL e GOOG separati)
  * COMPANY   -> chiave consolidata di società (Alphabet Inc. unica, con
                 dettaglio delle share class)

Il consolidamento per società è deliberatamente CONSERVATIVO: unisce solo
quando esiste una prova (stesso prefisso ISIN + stesso nome base, oppure stesso
nome base + stesso paese). Non unisce mai società diverse con nomi simili
solo perché le prime parole coincidono.
"""
from __future__ import annotations

import re
import unicodedata

from app.models.core import Holding

#: suffissi societari rimossi per ottenere il "nome base"
_LEGAL_SUFFIXES = [
    "incorporated", "inc", "corporation", "corp", "company", "co",
    "limited", "ltd", "plc", "llc", "lp", "nv", "n v", "bv", "b v",
    "sa", "s a", "spa", "s p a", "ag", "se", "ab", "asa", "as", "oyj", "oy",
    "kgaa", "gmbh", "srl", "s r l", "sas", "sarl", "holding", "holdings",
    "group", "grp", "the", "class", "cl", "ord", "ordinary", "shs", "shares",
    "reg", "registered", "adr", "gdr", "sponsored", "npv", "common", "stock",
    "cva", "sdr", "pcl", "tbk", "pjsc", "jsc", "psc", "aps", "kk", "k k",
]
_SUFFIX_RE = re.compile(r"\b(" + "|".join(map(re.escape, _LEGAL_SUFFIXES)) + r")\b")

#: marcatori di share class da isolare (A/B/C, preferred, ...)
_CLASS_RE = re.compile(
    r"\b(class\s+([a-z0-9])|cl\s+([a-z0-9])|\-([a-z])\b|series\s+([a-z0-9])"
    r"|(pref|preferred|prf)|(rights|warrant|units?))\b", re.I)


#: Lettere che la scomposizione Unicode non riporta all'alfabeto latino di base:
#: prima della 1.7.0 sparivano ("Ørsted" diventava "Rsted", "Łódź" "Odz").
_TRASLITTERA = str.maketrans({"Ø": "O", "ø": "o", "Æ": "AE", "æ": "ae", "Œ": "OE", "œ": "oe",
                              "ß": "ss", "Ł": "L", "ł": "l", "Đ": "D", "đ": "d", "Þ": "Th",
                              "þ": "th", "ı": "i", "Ħ": "H", "ħ": "h"})


def strip_accents(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.translate(_TRASLITTERA))
    return "".join(c for c in s if not unicodedata.combining(c))


def normalize_name(name: str | None) -> str:
    """Nome normalizzato per il confronto (maiuscole, accenti, punteggiatura)."""
    if not name:
        return ""
    s = strip_accents(str(name)).lower()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def base_company_name(name: str | None) -> str:
    """Nome base della società: senza suffissi legali e senza share class."""
    s = normalize_name(name)
    if not s:
        return ""
    s = _CLASS_RE.sub(" ", s)
    prev = None
    while prev != s:
        prev = s
        s = _SUFFIX_RE.sub(" ", s)
        s = re.sub(r"\s+", " ", s).strip()
    # Congiunzioni rimaste appese dopo la rimozione del suffisso legale:
    # "JPMORGAN CHASE & CO" diventerebbe "jpmorgan chase and". Toglierle rende
    # anche piu' solido il confronto fra fonti che scrivono "& Co" e fonti che
    # non lo scrivono affatto.
    s = re.sub(r"^(?:and|the|of)\b\s*|\s*\b(?:and|the|of)$", "", s).strip()
    return re.sub(r"\s+", " ", s)


def share_class_label(name: str | None) -> str | None:
    """Etichetta della share class se riconoscibile (es. 'A', 'C', 'PREF')."""
    if not name:
        return None
    m = _CLASS_RE.search(strip_accents(str(name)))
    if not m:
        return None
    for g in m.groups()[1:]:
        if g:
            return g.upper()
    return None


def security_key(h: Holding) -> tuple[str, str]:
    """Chiave a livello di singolo titolo. Restituisce (tipo_chiave, valore)."""
    if h.security_isin:
        return ("isin", h.security_isin.upper())
    if h.figi:
        return ("figi", h.figi.upper())
    if h.sedol:
        return ("sedol", h.sedol.upper())
    if h.cusip:
        return ("cusip", h.cusip.upper())
    if h.ticker and h.exchange:
        return ("ticker_exchange", f"{h.ticker.upper()}@{h.exchange.upper()}")
    if h.ticker and h.country_normalized:
        return ("ticker_country", f"{h.ticker.upper()}@{h.country_normalized}")
    if h.ticker:
        return ("ticker", h.ticker.upper())
    return ("name", base_company_name(h.name) or normalize_name(h.name))


def company_country_code(h: Holding) -> str:
    """Codice paese usato per disambiguare società omonime.

    Preferisce il prefisso dell'ISIN del titolo (identifica il paese di
    emissione), poi il paese normalizzato. '?' se nessuno dei due è noto.
    """
    from app.analytics.normalization import country_iso2
    if h.security_isin and len(h.security_isin) >= 2:
        return h.security_isin[:2].upper()
    iso = country_iso2(h.country_normalized)
    return iso or "?"


def company_key(h: Holding) -> tuple[str, str]:
    """Chiave consolidata di società (unisce le share class).

    Formato unico: ('company', '<CC>|<nome base>') dove CC è il prefisso ISIN
    o il codice paese normalizzato. Così GOOGL (US02079K3059) e GOOG
    (US02079K1079) si uniscono in 'US|alphabet', mentre due società omonime
    in paesi diversi restano separate.

    Le righe senza paese ricevono CC='?': l'aggregatore tenta poi di
    riconciliarle con un gruppo esistente SOLO se il nome base corrisponde a
    un unico gruppo (riconciliazione non ambigua).
    """
    base = base_company_name(h.name)
    if not base:
        return security_key(h)
    return ("company", f"{company_country_code(h)}|{base}")


#: parole che descrivono la STRUTTURA societaria. base_company_name() le
#: rimuove, perche' fonti diverse scrivono la stessa societa' con e senza
#: ("ASML Holding NV" e "ASML NV"): senza rimuoverle il consolidamento fra
#: emittenti diversi si spezzerebbe. Ma dentro UN SOLO file la nomenclatura e'
#: coerente, e li' quelle parole distinguono davvero due societa' quotate:
#: HEINEKEN NV (NL0000009165) e HEINEKEN HOLDING NV (NL0000008977) sono due
#: societa' diverse, non due share class.
_STRUCTURAL_SINGULAR = {"holdings": "holding", "grp": "group"}


def strict_company_name(name: str | None) -> str:
    """Nome base che CONSERVA le parole strutturali (holding, group).

    Uguale a base_company_name() tranne che 'holding(s)' e 'group' restano,
    normalizzati al singolare perché fonti diverse alternano le due forme.
    """
    s = normalize_name(name)
    if not s:
        return ""
    s = _CLASS_RE.sub(" ", s)
    tenute: list[str] = []

    def _segnaposto(m: re.Match) -> str:
        parola = m.group(1)
        if parola in ("holding", "holdings", "group", "grp"):
            tenute.append(_STRUCTURAL_SINGULAR.get(parola, parola))
            return f" \x00{len(tenute) - 1}\x00 "
        return " "

    prev = None
    while prev != s:
        prev = s
        s = _SUFFIX_RE.sub(_segnaposto, s)
        s = re.sub(r"\s+", " ", s).strip()
    for i, parola in enumerate(tenute):
        s = s.replace(f"\x00{i}\x00", parola)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^(?:and|the|of)\b\s*|\s*\b(?:and|the|of)$", "", s).strip()
    return re.sub(r"\s+", " ", s)


def resolve_company_keys(holdings) -> dict[int, tuple[str, str]]:
    """Chiavi società per un insieme di righe, con le omonimie separate.

    Restituisce id(riga) -> chiave. Per la maggior parte delle righe la chiave
    è quella di company_key(). Quando però due righe con la stessa chiave
    hanno nomi che si distinguono per una parola strutturale ('holding',
    'group'), la chiave viene resa distinta per TUTTE le righe di quel gruppo,
    comprese quelle che arrivano da altri ETF: così Heineken NV e Heineken
    Holding NV restano due società ovunque, e le righe di uno stesso ETF non
    si separano da quelle di un altro.

    Va chiamata una volta sull'insieme completo delle righe analizzate.
    """
    # Per ogni chiave: variante di nome -> insieme degli ISIN titolo visti.
    # La separazione avviene solo con una PROVA, cioe' quando ogni variante ha
    # almeno un ISIN e nessun ISIN compare sotto due varianti: allora sono due
    # titoli diversi (Heineken NV / Heineken Holding NV). Se invece lo stesso
    # ISIN compare scritto in due modi, o una variante non ha ISIN, si tratta di
    # due grafie della stessa societa' ("ASML Holding NV" e "ASML NV") e restano
    # unite: nel dubbio si preferisce l'unione, come nel resto del modulo.
    per_chiave: dict[tuple[str, str], dict[str, set[str]]] = {}
    chiavi: dict[int, tuple[str, str]] = {}
    for h in holdings:
        k = company_key(h)
        chiavi[id(h)] = k
        if company_key_parts(k) is None:
            continue
        varianti = per_chiave.setdefault(k, {})
        isins = varianti.setdefault(strict_company_name(h.name), set())
        if h.security_isin:
            isins.add(h.security_isin.upper())

    ambigue = set()
    for k, varianti in per_chiave.items():
        if len(varianti) < 2:
            continue
        if any(not isins for isins in varianti.values()):
            continue
        visti: set[str] = set()
        disgiunte = True
        for isins in varianti.values():
            if visti & isins:
                disgiunte = False
                break
            visti |= isins
        if disgiunte:
            ambigue.add(k)
    if ambigue:
        for h in holdings:
            k = chiavi[id(h)]
            if k in ambigue:
                chiavi[id(h)] = (k[0], f"{k[1]}#{strict_company_name(h.name)}")
    return _unisci_per_isin(holdings, chiavi)


def _unisci_per_isin(holdings, chiavi: dict[int, tuple[str, str]]
                     ) -> dict[int, tuple[str, str]]:
    """Unisce le chiavi società che contengono lo STESSO titolo (stesso ISIN).

    Dalla 1.7.0. Emittenti diversi scrivono la stessa società in modi diversi
    ("ROCHE HOLDING PAR AG" e "Roche Holding AG", "NOVO NORDISK A/S-B" e
    "NOVO NORDISK CLASS B"): il nome base non coincide, ma l'ISIN del titolo
    sì. Prima le due grafie restavano due società con metà esposizione
    ciascuna, e concentrazione e sovrapposizioni risultavano sottostimate.
    L'ISIN è l'identificatore più forte (vedi l'ordine in testa al modulo):
    due chiavi che condividono un ISIN valido sono la stessa società.
    Le omonimie separate da resolve_company_keys (Heineken NV / Heineken
    Holding NV) hanno insiemi di ISIN disgiunti e restano separate.
    """
    from app.utils.parsing import is_valid_isin

    padre: dict[tuple[str, str], tuple[str, str]] = {}

    def radice(k):
        padre.setdefault(k, k)
        while padre[k] != k:
            padre[k] = padre[padre[k]]
            k = padre[k]
        return k

    righe_per_chiave: dict[tuple[str, str], int] = {}
    chiave_per_isin: dict[str, tuple[str, str]] = {}
    for h in holdings:
        k = chiavi.get(id(h))
        if k is None:
            continue
        righe_per_chiave[k] = righe_per_chiave.get(k, 0) + 1
        radice(k)
        isin = (h.security_isin or "").upper()
        if not isin or not is_valid_isin(isin):
            continue
        prima = chiave_per_isin.setdefault(isin, k)
        if prima != k:
            a, b = radice(prima), radice(k)
            if a != b:
                padre[b] = a
    gruppi: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for k in padre:
        gruppi.setdefault(radice(k), []).append(k)
    canonica: dict[tuple[str, str], tuple[str, str]] = {}
    for membri in gruppi.values():
        if len(membri) < 2:
            continue
        # la grafia piu' diffusa; a parita', una chiave con il paese noto
        scelta = min(membri, key=lambda k: (-righe_per_chiave.get(k, 0),
                                            k[1].startswith("?|"), k))
        for k in membri:
            canonica[k] = scelta
    if not canonica:
        return chiavi
    return {i: canonica.get(k, k) for i, k in chiavi.items()}


def company_key_parts(key: tuple[str, str]) -> tuple[str, str] | None:
    """('company','US|apple') -> ('US','apple'); None se non è una chiave società."""
    if key[0] != "company" or "|" not in key[1]:
        return None
    cc, base = key[1].split("|", 1)
    return cc, base
