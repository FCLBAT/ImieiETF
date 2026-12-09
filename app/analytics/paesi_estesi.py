"""Paesi aggiuntivi riconosciuti dalla normalizzazione (dalla 1.4.0).

PERCHÉ ESISTE. Fino alla 1.3.3 la tabella dei paesi copriva i mercati
azionari principali. Con gli ETF obbligazionari compaiono gli emittenti
sovrani di tutta Europa e dei mercati emergenti: MISURATO il 28/10/2026 su
17 ETF obbligazionari reali di sei emittenti, 1.316 righe restavano senza
paese solo perché il nome non era in tabella (Slovacchia, Slovenia,
Croazia, Paesi baltici, Bulgaria, Kazakistan, Oman, Uruguay, ...). Gli
stessi paesi compaiono anche negli ETF azionari dei mercati di frontiera.

Ogni voce: nome canonico (inglese, chiave interna), codice ISO a due
lettere, nome italiano, altri modi in cui le fonti lo scrivono. I codici
ISO servono a Vanguard, che pubblica il paese come codice Bloomberg.
"""
from __future__ import annotations

# canonico: (iso2, italiano, [alias...])
PAESI_AGGIUNTIVI: dict[str, tuple[str, str, list[str]]] = {
    # ---------------------------------------------------------------- Europa
    "Albania": ("AL", "Albania", ["alb"]),
    "Andorra": ("AD", "Andorra", []),
    "Belarus": ("BY", "Bielorussia", ["blr", "bielorussia"]),
    "Bosnia and Herzegovina": ("BA", "Bosnia ed Erzegovina",
                               ["bih", "bosnia", "bosnia-herzegovina", "bosnia herzegovina"]),
    "Bulgaria": ("BG", "Bulgaria", ["bgr"]),
    "Croatia": ("HR", "Croazia", ["hrv", "croazia", "croatia (hrvatska)", "hrvatska"]),
    "Estonia": ("EE", "Estonia", ["est"]),
    "Faroe Islands": ("FO", "Isole Fær Øer", ["fro", "faroe islands", "faeroe islands"]),
    "Georgia": ("GE", "Georgia", ["geo"]),
    "Gibraltar": ("GI", "Gibilterra", ["gib", "gibilterra"]),
    "Greenland": ("GL", "Groenlandia", ["grl", "groenlandia"]),
    "Kosovo": ("XK", "Kosovo", []),
    "Latvia": ("LV", "Lettonia", ["lva", "lettonia"]),
    "Liechtenstein": ("LI", "Liechtenstein", ["lie"]),
    "Lithuania": ("LT", "Lituania", ["ltu", "lituania"]),
    "Moldova": ("MD", "Moldavia", ["mda", "moldavia", "moldova, republic of",
                                    "republic of moldova"]),
    "Monaco": ("MC", "Monaco", ["mco"]),
    "Montenegro": ("ME", "Montenegro", ["mne"]),
    "North Macedonia": ("MK", "Macedonia del Nord",
                        ["mkd", "macedonia", "republic of north macedonia",
                         "macedonia del nord", "north macedonia, republic of"]),
    "San Marino": ("SM", "San Marino", ["smr"]),
    "Serbia": ("RS", "Serbia", ["srb"]),
    "Slovakia": ("SK", "Slovacchia", ["svk", "slovak republic", "slovacchia"]),
    "Slovenia": ("SI", "Slovenia", ["svn"]),
    "Ukraine": ("UA", "Ucraina", ["ukr", "ucraina"]),
    # ------------------------------------------------------------------ Asia
    "Armenia": ("AM", "Armenia", ["arm"]),
    "Azerbaijan": ("AZ", "Azerbaigian", ["aze", "azerbaigian"]),
    "Bahrain": ("BH", "Bahrein", ["bhr", "bahrein"]),
    "Bangladesh": ("BD", "Bangladesh", ["bgd"]),
    "Brunei": ("BN", "Brunei", ["brn", "brunei darussalam"]),
    "Cambodia": ("KH", "Cambogia", ["khm", "cambogia"]),
    "Iran": ("IR", "Iran", ["irn", "iran, islamic republic of"]),
    "Iraq": ("IQ", "Iraq", ["irq"]),
    "Jordan": ("JO", "Giordania", ["jor", "giordania"]),
    "Kazakhstan": ("KZ", "Kazakistan", ["kaz", "kazakistan"]),
    "Kyrgyzstan": ("KG", "Kirghizistan", ["kgz", "kyrgyz republic", "kirghizistan"]),
    "Laos": ("LA", "Laos", ["lao", "lao people's democratic republic"]),
    "Lebanon": ("LB", "Libano", ["lbn", "libano"]),
    "Maldives": ("MV", "Maldive", ["mdv", "maldive"]),
    "Mongolia": ("MN", "Mongolia", ["mng"]),
    "Myanmar": ("MM", "Myanmar", ["mmr", "burma"]),
    "Nepal": ("NP", "Nepal", ["npl"]),
    "Oman": ("OM", "Oman", ["omn"]),
    "Pakistan": ("PK", "Pakistan", ["pak"]),
    "Sri Lanka": ("LK", "Sri Lanka", ["lka"]),
    "Tajikistan": ("TJ", "Tagikistan", ["tjk", "tagikistan"]),
    "Turkmenistan": ("TM", "Turkmenistan", ["tkm"]),
    "Uzbekistan": ("UZ", "Uzbekistan", ["uzb"]),
    "Mauritius": ("MU", "Mauritius", ["mus"]),
    # ---------------------------------------------------------------- Africa
    "Algeria": ("DZ", "Algeria", ["dza"]),
    "Angola": ("AO", "Angola", ["ago"]),
    "Benin": ("BJ", "Benin", ["ben"]),
    "Botswana": ("BW", "Botswana", ["bwa"]),
    "Burkina Faso": ("BF", "Burkina Faso", ["bfa"]),
    "Cameroon": ("CM", "Camerun", ["cmr", "camerun"]),
    "Congo": ("CG", "Congo", ["cog", "republic of the congo", "congo, republic of"]),
    "Democratic Republic of the Congo": ("CD", "Repubblica Democratica del Congo",
                                         ["cod", "congo, democratic republic",
                                          "congo, the democratic republic of the",
                                          "dr congo", "drc"]),
    "Ivory Coast": ("CI", "Costa d'Avorio",
                    ["civ", "cote d'ivoire", "côte d'ivoire", "cote divoire",
                     "costa d'avorio"]),
    "Ethiopia": ("ET", "Etiopia", ["eth", "etiopia"]),
    "Gabon": ("GA", "Gabon", ["gab"]),
    "Ghana": ("GH", "Ghana", ["gha"]),
    "Kenya": ("KE", "Kenya", ["ken"]),
    "Liberia": ("LR", "Liberia", ["lbr"]),
    "Libya": ("LY", "Libia", ["lby", "libia"]),
    "Mozambique": ("MZ", "Mozambico", ["moz", "mozambico"]),
    "Namibia": ("", "Namibia", ["nam"]),     # "NA" non si usa: vuol dire anche n/a
    "Rwanda": ("RW", "Ruanda", ["rwa", "ruanda"]),
    "Senegal": ("SN", "Senegal", ["sen"]),
    "Seychelles": ("SC", "Seychelles", ["syc"]),
    "Tanzania": ("TZ", "Tanzania", ["tza", "tanzania, united republic of"]),
    "Togo": ("TG", "Togo", ["tgo"]),
    "Tunisia": ("TN", "Tunisia", ["tun"]),
    "Uganda": ("UG", "Uganda", ["uga"]),
    "Zambia": ("ZM", "Zambia", ["zmb"]),
    "Zimbabwe": ("ZW", "Zimbabwe", ["zwe"]),
    # -------------------------------------------------------------- Americhe
    "Aruba": ("AW", "Aruba", ["abw"]),
    "Bahamas": ("BS", "Bahamas", ["bhs", "the bahamas"]),
    "Barbados": ("BB", "Barbados", ["brb"]),
    "Belize": ("BZ", "Belize", ["blz"]),
    "Bolivia": ("BO", "Bolivia", ["bol", "bolivia, plurinational state of"]),
    "British Virgin Islands": ("VG", "Isole Vergini Britanniche",
                               ["vgb", "virgin islands (british)", "virgin islands, british",
                                "british virgin", "british virgin is", "bvi",
                                "isole vergini britanniche"]),
    "Costa Rica": ("CR", "Costa Rica", ["cri"]),
    "Dominican Republic": ("DO", "Repubblica Dominicana",
                           ["dom", "repubblica dominicana"]),
    "Ecuador": ("EC", "Ecuador", ["ecu"]),
    "El Salvador": ("SV", "El Salvador", ["slv"]),
    "Guatemala": ("GT", "Guatemala", ["gtm"]),
    "Guyana": ("GY", "Guyana", ["guy"]),
    "Honduras": ("HN", "Honduras", ["hnd"]),
    "Jamaica": ("JM", "Giamaica", ["jam", "giamaica"]),
    "Nicaragua": ("NI", "Nicaragua", ["nic"]),
    "Paraguay": ("PY", "Paraguay", ["pry"]),
    "Puerto Rico": ("PR", "Porto Rico", ["pri", "porto rico"]),
    "Suriname": ("SR", "Suriname", ["sur"]),
    "Trinidad and Tobago": ("TT", "Trinidad e Tobago",
                            ["tto", "trinidad", "trinidad e tobago"]),
    "Turks and Caicos Islands": ("TC", "Isole Turks e Caicos", ["tca"]),
    "United States Virgin Islands": ("VI", "Isole Vergini Americane",
                                     ["vir", "virgin islands (u.s.)", "virgin islands, u.s."]),
    "Uruguay": ("UY", "Uruguay", ["ury"]),
    "Venezuela": ("VE", "Venezuela", ["ven", "venezuela, bolivarian republic of"]),
    # ---------------------------------------------------------------- Oceania
    "Fiji": ("FJ", "Figi", ["fji", "figi"]),
    "Guam": ("GU", "Guam", ["gum"]),
    "Marshall Islands": ("MH", "Isole Marshall", ["mhl", "isole marshall"]),
    "Papua New Guinea": ("PG", "Papua Nuova Guinea", ["png"]),
}

#: Nomi italiani dei paesi gia' presenti nella tabella principale ma senza
#: traduzione nella 1.3.3.
PAESI_IT_AGGIUNTIVI: dict[str, str] = {
    canonico: italiano for canonico, (_iso, italiano, _a) in PAESI_AGGIUNTIVI.items()
}
