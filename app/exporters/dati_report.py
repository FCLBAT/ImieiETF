"""Dati del report: un'unica fonte per l'Excel e per il PDF.

Tutto ciò che i due documenti mostrano viene calcolato qui, una volta sola,
a partire dall'analisi (AnalysisResult) e dal centro di controllo. Così Excel,
PDF e finestra del programma dicono sempre la stessa cosa.

Dalla 1.9.0 i testi per chi legge (voci, stati, motivi, frasi) sono già nella
lingua dell'interfaccia; le chiavi (chiave, livello) restano quelle dei calcoli.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from app.analytics.aggregation import BOND_NO_SECTOR, UNCLASSIFIED, company_weight
from app.analytics.normalization import paese_it, settore_it
from app.i18n import N_, tr, tr_testo, trn
from app.utils.formato import data as _data, data_ora as _data_ora, importo, numero, percentuale

_NON_CLASSIFICATE = (UNCLASSIFIED, BOND_NO_SECTOR)
_NON_CLASSIFICATO_OBB = N_("Non classificato")


def _categoria_it(chiave: str) -> str:
    from app.analytics.normalization import categoria_obbligazionaria_it
    return categoria_obbligazionaria_it(chiave)


_TRADUZIONI_OBBLIGAZIONI = {"paesi": paese_it, "categorie": _categoria_it}


@dataclass
class RigaRipartizione:
    voce: str                       # etichetta da mostrare (lingua dell'interfaccia)
    chiave: str                     # etichetta canonica usata nei calcoli
    esposizione: float
    pct_capitale: float             # % dell'intero portafoglio
    pct_titoli: float | None        # % sui soli titoli classificati (come gli emittenti)
    emittente: float | None = None  # confronto con la ripartizione pubblicata
    programma: float | None = None
    differenza: float | None = None
    # dalla 1.4.0: % della sola parte azionaria (solo se ci sono ETF obbligazionari)
    pct_parte: float | None = None


@dataclass
class RigaETF:
    isin: str
    nome: str
    emittente: str
    importo: float
    pct_portafoglio: float
    data_dati: date | None
    eta_giorni: int | None
    cadenza: str                    # "giornaliera" | "mensile" (tradotto)
    stato: str                      # etichetta leggibile (Aggiornato, Dati vecchi, ...), tradotta
    livello: str                    # ok | attenzione | problema
    incluso: bool                   # entra nel calcolo di societa'/paesi/settori
    motivo_esclusione: str
    n_titoli: int
    somma_pesi: float
    replica: str
    ultimo_controllo: datetime | None
    metodo: str
    fonte_url: str
    copertura_aziende: float
    copertura_paesi: float
    copertura_settori: float
    avvisi_tecnici: list[str] = field(default_factory=list)
    # dalla 1.4.0: tipo di ETF (Azionario, Obbligazionario, ...) e come e' stato stabilito
    classe: str = ""
    classe_fonte: str = ""


@dataclass
class RigaObbligazioni:
    """Una voce della parte obbligazionaria (paese, tipo di emittente, scadenza...)."""

    voce: str
    chiave: str
    esposizione: float
    pct_obbligazioni: float          # % sulle sole obbligazioni (come gli emittenti)
    pct_capitale: float              # % dell'intero portafoglio


#: Dimensioni della parte obbligazionaria, nell'ordine in cui si mostrano:
#: (chiave, titolo, nome della colonna); titolo e colonna si mostrano con tr().
DIMENSIONI_OBBLIGAZIONARIE = (
    ("paesi", N_("Paese dell'emittente"), N_("Paese")),
    ("categorie", N_("Tipo di emittente"), N_("Tipo di emittente")),
    ("scadenze", N_("Vita residua"), N_("Vita residua")),
    ("rating", N_("Rating"), N_("Classe di rating")),
    ("valute", N_("Valuta"), N_("Valuta")),
)


@dataclass
class Sovrapposizione:
    etf_a: str
    nome_a: str
    etf_b: str
    nome_b: str
    quota: float                    # % in comune (somma dei pesi minimi)
    societa_comuni: int


@dataclass
class RigaNotizia:
    """Notizia che riguarda il portafoglio, per l'appendice del PDF (dalla 1.10.0)."""
    data: datetime | None
    fonte: str                      # nome della fonte
    lingua: str                     # codice della lingua della fonte ("it", "en", ...)
    titolo: str                     # come l'ha pubblicato la fonte
    link: str
    riguarda: str                   # ETF (etichette) o emittenti citati
    sul_etf: bool                   # cita un ETF del portafoglio (altrimenti l'emittente)
    chiusura: bool = False          # parla di chiusura o fusione dell'ETF citato


@dataclass
class NotizieReport:
    """Notizie sul portafoglio dall'archivio locale (dalla 1.10.0)."""
    lette_il: datetime | None                         # ultima lettura riuscita delle fonti
    sugli_etf: list[RigaNotizia] = field(default_factory=list)
    sugli_emittenti: list[RigaNotizia] = field(default_factory=list)
    altre_etf: int = 0                                # oltre il massimo mostrato
    altre_emittenti: int = 0
    giorni_etf: int = 90
    giorni_emittenti: int = 30


def notizie_report(notizie, chiavi, lette_il: datetime | None, *, ora: datetime | None = None,
                   giorni_etf: int = 90, giorni_emittenti: int = 30, max_etf: int = 30,
                   max_emittenti: int = 20) -> NotizieReport:
    """Notizie dell'archivio che citano un ETF del portafoglio (ultimi ``giorni_etf``
    giorni) o il suo emittente (ultimi ``giorni_emittenti``), dalla più recente.

    chiavi: ChiaviPortafoglio (app/notizie/portafoglio.py). Stesse regole delle notizie
    in evidenza della finestra «Notizie ETF»."""
    from datetime import timedelta, timezone

    from app.notizie.fonti import PER_CHIAVE
    from app.notizie.portafoglio import LIVELLO_ETF, richiamo
    ora = ora or datetime.now(timezone.utc)
    sugli_etf, sugli_emittenti = [], []
    for n in notizie:
        if n.data is None:
            continue
        r = richiamo(n, chiavi)
        if r is None:
            continue
        sul_etf = r.livello == LIVELLO_ETF
        if ora - n.data > timedelta(days=giorni_etf if sul_etf else giorni_emittenti):
            continue
        f = PER_CHIAVE.get(n.fonte)
        riga = RigaNotizia(
            data=n.data, fonte=tr(f.nome) if f is not None else n.fonte,
            lingua=f.lingua if f is not None else "", titolo=n.titolo, link=n.link,
            riguarda=", ".join(r.etf if sul_etf else r.emittenti), sul_etf=sul_etf,
            chiusura=r.chiusura)
        (sugli_etf if sul_etf else sugli_emittenti).append(riga)
    for elenco in (sugli_etf, sugli_emittenti):
        elenco.sort(key=lambda x: x.data, reverse=True)
    return NotizieReport(
        lette_il=lette_il, sugli_etf=sugli_etf[:max_etf],
        sugli_emittenti=sugli_emittenti[:max_emittenti],
        altre_etf=max(0, len(sugli_etf) - max_etf),
        altre_emittenti=max(0, len(sugli_emittenti) - max_emittenti),
        giorni_etf=giorni_etf, giorni_emittenti=giorni_emittenti)


@dataclass
class DatiReport:
    generato: datetime
    nome_portafoglio: str
    valuta: str
    res: object                     # AnalysisResult
    ctl: object | None              # Riepilogo del centro di controllo
    etf: list[RigaETF]
    paesi: list[RigaRipartizione]
    settori: list[RigaRipartizione]
    conf_paesi: object | None = None
    conf_settori: object | None = None
    pubblicati: dict = field(default_factory=dict)
    sovrapposizioni: list[Sovrapposizione] = field(default_factory=list)
    # ---- dalla 1.5.0 (None/vuoti se non calcolabili: il report resta valido)
    costi: object | None = None            # app.analytics.costi.CostiPortafoglio
    fattori: object | None = None          # app.analytics.fattori.AnalisiFattori
    aree: list = field(default_factory=list)          # VoceArea, parte azionaria
    mercati: list = field(default_factory=list)
    aree_obbligazioni: list = field(default_factory=list)
    #: parte azionaria senza paese (liquidita', ETF non analizzati): [(etichetta, euro)]
    aree_resto: list = field(default_factory=list)
    obiettivi: object | None = None        # app.analytics.obiettivi.EsitoObiettivi
    variazioni: object | None = None       # VariazionePortafoglio
    variazioni_etf: dict = field(default_factory=dict)   # isin -> [VariazioneETF]
    #: isin -> {"quote", "nav", "valuta_nav", "data_nav", "cambio", "data_cambio"}
    quote: dict = field(default_factory=dict)
    nomi_etf: dict = field(default_factory=dict)
    #: dalla 1.10.0: notizie sul portafoglio per l'appendice del PDF (None se le fonti
    #: delle notizie non sono mai state lette)
    notizie: "NotizieReport | None" = None

    @property
    def ha_obiettivi(self) -> bool:
        return self.obiettivi is not None and bool(getattr(self.obiettivi, "confronti", None))

    @property
    def ha_variazioni(self) -> bool:
        return self.variazioni is not None or bool(self.variazioni_etf)

    # ----------------------------------------------------------- comodita'
    @property
    def valore(self) -> float:
        return self.res.portfolio_value

    def peso(self, esposizione: float) -> float:
        return company_weight(self.res, esposizione)

    def prime_societa(self, n: int = 20) -> list:
        return list(self.res.companies[:n])

    def societa_in_piu_etf(self, n: int = 20) -> list:
        multiple = [c for c in self.res.companies if c.etf_count >= 2]
        return multiple[:n]

    def quota_prime(self, n: int = 10) -> float:
        return sum(self.peso(c.exposure) for c in self.res.companies[:n])

    def societa_per_meta(self) -> int | None:
        """Quante società (dalla più grande) fanno metà dell'esposizione verso le società."""
        meta = sum(c.exposure for c in self.res.companies) / 2.0
        if meta <= 0:
            return None
        somma = 0.0
        for i, c in enumerate(self.res.companies, start=1):
            somma += c.exposure
            if somma >= meta:
                return i
        return None

    def paesi_classificati(self) -> list[RigaRipartizione]:
        return [r for r in self.paesi if r.chiave not in _NON_CLASSIFICATE]

    def settori_classificati(self) -> list[RigaRipartizione]:
        return [r for r in self.settori if r.chiave not in _NON_CLASSIFICATE]

    def etf_esclusi(self) -> list[RigaETF]:
        return [e for e in self.etf if not e.incluso]

    # ------------------------------------------- parte obbligazionaria (1.4.0)
    @property
    def bond(self):
        """AnalisiObbligazionaria, o None se il portafoglio non ha ETF obbligazionari."""
        b = getattr(self.res, "bond", None)
        return b if b is not None and getattr(b, "presente", False) else None

    @property
    def ha_obbligazioni(self) -> bool:
        return self.bond is not None

    @property
    def valore_azionario(self) -> float:
        return float(getattr(self.res, "equity_base", self.res.portfolio_value) or 0.0)

    def righe_obbligazioni(self, dimensione: str) -> list[RigaObbligazioni]:
        """Le voci di una dimensione della parte obbligazionaria, nella lingua dell'interfaccia."""
        b = self.bond
        if b is None:
            return []
        traduci = _TRADUZIONI_OBBLIGAZIONI.get(dimensione, str)
        tot = self.valore
        return [RigaObbligazioni(voce=tr_testo(traduci(v.etichetta) or v.etichetta),
                                 chiave=v.etichetta,
                                 esposizione=v.esposizione,
                                 pct_obbligazioni=b.quota_titoli(v.esposizione),
                                 pct_capitale=100.0 * v.esposizione / tot if tot else 0.0)
                for v in getattr(b, dimensione, [])]

    def cifre_obbligazioni(self) -> list[tuple[str, str]]:
        """(etichetta, testo) delle medie della parte obbligazionaria, con la provenienza."""
        b = self.bond
        if b is None:
            return []
        out = []
        if b.duration_media is not None:
            out.append((tr("Duration media"), tr(
                "{anni} anni (dichiarata dagli emittenti, copertura {copertura})",
                anni=numero(b.duration_media, 2),
                copertura=percentuale(b.copertura_duration, 0))))
        if b.rendimento_medio is not None:
            out.append((tr("Rendimento medio"), tr(
                "{rendimento} (dichiarato dagli emittenti, copertura {copertura})",
                rendimento=percentuale(b.rendimento_medio, 2),
                copertura=percentuale(b.copertura_rendimento, 0))))
        if b.vita_residua_media is not None:
            out.append((tr("Vita residua media"), tr(
                "{anni} anni (calcolata dalle scadenze, copertura {copertura})",
                anni=numero(b.vita_residua_media, 1), copertura=percentuale(b.copertura_vita, 0))))
        if b.cedola_media is not None:
            out.append((tr("Cedola media"), tr(
                "{cedola} (calcolata, copertura {copertura})",
                cedola=percentuale(b.cedola_media, 2),
                copertura=percentuale(b.copertura_cedola, 0))))
        ig = b.investment_grade
        if ig is not None:
            out.append((tr("Investment grade"), tr(
                "{quota} delle obbligazioni con rating (rating noto per il {copertura})",
                quota=percentuale(ig, 1), copertura=percentuale(b.copertura_rating, 0))))
        return out

    @property
    def livello_generale(self) -> str:
        return self.ctl.livello_generale.value if self.ctl is not None else "attenzione"

    def conta_avvisi(self) -> dict:
        """Avvisi per gravità (Priorita -> numero), dal più grave."""
        from app.analytics.controllo import Priorita
        conta = {p: 0 for p in Priorita}
        for a in (self.ctl.avvisi if self.ctl is not None else []):
            conta[Priorita(a.priorita)] += 1
        return conta

    def elenco_avvisi(self) -> str:
        """'1 critico, 2 medi' nella lingua dell'interfaccia ('' senza avvisi)."""
        from app.analytics.controllo import conteggio_priorita
        return ", ".join(conteggio_priorita(p, c) for p, c in self.conta_avvisi().items() if c)

    # ------------------------------------------------------------- sintesi
    def sintesi(self) -> list[str]:
        """Le frasi chiave, in parole semplici, per la prima pagina (lingua dell'interfaccia)."""
        r = self.res
        v = self.valuta
        frasi = []
        quota_an = 100.0 * r.analysed_value / r.portfolio_value if r.portfolio_value else 0.0
        frasi.append(tr("Il portafoglio vale {valore} ed è composto da {n} ETF.",
                        valore=importo(r.portfolio_value, v), n=len(self.etf)) + " "
                     + tr("Sono stati scomposti nei singoli titoli {scomposto} ({quota}).",
                          scomposto=importo(r.analysed_value, v), quota=percentuale(quota_an, 1)))
        b = self.bond
        if b is not None:
            q_az = 100.0 * self.valore_azionario / r.portfolio_value if r.portfolio_value else 0.0
            q_ob = 100.0 * b.valore / r.portfolio_value if r.portfolio_value else 0.0
            frasi.append(tr("Parte azionaria {azioni} ({quota_azioni}), parte obbligazionaria "
                            "{obbligazioni} ({quota_obbligazioni}): le due parti sono analizzate "
                            "separatamente; paesi, settori e società qui sotto riguardano la parte "
                            "azionaria.",
                            azioni=importo(self.valore_azionario, v), quota_azioni=percentuale(q_az, 1),
                            obbligazioni=importo(b.valore, v),
                            quota_obbligazioni=percentuale(q_ob, 1)))
        esclusi = self.etf_esclusi()
        if esclusi:
            nomi = "; ".join(f"{e.isin} ({e.motivo_esclusione})" for e in esclusi[:4])
            frasi.append(tr("Restano fuori dalla scomposizione {valore}: {etf}.",
                            valore=importo(r.excluded_value, v), etf=nomi))
        paesi = self.paesi_classificati()
        if paesi and b is not None:
            primi3 = sum(p.pct_parte or 0.0 for p in paesi[:3])
            frasi.append(tr("Nella parte azionaria il primo paese è {paese} con il {quota} della "
                            "parte azionaria ({quota_capitale} del capitale); i primi tre paesi "
                            "({paesi}) ne pesano il {quota_tre}.",
                            paese=paesi[0].voce, quota=percentuale(paesi[0].pct_parte or 0.0, 1),
                            quota_capitale=percentuale(paesi[0].pct_capitale, 1),
                            paesi=", ".join(p.voce for p in paesi[:3]),
                            quota_tre=percentuale(primi3, 1)))
        elif paesi:
            primi3 = sum(p.pct_capitale for p in paesi[:3])
            frasi.append(tr("Il primo paese è {paese} con il {quota} del capitale; i primi tre "
                            "paesi ({paesi}) pesano il {quota_tre}.",
                            paese=paesi[0].voce, quota=percentuale(paesi[0].pct_capitale, 1),
                            paesi=", ".join(p.voce for p in paesi[:3]),
                            quota_tre=percentuale(primi3, 1)))
        settori = self.settori_classificati()
        obblig = next((s for s in self.settori if s.chiave == BOND_NO_SECTOR), None)
        if settori:
            if obblig and obblig.pct_capitale > 0.5:
                frasi.append(tr("Il primo settore è {settore} ({quota}); le obbligazioni, che non "
                                "hanno un settore, sono il {quota_obbligazioni}.",
                                settore=settori[0].voce,
                                quota=percentuale(settori[0].pct_capitale, 1),
                                quota_obbligazioni=percentuale(obblig.pct_capitale, 1)))
            else:
                frasi.append(tr("Il primo settore è {settore} ({quota}).",
                                settore=settori[0].voce,
                                quota=percentuale(settori[0].pct_capitale, 1)))
        if r.companies:
            prima = r.companies[0]
            frasi.append(tr("Possiedi in tutto {n} società diverse: le prime 10 pesano il {quota} "
                            "del portafoglio e la prima è {nome} ({peso}).",
                            n=numero(r.n_companies, 0), quota=percentuale(self.quota_prime(10), 1),
                            nome=prima.name, peso=percentuale(self.peso(prima.exposure), 2)))
        multiple = [c for c in r.companies if c.etf_count >= 2]
        if multiple:
            esempi = ", ".join(tr("{nome} ({n} ETF)", nome=c.name, n=c.etf_count)
                               for c in multiple[:3])
            frasi.append(trn(len(multiple), "Una società è presente in più di un ETF: {esempi}.",
                             "{n} società sono presenti in più di un ETF; le maggiori sono "
                             "{esempi}.", n=numero(len(multiple), 0), esempi=esempi))
        if b is not None:
            # parti facoltative della frase, unite con "; "
            pezzi = [tr("Parte obbligazionaria: {n} ETF, scomposti nei singoli titoli per {valore}",
                        n=len(b.etf), valore=importo(b.valore_analizzato, v))]
            paesi_b = [x for x in self.righe_obbligazioni("paesi")
                       if x.chiave not in (_NON_CLASSIFICATO_OBB,)]
            if paesi_b:
                pezzi.append(tr("primo paese dell'emittente {paese} ({quota} delle obbligazioni)",
                                paese=paesi_b[0].voce,
                                quota=percentuale(paesi_b[0].pct_obbligazioni, 1)))
            cat = [x for x in self.righe_obbligazioni("categorie")
                   if x.chiave not in (_NON_CLASSIFICATO_OBB,)]
            if cat:
                pezzi.append(tr("prima categoria {categoria} ({quota})", categoria=cat[0].voce,
                                quota=percentuale(cat[0].pct_obbligazioni, 1)))
            if b.duration_media is not None:
                pezzi.append(tr("duration media {anni} anni (dichiarata)",
                                anni=numero(b.duration_media, 1)))
            ig = b.investment_grade
            if ig is not None:
                pezzi.append(tr("investment grade {quota} delle obbligazioni con rating",
                                quota=percentuale(ig, 0)))
            frasi.append("; ".join(pezzi) + ".")
        # dalla 1.5.0: aree, costi, obiettivi
        if self.aree:
            from app.analytics.aree import AREE
            base = r.equity_base
            principali = [a for a in self.aree if a.etichetta in AREE][:3]
            if principali:
                frasi.append(tr("Per area geografica (parte azionaria): {aree}.", aree=", ".join(
                    f"{tr_testo(a.etichetta)} {percentuale(a.pct_di(base), 1)}"
                    for a in principali)))
        c = self.costi
        if c is not None and c.ter_medio is not None:
            if c.completo:
                frasi.append(tr("Costo dei fondi: TER medio ponderato {ter}, circa {costo} l'anno, "
                                "già compresi nel valore delle quote.",
                                ter=percentuale(c.ter_medio, 3), costo=importo(c.costo_annuo, v)))
            else:
                frasi.append(tr("Costo dei fondi: TER medio ponderato {ter}, circa {costo} l'anno, "
                                "già compresi nel valore delle quote (TER noto per il {copertura} "
                                "del portafoglio).",
                                ter=percentuale(c.ter_medio, 3), costo=importo(c.costo_annuo, v),
                                copertura=percentuale(c.copertura, 0)))
        if self.ha_obiettivi:
            fuori = self.obiettivi.fuori
            if not fuori:
                frasi.append(tr("Rispetto agli obiettivi scelti: tutte le voci sono entro la "
                                "tolleranza."))
            else:
                frasi.append(trn(len(fuori),
                                 "Rispetto agli obiettivi scelti: {n} voce fuori tolleranza "
                                 "({voci}).",
                                 "Rispetto agli obiettivi scelti: {n} voci fuori tolleranza "
                                 "({voci}).",
                                voci=", ".join(tr_testo(x.etichetta) for _t, x in fuori[:4])))
        if self.sovrapposizioni:
            s = self.sovrapposizioni[0]
            if s.quota >= 5.0:
                frasi.append(tr("La sovrapposizione più alta è tra {etf_a} e {etf_b}: {quota} del "
                                "contenuto in comune.", etf_a=s.nome_a, etf_b=s.nome_b,
                                quota=percentuale(s.quota, 1)))
        if self.ctl is not None:
            n = len(self.ctl.etf)
            # parti facoltative della frase, unite con "; "
            pezzi = [tr("Stato dei dati: {ok} ETF su {n} in ordine", ok=self.ctl.n_ok, n=n)]
            if r.oldest_holdings_date and r.newest_holdings_date:
                pezzi.append(tr("le posizioni vanno dal {dal} al {al}",
                                dal=_data(r.oldest_holdings_date),
                                al=_data(r.newest_holdings_date)))
            if self.ctl.ultimo_controllo:
                pezzi.append(tr("ultimo controllo delle fonti {quando}",
                                quando=_data_ora(self.ctl.ultimo_controllo)))
            frasi.append("; ".join(pezzi) + ".")
            elenco = self.elenco_avvisi()
            if elenco:
                frasi.append(tr("Avvisi: {elenco} (dettaglio nella sezione Stato dei dati e "
                                "avvisi).", elenco=elenco))
        return frasi


def nome_breve(nome: str) -> str:
    """'State Street® SPDR® MSCI World UCITS ETF (Acc)' -> 'SPDR MSCI World' (grafici, dettagli)."""
    import re
    t = (nome or "").replace("®", "").replace("State Street ", "")
    t = re.sub(r"\bUCITS\b|\bETF\b|\((?:Acc|Dist|EUR|USD)[^)]*\)|\bAcc(?:umulating)?\b|"
               r"\b1C\b|\bacc\b|\b(?:EUR|USD|GBP|CHF)\b(?=\s*$)", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -")
    return t or nome


# ----------------------------------------------------------------- calcolo
def _quota_classificata(buckets, esposizione: float) -> float:
    noto = sum(b.exposure for b in buckets if b.label not in _NON_CLASSIFICATE)
    return 100.0 * esposizione / noto if noto else 0.0


def _ripartizione(buckets, valore: float, traduci, conf,
                  base_parte: float | None = None) -> list[RigaRipartizione]:
    emit = {v.etichetta: v for v in (conf.voci if conf is not None else [])}
    righe = []
    for b in buckets:
        e = emit.get(b.label)
        righe.append(RigaRipartizione(
            voce=tr_testo(traduci(b.label) or b.label), chiave=b.label, esposizione=b.exposure,
            pct_capitale=b.pct_of(valore),
            pct_titoli=(None if b.label in _NON_CLASSIFICATE
                        else _quota_classificata(buckets, b.exposure)),
            emittente=e.emittente if e else None, programma=e.programma if e else None,
            differenza=e.differenza if e else None,
            pct_parte=(100.0 * b.exposure / base_parte if base_parte else None)))
    return righe


def _etichetta_classe(classe: str | None) -> str:
    from app.models.core import ClasseETF
    try:
        c = ClasseETF(classe or "non_determinata")
    except ValueError:
        return ""
    return "" if c is ClasseETF.NON_DETERMINATA else c.etichetta


def calcola_sovrapposizioni(res) -> list[Sovrapposizione]:
    """Quota di contenuto in comune fra ogni coppia di ETF scomposti.

    Per ogni società presente in entrambi si prende il peso minore fra i due
    ETF e si sommano: è la misura classica di "overlap" (0% = niente in
    comune, 100% = stesso contenuto con gli stessi pesi). Dalla 1.6.0 il
    calcolo è quello di app.analytics.sovrapposizione, lo stesso della
    finestra del programma.
    """
    from app.analytics.sovrapposizione import calcola
    out = [Sovrapposizione(s.etf_a, s.nome_a, s.etf_b, s.nome_b, s.quota, s.societa_comuni)
           for s in calcola(res).coppie if s.societa_comuni]
    out.sort(key=lambda s: -s.quota)
    return out


def matrice_sovrapposizioni(dati: DatiReport) -> tuple[list[str], dict[tuple[str, str], float]]:
    isin = sorted({s.etf_a for s in dati.sovrapposizioni} | {s.etf_b for s in dati.sovrapposizioni})
    valori = {}
    for s in dati.sovrapposizioni:
        valori[(s.etf_a, s.etf_b)] = valori[(s.etf_b, s.etf_a)] = s.quota
    return isin, valori


def costruisci_dati(res, *, ctl=None, conf_paesi=None, conf_settori=None,
                    nome_portafoglio: str | None = None, generato: datetime | None = None,
                    pubblicati: dict | None = None) -> DatiReport:
    stati = {s.isin: s for s in (ctl.etf if ctl is not None else [])}
    righe_etf = []
    for e in res.etfs:
        s = stati.get(e.isin)
        incluso = bool(e.n_holdings) and e.lookthrough_reliable
        if s is not None and s.escluso:
            motivo = tr_testo(s.motivo_esclusione)
        elif not e.n_holdings:
            motivo = tr("nessun dato disponibile")
        elif not e.lookthrough_reliable:
            motivo = tr("composizione non affidabile")
        else:
            motivo = ""
        righe_etf.append(RigaETF(
            isin=e.isin, nome=e.name or e.isin, emittente=e.provider or "-",
            importo=e.amount, pct_portafoglio=company_weight(res, e.amount),
            data_dati=e.holdings_date, eta_giorni=e.age_days,
            cadenza=(tr("mensile") if getattr(e, "cadence", "daily") == "monthly"
                     else tr("giornaliera")),
            stato=tr_testo(s.etichetta) if s is not None else e.status.value,
            livello=s.livello.value if s is not None else "attenzione",
            incluso=incluso, motivo_esclusione=motivo, n_titoli=e.n_holdings,
            somma_pesi=e.sum_weights, replica=e.replication or "",
            ultimo_controllo=(s.ultimo_controllo if s is not None
                              else getattr(e, "checked_at", None)),
            metodo=tr_testo(e.method or ""), fonte_url=e.source_url or "",
            copertura_aziende=e.coverage_company, copertura_paesi=e.coverage_country,
            copertura_settori=e.coverage_sector,
            avvisi_tecnici=[tr_testo(w) for w in e.warnings],
            classe=tr_testo(_etichetta_classe(getattr(e, "classe", None))),
            classe_fonte=tr_testo(getattr(e, "classe_fonte", "") or "")))
    base_parte = (getattr(res, "equity_base", None)
                  if getattr(res, "bond_value", 0.0) > 0 else None)
    dati = DatiReport(
        generato=generato or datetime.now(),
        nome_portafoglio=(nome_portafoglio or tr("Portafoglio")).strip() or tr("Portafoglio"),
        valuta=getattr(res, "currency", "EUR"), res=res, ctl=ctl, etf=righe_etf,
        paesi=_ripartizione(res.countries, res.portfolio_value, paese_it, conf_paesi, base_parte),
        settori=_ripartizione(res.sectors, res.portfolio_value, settore_it, conf_settori,
                              base_parte),
        conf_paesi=conf_paesi, conf_settori=conf_settori,
        pubblicati=dict(pubblicati or {}))
    dati.sovrapposizioni = calcola_sovrapposizioni(res)
    return dati
