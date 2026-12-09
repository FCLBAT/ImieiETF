"""Aree geografiche e mercati (dalla 1.5.0).

Due raggruppamenti dei paesi, entrambi a partire dalle esposizioni per paese
già calcolate dal look-through (nessun dato nuovo, nessuna stima):

  * AREA GEOGRAFICA, per continente, con il Giappone a parte (pesa da solo
    quanto un'area intera nei portafogli globali):
        Nord America, Europa, Giappone, Asia-Pacifico (escluso Giappone),
        America Latina e Caraibi, Medio Oriente e Africa.
    È un fatto geografico: non dipende da nessun fornitore di indici.
    Turchia e Cipro sono in Europa, Kazakistan e Georgia in Asia, come
    nella prassi degli indici europei; la Russia in Europa.

  * MERCATO, secondo la classificazione MSCI in vigore a ottobre 2026
    (MSCI 2026 Market Classification Review, 23/06/2026): mercati
    sviluppati, emergenti, e "frontiera o altri" per tutti gli altri.
    La Grecia è ancora un mercato emergente: diventa sviluppato con la
    revisione degli indici di maggio 2027 (decisione del 31/03/2026).
    Altri fornitori classificano diversamente alcuni paesi (FTSE, per
    esempio, considera la Corea del Sud un mercato sviluppato): lo si
    dice all'utente accanto alla tabella.

Le quote che non hanno un paese ("Non classificato") restano a parte.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.i18n import N_

NORD_AMERICA = N_("Nord America")
EUROPA = N_("Europa")
GIAPPONE = N_("Giappone")
ASIA_PACIFICO = N_("Asia-Pacifico (escluso Giappone)")
AMERICA_LATINA = N_("America Latina e Caraibi")
MEDIO_ORIENTE_AFRICA = N_("Medio Oriente e Africa")
SOVRANAZIONALE_AREA = N_("Sovranazionale")
NON_CLASSIFICATO = N_("Non classificato")

#: Ordine di presentazione delle aree.
AREE = [NORD_AMERICA, EUROPA, GIAPPONE, ASIA_PACIFICO, AMERICA_LATINA, MEDIO_ORIENTE_AFRICA]

_AREA: dict[str, str] = {}


def _metti(area: str, paesi: str) -> None:
    for p in paesi.split("|"):
        p = p.strip()
        if p:
            _AREA[p] = area


_metti(NORD_AMERICA, "United States|Canada|Bermuda|Greenland|Puerto Rico|"
       "United States Virgin Islands|Guam|Marshall Islands")
_metti(EUROPA, "Albania|Andorra|Austria|Belarus|Belgium|Bosnia and Herzegovina|Bulgaria|"
       "Croatia|Cyprus|Czech Republic|Denmark|Estonia|Faroe Islands|Finland|France|Germany|"
       "Gibraltar|Greece|Guernsey|Hungary|Iceland|Ireland|Isle of Man|Italy|Jersey|Kosovo|"
       "Latvia|Liechtenstein|Lithuania|Luxembourg|Malta|Moldova|Monaco|Montenegro|"
       "Netherlands|North Macedonia|Norway|Poland|Portugal|Romania|Russia|San Marino|Serbia|"
       "Slovakia|Slovenia|Spain|Sweden|Switzerland|Turkey|Ukraine|United Kingdom")
_metti(GIAPPONE, "Japan")
_metti(ASIA_PACIFICO, "Armenia|Australia|Azerbaijan|Bangladesh|Brunei|Cambodia|China|Fiji|"
       "Georgia|Hong Kong|India|Indonesia|Kazakhstan|Kyrgyzstan|Laos|Macao|Malaysia|Maldives|"
       "Mongolia|Myanmar|Nepal|New Zealand|North Korea|Pakistan|Papua New Guinea|Philippines|"
       "Singapore|South Korea|Sri Lanka|Taiwan|Tajikistan|Thailand|Turkmenistan|Uzbekistan|"
       "Vietnam")
_metti(AMERICA_LATINA, "Argentina|Aruba|Bahamas|Barbados|Belize|Bolivia|Brazil|"
       "British Virgin Islands|Cayman Islands|Chile|Colombia|Costa Rica|Curacao|"
       "Dominican Republic|Ecuador|El Salvador|Guatemala|Guyana|Honduras|Jamaica|Mexico|"
       "Nicaragua|Panama|Paraguay|Peru|Suriname|Trinidad and Tobago|Turks and Caicos Islands|"
       "Uruguay|Venezuela")
_metti(MEDIO_ORIENTE_AFRICA, "Algeria|Angola|Bahrain|Benin|Botswana|Burkina Faso|Cameroon|"
       "Congo|Democratic Republic of the Congo|Egypt|Ethiopia|Gabon|Ghana|Iran|Iraq|Israel|"
       "Ivory Coast|Jordan|Kenya|Kuwait|Lebanon|Liberia|Libya|Mauritius|Morocco|Mozambique|"
       "Namibia|Nigeria|Oman|Qatar|Rwanda|Saudi Arabia|Senegal|Seychelles|South Africa|"
       "Tanzania|Togo|Tunisia|Uganda|United Arab Emirates|Zambia|Zimbabwe")

SVILUPPATI = N_("Mercati sviluppati")
EMERGENTI = N_("Mercati emergenti")
FRONTIERA = N_("Mercati di frontiera e altri")
MERCATI = [SVILUPPATI, EMERGENTI, FRONTIERA]

#: MSCI, ottobre 2026: 23 mercati sviluppati e 24 emergenti.
_SVILUPPATI = set("United States|Canada|Austria|Belgium|Denmark|Finland|France|Germany|Ireland|"
                  "Israel|Italy|Netherlands|Norway|Portugal|Spain|Sweden|Switzerland|"
                  "United Kingdom|Australia|Hong Kong|Japan|New Zealand|Singapore".split("|"))
_EMERGENTI = set("Brazil|Chile|Colombia|Mexico|Peru|Czech Republic|Egypt|Greece|Hungary|Kuwait|"
                 "Poland|Qatar|Saudi Arabia|South Africa|Turkey|United Arab Emirates|China|"
                 "India|Indonesia|South Korea|Malaysia|Philippines|Taiwan|Thailand".split("|"))
FONTE_MERCATI = N_("Classificazione dei mercati MSCI in vigore a ottobre 2026 (revisione del "
                   "23/06/2026); la Grecia diventa mercato sviluppato da maggio 2027. Altri "
                   "fornitori di indici classificano diversamente alcuni paesi (per esempio FTSE "
                   "considera sviluppata la Corea del Sud).")


def area_di(paese: str | None) -> str:
    """Area geografica di un paese (nome canonico inglese del programma)."""
    if not paese:
        return NON_CLASSIFICATO
    if paese == "Supranational":
        return SOVRANAZIONALE_AREA
    return _AREA.get(paese, NON_CLASSIFICATO)


def mercato_di(paese: str | None) -> str | None:
    """Sviluppato / emergente / frontiera e altri; None se il paese manca."""
    if not paese or paese == "Supranational":
        return None
    if paese in _SVILUPPATI:
        return SVILUPPATI
    if paese in _EMERGENTI:
        return EMERGENTI
    return FRONTIERA


@dataclass
class VoceArea:
    etichetta: str
    esposizione: float
    paesi: list[tuple[str, float]]          # (paese canonico, esposizione), dal maggiore

    def pct_di(self, totale: float) -> float:
        return 100.0 * self.esposizione / totale if totale else 0.0


def raggruppa(esposizioni: list[tuple[str, float]], per: str = "area") -> list[VoceArea]:
    """[(paese, esposizione)] -> voci per area ("area") o per mercato ("mercato").

    Le etichette che non sono paesi (Non classificato, Obbligazioni senza
    settore...) finiscono in "Non classificato", in fondo.
    """
    gruppi: dict[str, list[tuple[str, float]]] = {}
    for paese, esp in esposizioni:
        if per == "mercato":
            chiave = mercato_di(paese) or NON_CLASSIFICATO
        else:
            chiave = area_di(paese)
        gruppi.setdefault(chiave, []).append((paese, esp))
    ordine = (MERCATI if per == "mercato" else AREE) + [SOVRANAZIONALE_AREA, NON_CLASSIFICATO]
    out = []
    for chiave in ordine + sorted(k for k in gruppi if k not in ordine):
        if chiave not in gruppi:
            continue
        voci = sorted(gruppi[chiave], key=lambda x: -x[1])
        out.append(VoceArea(chiave, sum(e for _, e in voci), voci))
    return out


def tutti_i_paesi_mappati() -> set[str]:
    return set(_AREA)
