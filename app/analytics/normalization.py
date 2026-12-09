"""Normalizzazione di paesi e settori.

Principi:
  * Il valore grezzo del provider viene SEMPRE conservato (country_raw / sector_raw).
  * La normalizzazione è esplicita e tracciata (DataOrigin.NORMALIZED).
  * Se non riusciamo a mappare, restituiamo None -> la voce finisce in
    "Non classificato" e abbassa la copertura. Non inventiamo mai un valore.
  * Hong Kong, Macao e Taiwan restano giurisdizioni separate da China: non
    vengono mai fuse, a meno che la fonte stessa non lo faccia.
"""
from __future__ import annotations

import re
import unicodedata

from app.i18n import N_

# --------------------------------------------------------------------------
# PAESI
# --------------------------------------------------------------------------

# canonical_name -> (iso2, [alias...])
_COUNTRY_TABLE: dict[str, tuple[str, list[str]]] = {
    "United States": ("US", [
        "us", "usa", "u.s.", "u.s.a.", "united states", "united states of america",
        "stati uniti", "etats unis", "vereinigte staaten", "estados unidos", "usd",
        "verenigde staten",
    ]),
    "Canada": ("CA", ["ca", "can", "canada", "kanada"]),
    "United Kingdom": ("GB", [
        "gb", "uk", "gbr", "united kingdom", "great britain", "regno unito",
        "royaume uni", "grossbritannien", "england", "verenigd koninkrijk",
    ]),
    "Japan": ("JP", ["jp", "jpn", "japan", "giappone", "japon"]),
    "China": ("CN", ["cn", "chn", "china", "cina", "chine", "people's republic of china",
                     "china (mainland)", "mainland china"]),
    "Hong Kong": ("HK", ["hk", "hkg", "hong kong", "hong kong sar", "hong kong sar china"]),
    "Taiwan": ("TW", ["tw", "twn", "taiwan", "taiwan, province of china", "chinese taipei"]),
    "Macao": ("MO", ["mo", "mac", "macao", "macau"]),
    "South Korea": ("KR", ["kr", "kor", "korea", "south korea", "korea, republic of",
                           "republic of korea", "corea del sud", "corea", "korea (south)",
                           "zuid-korea", "zuid korea"]),
    "North Korea": ("KP", ["kp", "north korea"]),
    "India": ("IN", ["in", "ind", "india"]),
    "Germany": ("DE", ["de", "deu", "ger", "germany", "germania", "deutschland",
                       "allemagne", "duitsland"]),
    "France": ("FR", ["fr", "fra", "france", "francia", "frankreich", "frankrijk"]),
    "Switzerland": ("CH", ["ch", "che", "switzerland", "svizzera", "suisse", "schweiz",
                           "zwitserland"]),
    "Netherlands": ("NL", ["nl", "nld", "netherlands", "the netherlands", "holland",
                           "paesi bassi", "pays bas", "niederlande", "nederland"]),
    "Italy": ("IT", ["it", "ita", "italy", "italia", "italie", "italien"]),
    "Spain": ("ES", ["es", "esp", "spain", "spagna", "espagne", "espana", "españa",
                     "spanje"]),
    "Portugal": ("PT", ["pt", "prt", "portugal", "portogallo"]),
    "Belgium": ("BE", ["be", "bel", "belgium", "belgio", "belgique", "belgien", "belgie"]),
    "Austria": ("AT", ["at", "aut", "austria", "osterreich", "österreich", "autriche",
                       "oostenrijk"]),
    "Ireland": ("IE", ["ie", "irl", "ireland", "irlanda", "irlande", "ierland"]),
    "Luxembourg": ("LU", ["lu", "lux", "luxembourg", "lussemburgo", "luxemburg"]),
    "Denmark": ("DK", ["dk", "dnk", "denmark", "danimarca", "danemark", "denemarken"]),
    "Sweden": ("SE", ["se", "swe", "sweden", "svezia", "suede", "schweden", "zweden"]),
    "Norway": ("NO", ["no", "nor", "norway", "norvegia", "norvege"]),
    "Finland": ("FI", ["fi", "fin", "finland", "finlandia", "finlande"]),
    "Iceland": ("IS", ["is", "isl", "iceland", "islanda"]),
    "Poland": ("PL", ["pl", "pol", "poland", "polonia", "pologne"]),
    "Czech Republic": ("CZ", ["cz", "cze", "czech republic", "czechia", "repubblica ceca"]),
    "Hungary": ("HU", ["hu", "hun", "hungary", "ungheria", "hongrie"]),
    "Greece": ("GR", ["gr", "grc", "greece", "grecia", "grece"]),
    "Turkey": ("TR", ["tr", "tur", "turkey", "turchia", "turkiye", "türkiye"]),
    "Russia": ("RU", ["ru", "rus", "russia", "russian federation", "russie"]),
    "Romania": ("RO", ["ro", "rou", "romania"]),
    "Australia": ("AU", ["au", "aus", "australia", "australie"]),
    "New Zealand": ("NZ", ["nz", "nzl", "new zealand", "nuova zelanda"]),
    "Singapore": ("SG", ["sg", "sgp", "singapore"]),
    "Malaysia": ("MY", ["my", "mys", "malaysia", "malesia"]),
    "Thailand": ("TH", ["th", "tha", "thailand", "thailandia", "tailandia", "thailande"]),
    "Indonesia": ("ID", ["id", "idn", "indonesia"]),
    "Philippines": ("PH", ["ph", "phl", "philippines", "filippine"]),
    "Vietnam": ("VN", ["vn", "vnm", "vietnam", "viet nam"]),
    "Israel": ("IL", ["il", "isr", "israel", "israele"]),
    "Saudi Arabia": ("SA", ["sa", "sau", "saudi arabia", "arabia saudita"]),
    "United Arab Emirates": ("AE", ["ae", "are", "united arab emirates", "uae",
                                    "emirati arabi uniti"]),
    "Qatar": ("QA", ["qa", "qat", "qatar"]),
    "Kuwait": ("KW", ["kw", "kwt", "kuwait"]),
    "South Africa": ("ZA", ["za", "zaf", "south africa", "sudafrica", "sud africa",
                            "afrique du sud"]),
    "Egypt": ("EG", ["eg", "egy", "egypt", "egitto"]),
    "Nigeria": ("NG", ["ng", "nga", "nigeria"]),
    "Morocco": ("MA", ["ma", "mar", "morocco", "marocco"]),
    "Brazil": ("BR", ["br", "bra", "brazil", "brasile", "bresil", "brasil"]),
    "Mexico": ("MX", ["mx", "mex", "mexico", "messico", "mexique"]),
    "Chile": ("CL", ["cl", "chl", "chile", "cile"]),
    "Colombia": ("CO", ["co", "col", "colombia"]),
    "Peru": ("PE", ["pe", "per", "peru"]),
    "Argentina": ("AR", ["ar", "arg", "argentina"]),
    "Bermuda": ("BM", ["bm", "bmu", "bermuda"]),
    "Cayman Islands": ("KY", ["ky", "cym", "cayman islands", "cayman"]),
    "Jersey": ("JE", ["je", "jey", "jersey"]),
    "Guernsey": ("GG", ["gg", "ggy", "guernsey"]),
    "Isle of Man": ("IM", ["im", "imn", "isle of man"]),
    "Cyprus": ("CY", ["cy", "cyp", "cyprus", "cipro"]),
    "Malta": ("MT", ["mt", "mlt", "malta"]),
    "Curacao": ("CW", ["cw", "cuw", "curacao", "curaçao"]),
    "Panama": ("PA", ["pa", "pan", "panama"]),
    "Chile/Other": ("", []),
}

# Pseudo-paesi usati dai provider per cassa/derivati: non sono giurisdizioni.
_NON_COUNTRY_TOKENS = {
    "-", "--", "n/a", "na", "none", "other", "others", "cash", "cash and/or derivatives",
    "cash & derivatives", "derivatives", "unassigned", "not applicable", "supranational",
    "multinational", "aggregate", "money market", "", "unknown",
    "unione europea", "european union", "europese unie",
}

# Dalla 1.4.0: paesi aggiuntivi (emittenti sovrani europei ed emergenti,
# mercati di frontiera). Vedi paesi_estesi.py per la misura che li ha resi
# necessari.
from app.analytics.paesi_estesi import PAESI_AGGIUNTIVI as _PAESI_AGGIUNTIVI  # noqa: E402

for _canon, (_iso, _it, _aliases) in _PAESI_AGGIUNTIVI.items():
    _COUNTRY_TABLE.setdefault(_canon, (_iso, list(_aliases) + [_it.lower()]))

# Codici e sigle che le fonti usano al posto del paese ma che paese non sono:
# Vanguard scrive "SNAT" (sovranazionale), "MULT" (multinazionale) e "XE"
# (area euro, per la liquidita'); SPDR scrive "EUROPE" per la cassa.
_NON_COUNTRY_TOKENS |= {"snat", "mult", "xe", "europe", "europa", "eurozone",
                        "euro area", "emerging markets", "global", "world",
                        "sovranazionale", "sovranazionali", "supranationals",
                        "multi-national", "multinazionale"}

_COUNTRY_LOOKUP: dict[str, str] = {}
_ISO2: dict[str, str] = {}
for _canon, (_iso, _aliases) in _COUNTRY_TABLE.items():
    if not _iso and _canon not in _PAESI_AGGIUNTIVI:
        continue
    if _iso:
        _ISO2[_canon] = _iso
        _COUNTRY_LOOKUP[_iso.lower()] = _canon
    _COUNTRY_LOOKUP[_canon.lower()] = _canon
    for _a in _aliases:
        _COUNTRY_LOOKUP[_a] = _canon


def _slug(value: str) -> str:
    """Forma confrontabile di un'etichetta.

    Le fonti scrivono la stessa cosa in modi diversi: "Automobiles & Parts" e
    "Automobiles and Parts", "Oil, Gas & Coal" e "Oil Gas and Coal". Qui la "&"
    diventa "and" e la punteggiatura sparisce, così un'etichetta non resta non
    classificata solo per una virgola. Bug misurato il 16/09/2026 su Vanguard
    IE00BK5BQY34: il 40% del fondo finiva in "non classificato".
    """
    v = unicodedata.normalize("NFKD", value)
    v = "".join(c for c in v if not unicodedata.combining(c))
    v = v.strip().lower()
    v = v.replace("’", "'")
    v = v.replace("&", " and ")
    v = re.sub(r"[,;/]+", " ", v)
    v = re.sub(r"\s+", " ", v).strip()
    return v


for _k, _v in list(_COUNTRY_LOOKUP.items()):
    _COUNTRY_LOOKUP.setdefault(_slug(_k), _v)


def normalize_country(raw: str | None) -> str | None:
    """Restituisce il nome canonico del paese, oppure None se non mappabile."""
    if raw is None:
        return None
    s = _slug(str(raw))
    if s in _NON_COUNTRY_TOKENS:
        return None
    if s in _COUNTRY_LOOKUP:
        return _COUNTRY_LOOKUP[s]
    # rimuove suffissi comuni ("(the)", "republic of", punteggiatura finale)
    s2 = re.sub(r"[\.,;]+$", "", s)
    s2 = s2.replace("(the)", "").strip()
    if s2 in _COUNTRY_LOOKUP:
        return _COUNTRY_LOOKUP[s2]
    return None


def country_iso2(canonical: str | None) -> str | None:
    if canonical is None:
        return None
    return _ISO2.get(canonical)


# --------------------------------------------------------------------------
# SETTORI - tassonomia standard GICS a 11 settori
# --------------------------------------------------------------------------

GICS_SECTORS = [
    "Energy",
    "Materials",
    "Industrials",
    "Consumer Discretionary",
    "Consumer Staples",
    "Health Care",
    "Financials",
    "Information Technology",
    "Communication Services",
    "Utilities",
    "Real Estate",
]

_SECTOR_TABLE: dict[str, list[str]] = {
    "Energy": ["energy", "oil & gas", "oil and gas", "oil gas & consumable fuels",
               "energia", "petroleo", "energy minerals", "oil & gas producers",
               "energie"],
    "Materials": ["materials", "basic materials", "basic resources", "chemicals",
                  "metals & mining", "materiali", "process industries",
                  "non energy minerals", "construction materials", "mining", "materialen"],
    "Industrials": ["industrials", "industrial", "industrial goods & services",
                    "capital goods", "transportation", "commercial services",
                    "industriali", "producer manufacturing", "industrial services",
                    "aerospace & defense", "machinery", "industrie"],
    "Consumer Discretionary": [
        "consumer discretionary", "consumer cyclical", "consumer cyclicals",
        "retail", "automobiles & components", "automobiles and parts",
        "consumer services", "travel & leisure", "media & entertainment - discretionary",
        "beni di consumo discrezionali", "consumer durables", "retail trade",
        "consumer discretionary distribution & retail", "personal & household goods",
        "consumi discrezionali", "luxe-consumentengoederen", "luxe consumentengoederen",
    ],
    "Consumer Staples": [
        "consumer staples", "consumer defensive", "consumer non cyclical",
        "food beverage & tobacco", "food & beverage", "food and beverage",
        "household & personal products", "beni di prima necessita",
        "consumer non-durables", "distribution services",
        "consumer staples distribution & retail", "food & drug retailing",
        "generi di largo consumo", "basis-consumentengoederen", "basis consumentengoederen",
    ],
    "Health Care": ["health care", "healthcare", "health", "pharmaceuticals",
                    "pharmaceuticals biotechnology & life sciences", "health technology",
                    "salute", "sanita", "health services", "health care equipment & services",
                    "gezondheidszorg"],
    "Financials": ["financials", "financial", "financial services", "banks", "insurance",
                   "finance", "finanza", "finanziari", "diversified financials",
                   "financial services (sector)", "financiele waarden"],
    "Information Technology": [
        "information technology", "technology", "it", "tech", "info tech",
        "semiconductors & semiconductor equipment", "software & services",
        "technology hardware & equipment", "tecnologia", "electronic technology",
        "technology services", "software", "computer hardware",
    ],
    "Communication Services": [
        "communication services", "communication", "communications",
        "telecommunication", "telecommunications", "telecom", "telecommunication services",
        "media", "media & entertainment", "servizi di comunicazione", "comunicazione",
        "communicatie",
        "communications (sector)", "entertainment",
    ],
    "Utilities": ["utilities", "utility", "utilities (sector)", "servizi di pubblica utilita",
                  "electricity", "gas water & multiutilities", "nutsbedrijven"],
    "Real Estate": ["real estate", "reits", "reit", "equity real estate investment trusts",
                    "immobiliare", "immobili", "vastgoed", "real estate management & development",
                    "real estate investment trusts"],
}

#: Sottosettori ICB -> settore GICS.
#: Servono per le fonti che pubblicano ICB invece di GICS (Vanguard dichiara
#: "ICB Sectors": 38 etichette distinte misurate su IE00BK5BQY34 il 16/09/2026).
#: Sono mappati SOLO i sottosettori con corrispondenza GICS non ambigua: restano
#: fuori di proposito "Construction & Materials" (in GICS il cemento e' Materials
#: e le costruzioni sono Industrials) e "Alternative Energy" (Vestas e'
#: Industrials, un produttore di rinnovabili e' Utilities). Meglio "non
#: classificato" che un'attribuzione inventata.
_ICB_TO_GICS: dict[str, str] = {
    "banks": "Financials",
    "non-life insurance": "Financials",
    "life insurance": "Financials",
    "investment banking and brokerage services": "Financials",
    "finance and credit services": "Financials",
    "closed end investments": "Financials",
    "pharmaceuticals and biotechnology": "Health Care",
    "medical equipment and services": "Health Care",
    "health care providers": "Health Care",
    "software and computer services": "Information Technology",
    "technology hardware and equipment": "Information Technology",
    "telecommunications equipment": "Information Technology",
    "telecommunications service providers": "Communication Services",
    "media": "Communication Services",
    "personal goods": "Consumer Discretionary",
    "household goods and home construction": "Consumer Discretionary",
    "automobiles and parts": "Consumer Discretionary",
    "retailers": "Consumer Discretionary",
    "travel and leisure": "Consumer Discretionary",
    "consumer services": "Consumer Discretionary",
    "food producers": "Consumer Staples",
    "beverages": "Consumer Staples",
    "tobacco": "Consumer Staples",
    "personal care drug and grocery stores": "Consumer Staples",
    "aerospace and defense": "Industrials",
    "general industrials": "Industrials",
    "industrial engineering": "Industrials",
    "industrial transportation": "Industrials",
    "industrial support services": "Industrials",
    "electronic and electrical equipment": "Industrials",
    "chemicals": "Materials",
    "industrial metals and mining": "Materials",
    "precious metals and mining": "Materials",
    "industrial materials": "Materials",
    "oil gas and coal": "Energy",
    "electricity": "Utilities",
    "gas water and multi-utilities": "Utilities",
    "real estate investment trusts": "Real Estate",
    "real estate investment and services": "Real Estate",
}

# Valori che indicano assenza di settore: mai mappati, restano "non classificato".
_NON_SECTOR_TOKENS = {
    "-", "--", "n/a", "na", "none", "", "unknown", "not applicable", "unassigned",
    "cash", "cash and/or derivatives", "cash & derivatives", "derivatives",
    "other", "others", "money market", "fixed income", "government",
    "liquidita e/o derivati", "cash and/or derivatives",
    "liquide middelen en/of derivaten",
    # "Tesoro"/"Treasury": e' l'emittente, non un settore GICS
    "treasury", "ministerie van financien",
}

_SECTOR_LOOKUP: dict[str, str] = {}
for _canon, _aliases in _SECTOR_TABLE.items():
    _SECTOR_LOOKUP[_slug(_canon)] = _canon
    for _a in _aliases:
        _SECTOR_LOOKUP[_slug(_a)] = _canon
for _icb, _icb_canon in _ICB_TO_GICS.items():
    _SECTOR_LOOKUP.setdefault(_slug(_icb), _icb_canon)


def normalize_sector(raw: str | None) -> str | None:
    """Mappa il settore del provider sulla tassonomia GICS a 11 settori.

    Restituisce None se il valore non è un settore o non è mappabile:
    in quel caso la posizione risulterà non classificata (copertura < 100%).
    """
    if raw is None:
        return None
    s = _slug(str(raw))
    if s in _NON_SECTOR_TOKENS:
        return None
    if s in _SECTOR_LOOKUP:
        return _SECTOR_LOOKUP[s]
    s2 = re.sub(r"\s*\(.*?\)\s*", " ", s).strip()
    s2 = re.sub(r"\s+", " ", s2)
    if s2 in _SECTOR_LOOKUP:
        return _SECTOR_LOOKUP[s2]
    # fallback conservativo: contiene una parola chiave forte e non ambigua
    for key, canon in (
        ("real estate", "Real Estate"),
        ("semiconductor", "Information Technology"),
        ("biotech", "Health Care"),
        ("pharma", "Health Care"),
        ("bank", "Financials"),
        ("insur", "Financials"),
        ("utilit", "Utilities"),
        ("telecom", "Communication Services"),
    ):
        if key in s2:
            return canon
    return None


# --------------------------------------------------------------------------
# ETICHETTE IN ITALIANO
#
# Il nome canonico interno resta in inglese: e' la chiave con cui si
# riconciliano fonti diverse e non deve dipendere dalla lingua. Quello che
# l'utente legge, pero', va scritto come lo scrive l'emittente sulla pagina
# italiana, altrimenti il confronto riga per riga costringe a tradurre a mente
# ("Utilities" e "Servizi di pubblica utilita'" sembrano due cose diverse).
#
# I settori seguono la tassonomia GICS a 11 voci, con i nomi usati da Amundi,
# iShares e Vanguard sui rispettivi siti italiani.
# --------------------------------------------------------------------------

SETTORI_IT: dict[str, str] = {
    "Energy": "Energia",
    "Materials": "Materiali",
    "Industrials": "Industria",
    "Consumer Discretionary": "Beni voluttuari",
    "Consumer Staples": "Beni di prima necessità",
    "Health Care": "Sanità",
    "Financials": "Finanza",
    "Information Technology": "Tecnologia dell'informazione",
    "Communication Services": "Servizi di comunicazione",
    "Utilities": "Servizi di pubblica utilità",
    "Real Estate": "Immobiliare",
}

PAESI_IT: dict[str, str] = {
    "Argentina": "Argentina", "Australia": "Australia", "Austria": "Austria",
    "Belgium": "Belgio", "Bermuda": "Bermuda", "Brazil": "Brasile",
    "Canada": "Canada", "Cayman Islands": "Isole Cayman", "Chile": "Cile",
    "China": "Cina", "Colombia": "Colombia", "Curacao": "Curaçao",
    "Cyprus": "Cipro", "Czech Republic": "Repubblica Ceca", "Denmark": "Danimarca",
    "Egypt": "Egitto", "Finland": "Finlandia", "France": "Francia",
    "Germany": "Germania", "Greece": "Grecia", "Guernsey": "Guernsey",
    "Hong Kong": "Hong Kong", "Hungary": "Ungheria", "Iceland": "Islanda",
    "India": "India", "Indonesia": "Indonesia", "Ireland": "Irlanda",
    "Isle of Man": "Isola di Man", "Israel": "Israele", "Italy": "Italia",
    "Japan": "Giappone", "Jersey": "Jersey", "Kuwait": "Kuwait",
    "Luxembourg": "Lussemburgo", "Macao": "Macao", "Malaysia": "Malaysia",
    "Malta": "Malta", "Mexico": "Messico", "Morocco": "Marocco",
    "Netherlands": "Paesi Bassi", "New Zealand": "Nuova Zelanda",
    "Nigeria": "Nigeria", "North Korea": "Corea del Nord", "Norway": "Norvegia",
    "Panama": "Panama", "Peru": "Perù", "Philippines": "Filippine",
    "Poland": "Polonia", "Portugal": "Portogallo", "Qatar": "Qatar",
    "Romania": "Romania", "Russia": "Russia", "Saudi Arabia": "Arabia Saudita",
    "Singapore": "Singapore", "South Africa": "Sudafrica",
    "South Korea": "Corea del Sud", "Spain": "Spagna", "Sweden": "Svezia",
    "Switzerland": "Svizzera", "Taiwan": "Taiwan", "Thailand": "Thailandia",
    "Turkey": "Turchia", "United Arab Emirates": "Emirati Arabi Uniti",
    "United Kingdom": "Regno Unito", "United States": "Stati Uniti",
    "Vietnam": "Vietnam",
}


from app.analytics.paesi_estesi import PAESI_IT_AGGIUNTIVI as _PAESI_IT_AGG  # noqa: E402

for _k, _v in _PAESI_IT_AGG.items():
    PAESI_IT.setdefault(_k, _v)

#: Etichetta delle obbligazioni di emittenti sovranazionali (BEI, Unione
#: europea, Banca mondiale...): non hanno un paese, ma non sono un dato
#: mancante. Nell'analisi obbligazionaria hanno una riga propria.
SOVRANAZIONALE = "Supranational"
PAESI_IT[SOVRANAZIONALE] = "Sovranazionale"
_SOVRANAZIONALE_TOKENS = {"supranational", "supranationals", "snat", "european union",
                          "unione europea", "europese unie", "sovranazionale",
                          "sovranazionali", "multinational", "mult", "multi-national"}


def is_sovranazionale(raw: str | None) -> bool:
    """Vero se la fonte dichiara l'emittente sovranazionale invece di un paese."""
    return bool(raw) and _slug(str(raw)) in _SOVRANAZIONALE_TOKENS


def paese_it(canonical: str | None) -> str:
    """Nome del paese come va mostrato all'utente. Sconosciuto -> invariato."""
    if not canonical:
        return ""
    return PAESI_IT.get(canonical, canonical)


def settore_it(canonical: str | None) -> str:
    """Nome del settore come va mostrato all'utente. Sconosciuto -> invariato."""
    if not canonical:
        return ""
    return SETTORI_IT.get(canonical, canonical)


# --------------------------------------------------------------------------
# OBBLIGAZIONI (dalla 1.4.0)
#
# Le obbligazioni non hanno un settore GICS: gli emittenti le classificano per
# TIPO DI EMITTENTE, ognuno con il proprio vocabolario. Quello che segue e'
# l'elenco delle etichette MISURATE il 28/10/2026 sui file reali di 17 ETF
# obbligazionari (iShares: classificazione Bloomberg "BCLASS", 41 etichette;
# Amundi: tipo GOVERNMENT/CORPORATE + settore; Vanguard: codice del tipo di
# titolo FI.*; Xtrackers: "Type of Security"). Un'etichetta non elencata resta
# "Non classificato": non si indovina dal nome del titolo.
# --------------------------------------------------------------------------

#: categoria interna -> etichetta mostrata. L'ordine e' quello di visualizzazione.
CATEGORIE_OBBLIGAZIONARIE: dict[str, str] = {
    "government": N_("Titoli di Stato"),
    "government_related": N_("Enti pubblici, agenzie ed enti locali"),
    "supranational": N_("Sovranazionali"),
    "covered": N_("Obbligazioni garantite (covered)"),
    "securitized": N_("Cartolarizzazioni (MBS, ABS)"),
    "corporate_financial": N_("Societarie - finanziarie"),
    "corporate_industrial": N_("Societarie - industriali"),
    "corporate_utility": N_("Societarie - servizi di pubblica utilità"),
    "corporate": N_("Societarie - settore non dichiarato"),
}

_CATEGORIA_DA_ETICHETTA: dict[str, str] = {}
for _cat, _etichette in {
    "government": [
        "treasury", "treasuries", "sovereign", "sovereigns", "government", "governments",
        "govt", "government bond", "government bonds", "tesoro", "titoli di stato",
        "governativi", "governativo", "us treasury", "u.s. treasury", "staatsobligaties",
    ],
    "government_related": [
        "agency", "agencies", "owned no guarantee", "government guaranteed",
        "government sponsored", "government related", "government-related",
        "local government", "local government guarantee", "local government no guarantee",
        "local authority", "local authorities", "municipal", "municipals", "regional",
        "regional government", "quasi-government", "quasi government", "quasi-sovereign",
        "foreign agencies", "foreign local government", "sub-sovereign", "enti locali",
        "agenzie", "agenzia", "agenzie governative", "enti pubblici",
    ],
    "supranational": ["supranational", "supranationals", "sovranazionali",
                      "sovranazionale", "supranational bond"],
    "covered": ["covered", "covered bond", "covered bonds", "covered other",
                "mortgage collateralized", "public sector collateralized",
                "hybrid collateralized", "obbligazioni garantite", "pfandbriefe"],
    "securitized": [
        "agency fixed rate", "agency arm", "agency cmbs", "non-agency cmbs", "cmbs", "abs",
        "mbs", "mortgage backed", "mortgage-backed", "asset backed", "asset-backed",
        "securitized", "securitised", "cmo", "whole business", "auto loans", "credit cards",
        "student loans", "stranded cost utility", "cartolarizzazioni",
    ],
    "corporate_financial": [
        "banking", "banks", "bank", "insurance", "brokerage/asset managers/exchanges",
        "brokerage asset managers exchanges", "finance companies", "financial other",
        "financial institutions", "financials", "financial", "reits", "reit", "real estate",
        "attivita bancarie", "assicurazioni", "finanza", "finanziari", "finanziarie",
        "societa finanziarie",
    ],
    "corporate_utility": ["electric", "natural gas", "utility other", "utilities", "utility",
                          "elettrico", "gas naturale", "servizi di pubblica utilita"],
    "corporate_industrial": [
        "consumer cyclical", "consumer non-cyclical", "consumer non cyclical",
        "communications", "communication services", "capital goods", "healthcare",
        "health care", "energy", "transportation", "basic industry", "technology",
        "information technology", "industrial other", "industrial", "industrials",
        "consumer discretionary", "consumer staples", "materials", "other industrial",
        "beni di consumo ciclici", "comunicazioni", "sanita", "beni indiretti", "trasporto",
        "energia", "industria", "materiali", "tecnologia",
    ],
}.items():
    for _e in _etichette:
        _CATEGORIA_DA_ETICHETTA[_slug(_e)] = _cat

#: Codici del tipo di titolo di Vanguard (campo securityType), misurati su tre
#: ETF obbligazionari Vanguard il 28/10/2026.
_CATEGORIA_VANGUARD = {
    "FI.US_GOV": "government", "FI.NONUS_GOV": "government",
    "FI.MUNI": "government_related", "FI.AGENCY": "government_related",
    "FI.MBS": "securitized", "FI.ABS": "securitized", "FI.CMBS": "securitized",
}

#: Tipo del titolo di Amundi (campo "type"), misurato su quattro ETF Amundi.
_CATEGORIA_AMUNDI = {"GOVERNMENT": "government", "SUPRANATIONAL": "supranational",
                     "AGENCY": "government_related", "COVERED": "covered"}


def _categoria_societaria(settore_gics: str | None) -> str | None:
    """Obbligazione societaria: la categoria dipende dal settore dell'emittente."""
    if not settore_gics:
        return None
    if settore_gics in ("Financials", "Real Estate"):
        return "corporate_financial"
    if settore_gics == "Utilities":
        return "corporate_utility"
    return "corporate_industrial"


def normalize_bond_sector(raw: str | None = None, *, tipo: str | None = None,
                          paese_raw: str | None = None) -> str | None:
    """Categoria di emittente di un'obbligazione, oppure None se non dichiarata.

    raw   : l'etichetta della fonte (settore BCLASS di iShares, settore di Amundi,
            "Type of Security"/"Industry" di Xtrackers, ...);
    tipo  : il codice del tipo di titolo, se la fonte lo pubblica a parte
            (Vanguard "FI.CORP", Amundi "CORPORATE");
    paese_raw : serve solo a riconoscere gli emittenti sovranazionali, che
            alcune fonti dichiarano nel campo del paese ("SNAT", "Supranational").
    """
    t = str(tipo or "").strip().upper()
    gics = normalize_sector(raw) if raw else None
    if t:
        if t in _CATEGORIA_VANGUARD or t in _CATEGORIA_AMUNDI:
            cat = _CATEGORIA_VANGUARD.get(t) or _CATEGORIA_AMUNDI.get(t)
            if cat == "government" and is_sovranazionale(paese_raw):
                return "supranational"
            return cat
        if t in ("FI.CORP", "CORPORATE", "CORPORATE BOND"):
            cat = _CATEGORIA_DA_ETICHETTA.get(_slug(str(raw))) if raw else None
            if cat and cat.startswith("corporate"):
                return cat
            # La fonte dice che e' un'obbligazione societaria ma non di quale
            # settore: lo si dichiara cosi', non lo si lascia "non classificato".
            return _categoria_societaria(gics) or "corporate"
    if raw:
        cat = _CATEGORIA_DA_ETICHETTA.get(_slug(str(raw)))
        if cat:
            if cat == "government" and is_sovranazionale(paese_raw):
                return "supranational"
            return cat
    if is_sovranazionale(paese_raw):
        return "supranational"
    return None


def categoria_obbligazionaria_it(chiave: str | None) -> str:
    if not chiave:
        return N_("Non classificato")
    return CATEGORIE_OBBLIGAZIONARIE.get(chiave, chiave)


#: Classi di rating, dalla migliore. "Investment grade" = da AAA a BBB.
RATING_CLASSI = ["AAA", "AA", "A", "BBB", "BB", "B", N_("CCC e inferiori")]
INVESTMENT_GRADE = {"AAA", "AA", "A", "BBB"}

_MOODYS = [
    (re.compile(r"^Aaa$"), "AAA"), (re.compile(r"^Aa[123]?$"), "AA"),
    (re.compile(r"^A[123]$"), "A"), (re.compile(r"^Baa[123]?$"), "BBB"),
    (re.compile(r"^Ba[123]?$"), "BB"), (re.compile(r"^B[123]$"), "B"),
    (re.compile(r"^(Caa[123]?|Ca|C)$"), N_("CCC e inferiori")),
]
_SP_FITCH = [
    (re.compile(r"^AAA$"), "AAA"), (re.compile(r"^AA[+-]?$"), "AA"),
    (re.compile(r"^A[+-]?$"), "A"), (re.compile(r"^BBB[+-]?$"), "BBB"),
    (re.compile(r"^BB[+-]?$"), "BB"), (re.compile(r"^B[+-]?$"), "B"),
    (re.compile(r"^(CCC[+-]?|CC|C|D|SD|RD|DDD|DD)$"), N_("CCC e inferiori")),
]


def normalize_rating(raw: str | None) -> str | None:
    """Classe di rating (AAA ... CCC e inferiori) da una sigla Moody's o S&P/Fitch.

    Restituisce None per "senza rating", "NR", "-" o sigle non riconosciute:
    un titolo senza rating dichiarato non viene mai messo in una classe.
    Le due scale si distinguono dalla scrittura: Moody's usa maiuscole e
    minuscole con un numero (Aa3, Baa1), S&P e Fitch solo maiuscole con +/-.
    """
    if raw is None:
        return None
    s = str(raw).strip()
    s = re.sub(r"(?i)\s*(rated|rating)\s*$", "", s).strip()
    s = re.sub(r"\s*\(.*?\)\s*$", "", s).strip()
    if not s or s.lower() in {"-", "--", "nr", "n.r.", "n/a", "na", "not rated", "unrated",
                              "non classificato", "senza rating", "wr", "none", "other"}:
        return None
    for pat, classe in _MOODYS:
        if pat.match(s):
            return classe
    su = s.upper()
    for pat, classe in _SP_FITCH:
        if pat.match(su):
            return classe
    return None


#: Fasce di vita residua, in anni (estremo inferiore incluso).
FASCE_SCADENZA: list[tuple[float, float, str]] = [
    (0.0, 1.0, N_("Entro 1 anno")), (1.0, 3.0, N_("1-3 anni")), (3.0, 5.0, N_("3-5 anni")),
    (5.0, 7.0, N_("5-7 anni")), (7.0, 10.0, N_("7-10 anni")), (10.0, 15.0, N_("10-15 anni")),
    (15.0, 20.0, N_("15-20 anni")), (20.0, 30.0, N_("20-30 anni")), (30.0, 1e9, N_("Oltre 30 anni")),
]
SCADENZA_NON_PUBBLICATA = N_("Scadenza non disponibile")


def anni_alla_scadenza(scadenza, riferimento) -> float | None:
    """Vita residua in anni (anno di 365,25 giorni). None se manca un dato."""
    if scadenza is None or riferimento is None:
        return None
    return (scadenza - riferimento).days / 365.25


def fascia_scadenza(anni: float | None) -> str:
    if anni is None:
        return SCADENZA_NON_PUBBLICATA
    if anni < 0:
        return FASCE_SCADENZA[0][2]          # gia' scaduto alla data dei dati: rimborso imminente
    for lo, hi, etichetta in FASCE_SCADENZA:
        if lo <= anni < hi:
            return etichetta
    return FASCE_SCADENZA[-1][2]
