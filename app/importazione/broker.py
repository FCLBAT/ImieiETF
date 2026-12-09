"""Import del portafoglio dal file esportato dal broker (dalla 1.5.0).

I broker (Fineco, Directa, Degiro, ...) permettono di scaricare l'elenco dei
titoli posseduti come CSV o foglio Excel. I formati cambiano da broker a
broker e nel tempo, per questo il programma NON si affida a posizioni fisse:

  1. legge il file (CSV con qualunque separatore, XLSX, XLS, tabella HTML
     salvata con estensione .xls);
  2. trova la riga di intestazione e propone quale colonna è l'ISIN, quale
     la quantità, quale il controvalore (riconoscendo i nomi usati in
     italiano, inglese, tedesco, olandese, francese e spagnolo);
  3. capisce se i numeri sono scritti all'italiana (1.234,56) o
     all'inglese (1,234.56) guardando TUTTE le celle della colonna; se il
     file non permette di deciderlo, chiede;
  4. mostra un'anteprima in cui l'utente sceglie le righe da importare (gli
     ETF sono preselezionati: nome con "ETF"/"UCITS" o ISIN presente nei
     cataloghi degli emittenti) e può correggere le colonne.

Gli importi possono venire dal controvalore (euro) oppure dalla quantità:
in quel caso l'ETF entra "in quote" e l'importo si calcola dal NAV ufficiale
(vedi app.analytics.valutazione). Il file del broker resta sul computer: si
leggono solo ISIN, quantità e controvalore.
"""
from __future__ import annotations

import csv
import html as _html
import io
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from app.i18n import N_
from app.utils.parsing import is_valid_isin

#: nomi di colonna riconosciuti (minuscoli, senza accenti); l'ordine conta:
#: prima i nomi esatti, poi quelli contenuti.
COLONNE: dict[str, list[str]] = {
    "isin": ["isin", "codice isin", "cod. isin", "cod isin", "symbol/isin", "ticker/isin",
             "isin code", "isin-code", "code isin", "codigo isin", "wkn/isin", "isin/wkn"],
    "quantita": ["quantita", "qta", "q.ta", "qty", "quantity", "amount", "aantal", "anzahl",
                 "stuck", "stueck", "quantite", "cantidad", "nominale", "n. titoli",
                 "numero titoli", "pezzi", "quote", "shares", "units", "position"],
    "valore": ["valore in eur", "value in eur", "waarde in eur", "wert in eur", "valeur en eur",
               "valor en eur",
               # dalla 1.7.0: il controvalore DI MERCATO prima di quello generico
               # (con "Controvalore di carico | Controvalore di mercato" si prendeva
               # il costo d'acquisto)
               "controvalore di mercato", "controvalore mercato", "controvalore di mercato €",
               "controvalore di mercato eur", "ctv di mercato", "valore corrente",
               "current value",
               "controvalore", "controvalore eur", "controvalore (eur)",
               "controvalore €", "ctv", "ctv. mercato", "ctv mercato", "ctv. di mercato",
               "valore di mercato", "valore mercato", "valore di mercato €",
               "valore di mercato eur", "market value", "market value (eur)", "valore attuale",
               "valore", "value", "marktwert", "valore €", "valore (eur)"],
    "prezzo": ["prezzo", "prezzo di mercato", "p.zo di mercato", "p.zo mercato",
               "ultimo prezzo", "prezzo attuale", "chiusura", "closing", "slotkoers",
               "schlusskurs", "price", "last price", "cours"],
    "nome": ["prodotto", "product", "titolo", "descrizione", "strumento", "nome", "name",
             "produkt", "produit", "producto", "denominazione", "description", "security"],
    "valuta": ["divisa", "valuta", "currency", "devise", "waehrung", "moneda"],
}
ETICHETTE = {"isin": "ISIN", "quantita": N_("Quantità (quote)"),
             "valore": N_("Controvalore (EUR)"),
             "prezzo": N_("Prezzo"), "nome": N_("Nome"), "valuta": N_("Valuta")}

#: Intestazioni tipiche dei broker, per dire all'utente quale formato e' stato
#: riconosciuto. Il riconoscimento NON cambia la lettura (sempre per nome).
FIRME_BROKER = [
    ("Degiro", {"symbol/isin", "ticker/isin"}),
    ("Fineco", {"valore di mercato €", "p.zo di mercato", "p.zo medio di carico"}),
    ("Directa", {"ctv. mercato", "ctv mercato", "prezzo medio"}),
]


def _norm(v) -> str:
    t = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode()
    t = re.sub(r"\s+", " ", t.replace(" ", " ")).strip().lower().rstrip(":")
    return t


def _norm_simbolo(v) -> str:
    """Come _norm ma conserva il simbolo dell'euro (alcuni broker lo usano nei nomi)."""
    t = re.sub(r"\s+", " ", str(v or "").replace(" ", " ")).strip().lower()
    t = unicodedata.normalize("NFKD", t.replace("€", "\x00")).encode("ascii", "ignore").decode()
    return t.replace("\x00", "€").rstrip(":")


# ------------------------------------------------------------- lettura file
class FileNonLeggibile(Exception):
    pass


def _da_html(testo: str) -> list[list[str]]:
    righe = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", testo, re.S | re.I):
        celle = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S | re.I)
        righe.append([_html.unescape(re.sub(r"<[^>]+>", " ", c)).strip() for c in celle])
    return righe


def leggi_file(percorso: str | Path) -> tuple[list[list], str]:
    """(righe, formato) da CSV, XLSX, XLS o HTML salvato come .xls."""
    dati = Path(percorso).read_bytes()
    if not dati:
        raise FileNonLeggibile(N_("Il file è vuoto."))
    if dati[:2] == b"PK":
        from app.utils.xlsxread import read_sheet_rows
        try:
            righe, _ = read_sheet_rows(dati)
        except Exception as exc:                    # noqa: BLE001
            raise FileNonLeggibile(N_("Foglio Excel non leggibile: {errore}").format(
                errore=exc)) from exc
        return righe, "xlsx"
    if dati[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        try:
            import xlrd
        except ImportError as exc:                  # pragma: no cover
            raise FileNonLeggibile(N_("Lettura dei file .xls non disponibile.")) from exc
        try:
            wb = xlrd.open_workbook(file_contents=dati)
        except Exception as exc:                    # noqa: BLE001
            raise FileNonLeggibile(N_("File .xls non leggibile: {errore}").format(
                errore=exc)) from exc
        sh = wb.sheet_by_index(0)
        return [sh.row_values(r) for r in range(sh.nrows)], "xls"
    from app.utils.parsing import decodifica_testo
    testo = decodifica_testo(dati)
    if testo is None:
        raise FileNonLeggibile(N_("Codifica del file non riconosciuta."))
    if re.search(r"<table", testo[:20000], re.I):
        righe = _da_html(testo)
        if righe:
            return righe, "html"
    campione = testo[:8000]
    try:
        delim = csv.Sniffer().sniff(campione, delimiters=",;\t|").delimiter
    except csv.Error:
        conteggi = {d: campione.count(d) for d in (";", "\t", ",", "|")}
        delim = max(conteggi, key=conteggi.get)
    try:
        return [r for r in csv.reader(io.StringIO(testo), delimiter=delim)], "csv"
    except csv.Error as exc:
        raise FileNonLeggibile(N_("Il file non è un CSV leggibile ({errore}).").format(
            errore=exc)) from exc


# ------------------------------------------------------------- colonne
#: colonne di costo (prezzo medio, controvalore di carico): mai prese per il
#: controvalore o il prezzo di mercato quando il nome e' solo "contenuto"
_COSTO = re.compile(r"carico|acquist|medio|media\b|\bcosto?\b|\bcost\b|book|purchase|average|"
                    r"investit|\bpmc\b|einstand|kauf|aankoop", re.I)


def _trova(intestazione: list, nomi: list[str], esclusi: set[int],
           scarta: re.Pattern | None = None) -> int | None:
    norme = [_norm_simbolo(c) for c in intestazione]
    semplici = [_norm(c) for c in intestazione]
    for nome in nomi:                                   # nome esatto
        for i, (n, s) in enumerate(zip(norme, semplici)):
            if i not in esclusi and (n == nome or s == _norm(nome)):
                return i
    for nome in nomi:                                   # nome contenuto
        if len(nome) < 4:
            continue
        for i, s in enumerate(semplici):
            if i not in esclusi and _norm(nome) in s and not (scarta and scarta.search(s)):
                return i
    return None


def proponi_mappatura(intestazione: list) -> dict[str, int]:
    out: dict[str, int] = {}
    usati: set[int] = set()
    for campo in ("isin", "valore", "quantita", "prezzo", "nome", "valuta"):
        i = _trova(intestazione, COLONNE[campo], usati,
                   _COSTO if campo in ("valore", "prezzo") else None)
        if i is not None:
            out[campo] = i
            usati.add(i)
    return out


def trova_intestazione(righe: list[list], limite: int = 40) -> int:
    """Riga che riconosce più colonne (a parità, quella con l'ISIN)."""
    migliore, punti = 0, -1
    for i, riga in enumerate(righe[:limite]):
        m = proponi_mappatura(riga)
        p = len(m) + (2 if "isin" in m else 0)
        if p > punti:
            migliore, punti = i, p
    return migliore


def broker_riconosciuto(intestazione: list) -> str | None:
    nomi = {_norm_simbolo(c) for c in intestazione} | {_norm(c) for c in intestazione}
    for broker, firma in FIRME_BROKER:
        if nomi & firma:
            return broker
    return None


# ------------------------------------------------------------- numeri
_IT = re.compile(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$|^-?\d+,\d{1,2}$|^-?\d+,\d{4,}$")
_EN = re.compile(r"^-?\d{1,3}(,\d{3})+(\.\d+)?$|^-?\d+\.\d{1,2}$|^-?\d+\.\d{4,}$")


def _pulisci(v) -> str:
    t = str(v).strip().replace(" ", "").replace(" ", "").replace("'", "")
    t = re.sub(r"(?i)eur|€|\$|usd|chf|gbp", "", t)
    return t.strip()


#: "1.500", "104,520", "15,000": un solo gruppo di tre cifre dopo il separatore.
#: Puo' essere sia un separatore delle migliaia sia un decimale (prezzi a 3
#: decimali): da solo non dice nulla sul formato del file.
_AMBIGUO = re.compile(r"^-?\d{1,3}[.,]\d{3}$")


def rileva_decimale(valori: list) -> str | None:
    """',' (italiano), '.' (inglese) o None se il file non permette di dirlo.

    Dalla 1.7.0 i valori ambigui ("1.500", "104,520") non contano: prima un
    file Fineco con prezzi a tre decimali risultava "inglese" o indeciso e le
    quantità "1.500" diventavano 1,5.
    """
    it = en = 0
    for v in valori:
        if v is None or isinstance(v, (int, float)):
            continue
        t = _pulisci(v)
        if _AMBIGUO.match(t):
            continue
        if _IT.match(t):
            it += 1
        elif _EN.match(t):
            en += 1
    if it and not en:
        return ","
    if en and not it:
        return "."
    return None


def numeri_ambigui(valori: list) -> bool:
    """True se qualche valore si leggerebbe diversamente all'italiana e all'inglese."""
    for v in valori:
        if v is None or isinstance(v, (int, float)):
            continue
        if _AMBIGUO.match(_pulisci(v)):
            return True
    return False


def numero(v, decimale: str | None) -> float | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    t = _pulisci(v)
    if not t or t in ("-", "--"):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if decimale == ",":
        t = t.replace(".", "").replace(",", ".")
    elif decimale == ".":
        t = t.replace(",", "")
    else:
        if "," in t and "." in t:
            t = t.replace(".", "").replace(",", ".") if t.rfind(",") > t.rfind(".") \
                else t.replace(",", "")
        elif "," in t:
            t = t.replace(",", ".")
        # un solo punto: lettura inglese (ambigua: per questo si chiede)
    try:
        x = float(t)
    except ValueError:
        return None
    return -x if neg else x


# ------------------------------------------------------------- righe
@dataclass
class RigaBroker:
    indice: int                       # riga nel file (0 = prima)
    isin: str | None
    nome: str
    quantita: float | None
    valore: float | None
    prezzo: float | None
    valuta: str | None
    etf_probabile: bool = False
    note: list[str] = field(default_factory=list)

    @property
    def importabile(self) -> bool:
        return bool(self.isin) and ((self.valore or 0) > 0 or (self.quantita or 0) > 0)


_ETF = re.compile(r"\b(ETF|UCITS|ETC|INDEX FUND|TRACKER)\b|\bISHARES\b|\bXTRACKERS\b|"
                  r"\bVANGUARD\b|\bAMUNDI\b|\bSPDR\b|\bLYXOR\b|\bINVESCO\b|\bVANECK\b|"
                  r"\bWISDOMTREE\b|\bHSBC\b.*\bETF\b|\bJPM\b|\bFIDELITY\b.*\bETF\b", re.I)


_INDICE = re.compile(r"\b(MSCI|FTSE|S&P|STOXX|NASDAQ|BLOOMBERG|BARCLAYS|SOLACTIVE|"
                    r"MORNINGSTAR|RUSSELL|DJ|DOW JONES|NIKKEI|TOPIX|CORE|WORLD|GOVT|"
                    r"AGGREGATE|CORP|BOND|TREASURY)\b", re.I)


def estrai_righe(righe: list[list], intestazione: int, mappatura: dict[str, int], *,
                 decimale: str | None = None, isin_noti: set[str] | None = None
                 ) -> tuple[list[RigaBroker], str | None]:
    """Righe del file -> RigaBroker. Restituisce anche il separatore usato."""
    isin_noti = {i.upper() for i in (isin_noti or set())}
    corpo = righe[intestazione + 1:]

    def cella(r, campo):
        i = mappatura.get(campo)
        return r[i] if i is not None and i < len(r) else None

    if decimale is None:
        campione = []
        for r in corpo:
            for campo in ("valore", "quantita", "prezzo"):
                campione.append(cella(r, campo))
        decimale = rileva_decimale(campione)
    out: list[RigaBroker] = []
    for k, r in enumerate(corpo):
        if not any(str(c or "").strip() for c in r):
            continue
        isin_testo = str(cella(r, "isin") or "").strip().upper()
        m = re.search(r"\b([A-Z]{2}[A-Z0-9]{9}\d)\b", isin_testo)
        isin = m.group(1) if m and is_valid_isin(m.group(1)) else None
        nome = str(cella(r, "nome") or "").strip()
        if not isin and not nome:
            continue
        riga = RigaBroker(indice=intestazione + 1 + k, isin=isin, nome=nome or (isin or ""),
                          quantita=numero(cella(r, "quantita"), decimale),
                          valore=numero(cella(r, "valore"), decimale),
                          prezzo=numero(cella(r, "prezzo"), decimale),
                          valuta=(str(cella(r, "valuta") or "").strip().upper() or None))
        if not isin:
            if isin_testo or nome:
                riga.note.append(N_("ISIN mancante o non valido: riga non importabile"))
        else:
            riga.etf_probabile = (bool(_ETF.search(nome)) or isin in isin_noti
                                  or (isin[:2] in ("IE", "LU") and bool(_INDICE.search(nome))))
        if riga.valore is not None and riga.valore < 0:
            riga.note.append(N_("controvalore negativo: ignorato"))
            riga.valore = None
        if riga.quantita is not None and riga.quantita <= 0:
            riga.quantita = None
        if riga.valuta and riga.valuta not in ("EUR", "") and riga.valore is not None \
                and "valore" in mappatura and _norm(righe[intestazione][mappatura["valore"]]).find("eur") < 0:
            riga.note.append(N_("controvalore in {valuta}? Verificare che sia in euro").format(
                valuta=riga.valuta))
        out.append(riga)
    return out, decimale


def unisci_doppioni(righe: list[RigaBroker]) -> list[RigaBroker]:
    """Lo stesso ISIN su più righe (es. due depositi): si sommano quantità e valori."""
    per_isin: dict[str, RigaBroker] = {}
    altre: list[RigaBroker] = []
    for r in righe:
        if not r.isin:
            altre.append(r)
            continue
        if r.isin in per_isin:
            p = per_isin[r.isin]
            p.quantita = (p.quantita or 0) + (r.quantita or 0) or None
            p.valore = (p.valore or 0) + (r.valore or 0) or None
            if N_("più righe nel file: sommate") not in p.note:
                p.note.append(N_("più righe nel file: sommate"))
        else:
            per_isin[r.isin] = r
    return list(per_isin.values()) + altre
