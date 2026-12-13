"""Verifica il robots.txt di ogni fonte usata dal programma.

Scarica il robots.txt di ciascun sito, con lo stesso User-Agent del programma,
e controlla se gli INDIRIZZI REALMENTE USATI dai provider, dalle pagine degli
emittenti, dai cambi BCE, dalle notizie e (dalla 1.14.0) dall'avviso di versione
nuova (api.github.com) sono consentiti. Le regole sono quelle
che il programma applica a ogni richiesta dalla 1.11.0 (app/networking/robots.py,
RFC 9309: regola più lunga, Allow a parità, "*" e "$", query compresa).

Perché esiste: durante lo sviluppo è emerso che `etf.dws.com/robots.txt`
contiene `Disallow: /etfdata/*`, il percorso da cui si scaricava il file dei
costituenti Xtrackers. È una cosa da sapere e decidere, non da scoprire per caso.

Non modifica il programma: stampa un rapporto e scrive docs/ROBOTS_REPORT.md.

Uso:  .venv\\Scripts\\python.exe tools\\check_robots.py
"""
from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests                                                      # noqa: E402

from app.config import SETTINGS                                      # noqa: E402
from app.networking.robots import RegoleRobots                       # noqa: E402

#: (fonte, uso, indirizzo di esempio come lo costruisce il codice, automatico?)
#: "automatico" False = fonte che il programma NON interroga da solo (solo
#: import manuale): resta nell'elenco per documentare perché.
PERCORSI = [
    # --- iShares / BlackRock
    ("ishares", "catalogo prodotti",
     "https://www.ishares.com/varnish-api/blk-product-screener-server/api/v1/"
     "product-screener/product-data", True),
    ("ishares", "posizioni (v2)",
     "https://www.ishares.com/varnish-api/uk-retail01-product-data/product-data/"
     "api/v2/get-product-data", True),
    ("ishares", "posizioni (blackrock v1)",
     "https://www.blackrock.com/varnish-api/uk-retail01-product-data/product-data/"
     "api/v1/get-product-data", True),
    ("ishares", "pagina di prodotto IT",
     "https://www.ishares.com/it/investitore-privato/it/prodotti/253743/x", True),
    ("ishares", "pagina di prodotto UK",
     "https://www.ishares.com/uk/individual/en/products/253743/x", True),
    ("ishares", "pagina di prodotto NL",
     "https://www.ishares.com/nl/particuliere-belegger/nl/producten/253743/x", True),
    # --- Amundi
    ("amundi", "API prodotti e composizione",
     "https://www.amundietf.nl/mapi/ProductAPI/getProductsData", True),
    ("amundi", "report mensile PDF",
     "https://www.amundietf.it/pdfDocuments/monthly-factsheet/LU0908500753/"
     "ITA/ITA/RETAIL/ETF/20260831", True),
    # --- SPDR
    ("spdr", "fund finder",
     "https://www.ssga.com/bin/v1/ssmp/fund/fundfinder", True),
    ("spdr", "posizioni XLSX",
     "https://www.ssga.com/library-content/products/fund-data/etfs/emea/"
     "holdings-daily-emea-en-spyl-gy.xlsx", True),
    ("spdr", "pagina di prodotto",
     "https://www.ssga.com/uk/en_gb/intermediary/etfs/state-street-spdr-msci-world-ucits-etf-acc-sppw-gy", True),
    # --- HSBC
    ("hsbc", "token anonimo",
     "https://www.assetmanagement.hsbc.co.uk/api/v1/token/issue", True),
    ("hsbc", "catalogo",
     "https://www.assetmanagement.hsbc.co.uk/api/v1/nav/funds", True),
    ("hsbc", "profilo",
     "https://www.assetmanagement.hsbc.co.uk/api/v1/detail/presentation", True),
    ("hsbc", "posizioni",
     "https://www.assetmanagement.hsbc.co.uk/api/v1/download/document/"
     "IE00B4X9L533/gb/en/holdings", True),
    ("hsbc", "pagina del fondo",
     "https://www.assetmanagement.hsbc.co.uk/en/individual-investor/funds/IE00B4X9L533",
     True),
    # --- Vanguard
    ("vanguard", "GraphQL posizioni",
     "https://www.vanguard.co.uk/gpx/graphql", True),
    ("vanguard", "pagina di prodotto",
     "https://www.vanguard.co.uk/professional/product/etf/equity/9679/x", True),
    # --- Xtrackers / DWS
    ("xtrackers", "scheda JSON (non più usata dalla 1.11.0)",
     "https://etf.dws.com/api/pdp/en-gb/etf/IE00BJ0KDQ92/pdpMetaTagsTealium", False),
    ("xtrackers", "posizioni JSON (non più usate dalla 1.11.0)",
     "https://etf.dws.com/api/pdp/en-gb/etf/IE00BJ0KDQ92/holdings", False),
    ("xtrackers", "pagina di prodotto (solo nel browser dalla 1.11.0)",
     "https://etf.dws.com/en-gb/IE00BJ0KDQ92/", False),
    ("xtrackers", "sitemap del catalogo",
     "https://etf.deutsche-am.com/it-it/sitemap.xml", True),
    ("xtrackers", "file XLSX dei costituenti (fino alla 1.10.0)",
     "https://etf.dws.com/etfdata/export/GBR/ENG/excel/product/constituent/"
     "IE00BJ0KDQ92/", False),
    ("msci", "factsheet dell'indice (non più usato)",
     "https://www.msci.com/documents/10199/255599/msci-acwi.pdf", False),
    # --- J.P. Morgan
    ("jpmorgan", "product-data JSON",
     "https://am.jpmorgan.com/FundsMarketingHandler/product-data?cusip=IE00BF4G7076", True),
    ("jpmorgan", "pagina di prodotto",
     "https://am.jpmorgan.com/gb/en/asset-management/adv/products/x-ie00bf4g7076", True),
    # --- Franklin Templeton
    ("franklin", "sitemap prodotti",
     "https://www.franklintempleton.lu/binaries/content/assets/global/sitemaps/google/"
     "en-lu_product.xml", True),
    ("franklin", "API posizioni",
     "https://www.franklintempleton.lu/api/pds/price-and-performance", True),
    # --- VanEck
    ("vaneck", "catalogo",
     "https://www.vaneck.com/Main/FundListingUcits/GetFundData/", True),
    ("vaneck", "posizioni",
     "https://www.vaneck.com/Main/HoldingsBlock/GetContent/?blockid=194732&pageid=233164"
     "&ticker=1", True),
    ("vaneck", "dettagli del fondo",
     "https://www.vaneck.com/Main/FundDetailsBlock/GetContent/", True),
    ("vaneck", "file PCF",
     "https://www.vaneck.com/it/it/equity-etf/smh-pcf-xls/", True),
    ("vaneck", "scelta del tipo di investitore",
     "https://www.vaneck.com/it/it/?disclaimer=true&audience=retail&al=it", True),
    # --- Invesco
    ("invesco", "scheda della classe",
     "https://dng-api.invesco.com/cache/v1/accounts/en_GB/shareclasses/IE00B60SX394"
     "?idType=isin", True),
    ("invesco", "posizioni",
     "https://dng-api.invesco.com/cache/v1/accounts/en_GB/shareclasses/IE00B60SX394/"
     "holdings/fund?idType=isin", True),
    # --- fonti solo manuali
    ("ubs", "token (solo import manuale dalla 1.11.0)",
     "https://www.ubs.com/app/HA4/api/api/token-service/get-token", False),
    ("ubs", "GraphQL posizioni (solo import manuale dalla 1.11.0)",
     "https://www.ubs.com/app/HA4/api/graphql/", False),
    ("wisdomtree", "posizioni JSON (solo import manuale)",
     "https://www.wisdomtree.com/api/fund-holdings/1123138", False),
    ("wisdomtree", "risoluzione ISIN (solo import manuale dalla 1.11.0)",
     "https://dataspanapi.wisdomtree.com/funddetails/calendar_year_performance"
     "?isin=IE00BDVPNG13", False),
    ("fidelity", "file XLSX (solo import manuale)",
     "https://www.fidelity-italia.it/api/ce/fdh/etf/FullFundHoldings.xlsx", False),
    # --- cambi
    ("bce", "cambi giornalieri",
     "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml", True),
    ("bce", "cambi ultimi 90 giorni",
     "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml", True),
]


def _notizie() -> list[tuple[str, str, str, bool]]:
    from app.notizie.fonti import FONTI
    return [("notizie", f.nome, f.feed, True) for f in FONTI]


def _github() -> list[tuple[str, str, str, bool]]:
    """Dalla 1.14.0: l'avviso di versione nuova chiede a GitHub il numero dell'ultima
    versione, al massimo una volta al giorno. L'indirizzo del progetto è scritto in un
    posto solo (REPOSITORY_GITHUB in app/config.py): qui si usa quello che usa il
    programma, API_ULTIMA_VERSIONE."""
    from app.config import API_ULTIMA_VERSIONE
    return [("github", "ultima versione del programma", API_ULTIMA_VERSIONE, True)]


def scarica_robots(origine: str) -> tuple[str, str | None]:
    """(esito, testo). Stesse regole del programma: 4xx = nessun divieto."""
    try:
        r = requests.get(origine + "/robots.txt", timeout=20,
                         headers={"User-Agent": SETTINGS.user_agent})
    except Exception as exc:                          # noqa: BLE001
        return f"non raggiungibile ({type(exc).__name__})", None
    if r.status_code == 200:
        return "200", r.text
    if 400 <= r.status_code < 500:
        return f"{r.status_code} (nessun divieto)", ""
    return f"{r.status_code} (errore del server)", None


def main() -> int:
    cache: dict[str, tuple[str, RegoleRobots | None]] = {}
    righe = []
    problemi = []
    for fonte, uso, url, automatico in PERCORSI + _notizie() + _github():
        parti = urlsplit(url)
        origine = f"{parti.scheme}://{parti.netloc}"
        if origine not in cache:
            esito_robots, testo = scarica_robots(origine)
            cache[origine] = (esito_robots, RegoleRobots(testo) if testo is not None else None)
        esito_robots, regole = cache[origine]
        if regole is None:
            esito, regola = "robots non letto", None
        else:
            ok, regola = regole.decisione(url, SETTINGS.user_agent)
            esito = "consentito" if ok else "VIETATO"
        righe.append((fonte, uso, parti.netloc, url[len(origine):], esito, regola,
                      automatico, esito_robots))
        if esito != "consentito" and automatico:
            problemi.append(righe[-1])
        print(f"  {fonte:<10} {uso[:44]:<44} {esito:<16} {regola or ''}"
              f"{'' if automatico else '   [non automatico]'}")

    out = ROOT / "docs" / "ROBOTS_REPORT.md"
    testo = [
        "# Verifica del robots.txt delle fonti",
        "",
        f"Eseguita il {datetime.now().strftime('%d/%m/%Y %H:%M')} con lo User-Agent "
        "del programma.",
        "",
        "Il robots.txt è il modo in cui il gestore di un sito dice ai programmi quali "
        "indirizzi non vuole che leggano. Dalla 1.11.0 il programma lo controlla prima di "
        "ogni richiesta (app/networking/robots.py): questo rapporto mostra lo stato di "
        "tutte le fonti nel giorno della verifica.",
        "",
        "Le righe con «no» nella colonna «Automatico» sono indirizzi che il programma non "
        "richiede da solo: fonti aggiornate solo con l'import manuale del file (Xtrackers, "
        "UBS, WisdomTree, Fidelity) o indirizzi non più usati. Restano nell'elenco per "
        "documentare perché.",
        "",
        "| Fonte | Uso | Sito | Percorso | Esito | Regola decisiva | Automatico |",
        "|---|---|---|---|---|---|---|",
    ]
    for fonte, uso, host, path, esito, regola, automatico, _ in righe:
        testo.append(f"| {fonte} | {uso} | {host} | `{path[:70]}` | {esito} | "
                     f"`{regola or '-'}` | {'sì' if automatico else 'no'} |")
    testo += ["", "## robots.txt letti", ""]
    for origine, (esito_robots, _) in cache.items():
        testo.append(f"- {origine}/robots.txt: {esito_robots}")
    testo.append("")
    if problemi:
        testo += ["## Indirizzi automatici non consentiti", ""]
        for fonte, uso, host, path, esito, regola, _, _ in problemi:
            testo.append(f"- **{fonte}** ({uso}): `{host}{path}` -> {esito} `{regola or ''}`")
        testo.append("")
    else:
        testo += ["Tutti gli indirizzi che il programma interroga da solo sono consentiti. "
                  "Quelli segnati «no» nella colonna «Automatico» non vengono richiesti: "
                  "per quelle fonti si usa l'import manuale del file (vedi "
                  "docs/LIMITAZIONI.md).", ""]
    out.write_text("\n".join(testo) + "\n", encoding="utf-8")
    print(f"\nRapporto scritto in {out}")
    print(f"Indirizzi automatici non consentiti: {len(problemi)}")
    return 1 if problemi else 0


if __name__ == "__main__":
    raise SystemExit(main())
