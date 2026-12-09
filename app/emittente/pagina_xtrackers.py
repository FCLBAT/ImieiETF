"""Schema pubblico DWS pdpMetaTagsTealium, verificato il 19/09/2026.

I grafici usano frazioni: il frontend formatta `weighting` come percentuale.
`weightingText` contiene invece etichette errate (0.63% anziché 62.81%).
Le sezioni portfolio e indexPortfolio hanno significati e date distinti.
"""
from __future__ import annotations

import re
from app.analytics.normalization import normalize_country, normalize_sector
from app.models.core import ETFMetadata, ReplicationMethod
from app.emittente.modelli import RipartizionePubblicata, VocePubblicata, RIF_FONDO, RIF_INDICE
from app.i18n import N_
from app.utils.parsing import parse_date, parse_number

API_PRODUCT = "https://etf.dws.com/api/pdp/en-gb/etf/{isin}/pdpMetaTagsTealium"


def _items(node):
    if isinstance(node, dict):
        if "key" in node and "value" in node:
            yield node
        for value in node.values():
            yield from _items(value)
    elif isinstance(node, list):
        for value in node:
            yield from _items(value)


def metadata(data: dict, isin: str) -> ETFMetadata:
    sections = data.get("pdpResult", {}).get("pageSections", {})
    facts = {re.sub(r"<.*", "", str(x["key"])): x["value"]
             for x in _items(sections.get("keyFacts", {}))}
    identity = str(facts.get("ISIN", "")).strip().upper()
    if identity != isin.upper():
        raise ValueError(N_("Identità DWS non corrispondente: {trovata}, atteso {isin}.").format(
            trovata=repr(identity), isin=isin))
    method = str(facts.get("Investment methodology", "")).lower()
    if "hybrid" in method:
        replication = ReplicationMethod.HYBRID
    elif "indirect" in method or "swap" in method or "synthetic" in method:
        replication = ReplicationMethod.SYNTHETIC
    elif "direct" in method or "physical" in method:
        replication = ReplicationMethod.PHYSICAL
    else:
        replication = ReplicationMethod.UNKNOWN
    header = data.get("pdpResult", {}).get("pageFrame", {}).get("productHeader", {})
    return ETFMetadata(
        isin=isin.upper(), provider="Xtrackers / DWS", provider_key=isin.upper(),
        name=header.get("texts", {}).get("title"), ticker=facts.get("Ticker"),
        currency=facts.get("Share class currency"), domicile=facts.get("Fund domicile"),
        replication=replication, ter=parse_number(facts.get("Fund all-in fee (TER)")),
        product_page_url=data.get("metaTags", {}).get("canonical"),
        asset_class=classe_di_attivo(header))


def classe_di_attivo(header: dict) -> str | None:
    """Classe di attivo come la scrive DWS nell'intestazione ("Fixed Income", "Equities").

    È il collegamento al catalogo filtrato per classe (AssetClasses=...):
    verificato il 28/10/2026 su LU0290355717 e sulle schede in tests/fixtures.
    """
    for voce in header.get("tableValues") or []:
        valori = voce.get("value") if isinstance(voce, dict) else None
        if not isinstance(valori, list):
            continue
        for v in valori:
            if isinstance(v, dict) and "AssetClasses=" in str(v.get("href") or v.get("url") or ""):
                testo = str(v.get("text") or v.get("name") or "").strip()
                if testo:
                    return testo
    return None


def portfolio_date(data: dict):
    # Il nome del foglio XLSX indica la generazione dell'export, non la data holdings.
    return parse_date(data.get("pdpResult", {}).get("pageSections", {})
                      .get("portfolio", {}).get("asOfDate"))


def breakdown(data: dict, meta: ETFMetadata) -> RipartizionePubblicata | None:
    sections = data.get("pdpResult", {}).get("pageSections", {})
    use_index = meta.replication != ReplicationMethod.PHYSICAL
    section = sections.get("indexPortfolio" if use_index else "portfolio", {})
    rip = RipartizionePubblicata(
        etf_isin=meta.isin, documento=N_("Pagina ufficiale DWS"),
        fonte_url=API_PRODUCT.format(isin=meta.isin),
        data=parse_date(section.get("asOfDate")),
        riferimento=RIF_INDICE if use_index else RIF_FONDO)
    for card in section.get("charts", {}).get("cards", []):
        title = str(card.get("title", "")).lower()
        if title == "country allocation":
            target, normalizer = rip.paesi, normalize_country
        elif title.startswith("sector weighting"):
            target, normalizer = rip.settori, normalize_sector
        elif title == "top components":
            target, normalizer = rip.componenti, lambda value: value
        else:
            continue
        for row in card.get("data", []):
            name = str(row.get("allocationName") or "").strip()
            weight = parse_number(row.get("weighting"))
            if not name or weight is None:
                rip.completa = False
                continue
            if abs(weight) > 1.3:
                raise ValueError(N_("Scala inattesa dei grafici DWS: attese frazioni, non percentuali."))
            if name.lower() in {"other", "others"}:
                rip.completa = False
            target.append(VocePubblicata(name, weight * 100, normalizer(name)))
        total = sum(row.percentuale for row in target)
        if abs(total - 100) > 0.1:
            rip.completa = False
            # somma col punto decimale, come prima (testo identico in italiano)
            rip.note.append(N_("La tabella {tabella} somma {somma}%, "
                               "senza normalizzazione aggiuntiva.").format(
                                   tabella=card.get('title'), somma=f"{total:.4f}"))
    if not (rip.paesi or rip.settori or rip.componenti):
        return None
    if use_index:
        rip.note.append(N_("Composizione dell'indice pubblicata da DWS: non è "
                           "la composizione economica completa e corrente del fondo.") + " "
                        + N_("Non viene inclusa nei calcoli del portafoglio."))
    if not rip.completa:
        rip.note.append(N_("Elenco parziale: la voce Others raggruppa le voci non pubblicate."))
    if use_index:
        rip.note.append(N_("DWS classifica i paesi per registrazione dei titoli; "
                           "la classificazione può differire da quella del fornitore dell'indice."))
    return rip
