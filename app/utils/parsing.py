"""Parsing robusto di numeri, percentuali, date e tipi di asset."""
from __future__ import annotations

import re
from math import isfinite
import math
from datetime import date, datetime
from enum import Enum

from app.i18n import N_
from app.models.core import AssetType

_NUM_CLEAN = re.compile(r"[^\d,.\-+eE]")


_LETTERE = re.compile(r"[A-Za-z]{2,}")


def parse_number(value, *, default=None, decimale: str | None = None):
    """Converte in float gestendo separatori europei/US, %, spazi, parentesi.

    Esempi: '1.234,56' -> 1234.56 ; '1,234.56' -> 1234.56 ; '4,82%' -> 4.82
            '(1.5)' -> -1.5 ; '-' -> default ; '' -> default
            '0,123' -> 0.123 ; '1.234.567' -> 1234567 ; 'EUR 1.234,56' -> 1234.56

    decimale: "," o "." quando chi chiama SA quale separatore decimale usa la
    fonte (es. deciso una volta per tutta la colonna di un file importato).
    Senza indicazione un valore come "1,234" resta ambiguo e si legge come
    migliaia (1234), come prima della 1.7.0.
    """
    if value is None:
        return default
    if isinstance(value, (int, float)):
        f = float(value)
        return f if math.isfinite(f) else default
    s = str(value).strip()
    if not s or s in {"-", "--", "n/a", "N/A", "NA", "None"}:
        return default
    # segno meno tipografico (U+2212) e trattino medio usati da alcuni file
    s = s.replace("\u2212", "-").replace("\u2013", "-")
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    for spazio in ("%", "\xa0", "\u202f", "\u2009", " ", "'", "\u2019"):
        s = s.replace(spazio, "")
    # sigle di valuta e unita' ("EUR", "USD"): la "E" sopravviverebbe alla
    # pulizia (serve agli esponenti come 1.5E-3) e il numero non si leggeva
    s = _LETTERE.sub("", s)
    s = _NUM_CLEAN.sub("", s)
    if not s:
        return default
    if s.startswith("-"):
        neg = True
        s = s[1:]
    elif s.startswith("+"):
        s = s[1:]
    has_comma, has_dot = "," in s, "." in s
    if decimale == ",":
        s = s.replace(".", "").replace(",", ".")
    elif decimale == ".":
        s = s.replace(",", "")
    elif has_comma and has_dot:
        # l'ultimo separatore che appare e' quello decimale
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif has_comma:
        parts = s.split(",")
        if len(parts) == 2 and (len(parts[1]) != 3 or parts[0] in ("", "0")):
            # virgola decimale: "4,82", ",5" e "0,123" (dopo uno zero la
            # virgola non puo' separare le migliaia)
            s = s.replace(",", ".")
        else:
            s = s.replace(",", "")
    elif s.count(".") > 1:
        # "1.234.567": piu' punti senza virgola = separatori delle migliaia
        s = s.replace(".", "")
    try:
        f = float(s)
    except ValueError:
        return default
    if not math.isfinite(f):
        return default
    return -f if neg else f


_SEP_DECISO = (
    (re.compile(r"\d,\d{1,2}$|\d,\d{4,}$|^-?0,\d|\d\.\d{3},\d"), ","),
    (re.compile(r"\d\.\d{1,2}$|\d\.\d{4,}$|^-?0\.\d|\d,\d{3}\.\d"), "."),
)


def separatore_decimale(valori) -> str | None:
    """Separatore decimale di una COLONNA di numeri scritti come testo.

    Dalla 1.7.0. Un singolo "1,234" è ambiguo (1,234 o 1.234?), ma una
    colonna intera di solito non lo è: se almeno un valore è "60,5" o
    "0,012" i decimali sono con la virgola, se almeno uno è "60.5" con il
    punto. Restituisce "," o ".", oppure None se la colonna non lo dice o se
    i segnali sono contraddittori (allora si decide valore per valore).
    """
    voti: set[str] = set()
    for v in valori:
        if not isinstance(v, str):
            continue
        s = v.strip().replace("%", "").replace(" ", "").replace("\xa0", "")
        for rx, sep in _SEP_DECISO:
            if rx.search(s):
                voti.add(sep)
        if len(voti) > 1:
            return None
    return next(iter(voti)) if voti else None


def parse_percent(value, *, default=None):
    """Come parse_number ma normalizza le frazioni 0..1 in percentuali 0..100.

    Attenzione: una frazione 0.0553 e una percentuale 0.0553% sono ambigue.
    Per questo la conversione frazione->percentuale NON avviene qui: usa
    parse_weight_series() che decide guardando l'intera colonna.
    """
    return parse_number(value, default=default)


class WeightUnit(str, Enum):
    """Unità in cui una FONTE dichiara i pesi delle holdings.

    Requisito #40: l'unità non si indovina, si dichiara. Ogni provider sa
    cosa restituisce la propria fonte perché è stato verificato su dati
    reali, e lo scrive qui. Solo l'import manuale di un file arbitrario può
    non sapere l'unità: in quel caso, e solo in quello, si usa l'euristica
    più sotto, che però è fragile (vedi il suo docstring).
    """

    PERCENT = "percent"      # 5.53 significa 5,53%   (iShares, Vanguard, UBS, SPDR, Xtrackers)
    FRACTION = "fraction"    # 0.0553 significa 5,53% (Amundi, WisdomTree)
    UNKNOWN = "unknown"      # solo import manuale


def apply_weight_unit(weights: list[float | None], unit: WeightUnit
                      ) -> tuple[list[float | None], list[str]]:
    """Converte i pesi in percentuale 0..100 secondo l'unità DICHIARATA.

    La conversione è deterministica: non dipende dai dati. I dati servono
    solo a un controllo di plausibilità a posteriori, che produce un
    avviso ma non cambia mai silenziosamente la scala.

    Restituisce (pesi_in_percentuale, avvisi).
    """
    notes: list[str] = []
    if unit is WeightUnit.FRACTION:
        out = [None if w is None else float(w) * 100.0 for w in weights]
    elif unit is WeightUnit.PERCENT:
        out = [None if w is None else float(w) for w in weights]
    else:
        out = normalize_weight_series(weights)
        notes.append(N_("Unità dei pesi non dichiarata dalla fonte: è stata "
                        "dedotta dalla scala dei valori. Verificare la somma."))
        return out, notes

    present = [w for w in out if w is not None]
    if present:
        mx = max(abs(w) for w in present)
        if mx > 100.5:
            notes.append(
                N_("Anomalia sulla scala dei pesi: la fonte è dichiarata "
                   "'{unita}' ma dopo la conversione il peso massimo è "
                   "{peso}. I valori NON sono stati riscalati: il dato va "
                   "verificato prima di usarlo.").format(unita=unit.value, peso=f"{mx:.2f}%"))
    return out, notes


def weights_are_fractions(weights: list[float]) -> bool:
    """Euristica di RIPIEGO: decide se una serie di pesi è frazione o percentuale.

    ATTENZIONE - da usare SOLO quando l'unità non è dichiarabile (import
    manuale di un file arbitrario). È fragile per costruzione: si basa sul
    fatto che la somma sia vicina a 1, quindi su un file PARZIALE o su un ETF
    le cui righe non sommano a 100% sbaglia, lasciando i pesi 100 volte più
    piccoli. Per le fonti dei provider si usa apply_weight_unit(), che
    converte in base a ciò che la fonte dichiara e non ai dati.

    Regola: se la somma è vicina a 1 e nessun valore supera 1.5 -> frazioni.
    """
    vals = [w for w in weights if w is not None]
    if not vals:
        return False
    total = sum(abs(v) for v in vals)
    if max(abs(v) for v in vals) > 1.5:
        return False
    return 0.5 <= total <= 1.5


def normalize_weight_series(weights: list[float | None]) -> list[float | None]:
    """Riporta una serie di pesi alla scala percentuale 0..100."""
    present = [w for w in weights if w is not None]
    if weights_are_fractions(present):
        return [None if w is None else w * 100.0 for w in weights]
    return list(weights)


_MONTHS = {
    "jan": 1, "gen": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "mag": 5,
    "jun": 6, "giu": 6, "jul": 7, "lug": 7, "aug": 8, "ago": 8, "sep": 9,
    "sept": 9, "set": 9, "oct": 10, "ott": 10, "nov": 11, "dec": 12, "dic": 12,
}

_DATE_PATTERNS = [
    (re.compile(r"^(\d{4})-(\d{2})-(\d{2})$"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(r"^(\d{4})(\d{2})(\d{2})$"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$"), lambda m: (int(m[3]), int(m[2]), int(m[1]))),
    (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$"), lambda m: (int(m[3]), int(m[2]), int(m[1]))),
    # dalla 1.7.0: gg-mm-aaaa (file dei broker e degli emittenti europei)
    (re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})$"), lambda m: (int(m[3]), int(m[2]), int(m[1]))),
]


_COMMA_DECIMAL = re.compile(r"^-?\d{1,3}(?:\.\d{3})*(?:,\d+)?$|^-?\d+(?:,\d+)?$")


def parse_comma_decimal(value) -> float | None:
    """Numero in formato italiano/europeo: punto = migliaia, virgola = decimali.

    DELIBERATAMENTE RIGIDO, come parse_dot_decimal per UBS: si usa solo dove
    l'unità e il formato della fonte sono NOTI (CSV iShares locale it_IT).
    Accetta "5,68", "79.449.505,09", "-0,02", "1.234".
    RIFIUTA "5.68" e qualunque forma con il punto come decimale: in quel caso
    restituisce None invece di indovinare (un "5.68" letto come 568 sarebbe un
    errore di 100x).
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        f = float(value)
        return None if f != f else f
    s = str(value).strip().strip('"').strip()
    s = s.replace("%", "").replace("\u00a0", "").replace(" ", "")
    if not s or s in {"-", "--", "n/a", "N/A", "NA", "None"}:
        return None
    if not _COMMA_DECIMAL.match(s):
        return None
    s = s.replace(".", "").replace(",", ".")
    try:
        f = float(s)
    except ValueError:
        return None
    return None if f != f else f


def parse_date(value) -> date | None:
    """Parsing tollerante di date nei formati usati dagli emittenti.

    Gestisce: 2026-09-10, 20260910, 10/09/2026, 10-Sep-2026, 10/Sept/2026,
    'Sep 10, 2026', datetime/date nativi.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)):
        s = str(int(value))
    else:
        s = str(value).strip()
    if not s:
        return None
    s = s.strip().strip('"').strip()
    for pat, conv in _DATE_PATTERNS:
        m = pat.match(s)
        if m:
            try:
                y, mo, d = conv(m)
                return date(y, mo, d)
            except ValueError:
                return None
    # 10-Sep-2026 / 10/Sept/2026 / 10 September 2026
    m = re.match(r"^(\d{1,2})[\s/\-]+([A-Za-z]{3,12})[\s/\-]+(\d{4})$", s)
    if m:
        mon = _MONTHS.get(m.group(2)[:4].lower()) or _MONTHS.get(m.group(2)[:3].lower())
        if mon:
            try:
                return date(int(m.group(3)), mon, int(m.group(1)))
            except ValueError:
                return None
    # Sep 10, 2026
    m = re.match(r"^([A-Za-z]{3,12})[\s\.]+(\d{1,2}),?\s+(\d{4})$", s)
    if m:
        mon = _MONTHS.get(m.group(1)[:4].lower()) or _MONTHS.get(m.group(1)[:3].lower())
        if mon:
            try:
                return date(int(m.group(3)), mon, int(m.group(2)))
            except ValueError:
                return None
    # ISO con orario
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    return None


def e_indirizzo_web(url) -> bool:
    """Vero se `url` è un indirizzo http(s): solo questi diventano collegamenti da aprire
    (dalla 1.14.0; un indirizzo letto da una fonte può essere scritto in qualsiasi modo)."""
    return bool(url) and str(url).strip().lower().startswith(("https://", "http://"))


ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")


def is_valid_isin(code: str | None) -> bool:
    """Valida un ISIN inclusa la cifra di controllo (Luhn su alfabeto esteso)."""
    if not code:
        return False
    code = code.strip().upper()
    if not ISIN_RE.match(code):
        return False
    digits = ""
    for ch in code[:-1]:
        digits += str(ord(ch) - 55) if ch.isalpha() else ch
    total, double = 0, True
    for ch in reversed(digits):
        d = int(ch)
        if double:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        double = not double
    check = (10 - (total % 10)) % 10
    return check == int(code[-1])


_ASSET_TYPE_RULES: list[tuple[re.Pattern, AssetType]] = [
    (re.compile(r"\b(equity|equities|stock|share|common|ordinary|azion|aandel)", re.I),
     AssetType.EQUITY),
    # Azioni privilegiate / di risparmio e ricevute di deposito: sono azioni.
    # Misurato il 16/09/2026 sui file Amundi (IE000KCKFHE8, LU0908500753):
    # 19 righe come "VOLKSWAGEN AG-PFD" o "PETROBRAS-PFD" restavano di tipo
    # ignoto perche' nessuna regola conosceva la sigla "PFD".
    # Amundi scrive il tipo come "DEPOSITORY_RECEIPT" (con il trattino basso):
    # fino alla 1.3.2 non era riconosciuto e la regola della liquidita' ("deposit")
    # lo prendeva per contanti, escludendo le ADR dall'analisi (verificato il
    # 26/10/2026 su LU2109787551: 5 righe, 0,44% del fondo).
    (re.compile(r"(\bpfd\b|\bprf\b|\bpref\b|preferred|preference|\badr\b|"
                r"\bgdr\b|deposit[ao]ry[ _]?receipts?)", re.I),
     AssetType.EQUITY),
    (re.compile(r"\b(equity_ordinary|equity_preferred|equity_adr|equity_gdr)", re.I), AssetType.EQUITY),
    (re.compile(r"\b(cash|liquidity|money ?market|deposits?\b|liquidit|contant)", re.I), AssetType.CASH),
    (re.compile(r"\b(future|futures|fwd|forward)", re.I), AssetType.FUTURE),
    (re.compile(r"\b(swap|trs|total return swap)", re.I), AssetType.SWAP),
    (re.compile(r"\b(option|warrant|derivative|cfd)", re.I), AssetType.DERIVATIVE),
    (re.compile(r"\b(collateral|collaterale)", re.I), AssetType.COLLATERAL),
    (re.compile(r"\b(receivable|crediti)", re.I), AssetType.RECEIVABLE),
    (re.compile(r"\b(payable|debiti)", re.I), AssetType.PAYABLE),
    (re.compile(r"\b(bond|note|debt|fixed ?income|treasury|govt|government|corporate bond|obblig|obligat)", re.I), AssetType.BOND),
    (re.compile(r"\b(fund|etf|ucits|sicav|collective)", re.I), AssetType.FUND),
]


def classify_asset_type(raw: str | None, *, name: str | None = None) -> AssetType:
    """Classifica il tipo di strumento dal campo 'asset class'/'type' del provider."""
    for candidate in (raw, name):
        if not candidate:
            continue
        s = str(candidate)
        for pat, at in _ASSET_TYPE_RULES:
            if pat.search(s):
                return at
    return AssetType.UNKNOWN


# --------------------------------------------------------------------------
# Testo dei file importati (dalla 1.7.0)
# --------------------------------------------------------------------------
def decodifica_testo(dati: bytes) -> str | None:
    """Testo di un file CSV/TXT con la sua codifica, o None se illeggibile.

    Riconosce UTF-16 (il "Testo Unicode" di Excel e molti export dei broker,
    con o senza BOM), UTF-8 con o senza BOM, Windows-1252 e Latin-1. Prima un
    file UTF-16 veniva letto come Latin-1: una tabella di caratteri nulli e
    un errore incomprensibile del modulo csv. I caratteri nulli rimasti si
    tolgono sempre (il modulo csv li rifiuta).
    """
    if not dati:
        return ""
    testo = None
    if dati[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            testo = dati.decode("utf-16")
        except UnicodeDecodeError:
            testo = None
    elif len(dati) >= 4:
        campione = dati[:4000]
        pari, dispari = campione[0::2], campione[1::2]
        if dispari.count(0) > 0.4 * len(dispari) and pari.count(0) < 0.1 * len(pari):
            codifica = "utf-16-le"
        elif pari.count(0) > 0.4 * len(pari) and dispari.count(0) < 0.1 * len(dispari):
            codifica = "utf-16-be"
        else:
            codifica = None
        if codifica:
            try:
                testo = dati[: len(dati) - (len(dati) % 2)].decode(codifica)
            except UnicodeDecodeError:
                testo = None
    if testo is None:
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                testo = dati.decode(enc)
                break
            except UnicodeDecodeError:
                continue
    if testo is None:
        return None
    return testo.lstrip("﻿").replace("\x00", "")


# --------------------------------------------------------------------------
# Importi inseriti dall'utente (finestra "Aggiungi ETF")
# --------------------------------------------------------------------------
_MIGLIAIA_PUNTO = re.compile(r"^\d{1,3}(\.\d{3})+(,\d+)?$")       # 25.000 / 1.234,56
_MIGLIAIA_VIRGOLA = re.compile(r"^\d{1,3}(,\d{3})+(\.\d+)?$")     # 25,000 / 1,234.56


def parse_importo(testo: str) -> tuple[float | None, str | None]:
    """Importo scritto come si usa nella lingua dell'interfaccia -> (valore, errore).

    Prima "25.000" diventava 25 euro: il punto era preso come virgola
    decimale. Ora segue le convenzioni italiane e rifiuta i casi ambigui
    invece di indovinarli:
      25000, 25000,50, 25.000, 1.234,56  -> accettati
      25,5 / 25.5                         -> 25,5 (decimale)
      25,000 (virgola + 3 cifre, senza punto) -> ambiguo: rifiutato
    """
    # Dalla 1.9.0 conta la lingua dell'interfaccia: in inglese "25,000" sono
    # venticinquemila e "25.000" è il caso ambiguo; nelle altre lingue il contrario.
    from app.i18n import lingua, tr
    from app.utils.formato import numero
    inglese = lingua() == "en"
    t = (testo or "").strip().replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    t = t.replace("\u20ac", "").replace("EUR", "").replace("eur", "")
    if not t:
        return None, tr("importo mancante")
    if t.startswith("-"):
        return None, tr("l'importo deve essere positivo")
    if _MIGLIAIA_PUNTO.match(t) and not (inglese and re.fullmatch(r"\d+\.\d{3}", t)):
        t = t.replace(".", "").replace(",", ".")
    elif _MIGLIAIA_VIRGOLA.match(t) and ("." in t or inglese):
        t = t.replace(",", "")                                  # 1,234.56 (inglese)
    elif re.fullmatch(r"\d+,\d{3}", t) or re.fullmatch(r"\d+\.\d{3}", t):
        # Il messaggio mostra le due letture possibili del numero scritto
        # (prima diceva sempre "mille o uno virgola zero?", anche per 25,000).
        intero, decimali = re.split(r"[.,]", t)
        cifre = int(intero + decimali)
        return None, tr("'{testo}' è ambiguo ({migliaia} euro o {decimale} euro?): "
                        "per {migliaia} euro scrivi {cifre}, senza separatori",
                        testo=testo, migliaia=numero(cifre, 0),
                        decimale=numero(float(f"{intero}.{decimali}"),
                                        len(decimali.rstrip("0"))),
                        cifre=cifre)
    elif re.fullmatch(r"\d+(,\d+)?", t):
        t = t.replace(",", ".")
    elif not re.fullmatch(r"\d+(\.\d+)?", t):
        return None, tr("importo '{testo}' non valido", testo=testo)
    try:
        v = float(t)
    except ValueError:
        return None, tr("importo '{testo}' non valido", testo=testo)
    if not isfinite(v) or v <= 0:
        return None, tr("l'importo deve essere positivo")
    return v, None
