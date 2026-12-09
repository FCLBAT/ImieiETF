"""Classe dell'ETF: azionario, obbligazionario, monetario, misto... (dalla 1.4.0).

REGOLA. La classe si LEGGE da ciò che l'emittente dichiara (iShares, Amundi,
Vanguard, Xtrackers e UBS la pubblicano nei loro cataloghi). Solo quando
l'emittente non la dichiara (SPDR, import manuale) la si ricava dalla
composizione scaricata, e lo si scrive: "dedotta dalla composizione".

Se dichiarazione e composizione non vanno d'accordo (un ETF dichiarato
obbligazionario con il 90% di azioni) vale la dichiarazione, ma l'ETF riceve
un avviso: è il segno che qualcosa nei dati non torna e va guardato.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.i18n import N_
from app.models.core import AssetType, ClasseETF, NON_SECURITY_TYPES

#: Etichette delle classi di attivo come le scrivono gli emittenti, nelle
#: lingue dei siti da cui vengono i cataloghi (inglese, italiano, olandese).
#: MISURATE il 28/10/2026: iShares "Fixed Income"/"Reddito Fisso"/"Equity"/
#: "Azionario"; Amundi "Fixed Income", "Equity", "Multi Asset", "Commodities",
#: "Alternatives", "DIGITAL ASSET"; Vanguard "Bond", "Equity",
#: "Balanced/Diversified"; Xtrackers "Fixed Income", "Equities"; UBS (codici
#: del catalogo) "fix", "equities", "commodities".
_DICHIARATE: list[tuple[re.Pattern, ClasseETF]] = [
    (re.compile(r"money\s*market|monetar|geldmarkt|liquidit|cash", re.I), ClasseETF.MONETARIO),
    (re.compile(r"multi[\s-]*asset|balanced|diversified|mixed|bilanciat|misto|gemengd",
                re.I), ClasseETF.MISTO),
    (re.compile(r"fixed\s*income|reddito\s*fisso|obbligazion|\bbonds?\b|vastrentend|"
                r"obligat|^fix$|renten", re.I), ClasseETF.OBBLIGAZIONARIO),
    (re.compile(r"equit|azion|\bshares?\b|aandelen|aktien|stocks?|actions", re.I),
     ClasseETF.AZIONARIO),
    (re.compile(r"commodit|materie\s*prime|grondstof|rohstoff", re.I), ClasseETF.MATERIE_PRIME),
    (re.compile(r"alternative|digital|crypto|real\s*estate|immobil", re.I), ClasseETF.ALTRO),
]

#: Quota minima (sui soli titoli) perche' la composizione basti a decidere.
SOGLIA_COMPOSIZIONE = 80.0


def classe_dichiarata(asset_class: str | None) -> ClasseETF | None:
    if not asset_class:
        return None
    testo = str(asset_class).strip()
    for pat, classe in _DICHIARATE:
        if pat.search(testo):
            return classe
    return None


def quote_composizione(snap) -> tuple[float, float, float]:
    """(quota azioni, quota obbligazioni, quota altro) sui soli titoli, in %.

    Le righe di tipo non dichiarato contano come "altro": non si decide la
    classe di un ETF su righe di cui non si sa che cosa siano.
    """
    if snap is None:
        return 0.0, 0.0, 0.0
    az = ob = al = 0.0
    for h in snap.holdings:
        if h.asset_type in NON_SECURITY_TYPES or h.weight <= 0:
            continue
        if h.asset_type in (AssetType.EQUITY, AssetType.FUND):
            az += h.weight
        elif h.asset_type == AssetType.BOND:
            ob += h.weight
        else:
            al += h.weight
    tot = az + ob + al
    if tot <= 0:
        return 0.0, 0.0, 0.0
    return 100.0 * az / tot, 100.0 * ob / tot, 100.0 * al / tot


def classe_da_composizione(snap) -> ClasseETF | None:
    az, ob, _al = quote_composizione(snap)
    if az >= SOGLIA_COMPOSIZIONE:
        return ClasseETF.AZIONARIO
    if ob >= SOGLIA_COMPOSIZIONE:
        return ClasseETF.OBBLIGAZIONARIO
    if az + ob >= SOGLIA_COMPOSIZIONE and az > 0 and ob > 0:
        return ClasseETF.MISTO
    return None


@dataclass
class EsitoClasse:
    classe: ClasseETF
    fonte: str                      # "dichiarata dall'emittente" | "dedotta dalla composizione" | ...
    dichiarata_testo: str | None = None
    avviso: str | None = None


def classifica(asset_class: str | None, snap) -> EsitoClasse:
    """Classe dell'ETF con l'indicazione di come è stata stabilita."""
    dich = classe_dichiarata(asset_class)
    comp = classe_da_composizione(snap)
    if dich is not None:
        avviso = None
        if (comp is not None and comp != dich
                and {comp, dich} <= {ClasseETF.AZIONARIO, ClasseETF.OBBLIGAZIONARIO}):
            az, ob, _ = quote_composizione(snap)
            from app.utils.formato import percentuale
            avviso = (N_("L'emittente dichiara la classe «{classe}», ma nelle posizioni "
                         "scaricate le azioni sono il {azioni} e le obbligazioni il "
                         "{obbligazioni}:").format(classe=asset_class,
                                                   azioni=percentuale(az, 1),
                                                   obbligazioni=percentuale(ob, 1))
                      + " " + N_("verificare i dati.")
                      + " " + N_("Vale la dichiarazione dell'emittente."))
        return EsitoClasse(dich, N_("dichiarata dall'emittente"), str(asset_class), avviso)
    if comp is not None:
        return EsitoClasse(comp, N_("dedotta dalla composizione (l'emittente non la dichiara)"))
    return EsitoClasse(ClasseETF.NON_DETERMINATA,
                       N_("non dichiarata dall'emittente e non deducibile dalla composizione"))
