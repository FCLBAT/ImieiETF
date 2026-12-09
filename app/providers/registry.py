"""Registro provider + matrice di verifica mostrata nell'interfaccia."""
from __future__ import annotations

from dataclasses import dataclass

from app.i18n import N_
from app.providers.amundi import AmundiProvider
from app.providers.base import ETFProvider
from app.providers.franklin import FranklinProvider
from app.providers.hsbc import HSBCProvider
from app.providers.invesco import InvescoProvider
from app.providers.ishares import ISharesProvider
from app.providers.jpmorgan import JPMorganProvider
from app.providers.manual import ManualProvider
from app.providers.spdr import SPDRProvider
from app.providers.vanguard import VanguardProvider
from app.providers.vaneck import VanEckProvider
from app.providers.xtrackers import XtrackersProvider

#: Ordine di tentativo del resolver. I provider con un indice ISIN completo
#: vengono provati per primi (nessuna richiesta inutile ai siti degli altri).
#:
#: Dalla 1.11.0 NON ci sono più UBS e WisdomTree: i loro siti rifiutano il
#: programma (UBS: 403 a ogni richiesta con il suo nome; WisdomTree: verifica
#: anti-bot Cloudflare e "Disallow: /api" sul percorso delle posizioni). Le
#: classi restano in app/providers/ubs.py e wisdomtree.py, non registrate.
PROVIDER_CLASSES: list[type[ETFProvider]] = [
    ISharesProvider,      # indice ISIN completo (screener), in cache
    AmundiProvider,       # indice ISIN completo (API), in cache
    SPDRProvider,         # indice ISIN completo (fund finder), in cache
    HSBCProvider,         # dalla 1.5.0: catalogo ETF (API nav/funds), in cache
    VanguardProvider,     # indice per sweep di portId, costruito una volta sola
    XtrackersProvider,    # dalla 1.11.0: indice dalle sitemap, posizioni solo a mano
    JPMorganProvider,     # dalla 1.5.0: JSON product-data per ISIN (sonda senza retry)
    # Aggiunti il 28/11/2026 (verificati su dati reali il 27/11/2026):
    FranklinProvider,     # catalogo ISIN dalla sitemap prodotti, in cache
    VanEckProvider,       # catalogo ISIN dal fund explorer, in cache (non serve piu' l'hint)
    InvescoProvider,      # scheda JSON per ISIN (sonda senza retry: '{}' se non e' suo)
]

#: Provider che il committente considera release blocker (dalla 1.11.0 senza UBS
#: e WisdomTree, non più interrogati; Xtrackers resta: riconoscimento automatico).
MANDATORY_PROVIDER_KEYS = (
    "amundi", "vanguard", "ishares", "spdr", "xtrackers",
)

#: Dalla 1.11.0. Emittenti i cui ETF si aggiornano SOLO con l'import manuale
#: perché il sito rifiuta i programmi: nome come lo salvano le versioni
#: precedenti -> motivo mostrato all'utente.
EMITTENTI_SOLO_MANUALI: dict[str, str] = {
    "UBS ETF": N_("Il sito di UBS rifiuta le richieste dei programmi come questo: le posizioni "
                  "degli ETF UBS non si scaricano in automatico."),
    "WisdomTree": N_("Il sito di WisdomTree blocca i programmi con una verifica anti-bot e il suo "
                     "robots.txt esclude il percorso delle posizioni: le posizioni degli ETF "
                     "WisdomTree non si scaricano in automatico."),
}


@dataclass(frozen=True)
class ProviderVerification:
    provider: str
    method: str
    official_source: str
    complete_holdings: str
    date_present: str
    real_test: str
    fallback: str


#: MATRICE DI VERIFICA - riflette test realmente eseguiti il 2026-09-12.
#: "NON VERIFICATO" significa esattamente quello: nessun automatismo e' stato
#: implementato su supposizioni.
VERIFICATION_MATRIX: list[ProviderVerification] = [
    ProviderVerification(
        "iShares / BlackRock",
        N_("JSON ufficiale (holdings.all) + CSV ufficiale come fallback; locale e "
           "targetSite presi dal sito su cui il prodotto è pubblicato (UK en_GB / IT it_IT)"),
        "www.ishares.com /varnish-api/.../get-product-data + blackrock.com get-fund-document",
        N_("Sì - 1321 righe su IE00B4L5Y983, con ISIN dei titoli"),
        N_("Sì - asOfDate 20260910"),
        N_("OK - download reale, somma pesi 99,9999%; DE0002635299 (domicilio DE, sito IT) "
           "verificato il 2026-09-13 con locale it_IT: 53 righe, somma 99,99997%"),
        N_("CSV ufficiale, poi import manuale"),
    ),
    ProviderVerification(
        "Amundi ETF (incl. ex Lyxor)",
        N_("API POST ufficiale getProductsData (composition)"),
        "www.amundietf.nl /mapi/ProductAPI/getProductsData",
        N_("Sì - 1254 righe su IE000BI8OT95, con ISIN dei titoli"),
        N_("Sì - campo date per riga (2026-09-09)"),
        N_("OK - download reale, somma pesi 1,00000; rilevato ETF swap LU1681043599 (88 righe)"),
        N_("Import manuale"),
    ),
    ProviderVerification(
        "Xtrackers / DWS",
        N_("Dalla 1.11.0: riconoscimento dalle sitemap del catalogo; posizioni dal file XLSX "
           "'constituent' scaricato dall'utente con il browser e importato"),
        "etf.deutsche-am.com /{it-it,de-de,en-gb}/sitemap.xml",
        N_("Sì - 1273 righe su IE00BJ0KDQ92, con ISIN dei titoli (file importato)"),
        N_("Data di esportazione del file (nome del foglio), se non la indichi a mano"),
        N_("Robots.txt di DWS del 06/12/2026: Disallow per /etfdata/ e /api/. Il programma "
           "non scarica più il file né la scheda JSON; le sitemap sono consentite"),
        N_("Import manuale (obbligatorio): pulsante «Scarica dal sito dell'emittente»"),
    ),
    ProviderVerification(
        "SPDR / State Street",
        N_("XLSX ufficiale holdings-daily + fund finder JSON per ISIN->file"),
        "www.ssga.com /library-content/.../holdings-daily-emea-en-{key}.xlsx",
        N_("Sì - con ISIN e SEDOL dei titoli"),
        N_("Sì - riga 'Holdings As Of' (10-Sep-2026)"),
        N_("OK - download reale 58.173 byte; fund finder 176 ETF UCITS"),
        N_("Import manuale"),
    ),
    ProviderVerification(
        "VanEck",
        N_("Catalogo fund explorer (ISIN -> sigla del fondo) + JSON holdings della pagina "
           "prodotto; PCF CSV solo con hint manuale"),
        "www.vaneck.com /Main/FundListingUcits/GetFundData/ + /Main/HoldingsBlock/GetContent/",
        N_("Sì - con ISIN dei titoli, paese e settore (60 righe su IE00BQQP9F84)"),
        N_("Sì - campo AsOfDate (2026-11-26)"),
        N_("OK - verificato il 2026-11-27 su 18 ETF. Il catalogo completo arriva solo dopo "
           "la scelta 'tipo di investitore' che il sito mostra a ogni visitatore: il "
           "programma dichiara 'investitore privato, Italia'"),
        N_("Import manuale"),
    ),
    ProviderVerification(
        "WisdomTree",
        N_("dataspanapi (ISIN->productName) -> pagina prodotto (classID) -> "
           "endpoint JSON /api/fund-holdings"),
        "dataspanapi.wisdomtree.com/funddetails/calendar_year_performance + "
        "www.wisdomtree.com/api/fund-holdings/{classID}",
        N_("Sì - 71 righe su classID 1123138; SENZA ISIN dei titoli e SENZA paese"),
        N_("Sì - campo dt (2026-09-10)"),
        N_("Dalla 1.11.0 non interrogato: verifica anti-bot Cloudflare a ogni client HTTP "
           "(dal 13/09/2026) e robots.txt con Disallow per /api, il percorso delle posizioni"),
        N_("Import manuale (obbligatorio): scaricare il file dalla pagina dell'ETF"),
    ),
    ProviderVerification(
        "Invesco",
        N_("API JSON delle pagine prodotto: scheda della classe per ISIN + 'holdings/fund'"),
        "dng-api.invesco.com /cache/v1/accounts/en_GB/shareclasses/{ISIN}[/holdings/fund]",
        N_("Sì - 2088 righe su IE000716YHJ7 con ISIN dei titoli; SENZA paese e SENZA "
           "settore; pesi a 2 decimali"),
        N_("Sì - campo effectiveDate (2026-11-26)"),
        N_("OK - verificato il 2026-11-27 su 9 ETF (fisici, sintetici, obbligazionari, "
           "materie prime); metodo di replica dichiarato dalla fonte; ETC ed ETP fisici "
           "restano non scomponibili"),
        N_("Import manuale"),
    ),
    ProviderVerification(
        "Vanguard",
        N_("GraphQL ufficiale borHoldings con paginazione (header X-Consumer-ID: uk2)"),
        "www.vanguard.co.uk /gpx/graphql",
        N_("Sì - 4285 holdings su IE00BK5BQT80, 1500 per pagina; SENZA ISIN dei "
           "titoli (si usa il SEDOL)"),
        N_("Sì - effectiveDate, ma il dato è MENSILE (31/07/2026 al 13/09/2026)"),
        N_("OK - verificato il 2026-09-13; la pagina prodotto mostra 10 righe, "
           "l'endpoint ne restituisce 4285"),
        N_("Import manuale"),
    ),
    ProviderVerification(
        "UBS ETF",
        N_("Token anonimo -> ISIN/instId -> GraphQL getConstituentsExcel "
           "(segmento retail italiano etf.emwh, locale en_IT_RETL)"),
        "www.ubs.com /app/HA4/api/graphql/ + /api/etf-funddetail-services/*",
        N_("Sì - 1180 posizioni su IE00BD4TXV59 con ISIN e SEDOL; SENZA settore "
           "e SENZA paese"),
        N_("Sì - campo date (2026-09-09)"),
        N_("Dalla 1.11.0 non interrogato: il sito risponde 403 a ogni richiesta che porta il "
           "nome del programma (verificato il 06/12/2026 su API e pagine pubbliche)"),
        N_("Import manuale (obbligatorio): scaricare il file dalla pagina dell'ETF"),
    ),
    ProviderVerification(
        "HSBC Asset Management",
        N_("Catalogo ETF dall'API del fund centre (token anonimo) + file delle posizioni "
           "del link 'Holdings' + profilo dall'API detail"),
        "www.assetmanagement.hsbc.co.uk /api/v1/nav/funds + "
        "/api/v1/download/document/{isin}/gb/en/holdings",
        N_("Sì - 1.311 righe su IE00B4X9L533 (.xls) con ISIN e paese; SENZA settore "
           "(completato da altri emittenti); alcuni obbligazionari senza pesi (calcolati "
           "dai valori di mercato) e senza ISIN"),
        N_("Sì - riga 'Date' del file (23/10/2026) o colonna PortfolioDate"),
        N_("OK - verificato il 28/10/2026 su 2 ETF; catalogo di 56 fondi / 118 classi; "
           "robots.txt rispettato (Crawl-delay 2)"),
        N_("Import manuale"),
    ),
    ProviderVerification(
        "J.P. Morgan Asset Management",
        N_("JSON product-data della pagina di prodotto (dailyHoldingsAll)"),
        "am.jpmorgan.com /FundsMarketingHandler/product-data?cusip={ISIN}",
        N_("Sì - 255 righe su IE00BF4G7076, 296 su IE00BDFC6G93, con ISIN e paese; "
           "SENZA settore (completato da altri emittenti)"),
        N_("Sì - effectiveDate (27/10/2026)"),
        N_("OK - verificato il 28/10/2026 su 3 ETF; un ISIN di altri emittenti risponde 500"),
        N_("Import manuale"),
    ),
    ProviderVerification(
        "Fidelity International (ETF)",
        N_("NON AUTOMATIZZABILE nel rispetto delle regole del sito"),
        "fidelityinternational.com / fidelity-italia.it /api/ce/fdh/etf/FullFundHoldings.xlsx",
        N_("Il file completo esiste, ma il robots.txt dei siti Fidelity esclude per gli "
           "accessi automatici tutti i file .xlsx (Disallow: /*.xlsx*)"),
        N_("Non verificata (file non scaricato)"),
        N_("VERIFICATO il 28/10/2026: gli elenchi JSON dei fondi (FundList, FundSearch) non "
           "comprendono gli ETF UCITS; www.fidelity-etfs.com rifiuta la connessione"),
        N_("Import manuale (obbligatorio): scaricare il file dalla pagina dell'ETF"),
    ),
    ProviderVerification(
        "Franklin Templeton",
        N_("Sitemap prodotti (ISIN -> fundid) + GraphQL ufficiale della pagina prodotto"),
        "www.franklintempleton.lu /api/pds/price-and-performance (operazione Holdings)",
        N_("Sì - 280 righe su IE00BHZRQZ17 con ISIN dei titoli; SENZA paese e SENZA settore"),
        N_("Sì - campo asofdatestd (2026-11-26)"),
        N_("OK - verificato il 2026-11-27 su 15 ETF (azionari, obbligazionari), somma pesi "
           "99,9-100,4%; replica dichiarata solo per gli ETF indicizzati"),
        N_("Import manuale"),
    ),
]


def build_providers(http, store) -> list[ETFProvider]:
    return [cls(http, store) for cls in PROVIDER_CLASSES]


def manual_provider(http, store) -> ManualProvider:
    return ManualProvider(http, store)
