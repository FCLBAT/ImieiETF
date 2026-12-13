"""Celle "sicure" per CSV ed Excel (dalla 1.7.0).

Un solo posto per quattro regole che valgono per ogni file esportato:

* **decimali con la virgola** nei CSV: i file usano il punto e virgola come
  separatore e si aprono con un doppio clic in Excel italiano, che legge
  "19.800000" come 19 milioni e 800 mila (il punto è il separatore delle
  migliaia). Prima della 1.7.0 i pesi diventavano numeri enormi e gli importi
  testo (somma = 0);
* **niente formule**: un nome che inizia con =, +, -, @ (anche arrivato da un
  file di un emittente) in Excel diventerebbe una formula, persino un
  collegamento. Nei CSV si antepone un apostrofo, nell'Excel la cella resta testo;
* **niente caratteri di controllo**: Excel non li accetta e un solo carattere
  bloccava l'intera esportazione;
* **niente cartelle del PC** (dalla 1.14.0): di un file si scrive solo il nome. Nel
  percorso c'è il nome dell'utente di Windows, e un file esportato si manda ad altri.

Dalla 1.8.0 il formato dei CSV si sceglie in Impostazioni (SETTINGS.csv_format):
**italiano** (come sopra: ';' fra le colonne, virgola decimale) oppure
**internazionale** (',' fra le colonne, punto decimale: Excel in inglese,
Python, R, database). Le altre regole (BOM UTF-8, niente formule, niente
caratteri di controllo, date AAAA-MM-GG) valgono per tutti e due.
"""
from __future__ import annotations

import contextvars
import csv
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from app.i18n import N_


@dataclass(frozen=True)
class FormatoCsv:
    separatore: str          # fra le colonne
    decimale: str            # separatore decimale
    etichetta: str           # per l'interfaccia (in italiano: si mostra con tr_testo)
    descrizione: str         # per suggerimenti e LEGGIMI (idem)


FORMATI_CSV: dict[str, FormatoCsv] = {
    "it": FormatoCsv(";", ",", N_("Europeo (punto e virgola, virgola decimale)"),
                     N_("colonne separate da punto e virgola, numeri con la virgola decimale "
                        "(19,8): si aprono con un doppio clic in Excel in italiano, francese, tedesco "
                                 "o spagnolo")),
    "int": FormatoCsv(",", ".", N_("Internazionale (virgola, punto decimale)"),
                      N_("colonne separate da virgola, numeri con il punto decimale (19.8): "
                         "formato standard per Excel in inglese, Python, R e database")),
}

#: formato in uso per i CSV scritti da questo thread (vedi formato_csv())
_FORMATO = contextvars.ContextVar("formato_csv", default="it")


def formato_corrente() -> FormatoCsv:
    return FORMATI_CSV.get(_FORMATO.get(), FORMATI_CSV["it"])


@contextmanager
def formato_csv(chiave: str | None):
    """Dentro il blocco i CSV si scrivono nel formato scelto ("it" o "int").

    Senza chiave (None) vale l'impostazione dell'utente (SETTINGS.csv_format).
    """
    if chiave is None:
        from app.config import SETTINGS
        chiave = getattr(SETTINGS, "csv_format", "it")
    token = _FORMATO.set(chiave if chiave in FORMATI_CSV else "it")
    try:
        yield formato_corrente()
    finally:
        _FORMATO.reset(token)

#: "19.800000", "-617.28": numero scritto con il punto decimale
_NUMERO_PUNTO = re.compile(r"^-?\d+\.\d+$")
#: testo che e' un numero (resta com'e', anche se inizia con il segno meno)
_NUMERICO = re.compile(r"^[-+]?\d+(?:[.,]\d+)?$")
#: caratteri con cui un foglio di calcolo fa iniziare una formula
_INIZIO_FORMULA = ("=", "+", "-", "@", "\t", "\r")
#: caratteri di controllo non ammessi in un file Excel (come openpyxl)
_CONTROLLO = re.compile(r"[\000-\010]|[\013-\014]|[\016-\037]")


#: le cartelle di un percorso («C:\Users\…\», anche con «/», e «\\server\…\»);
#: dopo «Users» anche il nome dell'utente, pure se il percorso finisce lì
_PARTE = r"[^\\/:*?\"<>|\r\n]+"
_CARTELLE = re.compile(
    rf"(?<![A-Za-z])[A-Za-z]:[\\/]+(?:(?:Users|Utenti)[\\/]+{_PARTE}(?:[\\/]+|$|(?=[:*?\"<>|\r\n])))?"
    rf"(?:{_PARTE}[\\/]+)*"
    rf"|(?<![\w:/\\])(?:\\\\+|//)(?:{_PARTE}[\\/]+)+", re.IGNORECASE)


def senza_cartelle(testo: str) -> str:
    """«C:\\Users\\…\\holdings.csv» -> «holdings.csv»; gli indirizzi web non cambiano."""
    if ":" not in testo and "\\\\" not in testo and "//" not in testo:
        return testo
    return _CARTELLE.sub("", testo)


def senza_controllo(testo: str) -> str:
    """Toglie i caratteri di controllo (tranne tabulazione e a capo)."""
    return _CONTROLLO.sub("", testo)


def numero_decimale(x: float, cifre: int = 6, decimale: str = ",") -> str:
    """0.00001 -> '0,00001'; 12.5 -> '12,5' (mai la notazione 1e-05).

    Con decimale="." (formato internazionale) 12.5 -> '12.5'.
    """
    testo = f"{x:.{cifre}f}"
    if "." in testo:
        testo = testo.rstrip("0").rstrip(".")
    return "0" if testo in ("-0", "") else testo.replace(".", decimale)


def cella_csv(v, decimale: str | None = None) -> str:
    """Valore pronto per una cella di un CSV.

    decimale: "," (formato italiano) o "."; None = quello del formato in uso.
    """
    if decimale is None:
        decimale = formato_corrente().decimale
    if v is None:
        return ""
    if isinstance(v, bool):
        return "si" if v else "no"
    if isinstance(v, datetime):
        return v.isoformat(sep=" ", timespec="seconds")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return numero_decimale(v, decimale=decimale) \
            if v == v and abs(v) != float("inf") else ""
    testo = senza_cartelle(senza_controllo(str(v)))
    if _NUMERO_PUNTO.match(testo):
        return testo.replace(".", decimale)
    if testo.startswith(_INIZIO_FORMULA) and not _NUMERICO.match(testo):
        return "'" + testo
    return testo


def scrivi_csv(path: Path, intestazione: list[str], righe, formato: str | None = None) -> Path:
    """CSV con BOM UTF-8 e celle sicure, nel formato in uso (o in quello indicato)."""
    fmt = FORMATI_CSV.get(formato) if formato else formato_corrente()
    fmt = fmt or FORMATI_CSV["it"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        wr = csv.writer(f, delimiter=fmt.separatore)
        wr.writerow(intestazione)
        for r in righe:
            wr.writerow([cella_csv(v, fmt.decimale) for v in r])
    return path


def numero_da_csv(testo: str, decimale: str = ",") -> float:
    """Il contrario di cella_csv per i numeri: '19,8' -> 19.8 (per prove e strumenti).

    Con decimale="." (formato internazionale) il testo si legge così com'è.
    """
    if decimale == ".":
        return float(testo)
    return float(str(testo).replace(".", "").replace(",", ".")) if "," in str(testo) \
        else float(testo)


def testo_excel(v):
    """Valore pronto per una cella Excel: testi senza caratteri di controllo e senza le
    cartelle del PC."""
    if isinstance(v, str):
        return senza_cartelle(senza_controllo(v))
    return v


def disattiva_formule(wb) -> int:
    """Le celle che openpyxl ha preso per formule (testo che inizia con '=')
    tornano testo: il programma non scrive mai formule. Restituisce quante."""
    n = 0
    for ws in wb.worksheets:
        for riga in ws.iter_rows():
            for c in riga:
                if c.data_type == "f":
                    c.data_type = "s"
                    n += 1
    return n
