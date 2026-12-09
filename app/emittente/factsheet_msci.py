"""Factsheet pubblici MSCI: lettura per coordinate, senza API private o login."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from io import BytesIO
import re

from app.analytics.normalization import normalize_country, normalize_sector
from app.emittente.factsheet_amundi import _linee
from app.emittente.modelli import RIF_INDICE, RipartizionePubblicata, VocePubblicata
from app.i18n import N_


@dataclass(frozen=True)
class IndexSource:
    name: str
    url: str


ACWI = IndexSource("MSCI ACWI Index", "https://www.msci.com/documents/10199/255599/msci-acwi.pdf")
WORLD = IndexSource("MSCI World Index", "https://www.msci.com/documents/10199/178e6643-6ae6-47b9-82be-e1fc565ededb")
USA = IndexSource("MSCI USA Index", "https://www.msci.com/documents/10199/67a768a1-71d0-4bd0-8d7e-f7b53e8d0d9f")
# Corrispondenze esatte verificate nelle schede DWS. Mai matching per sottostringa:
# World ESG, ACWI IMI, fattoriali e hedged non sono intercambiabili con questi.
SOURCES = {
    "MSCI ACWI Index": ACWI,
    "MSCI Total Return Net World Index": WORLD,
    "MSCI World Index": WORLD,
    "MSCI Total Return Net USA Index": USA,
    "MSCI USA Index": USA,
}
_MONTHS = {m: i for i, m in enumerate(
    "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
_DATE = re.compile(r"^([A-Z]{3}) (\d{1,2}), (\d{4})$")
_LEGEND = re.compile(r"^([A-Za-z][A-Za-z &.,()/-]+?)\s+(\d+(?:\.\d+)?)%$")


def parse(content: bytes, isin: str, source: IndexSource, *, today=None) -> RipartizionePubblicata:
    from pdfminer.high_level import extract_pages
    if not content.startswith(b"%PDF"):
        raise ValueError(N_("MSCI: risposta non PDF (possibile pagina di errore)."))
    pages = list(extract_pages(BytesIO(content)))
    if len(pages) < 2:
        raise ValueError(N_("MSCI: documento incompleto."))
    first = [t for *_, t in _linee(pages[0])]
    if source.name + " (USD)" not in first:
        raise ValueError(N_("MSCI: identità dell'indice non corrispondente al benchmark."))
    for page in pages:
        lines = list(_linee(page))
        if any(t == "TOP 10 CONSTITUENTS" for *_, t in lines):
            break
    else:
        raise ValueError(N_("MSCI: tabella dei componenti non trovata."))
    dates = [m for x, _, y, t in lines
             if x < page.width / 2 and y > page.height * .9 and (m := _DATE.fullmatch(t))]
    if len(dates) != 1:
        raise ValueError(N_("MSCI: data della composizione non univoca."))
    m = dates[0]
    asof = date(int(m[3]), _MONTHS[m[1]], int(m[2]))
    if asof > (today or date.today()):
        raise ValueError(N_("MSCI: data della composizione nel futuro."))

    def anchor(text):
        matches = [r for r in lines if r[3] == text]
        if len(matches) != 1:
            raise ValueError(N_("MSCI: intestazione {intestazione} mancante o ambigua.").format(
                intestazione=text))
        return matches[0]

    top = anchor("TOP 10 CONSTITUENTS")
    weight_header = anchor("Wt. (%)")
    total = next((r for r in lines if r[3] == "Total" and r[0] >= top[0]), None)
    if total is None:
        raise ValueError(N_("MSCI: totale primi dieci mancante."))
    rows = sorted((r for r in lines if top[0] <= r[0] < top[0] + 20
                   and total[2] < r[2] < weight_header[2]), key=lambda r: -r[2])
    components = []
    for x, _, y, name in rows + [total]:
        weights = [float(t) for _, right, yy, t in lines
                   if abs(right - weight_header[1]) < 2 and abs(yy - y) < 2
                   and re.fullmatch(r"\d+(?:\.\d+)?", t)]
        if len(weights) != 1 or not 0 < weights[0] <= 100:
            raise ValueError(N_("MSCI: associazione titolo/peso non verificabile."))
        if name == "Total":
            if abs(sum(v.percentuale for v in components) - weights[0]) > .06:
                raise ValueError(N_("MSCI: totale primi dieci incoerente."))
        else:
            components.append(VocePubblicata(name, weights[0], name))
    if len(components) != 10 or sum(v.percentuale for v in components) > 100.06:
        raise ValueError(N_("MSCI: elenco primi dieci incompleto o incoerente."))

    sector_header = anchor("SECTOR WEIGHTS")
    country_header = next((r for r in lines if r[3] == "COUNTRY WEIGHTS"), None)
    split = country_header[0] if country_header else page.width
    sectors, countries = [], []
    for x, _, y, text in sorted(lines, key=lambda r: (-r[2], r[0])):
        if y >= sector_header[2] or not (m := _LEGEND.fullmatch(text)):
            continue
        name, weight = m[1], float(m[2])
        target, norm = (sectors, normalize_sector) if x < split else (countries, normalize_country)
        if not 0 <= weight <= 100:
            raise ValueError(N_("MSCI: peso fuori intervallo."))
        target.append(VocePubblicata(name, weight, norm(name)))
    if len(sectors) != 11 or len({v.etichetta_fonte for v in sectors}) != 11:
        raise ValueError(N_("MSCI: ripartizione settoriale incompleta."))
    for values in (sectors, countries):
        if values and (abs(sum(v.percentuale for v in values) - 100) > .12
                       or len({v.etichetta_fonte for v in values}) != len(values)):
            raise ValueError(N_("MSCI: ripartizione incoerente, nessuna normalizzazione applicata."))
    if country_header and not countries:
        raise ValueError(N_("MSCI: legenda geografica non leggibile."))
    return RipartizionePubblicata(
        etf_isin=isin, documento=N_("{indice} - factsheet MSCI").format(indice=source.name),
        fonte_url=source.url, data=asof, riferimento=RIF_INDICE,
        paesi=countries, settori=sectors, componenti=components,
        completa=False, decimali=2, benchmark=source.name,
        note=[N_("Fonte gratuita MSCI: pubblicazione periodica, normalmente mensile.") + " "
              + N_("La data del documento indica la data dei pesi, non quella del download."),
              N_("Settori: tutte le 11 categorie.") + " "
              + N_("Titoli: solo i primi 10, senza rinormalizzazione.") + " "
              + N_("Paesi: quelli pubblicati; Other raggruppa i restanti paesi."),
              N_("Composizione del benchmark, distinta dalle holdings effettive del fondo.") + " "
              + N_("Non viene inclusa nel look-through delle società.")])
