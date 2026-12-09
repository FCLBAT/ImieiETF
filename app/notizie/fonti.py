"""Fonti delle notizie sugli ETF (dalla 1.7.0).

Criteri di scelta, verificati il 06/12/2026 su ogni fonte:

* testata giornalistica, istituzione o società di ricerca riconosciuta nel
  settore del risparmio gestito, con redazione e autori dichiarati;
* feed RSS/Atom PUBBLICO offerto dalla fonte stessa (niente aggregatori, niente
  pagine lette "a strappo"): il programma mostra titolo, data, autore e il
  sommario che la fonte pubblica nel feed, con il collegamento all'articolo
  originale, come fa qualunque lettore di feed;
* il robots.txt del sito consente la lettura del feed (ricontrollato dal
  programma a ogni giornata d'uso, vedi archivio.py) e la fonte non blocca i
  programmi automatici. Escluse per questo motivo: ETF Stream e Morningstar
  (risposta 403/202 di una protezione anti-bot, che non si aggira), EFAMA (403);
* notizie recenti (escluso ETF.com: il feed pubblico era fermo ad aprile 2026);
* per le fonti generaliste del settore si tengono solo le notizie che parlano di
  ETF (filtro sul titolo, sul sommario e sulle categorie). I contenuti
  sponsorizzati dichiarati come tali dalla fonte sono esclusi.

Le fonti sono per un pubblico professionale: stampa specializzata sugli ETF,
riviste per consulenti e selezionatori di fondi, ricerca sui flussi, autorità
di vigilanza europea.

Dalla 1.10.0 anche fonti in francese, tedesco e spagnolo, scelte con gli
stessi criteri e verificate il 06/12/2026 con il client del programma:
L'Agefi (sezione ETF) e Allnews (argomento ETF) in francese; Institutional
Money (esclusi gli «Advertorial», dichiarati come tali nel feed) e Börse
Frankfurt (Deutsche Börse) in tedesco; FundsPeople España e Funds Society
(sezioni ETF) in spagnolo. Escluse: Funds Magazine (403 ai programmi
automatici), FONDS professionell, DAS INVESTMENT, justETF ed extraETF (nessun
feed pubblico leggibile).

Dalla 1.11.0 tolta LSEG Lipper Alpha Insight: il robots.txt del sito
(verificato il 06/12/2026) esclude il percorso /feed/. RE_FLUSSI resta per
un'eventuale fonte sui flussi che lo consenta.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.i18n import N_

#: Tipi di fonte, nell'ordine in cui compaiono nel filtro della finestra.
TIPI = (N_("Stampa specializzata ETF"), N_("Risparmio gestito e consulenza"),
        N_("Ricerca e flussi"), N_("Vigilanza"))

#: Notizie che parlano di ETF e prodotti quotati affini (dalla 1.10.0 anche le parole
#: francesi, tedesche e spagnole: trackers, fonds indiciels, Indexfonds, fondos indexados...).
RE_ETF = re.compile(
    r"\bETFs?\b|\bETCs?\b|\bETNs?\b|\bETPs?\b|exchange[- ]traded|\bUCITS\b|\bindex funds?\b|"
    r"fondi indicizzati|\bindicizzat|gestione passiva|\bpassive (?:investing|funds?|management)|"
    r"smart beta|"
    r"\btrackers?\b|\bfonds indiciels?\b|\bgestion passive\b|"
    r"\bIndexfonds\b|\bbörsengehandelte[nrs]? (?:Index)?[Ff]onds\b|"
    r"\bpassive[nrs]? (?:Management|Investieren|Anlegen|Fonds)\b|"
    r"\bfondos? (?:indexados?|cotizados?)\b|\bgesti[oó]n pasiva\b", re.I)

#: Comunicati dell'autorita' di vigilanza che riguardano fondi, ETF, indici,
#: distribuzione ai risparmiatori e funzionamento dei mercati.
RE_VIGILANZA = re.compile(
    RE_ETF.pattern + r"|\bfunds?\b|\bfondi\b|asset manag|\bbenchmarks?\b|\bindices\b|\bindex\b|"
    r"\bMiFID|\bMiFIR|\bPRIIPs?\b|\bKIDs?\b|\bSFDR\b|\bESG\b|sustainab|investor protection|"
    r"retail invest|costs and charges|\bAIFs?\b|\bAIFMD\b|money market|securities lending|"
    r"consolidated tape|\bT\+1\b|settlement|market data", re.I)

#: Ricerca sui flussi: solo gli articoli su ETF e flussi dei fondi.
#: ("flows" al plurale, "inflows"/"outflows": "free cash flow" non e' un flusso
#: dei fondi)
RE_FLUSSI = re.compile(RE_ETF.pattern + r"|\bfund flows?\b|\bflows\b|\binflows?\b|\boutflows?\b",
                       re.I)


@dataclass(frozen=True)
class FonteNotizie:
    chiave: str
    nome: str
    tipo: str
    lingua: str                     # "it", "en", "fr", "de" o "es" (vedi LINGUE)
    feed: str                       # indirizzo del feed RSS/Atom pubblicato dalla fonte
    sito: str                       # pagina della fonte da aprire nel browser
    domini: tuple[str, ...]         # i collegamenti delle notizie devono stare qui
    descrizione: str
    #: solo le notizie che corrispondono (None = tutte: fonte dedicata agli ETF)
    filtro: re.Pattern | None = None
    #: collegamenti da escludere (contenuti sponsorizzati dichiarati dalla fonte)
    escludi_link: re.Pattern | None = None
    #: nota mostrata accanto alla fonte (es. articoli riservati agli abbonati)
    nota: str = ""
    #: categorie del feed da escludere (dalla 1.10.0: «Advertorial» di Institutional Money)
    escludi_categoria: re.Pattern | None = None


#: Lingue delle fonti, nell'ordine del filtro della finestra (dalla 1.10.0 anche
#: francese, tedesco e spagnolo), con l'intestazione Accept-Language delle richieste.
LINGUE = {"it": N_("Italiano"), "en": N_("Inglese"), "fr": N_("Francese"),
          "de": N_("Tedesco"), "es": N_("Spagnolo")}
ACCEPT_LANGUAGE = {"it": "it-IT,it;q=0.9,en;q=0.6", "en": "en-GB,en;q=0.9",
                   "fr": "fr-FR,fr;q=0.9,en;q=0.6", "de": "de-DE,de;q=0.9,en;q=0.6",
                   "es": "es-ES,es;q=0.9,en;q=0.6"}


FONTI: tuple[FonteNotizie, ...] = (
    FonteNotizie(
        "etfexpress", "ETF Express", TIPI[0], "en",
        "https://www.etfexpress.com/feed/", "https://www.etfexpress.com/",
        ("etfexpress.com",),
        N_("Testata dedicata all'industria degli ETF: lanci, emittenti, mercati, regole, "
           "con attenzione all'Europa.")),
    FonteNotizie(
        "ft_etfhub", "Financial Times - ETF Hub", TIPI[0], "en",
        "https://www.ft.com/etf-hub?format=rss", "https://www.ft.com/etf-hub",
        ("ft.com",),
        N_("Sezione del Financial Times dedicata agli ETF."),
        nota=N_("Gli articoli completi sono riservati agli abbonati del Financial Times.")),
    FonteNotizie(
        "etftrends", "ETF Trends (VettaFi)", TIPI[0], "en",
        "https://www.etftrends.com/feed", "https://www.etftrends.com/",
        ("etftrends.com",),
        N_("Notizie e analisi sugli ETF, soprattutto del mercato statunitense, per consulenti "
           "finanziari."),
        # «Content Hub»: articoli scritti dagli emittenti e pubblicati come
        # contenuto sponsorizzato. Non sono notizie della redazione.
        escludi_link=re.compile(r"content-hub", re.I),
        nota=N_("Esclusi gli articoli dei «Content Hub», scritti dagli emittenti.")),
    FonteNotizie(
        "etfworld", "ETFWorld", TIPI[0], "it",
        "https://www.etfworld.it/feed/", "https://www.etfworld.it/",
        ("etfworld.it",),
        N_("Testata italiana dedicata a ETF, ETC ed ETN: nuove quotazioni in Europa e su Borsa "
           "Italiana, emittenti, indici. Escluse le rubriche di commento generale."),
        # pubblica anche rubriche di mercato e di attualita' non legate agli ETF
        filtro=RE_ETF),
    FonteNotizie(
        "fundspeople", "FundsPeople Italia - ETF", TIPI[1], "it",
        "https://fundspeople.com/it/tag/etf/feed/", "https://fundspeople.com/it/",
        ("fundspeople.com",),
        N_("Rivista per i professionisti del risparmio gestito (selezionatori di fondi, "
           "consulenti, gestori): gli articoli della sezione ETF."),
        filtro=RE_ETF),
    FonteNotizie(
        "bluerating", "Bluerating - ETF", TIPI[1], "it",
        "https://www.bluerating.com/tag/etf/feed", "https://www.bluerating.com/",
        ("bluerating.com",),
        N_("Testata per consulenti finanziari e private banker: gli articoli della sezione "
           "ETF."),
        filtro=RE_ETF),
    FonteNotizie(
        "investmentweek", "Investment Week", TIPI[1], "en",
        "https://www.investmentweek.co.uk/feeds/rss", "https://www.investmentweek.co.uk/",
        ("investmentweek.co.uk",),
        N_("Settimanale britannico per gli investitori professionali: solo gli articoli che "
           "parlano di ETF."),
        filtro=RE_ETF),
    # ---- dalla 1.10.0: fonti in francese, tedesco e spagnolo (verificate il 06/12/2026)
    FonteNotizie(
        "agefi", "L'Agefi - ETF", TIPI[0], "fr",
        "https://www.agefi.fr/etf.rss", "https://www.agefi.fr/etf",
        ("agefi.fr",),
        N_("Quotidiano francese della finanza e del risparmio gestito: gli articoli della "
           "sezione ETF."),
        nota=N_("Parte degli articoli completi è riservata agli abbonati de L'Agefi.")),
    FonteNotizie(
        "allnews", "Allnews - ETF", TIPI[1], "fr",
        "https://www.allnews.ch/taxonomy/term/111/feed", "https://www.allnews.ch/tags/etf",
        ("allnews.ch",),
        N_("Testata svizzera in francese per i professionisti della finanza: gli articoli "
           "sull'argomento ETF.")),
    FonteNotizie(
        "institutionalmoney", "Institutional Money", TIPI[1], "de",
        "https://www.institutional-money.com/news.atom", "https://www.institutional-money.com/",
        ("institutional-money.com",),
        N_("Rivista in lingua tedesca per gli investitori istituzionali: solo gli articoli che "
           "parlano di ETF e di gestione passiva."),
        filtro=RE_ETF,
        # «Advertorial»: contenuti a pagamento, dichiarati come tali nella categoria del feed
        escludi_categoria=re.compile(r"^\s*advertorial\s*$", re.I),
        nota=N_("Esclusi gli articoli pubblicati come «Advertorial» (contenuti a pagamento).")),
    FonteNotizie(
        "boersefrankfurt", "Börse Frankfurt", TIPI[2], "de",
        "https://api.boerse-frankfurt.de/v1/feeds/news.rss", "https://www.boerse-frankfurt.de/etf",
        ("boerse-frankfurt.de",),
        N_("Notizie della Borsa di Francoforte (Deutsche Börse, che gestisce Xetra): solo quelle "
           "su ETF, ETC ed ETN, come il resoconto settimanale degli scambi e le nuove quotazioni."),
        filtro=RE_ETF),
    FonteNotizie(
        "fundspeople_es", "FundsPeople España - ETF", TIPI[1], "es",
        "https://fundspeople.com/es/tag/etf/feed/", "https://fundspeople.com/es/",
        ("fundspeople.com",),
        N_("Edizione spagnola della rivista per i professionisti del risparmio gestito: gli "
           "articoli della sezione ETF."),
        filtro=RE_ETF),
    FonteNotizie(
        "fundssociety", "Funds Society - ETF", TIPI[1], "es",
        "https://www.fundssociety.com/es/categoria/etf/feed/",
        "https://www.fundssociety.com/es/categoria/etf/",
        ("fundssociety.com",),
        N_("Testata in lingua spagnola per i professionisti del risparmio gestito e della "
           "consulenza: gli articoli della sezione ETF.")),
    FonteNotizie(
        "esma", N_("ESMA (autorità europea dei mercati)"), TIPI[3], "en",
        "https://www.esma.europa.eu/rss.xml", "https://www.esma.europa.eu/press-news/esma-news",
        ("esma.europa.eu",),
        N_("Comunicati della European Securities and Markets Authority: solo quelli su fondi, "
           "ETF, indici, tutela degli investitori e regole di mercato."),
        filtro=RE_VIGILANZA),
)

PER_CHIAVE = {f.chiave: f for f in FONTI}


#: Emittenti riconosciuti nel titolo e nel sommario delle notizie.
EMITTENTI: tuple[tuple[str, re.Pattern], ...] = tuple(
    (nome, re.compile(rx, re.I)) for nome, rx in (
        ("iShares / BlackRock", r"\biShares\b|\bBlackRock\b"),
        ("Amundi", r"\bAmundi\b|\bLyxor\b"),
        ("Vanguard", r"\bVanguard\b"),
        ("Xtrackers / DWS", r"\bXtrackers\b|\bDWS\b"),
        ("SPDR / State Street", r"\bSPDR\b|\bState Street\b|\bSSGA\b"),
        ("UBS", r"\bUBS\b"),
        ("Invesco", r"\bInvesco\b"),
        ("HSBC", r"\bHSBC\b"),
        ("J.P. Morgan", r"\bJ\.\s?P\.\s?Morgan\b|\bJPMorgan\b|\bJPM\b"),
        ("Franklin Templeton", r"\bFranklin\b"),
        ("VanEck", r"\bVan\s?Eck\b"),
        ("WisdomTree", r"\bWisdomTree\b"),
        ("Fidelity", r"\bFidelity\b"),
        ("Legal & General", r"\bLegal\s*&\s*General\b|\bL&G\b|\bLGIM\b"),
        ("Global X", r"\bGlobal X\b"),
        ("BNP Paribas AM", r"\bBNP Paribas\b"),
        ("Deka", r"\bDeka\b"),
        ("Ossiam", r"\bOssiam\b"),
        ("First Trust", r"\bFirst Trust\b"),
        ("Goldman Sachs AM", r"\bGoldman Sachs\b"),
    ))


def emittenti_citati(testo: str) -> list[str]:
    """Emittenti di ETF nominati nel testo, nell'ordine dell'elenco EMITTENTI."""
    if not testo:
        return []
    return [nome for nome, rx in EMITTENTI if rx.search(testo)]
