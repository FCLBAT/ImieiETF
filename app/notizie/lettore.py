"""Lettura dei feed RSS 2.0, RSS 1.0 (RDF) e Atom delle fonti di notizie.

Il lettore non inventa e non riassume: titolo, data, autore e sommario sono
quelli pubblicati dalla fonte. Il sommario viene solo ripulito dal codice HTML
e dalle frasi di servizio aggiunte dai siti ("L'articolo ... proviene da ...",
"Leggi tutto", inviti alla newsletter) e accorciato a una lunghezza leggibile.

Sicurezza: il feed arriva da Internet. Si rifiutano i documenti con
dichiarazioni di entità (DOCTYPE/ENTITY: attacchi di espansione), si accettano
solo collegamenti http/https verso i domini della fonte, si limita la
dimensione del documento e il numero di notizie lette.
"""
from __future__ import annotations

import hashlib
import html
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from app.i18n import N_
from app.notizie.fonti import FonteNotizie, emittenti_citati
from app.utils.xml_sicuro import dichiara_entita, testo_xml

#: dimensione massima di un feed accettato (i feed veri pesano 10-600 kB)
MAX_BYTE = 5 * 1024 * 1024
#: notizie lette al massimo da un solo feed
MAX_VOCI = 150
#: lunghezza massima del sommario mostrato
MAX_SOMMARIO = 700


class FeedNonValido(ValueError):
    """Il documento ricevuto non è un feed RSS/Atom leggibile."""


@dataclass
class Notizia:
    fonte: str                      # chiave della fonte (fonti.FONTI)
    titolo: str
    link: str
    data: datetime | None           # con fuso orario (UTC); None se la fonte non la scrive
    autore: str = ""
    sommario: str = ""
    categorie: list[str] = field(default_factory=list)
    uid: str = ""
    emittenti: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["data"] = self.data.isoformat() if self.data else None
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Notizia":
        data = d.get("data")
        try:
            data = datetime.fromisoformat(data) if data else None
            if data is not None and data.tzinfo is None:
                data = data.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            data = None
        return cls(fonte=str(d.get("fonte") or ""), titolo=str(d.get("titolo") or ""),
                   link=str(d.get("link") or ""), data=data,
                   autore=str(d.get("autore") or ""), sommario=str(d.get("sommario") or ""),
                   categorie=[str(c) for c in (d.get("categorie") or [])],
                   uid=str(d.get("uid") or ""),
                   emittenti=[str(e) for e in (d.get("emittenti") or [])])


# --------------------------------------------------------------------- testo
class _Testo(HTMLParser):
    """Testo visibile di un frammento HTML (senza script, stili, commenti)."""

    _SALTA = {"script", "style", "noscript", "iframe", "svg"}
    _A_CAPO = {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parti: list[str] = []
        self._salta = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SALTA:
            self._salta += 1
        elif tag in self._A_CAPO:
            self.parti.append(" ")

    def handle_endtag(self, tag):
        if tag in self._SALTA and self._salta:
            self._salta -= 1
        elif tag in self._A_CAPO:
            self.parti.append(" ")

    def handle_data(self, data):
        if not self._salta:
            self.parti.append(data)


#: frasi di servizio aggiunte dai siti in coda (o in testa) al sommario
_SERVIZIO = [
    re.compile(r"\bL['’]articolo\b.{0,300}?\bproviene da\b.{0,120}?\.?\s*$", re.I | re.S),
    re.compile(r"\bThe post\b.{0,300}?\bappeared first on\b.{0,120}?\.?\s*$", re.I | re.S),
    # dalla 1.10.0 le stesse frasi dei siti WordPress in francese, spagnolo e tedesco
    re.compile(r"\b(?:L['’]article|Cet article)\b.{0,300}?\best apparu en premier sur\b.{0,120}?"
               r"\.?\s*$", re.I | re.S),
    re.compile(r"\bLa entrada\b.{0,300}?\bse public[oó] primero en\b.{0,120}?\.?\s*$",
               re.I | re.S),
    re.compile(r"\bDer Beitrag\b.{0,300}?\berschien zuerst auf\b.{0,120}?\.?\s*$", re.I | re.S),
    re.compile(r"Se vuoi ricevere le principali notizie.*$", re.I | re.S),
    re.compile(r"Articolo creato dalla Redazione.*$", re.I | re.S),
    re.compile(r"\s*(?:\[(?:\.\.\.|…)\]|\[&hellip;\])\s*", re.I),
    re.compile(r"\s*(?:Leggi tutto|Continua a leggere|Read more|Continue reading|Lire la suite|"
               r"Weiterlesen|Mehr lesen|Leer m[aá]s|Seguir leyendo)\W*$", re.I),
    re.compile(r"^\s*To download the full .{0,80}? click\s*here\.?\s*", re.I),
]
#: sommario fatto solo di autore e data, dopo il titolo ("frqu Thu, 12/03/2026 - 13:41":
#: siti Drupal come Allnews, dalla 1.10.0): non è un sommario
_SOLO_AUTORE_DATA = re.compile(r"^\s*(?:\S{1,40}\s+)?(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), "
                               r"\d{2}/\d{2}/\d{4} - \d{2}:\d{2}\s*$")
#: "autore" che in realtà è la dicitura del diritto d'autore (L'Agefi)
_NON_AUTORE = re.compile(r"©|\bcopyright\b|droit de reproduction|all rights reserved|"
                         r"tous droits r[ée]serv", re.I)


def testo_pulito(frammento: str | None, *, massimo: int = MAX_SOMMARIO) -> str:
    """Testo leggibile da un frammento HTML (o testo semplice) di un feed."""
    if not frammento:
        return ""
    p = _Testo()
    try:
        p.feed(frammento)
        p.close()
        testo = "".join(p.parti)
    except Exception:                                  # noqa: BLE001 - HTML malformato
        testo = re.sub(r"<[^>]+>", " ", frammento)
    testo = html.unescape(testo).replace("\xa0", " ")
    testo = re.sub(r"\s+", " ", testo).strip()
    for rx in _SERVIZIO:
        testo = rx.sub(" ", testo).strip()
    testo = re.sub(r"\s+", " ", testo).strip()
    if len(testo) > massimo:
        taglio = testo[:massimo].rsplit(" ", 1)[0].rstrip(",;:-–")
        testo = taglio + " …"
    return testo


# ---------------------------------------------------------------------- date
def leggi_data(testo: str | None) -> datetime | None:
    """Data di un feed (RFC 822 per RSS, ISO 8601 per Atom e Dublin Core), in UTC."""
    if not testo:
        return None
    s = testo.strip()
    d = None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2})?))?", s)
            if not m:
                return None
            try:
                d = datetime.fromisoformat(m.group(1) + ("T" + m.group(2) if m.group(2) else ""))
            except ValueError:
                return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


# ------------------------------------------------------------------ feed XML
def _locale(tag) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _figli(el, nome: str):
    return [c for c in el if _locale(c.tag) == nome]


def _testo_figlio(el, *nomi: str) -> str:
    for nome in nomi:
        for c in _figli(el, nome):
            t = "".join(c.itertext()).strip()
            if t:
                return t
    return ""


def _link(el) -> str:
    for c in _figli(el, "link"):
        href = c.get("href")
        if href and c.get("rel", "alternate") == "alternate":
            return href.strip()
        t = (c.text or "").strip()
        if t:
            return t
    for c in _figli(el, "link"):
        if c.get("href"):
            return c.get("href").strip()
    guid = _figli(el, "guid")
    if guid and (guid[0].get("isPermaLink", "true").lower() == "true"):
        return (guid[0].text or "").strip()
    return ""


def _autore(el) -> str:
    a = _autore_grezzo(el)
    return "" if _NON_AUTORE.search(a) else a


def _autore_grezzo(el) -> str:
    a = _testo_figlio(el, "creator")
    if a:
        return a
    for c in _figli(el, "author"):
        nome = _testo_figlio(c, "name")
        if nome:
            return nome
        t = (c.text or "").strip()
        # RSS 2.0: "indirizzo@dominio (Nome Cognome)": si tiene solo il nome
        m = re.search(r"\(([^)]+)\)\s*$", t)
        if m:
            return m.group(1).strip()
        if t and "@" not in t:
            return t
    return ""


def _categorie(el) -> list[str]:
    out = []
    for c in _figli(el, "category"):
        t = (c.get("term") or c.text or "").strip()
        if t and t.lower() not in {x.lower() for x in out}:
            out.append(t)
    return out[:8]


def _sezioni_esma(grezzo: str) -> tuple[str, str]:
    """ESMA mette nel sommario sezione e introduzione in campi con classi proprie."""
    sezione = intro = ""
    m = re.search(r'field--name-field-news-section.*?<div class="field__item">(.*?)</div>',
                  grezzo, re.S)
    if m:
        sezione = testo_pulito(m.group(1), massimo=80)
    m = re.search(r'field--name-field-news-introduction[^>]*>(.*?)</div>', grezzo, re.S)
    if m:
        intro = m.group(1)
    return sezione, intro


def dominio_ammesso(link: str, domini: tuple[str, ...]) -> bool:
    """True se il collegamento è http(s) e punta a uno dei domini della fonte."""
    try:
        p = urlsplit(link)
    except ValueError:
        return False
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    host = p.hostname.lower()
    return any(host == d or host.endswith("." + d) for d in domini)


def leggi_feed(contenuto: bytes, fonte: FonteNotizie) -> list[Notizia]:
    """Notizie di un feed, già filtrate per pertinenza e ripulite.

    Solleva FeedNonValido se il documento non è un feed RSS/Atom.
    """
    contenuto = contenuto or b""
    if len(contenuto) > MAX_BYTE:
        raise FeedNonValido(N_("documento troppo grande ({dimensione} kB)").format(
            dimensione=len(contenuto) // 1024))
    # Dalla 1.10.0: righe vuote prima della dichiarazione XML (difetto frequente dei
    # siti WordPress, per esempio Funds Society) non rendono illeggibile il feed
    contenuto = contenuto.lstrip(b" \t\r\n")
    if not contenuto:
        raise FeedNonValido(N_("risposta vuota"))
    testa = contenuto[:65536].lower()
    # dalla 1.14.0 si cerca in tutto il documento, e il testo lo decodifica Python
    testo = testo_xml(contenuto)
    if dichiara_entita(testo):
        raise FeedNonValido(N_("il documento dichiara entità XML: rifiutato per sicurezza"))
    if testa.lstrip().startswith(b"<!doctype html") or b"<html" in testa[:512]:
        raise FeedNonValido(N_("la fonte ha restituito una pagina web invece del feed"))
    try:
        radice = ET.fromstring(testo)
    except ET.ParseError as exc:
        raise FeedNonValido(N_("XML non leggibile ({errore})").format(errore=exc)) from exc
    if _locale(radice.tag) not in ("rss", "feed", "rdf"):
        raise FeedNonValido(N_("documento <{elemento}> non riconosciuto come feed").format(
            elemento=_locale(radice.tag)))

    voci = [el for el in radice.iter() if _locale(el.tag) in ("item", "entry")][:MAX_VOCI]
    out: list[Notizia] = []
    visti: set[str] = set()
    for el in voci:
        titolo = testo_pulito(_testo_figlio(el, "title"), massimo=300)
        link = _link(el)
        if not titolo or not link or not dominio_ammesso(link, fonte.domini):
            continue
        if fonte.escludi_link is not None and fonte.escludi_link.search(link):
            continue
        grezzo = _testo_figlio(el, "description", "summary")
        if not grezzo:
            grezzo = _testo_figlio(el, "encoded", "content")[:5000]
        categorie = _categorie(el)
        if fonte.escludi_categoria is not None and any(
                fonte.escludi_categoria.search(c) for c in categorie):
            continue
        m_data = re.search(r'datetime="([^"]+)"', grezzo)
        if "news-introduction" in grezzo:
            sezione, intro = _sezioni_esma(grezzo)
            if sezione and sezione not in categorie:
                categorie.insert(0, sezione)
            if intro:
                grezzo = intro
        sommario = testo_pulito(grezzo)
        if sommario.lower().startswith(titolo.lower()):
            sommario = sommario[len(titolo):].strip(" -–:.")
        if _SOLO_AUTORE_DATA.match(sommario):
            sommario = ""
        data = leggi_data(_testo_figlio(el, "pubdate", "published", "updated", "date",
                                        "issued", "modified"))
        if data is None and m_data:
            # ESMA: nessuna data nel feed, solo <time datetime="..."> nel sommario
            data = leggi_data(m_data.group(1))
        if fonte.filtro is not None and not fonte.filtro.search(
                " ".join([titolo, sommario, " ".join(categorie)])):
            continue
        uid = _testo_figlio(el, "guid", "id") or link
        chiave = hashlib.sha1(f"{fonte.chiave}|{uid}".encode("utf-8", "replace")).hexdigest()[:20]
        if chiave in visti:
            continue
        visti.add(chiave)
        out.append(Notizia(fonte=fonte.chiave, titolo=titolo, link=link, data=data,
                           autore=_autore(el)[:120], sommario=sommario, categorie=categorie,
                           uid=chiave, emittenti=emittenti_citati(f"{titolo} {sommario}")))
    return out
