# Verifica del robots.txt delle fonti

Eseguita il 12/12/2026 17:19 con lo User-Agent del programma.

Il robots.txt è il modo in cui il gestore di un sito dice ai programmi quali indirizzi non vuole che leggano. Dalla 1.11.0 il programma lo controlla prima di ogni richiesta (app/networking/robots.py): questo rapporto mostra lo stato di tutte le fonti nel giorno della verifica.

Le righe con «no» nella colonna «Automatico» sono indirizzi che il programma non richiede da solo: fonti aggiornate solo con l'import manuale del file (Xtrackers, UBS, WisdomTree, Fidelity) o indirizzi non più usati. Restano nell'elenco per documentare perché.

| Fonte | Uso | Sito | Percorso | Esito | Regola decisiva | Automatico |
|---|---|---|---|---|---|---|
| ishares | catalogo prodotti | www.ishares.com | `/varnish-api/blk-product-screener-server/api/v1/product-screener/produ` | consentito | `-` | sì |
| ishares | posizioni (v2) | www.ishares.com | `/varnish-api/uk-retail01-product-data/product-data/api/v2/get-product-` | consentito | `-` | sì |
| ishares | posizioni (blackrock v1) | www.blackrock.com | `/varnish-api/uk-retail01-product-data/product-data/api/v1/get-product-` | consentito | `-` | sì |
| ishares | pagina di prodotto IT | www.ishares.com | `/it/investitore-privato/it/prodotti/253743/x` | consentito | `-` | sì |
| ishares | pagina di prodotto UK | www.ishares.com | `/uk/individual/en/products/253743/x` | consentito | `-` | sì |
| ishares | pagina di prodotto NL | www.ishares.com | `/nl/particuliere-belegger/nl/producten/253743/x` | consentito | `-` | sì |
| amundi | API prodotti e composizione | www.amundietf.nl | `/mapi/ProductAPI/getProductsData` | consentito | `-` | sì |
| amundi | report mensile PDF | www.amundietf.it | `/pdfDocuments/monthly-factsheet/LU0908500753/ITA/ITA/RETAIL/ETF/202608` | consentito | `-` | sì |
| spdr | fund finder | www.ssga.com | `/bin/v1/ssmp/fund/fundfinder` | consentito | `-` | sì |
| spdr | posizioni XLSX | www.ssga.com | `/library-content/products/fund-data/etfs/emea/holdings-daily-emea-en-s` | consentito | `-` | sì |
| spdr | pagina di prodotto | www.ssga.com | `/uk/en_gb/intermediary/etfs/state-street-spdr-msci-world-ucits-etf-acc` | consentito | `-` | sì |
| hsbc | token anonimo | www.assetmanagement.hsbc.co.uk | `/api/v1/token/issue` | consentito | `-` | sì |
| hsbc | catalogo | www.assetmanagement.hsbc.co.uk | `/api/v1/nav/funds` | consentito | `-` | sì |
| hsbc | profilo | www.assetmanagement.hsbc.co.uk | `/api/v1/detail/presentation` | consentito | `-` | sì |
| hsbc | posizioni | www.assetmanagement.hsbc.co.uk | `/api/v1/download/document/IE00B4X9L533/gb/en/holdings` | consentito | `-` | sì |
| hsbc | pagina del fondo | www.assetmanagement.hsbc.co.uk | `/en/individual-investor/funds/IE00B4X9L533` | consentito | `-` | sì |
| vanguard | GraphQL posizioni | www.vanguard.co.uk | `/gpx/graphql` | consentito | `/` | sì |
| vanguard | pagina di prodotto | www.vanguard.co.uk | `/professional/product/etf/equity/9679/x` | consentito | `/` | sì |
| xtrackers | scheda JSON (non più usata dalla 1.11.0) | etf.dws.com | `/api/pdp/en-gb/etf/IE00BJ0KDQ92/pdpMetaTagsTealium` | VIETATO | `/api/` | no |
| xtrackers | posizioni JSON (non più usate dalla 1.11.0) | etf.dws.com | `/api/pdp/en-gb/etf/IE00BJ0KDQ92/holdings` | VIETATO | `/api/` | no |
| xtrackers | pagina di prodotto (solo nel browser dalla 1.11.0) | etf.dws.com | `/en-gb/IE00BJ0KDQ92/` | consentito | `-` | no |
| xtrackers | sitemap del catalogo | etf.deutsche-am.com | `/it-it/sitemap.xml` | consentito | `-` | sì |
| xtrackers | file XLSX dei costituenti (fino alla 1.10.0) | etf.dws.com | `/etfdata/export/GBR/ENG/excel/product/constituent/IE00BJ0KDQ92/` | VIETATO | `/etfdata/*` | no |
| msci | factsheet dell'indice (non più usato) | www.msci.com | `/documents/10199/255599/msci-acwi.pdf` | consentito | `-` | no |
| jpmorgan | product-data JSON | am.jpmorgan.com | `/FundsMarketingHandler/product-data?cusip=IE00BF4G7076` | consentito | `-` | sì |
| jpmorgan | pagina di prodotto | am.jpmorgan.com | `/gb/en/asset-management/adv/products/x-ie00bf4g7076` | consentito | `/*/*/asset-management/` | sì |
| franklin | sitemap prodotti | www.franklintempleton.lu | `/binaries/content/assets/global/sitemaps/google/en-lu_product.xml` | consentito | `-` | sì |
| franklin | API posizioni | www.franklintempleton.lu | `/api/pds/price-and-performance` | consentito | `-` | sì |
| vaneck | catalogo | www.vaneck.com | `/Main/FundListingUcits/GetFundData/` | consentito | `-` | sì |
| vaneck | posizioni | www.vaneck.com | `/Main/HoldingsBlock/GetContent/?blockid=194732&pageid=233164&ticker=1` | consentito | `-` | sì |
| vaneck | dettagli del fondo | www.vaneck.com | `/Main/FundDetailsBlock/GetContent/` | consentito | `-` | sì |
| vaneck | file PCF | www.vaneck.com | `/it/it/equity-etf/smh-pcf-xls/` | consentito | `-` | sì |
| vaneck | scelta del tipo di investitore | www.vaneck.com | `/it/it/?disclaimer=true&audience=retail&al=it` | consentito | `-` | sì |
| invesco | scheda della classe | dng-api.invesco.com | `/cache/v1/accounts/en_GB/shareclasses/IE00B60SX394?idType=isin` | consentito | `-` | sì |
| invesco | posizioni | dng-api.invesco.com | `/cache/v1/accounts/en_GB/shareclasses/IE00B60SX394/holdings/fund?idTyp` | consentito | `-` | sì |
| ubs | token (solo import manuale dalla 1.11.0) | www.ubs.com | `/app/HA4/api/api/token-service/get-token` | consentito | `-` | no |
| ubs | GraphQL posizioni (solo import manuale dalla 1.11.0) | www.ubs.com | `/app/HA4/api/graphql/` | consentito | `-` | no |
| wisdomtree | posizioni JSON (solo import manuale) | www.wisdomtree.com | `/api/fund-holdings/1123138` | VIETATO | `/api` | no |
| wisdomtree | risoluzione ISIN (solo import manuale dalla 1.11.0) | dataspanapi.wisdomtree.com | `/funddetails/calendar_year_performance?isin=IE00BDVPNG13` | consentito | `-` | no |
| fidelity | file XLSX (solo import manuale) | www.fidelity-italia.it | `/api/ce/fdh/etf/FullFundHoldings.xlsx` | VIETATO | `/*.xlsx*` | no |
| bce | cambi giornalieri | www.ecb.europa.eu | `/stats/eurofxref/eurofxref-daily.xml` | consentito | `-` | sì |
| bce | cambi ultimi 90 giorni | www.ecb.europa.eu | `/stats/eurofxref/eurofxref-hist-90d.xml` | consentito | `-` | sì |
| notizie | ETF Express | www.etfexpress.com | `/feed/` | consentito | `-` | sì |
| notizie | Financial Times - ETF Hub | www.ft.com | `/etf-hub?format=rss` | consentito | `-` | sì |
| notizie | ETF Trends (VettaFi) | www.etftrends.com | `/feed` | consentito | `-` | sì |
| notizie | ETFWorld | www.etfworld.it | `/feed/` | consentito | `-` | sì |
| notizie | FundsPeople Italia - ETF | fundspeople.com | `/it/tag/etf/feed/` | consentito | `-` | sì |
| notizie | Bluerating - ETF | www.bluerating.com | `/tag/etf/feed` | consentito | `/` | sì |
| notizie | Investment Week | www.investmentweek.co.uk | `/feeds/rss` | consentito | `-` | sì |
| notizie | L'Agefi - ETF | www.agefi.fr | `/etf.rss` | consentito | `-` | sì |
| notizie | Allnews - ETF | www.allnews.ch | `/taxonomy/term/111/feed` | consentito | `-` | sì |
| notizie | Institutional Money | www.institutional-money.com | `/news.atom` | consentito | `-` | sì |
| notizie | Börse Frankfurt | api.boerse-frankfurt.de | `/v1/feeds/news.rss` | consentito | `-` | sì |
| notizie | FundsPeople España - ETF | fundspeople.com | `/es/tag/etf/feed/` | consentito | `-` | sì |
| notizie | Funds Society - ETF | www.fundssociety.com | `/es/categoria/etf/feed/` | consentito | `-` | sì |
| notizie | ESMA (autorità europea dei mercati) | www.esma.europa.eu | `/rss.xml` | consentito | `-` | sì |
| github | ultima versione del programma | api.github.com | `/repos/FCLBAT/ImieiETF/releases/latest` | consentito | `-` | sì |

## robots.txt letti

- https://www.ishares.com/robots.txt: 200
- https://www.blackrock.com/robots.txt: 200
- https://www.amundietf.nl/robots.txt: 200
- https://www.amundietf.it/robots.txt: 200
- https://www.ssga.com/robots.txt: 200
- https://www.assetmanagement.hsbc.co.uk/robots.txt: 200
- https://www.vanguard.co.uk/robots.txt: 200
- https://etf.dws.com/robots.txt: 200
- https://etf.deutsche-am.com/robots.txt: 200
- https://www.msci.com/robots.txt: 200
- https://am.jpmorgan.com/robots.txt: 200
- https://www.franklintempleton.lu/robots.txt: 200
- https://www.vaneck.com/robots.txt: 200
- https://dng-api.invesco.com/robots.txt: 401 (nessun divieto)
- https://www.ubs.com/robots.txt: 200
- https://www.wisdomtree.com/robots.txt: 200
- https://dataspanapi.wisdomtree.com/robots.txt: 404 (nessun divieto)
- https://www.fidelity-italia.it/robots.txt: 200
- https://www.ecb.europa.eu/robots.txt: 200
- https://www.etfexpress.com/robots.txt: 200
- https://www.ft.com/robots.txt: 200
- https://www.etftrends.com/robots.txt: 200
- https://www.etfworld.it/robots.txt: 200
- https://fundspeople.com/robots.txt: 200
- https://www.bluerating.com/robots.txt: 200
- https://www.investmentweek.co.uk/robots.txt: 200
- https://www.agefi.fr/robots.txt: 200
- https://www.allnews.ch/robots.txt: 200
- https://www.institutional-money.com/robots.txt: 200
- https://api.boerse-frankfurt.de/robots.txt: 404 (nessun divieto)
- https://www.fundssociety.com/robots.txt: 200
- https://www.esma.europa.eu/robots.txt: 200
- https://api.github.com/robots.txt: 404 (nessun divieto)

Tutti gli indirizzi che il programma interroga da solo sono consentiti. Quelli segnati «no» nella colonna «Automatico» non vengono richiesti: per quelle fonti si usa l'import manuale del file (vedi docs/LIMITAZIONI.md).

