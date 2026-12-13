"""XML che arriva da fuori, letto con prudenza (dalla 1.14.0).

Il lettore XML di Python (Expat) è scritto in C e ogni tanto vi si trova un difetto; quasi
tutti riguardano documenti in UTF-16 o in codifiche insolite, oppure le dichiarazioni del
DOCTYPE. Notizie, cambi della BCE e fogli Excel non ne hanno bisogno: qui il testo lo
decodifica Python, e i documenti con quelle parti non arrivano al lettore.

* ``testo_xml``: i byte di un documento scaricato -> testo già decodificato. Al lettore un
  testo arriva sempre in UTF-8, qualunque codifica dichiari;
* ``dichiara_entita``: vero se il documento contiene dichiarazioni di entità;
* ``parte_xml_insolita``: per le parti XML di un file Excel, che legge openpyxl: vero se
  non sono scritte come le scrivono Excel e gli altri programmi (UTF-8, niente DOCTYPE).
"""
from __future__ import annotations

import codecs
import re

_DICHIARAZIONE = re.compile(rb"^\s*<\?xml\s(.*?)\?>", re.DOTALL)
_CODIFICA = re.compile(rb"\bencoding\s*=\s*[\"']\s*([^\"']*?)\s*[\"']")
#: commenti e istruzioni, che possono stare prima dell'elemento principale
_CONTORNO = re.compile(rb"<!--.*?-->|<\?.*?\?>", re.DOTALL)
#: codifiche di un byte per carattere (o UTF-8) che si accettano se dichiarate
_AMMESSE = {"utf-8", "ascii", "iso8859-1", "iso8859-15", "cp1252"}
#: quanto si guarda di una parte XML di un file Excel
INIZIO = 64 * 1024


def _codifica_dichiarata(inizio: bytes) -> str:
    """Nome normalizzato della codifica dichiarata: «utf-8» se manca, "" se è ignota."""
    m = _DICHIARAZIONE.match(inizio)
    m = _CODIFICA.search(m[1]) if m else None
    if m is None:
        return "utf-8"
    try:
        return codecs.lookup(m[1].decode("ascii")).name
    except (LookupError, ValueError):
        return ""


def testo_xml(contenuto: bytes | str) -> str:
    """Il documento come testo. I byte che non si possono leggere diventano «�»."""
    if isinstance(contenuto, str):
        return contenuto
    if contenuto.startswith(codecs.BOM_UTF8):
        return contenuto[len(codecs.BOM_UTF8):].decode("utf-8", errors="replace")
    if contenuto.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return contenuto.decode("utf-16", errors="replace")
    codifica = _codifica_dichiarata(contenuto[:INIZIO])
    return contenuto.decode(codifica if codifica in _AMMESSE else "utf-8", errors="replace")


def dichiara_entita(testo: str) -> bool:
    """Le entità dichiarate servono solo agli attacchi (nei feed e nei cambi non ce ne sono)."""
    return "<!entity" in testo.lower()


def sembra_xml(inizio: bytes) -> bool:
    """Vero per un testo che comincia con «<», in qualunque codifica: una parte di un file
    Excel può chiamarsi come vuole, conta che cosa contiene."""
    resto = inizio.replace(b"\x00", b"").lstrip(b"\xef\xbb\xbf\xff\xfe \t\r\n")
    return resto.startswith(b"<") or (not resto and len(inizio) >= INIZIO)


def parte_xml_insolita(inizio: bytes) -> bool:
    """`inizio`: i primi INIZIO byte di una parte XML di un file Excel.

    Il DOCTYPE può stare solo prima dell'elemento principale: prima di quello si
    accettano soltanto la dichiarazione XML, le istruzioni e i commenti interi.
    """
    if b"\x00" in inizio or inizio.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return True                                    # UTF-16: nell'UTF-8 lo zero non c'è mai
    senza_bom = inizio.removeprefix(codecs.BOM_UTF8)
    if _codifica_dichiarata(senza_bom) not in _AMMESSE:
        return True
    resto = _CONTORNO.sub(b"", senza_bom)
    if len(inizio) >= INIZIO and b"<" not in resto:
        return True                                    # tutto contorno: il seguito non si vede
    return resto.partition(b"<")[2][:1] in (b"!", b"?")
