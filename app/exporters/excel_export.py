"""Export Excel del portafoglio analizzato: tabelle ordinate e grafici nativi.

Fogli (in italiano, nell'ordine in cui servono a chi legge):
  Riepilogo        dati principali, frasi chiave, quattro grafici, indice dei fogli
  Controllo        stato dei dati ETF per ETF
  Avvisi           gli avvisi, con la spiegazione e "cosa fare"
  Portafoglio      gli ETF, con importo, peso, data dei dati e stato (+ grafico)
  Aziende          tutte le società, dalla più grande
  Paesi, Settori   ripartizioni della parte azionaria (+ grafico) e confronto con
                   quanto pubblica l'emittente
  Obbligazioni     la parte obbligazionaria: paesi, tipo di emittente, scadenze,
                   rating, valute, ETF obbligazionari (dalla 1.4.0, se presente)
  Titoli obbligazionari  le singole obbligazioni, con scadenza, cedola e rating
  Sovrapposizioni  quanto contenuto hanno in comune gli ETF (coppie e matrice)
  Società in più ETF  le società comprate da più ETF, con il dettaglio
  Titoli           le singole share class
  Posizioni ETF    ogni riga dei file degli emittenti, con l'esposizione in euro
  Fonti            da dove viene ogni dato e di che data è
  Qualità dati    controlli e note tecniche per ETF
  Dati ufficiali   ripartizioni pubblicate dagli emittenti (se presenti)
  Note             come leggere i numeri

Ogni elenco è una "tabella" di Excel (filtri, ordinamento, righe alterne).
I numeri restano numeri: importi con il formato valuta, percentuali come
percentuali vere (0,0666 mostrato 6,66%), date come date.

Dalla 1.9.0 tutti i testi sono nella lingua dell'interfaccia, compresi i nomi
dei fogli: si scrivono in italiano in NOMI_FOGLI (sono le chiavi) e si usano
con nome_foglio(), che li rende validi per Excel in ogni lingua.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, DoughnutChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink
from openpyxl.worksheet.table import Table, TableStyleInfo

from app.analytics.aggregation import AnalysisResult, BOND_NO_SECTOR, UNCLASSIFIED
from app.analytics.normalization import categoria_obbligazionaria_it, paese_it, settore_it
from app.config import APP_VERSION, NOME_PROGRAMMA
from app.exporters.dati_report import (
    DIMENSIONI_OBBLIGAZIONARIE, DatiReport, costruisci_dati, matrice_sovrapposizioni, nome_breve,
)
from app.models.core import HoldingsSnapshot
from app.exporters.celle import disattiva_formule, testo_excel
from app.i18n import N_, tr, tr_testo, trc
from app.utils.formato import accenti, data, importo, numero, percentuale

BLU = "1F3864"
BLU_CHIARO = "DCE6F2"
GRIGIO = "595959"
_FILL = {"ok": "C6EFCE", "attenzione": "FFEB9C", "problema": "FFC7CE"}
_FONT_LIV = {"ok": "006100", "attenzione": "9C5700", "problema": "9C0006"}
_PRIO_FILL = {0: "FFC7CE", 1: "F8CBAD", 2: "FFEB9C", 3: "EDEDED"}
_SERIE = "2563EB"
_STILE_TABELLA = "TableStyleMedium2"

#: Etichette in italiano (chiavi di traduzione): si mostrano con tr().
TIPI_STRUMENTO = {
    "equity": N_("Azione"), "bond": N_("Obbligazione"), "cash": N_("Liquidità"),
    "future": N_("Future"), "swap": N_("Swap"), "derivative": N_("Derivato"),
    "collateral": N_("Collaterale"), "receivable": N_("Credito"), "payable": N_("Debito"),
    "fund": N_("Fondo"), "other": N_("Altro"), "unknown": N_("Non dichiarato"),
}
TIPI_PANIERE = {
    "portfolio": N_("Portafoglio del fondo"),
    "substitute_basket": N_("Paniere sostitutivo (swap)"), "collateral": N_("Collaterale"),
    "index_constituents": N_("Costituenti dell'indice"),
    "hybrid_basket": N_("Componente di replica ibrida"),
    "partial_component": N_("Componente parziale"), "unknown": N_("Non determinato"),
}
LIVELLI = {"ok": N_("In ordine"), "attenzione": N_("Da controllare"), "problema": N_("Problemi")}

# ------------------------------------------------------------ nomi dei fogli
#: Nomi dei fogli in italiano: sono le chiavi di traduzione e i nomi con cui il
#: codice li indica. Il nome visibile (tradotto) e' nome_foglio(FOGLIO_...).
FOGLIO_RIEPILOGO = N_("Riepilogo")
FOGLIO_CONTROLLO = N_("Controllo")
FOGLIO_AVVISI = N_("Avvisi")
FOGLIO_PORTAFOGLIO = N_("Portafoglio")
FOGLIO_AZIENDE = N_("Aziende")
FOGLIO_PAESI = N_("Paesi")
FOGLIO_SETTORI = N_("Settori")
FOGLIO_OBBLIGAZIONI = N_("Obbligazioni")
FOGLIO_TITOLI_OBB = N_("Titoli obbligazionari")
FOGLIO_AREE = N_("Aree e mercati")
FOGLIO_COSTI = N_("Costi e fattori")
FOGLIO_OBIETTIVI = N_("Obiettivi")
FOGLIO_VARIAZIONI = N_("Variazioni")
FOGLIO_SOVRAPPOSIZIONI = N_("Sovrapposizioni")
FOGLIO_SOCIETA_PIU_ETF = N_("Società in più ETF")
FOGLIO_CONTRIBUTI = N_("Contributi")
FOGLIO_TITOLI = N_("Titoli")
FOGLIO_POSIZIONI = N_("Posizioni ETF")
FOGLIO_FONTI = N_("Fonti")
FOGLIO_QUALITA = N_("Qualità dati")
FOGLIO_UFFICIALI = N_("Dati ufficiali")
FOGLIO_NOTE = N_("Note")
NOMI_FOGLI = (
    FOGLIO_RIEPILOGO, FOGLIO_CONTROLLO, FOGLIO_AVVISI, FOGLIO_PORTAFOGLIO, FOGLIO_AZIENDE,
    FOGLIO_PAESI, FOGLIO_SETTORI, FOGLIO_OBBLIGAZIONI, FOGLIO_TITOLI_OBB, FOGLIO_AREE,
    FOGLIO_COSTI, FOGLIO_OBIETTIVI, FOGLIO_VARIAZIONI, FOGLIO_SOVRAPPOSIZIONI,
    FOGLIO_SOCIETA_PIU_ETF, FOGLIO_CONTRIBUTI, FOGLIO_TITOLI, FOGLIO_POSIZIONI, FOGLIO_FONTI,
    FOGLIO_QUALITA, FOGLIO_UFFICIALI, FOGLIO_NOTE,
)
#: caratteri che Excel non accetta nel nome di un foglio
_VIETATI_FOGLIO = re.compile(r"[\[\]:*?/\\]")


def nomi_fogli() -> dict[str, str]:
    """{nome italiano: nome visibile} nella lingua in uso.

    Il nome visibile resta valido per Excel qualunque sia la traduzione: al
    massimo 31 caratteri, senza []:*?/\\ né apostrofo in testa o in coda,
    diverso da "History" (riservato) e diverso dagli altri fogli.
    """
    out: dict[str, str] = {}
    usati = {"history"}
    for chiave in NOMI_FOGLI:
        nome = _VIETATI_FOGLIO.sub(" ", tr(chiave))
        nome = " ".join(nome.split()).strip("'")[:31].strip() or chiave
        base, i = nome, 2
        while nome.lower() in usati:
            coda = f" ({i})"
            nome, i = base[:31 - len(coda)].rstrip() + coda, i + 1
        usati.add(nome.lower())
        out[chiave] = nome
    return out


def nome_foglio(chiave: str) -> str:
    """Nome visibile del foglio (chiave: una di NOMI_FOGLI, in italiano)."""
    return nomi_fogli().get(chiave, chiave)


# ---------------------------------------------------------------- utilita'
def _cella(ws, riga: int, colonna: int, valore=None):
    """ws.cell senza caratteri di controllo nei testi (dalla 1.7.0: un solo
    carattere non ammesso da Excel, arrivato con il nome di un titolo, faceva
    fallire l'intera esportazione)."""
    return ws.cell(riga, colonna, testo_excel(valore))


def _tt(testo):
    """tr_testo per un testo arrivato dalle analisi; None e "" restano come sono."""
    return tr_testo(testo) if testo else testo


def _fmt_valuta(valuta: str) -> str:
    return f'#,##0.00 "{valuta}"'


def _pct(v):
    """Percentuale del programma (28,44) -> frazione per Excel (0,2844)."""
    return None if v is None else v / 100.0


def _nome_tabella(ws_title: str, usate: set[str]) -> str:
    import unicodedata
    piano = unicodedata.normalize("NFKD", ws_title).encode("ascii", "ignore").decode()
    import re
    base = "".join(w[:1].upper() + w[1:] for w in re.split(r"[^A-Za-z0-9]+", piano)) or "Tabella"
    if not base[0].isalpha():
        base = "T" + base
    nome, i = base, 2
    while nome in usate:
        nome, i = f"{base}{i}", i + 1
    usate.add(nome)
    return nome


class _Foglio:
    """Scrive una tabella Excel formattata a partire da (titolo, formato, larghezza)."""

    def __init__(self, wb: Workbook, nomi_tabelle: set[str]):
        self.wb = wb
        self.nomi = nomi_tabelle

    def tabella(self, ws, riga: int, colonne: list[tuple[str, str | None, float]],
                righe: list[list], nome: str | None = None, col: int = 1):
        """Scrive intestazione + righe da (riga, col); restituisce l'ultima riga scritta."""
        for j, (titolo, _f, larghezza) in enumerate(colonne):
            c = _cella(ws, riga, col + j, titolo)
            # Formato esplicito oltre allo stile della tabella: cosi' l'intestazione
            # si legge anche dove lo stile non e' applicato (LibreOffice, stampa).
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor=BLU)
            c.alignment = Alignment(vertical="center", wrap_text=True)
            lettera = get_column_letter(col + j)
            if larghezza and (ws.column_dimensions[lettera].width or 0) < larghezza:
                ws.column_dimensions[lettera].width = larghezza
        if not righe:
            righe = [[tr("(nessun dato)")] + [None] * (len(colonne) - 1)]
        for i, valori in enumerate(righe, start=riga + 1):
            for j, valore in enumerate(valori):
                c = _cella(ws, i, col + j, valore)
                formato = colonne[j][1]
                if formato and valore is not None and not isinstance(valore, str):
                    c.number_format = formato
        ultima = riga + len(righe)
        rif = f"{get_column_letter(col)}{riga}:{get_column_letter(col + len(colonne) - 1)}{ultima}"
        t = Table(displayName=_nome_tabella(nome or ws.title, self.nomi), ref=rif)
        t.tableStyleInfo = TableStyleInfo(name=_STILE_TABELLA, showRowStripes=True)
        ws.add_table(t)
        ws.row_dimensions[riga].height = 30
        return ultima


def _stampa(ws, orizzontale: bool = True) -> None:
    ws.page_setup.orientation = "landscape" if orizzontale else "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    # &A, &P e &N sono i codici di Excel per nome del foglio, pagina e numero di pagine
    ws.oddFooter.center.text = tr("{foglio} - pagina {pagina} di {pagine}", foglio="&A",
                                  pagina="&P", pagine="&N")
    ws.oddFooter.right.text = f"{NOME_PROGRAMMA} {APP_VERSION}"


def _titolo(ws, testo: str, sotto: str | None = None, larghezza_col: int = 10) -> int:
    ws["A1"] = testo_excel(testo)
    ws["A1"].font = Font(bold=True, size=15, color=BLU)
    if sotto:
        ws["A2"] = testo_excel(sotto)
        ws["A2"].font = Font(italic=True, color=GRIGIO)
        ws["A2"].alignment = Alignment(wrap_text=False)
    return 4


def _etichette(*, valore=False, percento=False) -> DataLabelList:
    """Etichette dei dati con ogni opzione esplicita (LibreOffice non usa i default di Excel)."""
    e = DataLabelList()
    e.showVal = valore
    e.showPercent = percento
    e.showCatName = False
    e.showSerName = False
    e.showLegendKey = False
    e.showLeaderLines = False
    return e


def _grafico_barre(titolo: str, ws_dati, col_cat: int, col_val: int, riga_da: int,
                   riga_a: int, *, formato: str = "0.0%", larghezza: float = 16,
                   altezza: float = 9, colore: str = _SERIE) -> BarChart:
    ch = BarChart()
    ch.type = "bar"
    ch.style = 10
    ch.title = titolo
    ch.title.overlay = False                      # il titolo sopra il grafico, non sulle barre
    ch.legend = None
    dati = Reference(ws_dati, min_col=col_val, min_row=riga_da, max_row=riga_a)
    cat = Reference(ws_dati, min_col=col_cat, min_row=riga_da, max_row=riga_a)
    ch.add_data(dati, titles_from_data=False)
    ch.set_categories(cat)
    serie = ch.series[0]
    serie.graphicalProperties.solidFill = colore
    serie.graphicalProperties.line.solidFill = colore
    ch.gapWidth = 40
    ch.dataLabels = _etichette(valore=True)
    ch.dataLabels.numFmt = formato
    ch.y_axis.numFmt = formato.split(".")[0] + "%" if "%" in formato else formato
    ch.y_axis.majorGridlines = None
    ch.x_axis.scaling.orientation = "maxMin"      # la voce piu' grande in alto
    ch.y_axis.crosses = "max"                     # asse dei valori in basso
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    ch.width, ch.height = larghezza, altezza
    return ch


# --------------------------------------------------------------- fogli
def _riepilogo(wb, dati: DatiReport, fogli: list[str]) -> None:
    r = dati.res
    v = dati.valuta
    ws = wb.create_sheet(nome_foglio(FOGLIO_RIEPILOGO))
    ws.sheet_view.showGridLines = False
    ws["A1"] = testo_excel(tr("Analisi del portafoglio - {nome}", nome=dati.nome_portafoglio))
    ws["A1"].font = Font(bold=True, size=18, color=BLU)
    ws["A2"] = testo_excel(
        tr("Generato il {data} alle {ora} con {programma}.", data=data(dati.generato),
           ora=f"{dati.generato:%H:%M}", programma=f"{NOME_PROGRAMMA} {APP_VERSION}") + " "
        + tr("Analisi look-through: gli ETF sono scomposti nei titoli che contengono, secondo i "
             "file pubblicati dagli emittenti."))
    ws["A2"].font = Font(italic=True, color=GRIGIO)

    liv = dati.livello_generale
    if dati.ctl is not None:
        conta = dati.elenco_avvisi()
        if conta:
            testo = tr("Stato dei dati: {livello} - {ok} ETF su {n} con dati in ordine; avvisi: "
                       "{elenco} (foglio {foglio})", livello=tr(LIVELLI[liv]).upper(),
                       ok=dati.ctl.n_ok, n=len(dati.ctl.etf),
                       elenco=conta, foglio=nome_foglio(FOGLIO_AVVISI))
        else:
            testo = tr("Stato dei dati: {livello} - {ok} ETF su {n} con dati in ordine",
                       livello=tr(LIVELLI[liv]).upper(), ok=dati.ctl.n_ok, n=len(dati.ctl.etf))
    else:
        testo = tr("Stato dei dati non disponibile.")
    ws["A3"] = testo_excel(testo)
    ws["A3"].font = Font(bold=True, color=_FONT_LIV.get(liv, "000000"))
    ws["A3"].fill = PatternFill("solid", fgColor=_FILL.get(liv, "EDEDED"))
    ws.merge_cells("A3:N3")
    ws.row_dimensions[3].height = 22
    ws["A3"].alignment = Alignment(vertical="center")

    ws["A5"] = tr("Dati principali")
    ws["A5"].font = Font(bold=True, size=12, color="FFFFFF")
    for c in ("A5", "B5", "C5"):
        ws[c].fill = PatternFill("solid", fgColor=BLU)
    quota_an = r.analysed_value / r.portfolio_value if r.portfolio_value else 0
    quota_es = r.excluded_value / r.portfolio_value if r.portfolio_value else 0
    meta = dati.societa_per_meta()
    b = dati.bond
    nd = tr("n.d.")
    kpi = [
        (tr("Valore del portafoglio"), r.portfolio_value, _fmt_valuta(v), None),
        (tr("Scomposto nei singoli titoli"), r.analysed_value, _fmt_valuta(v), quota_an),
        (tr("Escluso dalla scomposizione"), r.excluded_value, _fmt_valuta(v), quota_es),
    ]
    if b is not None:
        kpi += [
            (tr("Parte azionaria"), dati.valore_azionario, _fmt_valuta(v),
             dati.valore_azionario / r.portfolio_value if r.portfolio_value else 0),
            (tr("Parte obbligazionaria (foglio {foglio})", foglio=nome_foglio(FOGLIO_OBBLIGAZIONI)),
             b.valore, _fmt_valuta(v), b.valore / r.portfolio_value if r.portfolio_value else 0),
        ]
    if b is not None:                     # con ETF obbligazionari: "(parte azionaria)"
        et_societa = tr("Società diverse (parte azionaria)")
        et_aziende = tr("Copertura aziende (parte azionaria)")
        et_paesi = tr("Copertura paesi (parte azionaria)")
        et_settori = tr("Copertura settori (parte azionaria)")
    else:
        et_societa, et_aziende = tr("Società diverse"), tr("Copertura aziende")
        et_paesi, et_settori = tr("Copertura paesi"), tr("Copertura settori")
    kpi += [
        (tr("Numero di ETF"), len(dati.etf), "0", None),
        (et_societa, r.n_companies, "#,##0", None),
        (tr("Titoli diversi (share class)"), len(r.securities), "#,##0", None),
        (et_aziende, _pct(r.coverage_company), "0.00%", None),
        (et_paesi, _pct(r.coverage_country), "0.00%", None),
        (et_settori, _pct(r.coverage_sector), "0.00%", None),
        (tr("Peso delle prime 10 società"), _pct(dati.quota_prime(10)), "0.00%", None),
        (tr("Società che fanno metà dell'esposizione"), meta if meta else nd, "#,##0", None),
        (tr("Posizioni più vecchie al"), r.oldest_holdings_date or nd, "DD/MM/YYYY", None),
        (tr("Posizioni più recenti al"), r.newest_holdings_date or nd, "DD/MM/YYYY", None),
        (tr("Ultimo controllo delle fonti"),
         (dati.ctl.ultimo_controllo if dati.ctl is not None and dati.ctl.ultimo_controllo
          else tr("mai")), "DD/MM/YYYY HH:MM", None),
    ]
    # dalla 1.5.0: costi
    c_ = dati.costi
    if c_ is not None and c_.ter_medio is not None:
        kpi += [(tr("Costo annuo dal TER (foglio {foglio})", foglio=nome_foglio(FOGLIO_COSTI)),
                 c_.costo_annuo, _fmt_valuta(v), None),
                (tr("TER medio ponderato") if c_.completo else
                 tr("TER medio ponderato (noto per il {copertura})",
                    copertura=percentuale(c_.copertura, 0)),
                 c_.ter_medio / 100.0, "0.000%", None)]
    bordo = Border(bottom=Side(style="thin", color="D9D9D9"))
    for i, (etichetta, valore, formato, quota) in enumerate(kpi, start=6):
        a = _cella(ws, i, 1, etichetta)
        a.font = Font(bold=True)
        b = _cella(ws, i, 2, valore)
        if not isinstance(valore, str):
            b.number_format = formato
        b.alignment = Alignment(horizontal="right")
        if quota is not None:
            c = _cella(ws, i, 3, quota)
            c.number_format = "0.0%"
            c.font = Font(color=GRIGIO)
        for col in (1, 2, 3):
            _cella(ws, i, col).border = bordo
    ws.column_dimensions["A"].width = 46
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 9
    ws.column_dimensions["D"].width = 3

    # composizione per ETF (dal foglio Portafoglio)
    port = wb[nome_foglio(FOGLIO_PORTAFOGLIO)]
    n = len(dati.etf)
    if n:
        ch = DoughnutChart()
        ch.title = tr("Composizione del portafoglio per ETF")
        ch.title.overlay = False
        ch.add_data(Reference(port, min_col=4, min_row=5, max_row=4 + n), titles_from_data=False)
        # categorie dalla colonna "Nome breve": con i nomi completi la legenda veniva tagliata
        ch.set_categories(Reference(port, min_col=15, min_row=5, max_row=4 + n))
        ch.dataLabels = _etichette(percento=True)
        ch.holeSize = 45
        ch.width, ch.height = 19, 10
        ch.legend.position = "r"
        ws.add_chart(ch, "E5")

    riga = max(25, 6 + len(kpi) + 2)
    _cella(ws, riga, 1, tr("In sintesi")).font = Font(bold=True, size=12, color=BLU)
    for frase in dati.sintesi():
        riga += 1
        c = _cella(ws, riga, 1, "•  " + accenti(frase))
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=riga, start_column=1, end_row=riga, end_column=14)
        ws.row_dimensions[riga].height = 15 * max(1, -(-len(frase) // 150))

    riga += 2
    _cella(ws, riga, 1, tr("Grafici")).font = Font(bold=True, size=12, color=BLU)
    paesi_ws, settori_ws, aziende_ws = (wb[nome_foglio(FOGLIO_PAESI)],
                                        wb[nome_foglio(FOGLIO_SETTORI)],
                                        wb[nome_foglio(FOGLIO_AZIENDE)])
    n_p = min(10, len(dati.paesi))
    n_s = len(dati.settori)
    n_a = min(10, len(r.companies))
    if n_p:
        ws.add_chart(_grafico_barre(tr("Primi 10 paesi (% del capitale)"), paesi_ws, 1, 3, 5,
                                    4 + n_p), f"A{riga + 1}")
    if n_s:
        ws.add_chart(_grafico_barre(tr("Settori (% del capitale)"), settori_ws, 1, 3, 5,
                                    4 + n_s, colore="0891B2"), f"F{riga + 1}")
    if n_a:
        ws.add_chart(_grafico_barre(tr("Prime 10 società (% del portafoglio)"), aziende_ws, 2, 6,
                                    5, 4 + n_a, formato="0.00%", colore="7C3AED"),
                     f"A{riga + 20}")
    if b is not None and nome_foglio(FOGLIO_OBBLIGAZIONI) in wb.sheetnames:
        obb_ws = wb[nome_foglio(FOGLIO_OBBLIGAZIONI)]
        da, a = getattr(obb_ws, "_riquadro_paesi", (0, 0))
        if a >= da > 0:
            ws.add_chart(_grafico_barre(
                tr("Obbligazioni: paesi dell'emittente (% delle obbligazioni)"),
                obb_ws, 1, 3, da, min(a, da + 9), colore="B45309"), f"F{riga + 20}")
    riga += 40
    _cella(ws, riga, 1, tr("Contenuto del file")).font = Font(bold=True, size=12, color=BLU)
    descrizioni = {
        FOGLIO_CONTROLLO: tr("stato dei dati ETF per ETF"),
        FOGLIO_AVVISI: tr("gli avvisi, con la spiegazione e cosa fare"),
        FOGLIO_PORTAFOGLIO: tr("gli ETF, con importo, peso, data dei dati e stato"),
        FOGLIO_AZIENDE: tr("tutte le società, dalla più grande"),
        FOGLIO_PAESI: (tr("ripartizione geografica della parte azionaria e confronto con gli "
                          "emittenti") if b is not None else
                       tr("ripartizione geografica e confronto con gli emittenti")),
        FOGLIO_SETTORI: (tr("ripartizione per settore (GICS) della parte azionaria e confronto "
                            "con gli emittenti") if b is not None else
                         tr("ripartizione per settore (GICS) e confronto con gli emittenti")),
        FOGLIO_OBBLIGAZIONI: tr("la parte obbligazionaria: paesi, tipo di emittente, scadenze, "
                                "rating, valute e ETF obbligazionari"),
        FOGLIO_TITOLI_OBB: tr("le singole obbligazioni, con scadenza, cedola e rating"),
        FOGLIO_SOVRAPPOSIZIONI: tr("quanto contenuto hanno in comune gli ETF, coppia per coppia"),
        FOGLIO_CONTRIBUTI: tr("quali ETF formano ogni paese e settore, in punti percentuali"),
        FOGLIO_SOCIETA_PIU_ETF: tr("le società comprate da più ETF, con il dettaglio"),
        FOGLIO_TITOLI: tr("le singole share class"),
        FOGLIO_POSIZIONI: tr("ogni riga dei file degli emittenti, con l'esposizione in euro"),
        FOGLIO_FONTI: tr("da dove viene ogni dato e di che data è"),
        FOGLIO_QUALITA: tr("controlli e note tecniche per ETF"),
        FOGLIO_UFFICIALI: tr("ripartizioni pubblicate dagli emittenti"),
        FOGLIO_NOTE: tr("come leggere i numeri"),
    }
    # le chiavi sono i nomi italiani dei fogli: qui servono quelli visibili
    descrizioni = {nome_foglio(k): testo for k, testo in descrizioni.items()}
    for nome in fogli:
        if nome == nome_foglio(FOGLIO_RIEPILOGO):
            continue
        riga += 1
        c = _cella(ws, riga, 1, nome)
        rif = nome.replace("'", "''")             # apostrofo nel nome (traduzioni): raddoppiato
        c.hyperlink = Hyperlink(ref=c.coordinate, location=f"'{rif}'!A1", display=nome)
        c.font = Font(color="0563C1", underline="single")
        _cella(ws, riga, 2, descrizioni.get(nome, "")).font = Font(color=GRIGIO)
    _stampa(ws, orizzontale=False)


def _portafoglio(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    ws = wb.create_sheet(nome_foglio(FOGLIO_PORTAFOGLIO))
    _titolo(ws, tr("Gli ETF del portafoglio"),
            tr("Importo inserito, peso sul totale, data delle posizioni pubblicate e stato dei "
               "dati."))
    v = dati.valuta
    colonne = [("ISIN", None, 15), ("ETF", None, 48), (tr("Emittente"), None, 20),
               (tr("Importo"), _fmt_valuta(v), 16), (tr("Peso nel portafoglio"), "0.00%", 12),
               (tr("Incluso nell'analisi"), None, 11), (tr("Motivo dell'esclusione"), None, 34),
               (tr("Posizioni al"), "DD/MM/YYYY", 12), (tr("Età (giorni)"), "0", 9),
               (tr("Pubblicazione"), None, 13), (tr("Stato dei dati"), None, 26),
               (tr("Ultimo controllo"), "DD/MM/YYYY HH:MM", 17), (tr("N. titoli"), "#,##0", 9),
               (tr("Replica"), None, 11), (tr("Nome breve"), None, 30),
               (tr("Tipo di ETF"), None, 16), (tr("Come è stato stabilito il tipo"), None, 40),
               # dalla 1.5.0 (in coda: le colonne 4 e 15 servono al grafico del Riepilogo)
               ("TER", "0.00%", 9), (tr("Costo annuo (dal TER)"), _fmt_valuta(v), 14),
               (tr("Quote"), "General", 11), (tr("NAV usato"), "#,##0.0000", 12),
               (tr("Valuta del NAV"), None, 9), (tr("NAV al"), "DD/MM/YYYY", 12),
               (tr("Cambio BCE (per 1 EUR)"), "0.0000", 11)]
    ter = {}
    if dati.costi is not None:
        ter = {c.isin: c for c in dati.costi.voci}
    righe = []
    for e in dati.etf:
        c = ter.get(e.isin)
        q = dati.quote.get(e.isin) or {}
        righe.append([e.isin, e.nome, e.emittente, e.importo, _pct(e.pct_portafoglio),
                      tr("Sì") if e.incluso else tr("No"), accenti(e.motivo_esclusione) or None,
                      e.data_dati, e.eta_giorni, e.cadenza, e.stato, e.ultimo_controllo,
                      e.n_titoli, e.replica or None, nome_breve(e.nome),
                      e.classe or tr("Non determinato"), accenti(e.classe_fonte) or None,
                      _pct(c.ter) if c is not None and c.ter is not None else None,
                      c.costo_annuo if c is not None else None,
                      q.get("quote"), q.get("nav"), q.get("valuta_nav"), q.get("data_nav"),
                      q.get("cambio")])
    ultima = scrivi.tabella(ws, 4, colonne, righe)
    for i, e in enumerate(dati.etf, start=5):
        c = _cella(ws, i, 11)
        c.fill = PatternFill("solid", fgColor=_FILL.get(e.livello, "EDEDED"))
        c.font = Font(color=_FONT_LIV.get(e.livello, "000000"))
        if not e.incluso:
            _cella(ws, i, 6).font = Font(bold=True, color="9C0006")
    tot = ultima + 1
    _cella(ws, tot, 2, tr("Totale")).font = Font(bold=True)
    c = _cella(ws, tot, 4, dati.valore)
    c.number_format = _fmt_valuta(v)
    c.font = Font(bold=True)
    c = _cella(ws, tot, 5, 1.0 if dati.valore else 0)
    c.number_format = "0.00%"
    c.font = Font(bold=True)
    ws.freeze_panes = "C5"
    _stampa(ws)


def _controllo(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    from app.analytics.controllo import NOMI_PRIORITA
    ws = wb.create_sheet(nome_foglio(FOGLIO_CONTROLLO))
    _titolo(ws, tr("Stato dei dati e avvisi"),
            tr("Verde: dati recenti e controllati. Giallo: da ricontrollare. Rosso: dati vecchi, "
               "assenti o parte di portafoglio non analizzata."))
    if dati.ctl is None:
        ws["A4"] = tr("Stato dei dati non disponibile.")
        return
    v = dati.valuta
    colonne = [("ISIN", None, 15), ("ETF", None, 46), (tr("Emittente"), None, 20),
               (tr("Importo"), _fmt_valuta(v), 15), (tr("Dati al"), "DD/MM/YYYY", 12),
               (tr("Età (giorni)"), "0", 9), (tr("Pubblicazione"), None, 13),
               (tr("Ultimo controllo"), "DD/MM/YYYY HH:MM", 17), (tr("Stato"), None, 26),
               (tr("Livello"), None, 14), (tr("Escluso dall'analisi"), None, 11),
               (tr("Dettaglio"), None, 80)]
    righe = [[s.isin, s.nome, s.emittente, s.importo, s.data_dati, s.eta_giorni,
              tr("mensile") if s.cadenza == "monthly" else tr("giornaliera"), s.ultimo_controllo,
              tr_testo(s.etichetta), tr(LIVELLI[s.livello.value]),
              tr("Sì") if s.escluso else tr("No"),
              accenti(tr_testo(s.dettaglio))] for s in dati.ctl.etf]
    ultima = scrivi.tabella(ws, 4, colonne, righe, nome="StatoETF")
    for i, s in enumerate(dati.ctl.etf, start=5):
        for col in (9, 10):
            c = _cella(ws, i, col)
            c.fill = PatternFill("solid", fgColor=_FILL[s.livello.value])
            c.font = Font(color=_FONT_LIV[s.livello.value])
    _cella(ws, ultima + 2, 1, tr("Gli avvisi, con la spiegazione e cosa fare, sono nel foglio "
                                 "{foglio}.", foglio=nome_foglio(FOGLIO_AVVISI))
           ).font = Font(italic=True, color=GRIGIO)
    ws.freeze_panes = "C5"
    _stampa(ws)

    ws = wb.create_sheet(nome_foglio(FOGLIO_AVVISI))
    _titolo(ws, tr("Avvisi, dal più grave"),
            tr("Critico: una parte del portafoglio non è analizzata. Alto: dati da verificare. "
               "Medio: da sapere, i numeri restano corretti. Info: solo informativo."))
    colonne = [(tr("Gravità"), None, 10), (tr("Tipo"), None, 20), (tr("Avviso"), None, 48),
               ("ISIN", None, 15), (tr("Spiegazione"), None, 70), (tr("Cosa fare"), None, 55)]
    # (la citazione, dalla 1.10.0, resta com'è: titoli delle notizie nella lingua della fonte)
    righe = [[tr_testo(NOMI_PRIORITA[a.priorita]), accenti(tr_testo(a.categoria)),
              accenti(tr_testo(a.titolo)), a.isin or "-",
              accenti(tr_testo(a.dettaglio)) + (" " + a.citazione if a.citazione else ""),
              accenti(tr_testo(a.azione))] for a in dati.ctl.avvisi]
    ultima = scrivi.tabella(ws, 4, colonne, righe, nome="Avvisi")
    for i, a in enumerate(dati.ctl.avvisi, start=5):
        _cella(ws, i, 1).fill = PatternFill("solid", fgColor=_PRIO_FILL[int(a.priorita)])
        for col in range(1, 7):
            _cella(ws, i, col).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A5"
    _stampa(ws)


def _aziende(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    r = dati.res
    ws = wb.create_sheet(nome_foglio(FOGLIO_AZIENDE))
    _titolo(ws, tr("Esposizione per società"),
            tr("Tutte le società, sommando gli ETF. Peso calcolato sul valore TOTALE del "
               "portafoglio. Più share class della stessa società sono unite."))
    v = dati.valuta
    colonne = [(tr("N."), "0", 7), (tr("Società"), None, 38), (tr("Paese"), None, 18),
               (tr("Settore"), None, 26), (tr("Esposizione"), _fmt_valuta(v), 16),
               (tr("Peso nel portafoglio"), "0.000%", 12), (tr("N. ETF"), "0", 8),
               (tr("ETF che la contengono"), None, 44), (tr("Ticker"), None, 12),
               ("ISIN", None, 16)]
    righe = []
    for i, c in enumerate(r.companies, start=1):
        righe.append([i, c.name, tr_testo(paese_it(c.country)) or None,
                      tr_testo(settore_it(c.sector)) or None,
                      c.exposure, _pct(dati.peso(c.exposure)), c.etf_count,
                      ", ".join(sorted({x.etf_isin for x in c.contributions})),
                      ", ".join(c.tickers) or None, ", ".join(c.isins) or None])
    scrivi.tabella(ws, 4, colonne, righe)
    ws.freeze_panes = "C5"
    _stampa(ws)


def _ripartizione(wb, scrivi: _Foglio, dati: DatiReport, chiave: str, righe_dati, conf,
                  colore: str) -> None:
    """Foglio Paesi o Settori (chiave: FOGLIO_PAESI o FOGLIO_SETTORI)."""
    nome = nome_foglio(chiave)
    ws = wb.create_sheet(nome)
    paesi = chiave == FOGLIO_PAESI
    voce = tr("Paese") if paesi else tr("Settore")
    parte = dati.ha_obbligazioni
    if paesi:
        titolo = tr("Ripartizione per paese - parte azionaria") if parte else \
            tr("Ripartizione per paese")
    else:
        titolo = tr("Ripartizione per settore - parte azionaria") if parte else \
            tr("Ripartizione per settore")
    _titolo(ws, titolo,
            (tr("Solo la parte azionaria: gli ETF obbligazionari sono nel foglio {foglio}.",
                foglio=nome_foglio(FOGLIO_OBBLIGAZIONI)) + " " if parte else "") +
            tr("% del capitale: sull'intero portafoglio (risponde a 'quanto dei miei soldi'). "
               "% sui soli titoli: come la calcolano gli emittenti. Le colonne Emittente/Programma "
               "confrontano, sugli stessi ETF, il programma con quanto pubblica l'emittente."))
    v = dati.valuta
    colonne = [(voce, None, 34), (tr("Esposizione"), _fmt_valuta(v), 16),
               (tr("% del capitale"), "0.00%", 11), (tr("% sui soli titoli"), "0.00%", 11),
               (tr("Emittente (pubblicato)"), "0.00%", 13),
               (tr("Programma (stessi ETF)"), "0.00%", 13),
               (tr("Differenza (punti)"), "+0.000;-0.000;0.000", 12)]
    righe = [[x.voce, x.esposizione, _pct(x.pct_capitale), _pct(x.pct_titoli),
              _pct(x.emittente), _pct(x.programma),
              None if x.differenza is None else (round(x.differenza, 3) or 0.0)]
             for x in righe_dati]
    if parte:
        colonne.append((tr("% della parte azionaria"), "0.00%", 12))
        for riga_x, x in zip(righe, righe_dati):
            riga_x.append(_pct(x.pct_parte))
    ultima = scrivi.tabella(ws, 4, colonne, righe)
    if conf is not None and getattr(conf, "disponibile", False):
        if conf.data_max:
            nota = tr("Confronto su {copertura} del capitale; dati dell'emittente al {data}; "
                      "scarto massimo {scarto} punti.",
                      copertura=percentuale(conf.copertura, 1), data=data(conf.data_max),
                      scarto=numero(conf.scarto_massimo, 3))
        else:
            nota = tr("Confronto su {copertura} del capitale; scarto massimo {scarto} punti.",
                      copertura=percentuale(conf.copertura, 1),
                      scarto=numero(conf.scarto_massimo, 3))
    else:
        nota = tr("Nessuna ripartizione pubblicata confrontabile per questi ETF.")
    _cella(ws, ultima + 2, 1, nota).font = Font(italic=True, color=GRIGIO)
    n = min(15, len(righe_dati))
    if n:
        ws.add_chart(_grafico_barre(tr("{foglio}: primi {n} (% del capitale)", foglio=nome, n=n),
                                    ws, 1, 3, 5, 4 + n,
                                    colore=colore, larghezza=17, altezza=10),
                     "J4" if parte else "I4")
    ws.freeze_panes = "B5"
    _stampa(ws)


_NOMI_TABELLE_OBB = {"paesi": "ObbPaesi", "categorie": "ObbTipoEmittente",
                     "scadenze": "ObbScadenze", "rating": "ObbRating", "valute": "ObbValute"}


def _obbligazioni(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    """Fogli Obbligazioni e Titoli obbligazionari (dalla 1.4.0)."""
    b = dati.bond
    v = dati.valuta
    tot = dati.valore
    ws = wb.create_sheet(nome_foglio(FOGLIO_OBBLIGAZIONI))
    _titolo(ws, tr("Parte obbligazionaria"),
            tr("Gli ETF obbligazionari scomposti nei singoli titoli. % delle obbligazioni: sulle "
               "sole obbligazioni (come gli emittenti). % del capitale: sull'intero portafoglio."))
    riga = 4
    sintesi = [(tr("Parte obbligazionaria"), b.valore, _fmt_valuta(v),
                b.valore / tot if tot else 0),
               (tr("Scomposta nei singoli titoli"), b.valore_analizzato, _fmt_valuta(v),
                b.valore_analizzato / b.valore if b.valore else 0),
               (tr("Esclusa dalla scomposizione"), b.valore_escluso, _fmt_valuta(v),
                b.valore_escluso / b.valore if b.valore else 0),
               (tr("Obbligazioni"), b.esposizione_titoli, _fmt_valuta(v), None),
               (tr("Liquidità e derivati negli ETF obbligazionari"), b.esposizione_non_titoli,
                _fmt_valuta(v), None)]
    if b.esposizione_altro:
        sintesi.append((tr("Altri strumenti (azioni, fondi)"), b.esposizione_altro,
                        _fmt_valuta(v), None))
    if b.esposizione_completata:
        sintesi.append((tr("Obbligazioni con dati presi da altri emittenti (per ISIN)"),
                        b.esposizione_completata, _fmt_valuta(v), None))
    bordo = Border(bottom=Side(style="thin", color="D9D9D9"))
    for etichetta, valore, formato, quota in sintesi:
        _cella(ws, riga, 1, etichetta).font = Font(bold=True)
        c = _cella(ws, riga, 2, valore)
        c.number_format = formato
        if quota is not None:
            q = _cella(ws, riga, 3, quota)
            q.number_format = "0.0%"
            q.font = Font(color=GRIGIO)
            _cella(ws, riga, 4, tr("del portafoglio") if riga == 4 else
                    tr("della parte obbligazionaria")).font = Font(color=GRIGIO, italic=True)
        for col in (1, 2, 3):
            _cella(ws, riga, col).border = bordo
        riga += 1
    for etichetta, testo in dati.cifre_obbligazioni():
        _cella(ws, riga, 1, etichetta).font = Font(bold=True)
        _cella(ws, riga, 2, accenti(testo))
        riga += 1
    for nota in b.note:
        _cella(ws, riga, 1, accenti(tr_testo(nota))).font = Font(italic=True, color=GRIGIO)
        riga += 1
    ws.column_dimensions["A"].width = 46
    riga += 1
    for dimensione, titolo, voce in DIMENSIONI_OBBLIGAZIONARIE:
        righe_dati = dati.righe_obbligazioni(dimensione)
        titolo = tr(titolo)
        _cella(ws, riga, 1, titolo).font = Font(bold=True, size=12, color=BLU)
        colonne = [(tr(voce), None, 46), (tr("Esposizione"), _fmt_valuta(v), 16),
                   (tr("% delle obbligazioni"), "0.00%", 12), (tr("% del capitale"), "0.00%", 12)]
        righe = [[x.voce, x.esposizione, _pct(x.pct_obbligazioni), _pct(x.pct_capitale)]
                 for x in righe_dati]
        inizio = riga + 1
        ultima = scrivi.tabella(ws, inizio, colonne, righe, nome=_NOMI_TABELLE_OBB[dimensione])
        if righe_dati:
            if dimensione == "paesi":
                ws._riquadro_paesi = (inizio + 1, ultima)
            n = min(12, len(righe_dati))
            ws.add_chart(_grafico_barre(tr("{titolo} (% delle obbligazioni)", titolo=titolo),
                                        ws, 1, 3, inizio + 1, inizio + n, colore="B45309",
                                        larghezza=15, altezza=max(5.5, 0.55 * n + 2.5)),
                         f"F{inizio}")
        riga = max(ultima, inizio + 15 if righe_dati else ultima) + 2
    _cella(ws, riga, 1, tr("ETF obbligazionari")).font = Font(bold=True, size=12, color=BLU)
    colonne = [("ISIN", None, 15), ("ETF", None, 46), (tr("Importo (parte obbligazionaria)"),
               _fmt_valuta(v), 16), (tr("Scomposto"), None, 10),
               (tr("Posizioni al"), "DD/MM/YYYY", 12),
               (tr("N. titoli"), "#,##0", 9), (tr("% in obbligazioni"), "0.0%", 11),
               (tr("Vita residua (anni, calcolata)"), "0.0", 12),
               (tr("Copertura vita residua"), "0%", 11),
               (tr("Cedola media (calcolata)"), "0.00%", 11),
               (tr("Duration (dichiarata)"), "0.00", 11),
               (tr("Rendimento (dichiarato)"), "0.00%", 11), (tr("Metriche al"), "DD/MM/YYYY", 12),
               (tr("Fonte delle metriche"), None, 30)]
    righe = [[e.isin, e.nome, e.importo, tr("Sì") if e.incluso else tr("No"), e.data_posizioni,
              e.n_titoli, _pct(e.quota_titoli), e.vita_residua, _pct(e.copertura_vita),
              _pct(e.cedola_media), e.duration, _pct(e.rendimento), e.data_metriche,
              _tt(e.fonte_metriche)] for e in b.etf]
    scrivi.tabella(ws, riga + 1, colonne, righe, nome="ETFObbligazionari")
    ws.freeze_panes = "A4"
    _stampa(ws)

    ws = wb.create_sheet(nome_foglio(FOGLIO_TITOLI_OBB))
    _titolo(ws, tr("Le singole obbligazioni"),
            tr("Sommate fra gli ETF (stesso ISIN = stessa obbligazione). Paese, tipo di emittente "
               "e rating come li pubblicano gli emittenti; campo vuoto = dato non pubblicato."))
    colonne = [(tr("N."), "0", 7), (tr("Obbligazione"), None, 40), ("ISIN", None, 15),
               (tr("Paese dell'emittente"), None, 18), (tr("Tipo di emittente"), None, 26),
               (tr("Cedola"), "0.000%", 9), (tr("Scadenza"), "DD/MM/YYYY", 12),
               (tr("Rating"), None, 9), (tr("Classe di rating"), None, 10),
               (tr("Valuta"), None, 8), (tr("Esposizione"), _fmt_valuta(v), 15),
               (tr("% delle obbligazioni"), "0.000%", 11), (tr("% del portafoglio"), "0.000%", 11),
               (tr("N. ETF"), "0", 7), (tr("ETF che la contengono"), None, 36),
               (tr("Dati da altri emittenti"), None, 10)]
    righe = []
    for i, t in enumerate(b.titoli, start=1):
        righe.append([i, t.nome, t.isin, tr_testo(paese_it(t.paese)) if t.paese else None,
                      tr_testo(categoria_obbligazionaria_it(t.categoria)) if t.categoria else None,
                      _pct(t.cedola), t.scadenza, t.rating, _tt(t.classe_rating), t.valuta,
                      t.esposizione, _pct(b.quota_titoli(t.esposizione)),
                      _pct(100.0 * t.esposizione / tot if tot else 0.0), t.n_etf,
                      ", ".join(sorted({c.etf_isin for c in t.contributi})),
                      tr("Sì") if t.dati_completati else None])
    scrivi.tabella(ws, 4, colonne, righe, nome="TitoliObbligazionari")
    ws.freeze_panes = "C5"
    _stampa(ws)


def _contributi(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    """Dalla 1.6.0: quali ETF formano ogni paese e ogni settore (stessi numeri della finestra)."""
    from app.analytics.contributi import RIGHE_SPECIALI, contributi_categoria
    res = dati.res
    ws = wb.create_sheet(nome_foglio(FOGLIO_CONTRIBUTI))
    _titolo(ws, tr("Contributi degli ETF a paesi e settori"),
            tr("Contributo (punti %) = 100 x peso dell'ETF nel portafoglio x peso della voce "
               "nell'ETF. Le righe di una voce sommano al suo peso nelle schede {paesi} e "
               "{settori}.", paesi=nome_foglio(FOGLIO_PAESI), settori=nome_foglio(FOGLIO_SETTORI)))
    colonne = [(tr("Dimensione"), None, 12), (tr("Voce"), None, 30), (tr("ISIN ETF"), None, 15),
               ("ETF", None, 40), (tr("Peso ETF nel portafoglio"), "0.00%", 13),
               (tr("Peso voce nell'ETF"), "0.00%", 13),
               (tr("Contributo (punti %)"), "0.0000", 13),
               (tr("Quota della voce"), "0.0%", 11), (tr("Esposizione"), "#,##0.00", 14),
               (tr("Dati al"), "DD/MM/YYYY", 11), (tr("Composizione usata"), None, 28)]
    righe = []
    for dim, nome, voci in (("paesi", tr("Paese"), [b.label for b in res.countries]),
                            ("settori", tr("Settore"), [b.label for b in res.sectors]),
                            ("speciale", tr("Riconciliazione"), list(RIGHE_SPECIALI))):
        for etichetta in voci:
            cat = contributi_categoria(res, dim, etichetta)
            etichetta_cat = tr_testo(cat.etichetta_it)
            for r in cat.righe:
                righe.append([nome, etichetta_cat, r.isin, r.nome, r.peso_portafoglio / 100.0,
                              r.peso_nella_categoria / 100.0, r.contributo_pp,
                              None if r.quota_categoria is None else r.quota_categoria / 100.0,
                              r.esposizione, r.data_dati, _tt(r.tipo_composizione)])
    scrivi.tabella(ws, 4, colonne, righe, nome="ContributiETF")
    ws.freeze_panes = "C5"
    _stampa(ws)


def _sovrapposizioni(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    ws = wb.create_sheet(nome_foglio(FOGLIO_SOVRAPPOSIZIONI))
    _titolo(ws, tr("Sovrapposizioni fra ETF"),
            tr("Quota di contenuto in comune fra due ETF: per ogni società presente in entrambi si "
               "somma il peso minore. 0% = niente in comune; 100% = stesso contenuto."))
    colonne = [(tr("ISIN ETF 1"), None, 15), (tr("ETF 1"), None, 40), (tr("ISIN ETF 2"), None, 15),
               (tr("ETF 2"), None, 40), (tr("In comune"), "0.0%", 11),
               (tr("Società in comune"), "#,##0", 11)]
    righe = [[s.etf_a, s.nome_a, s.etf_b, s.nome_b, s.quota / 100.0, s.societa_comuni]
             for s in dati.sovrapposizioni]
    scrivi.tabella(ws, 4, colonne, righe, nome="CoppieETF")
    # matrice a destra della tabella: colonne di larghezza propria
    isin, valori = matrice_sovrapposizioni(dati)
    if len(isin) >= 2:
        c0 = 8                                          # colonna H
        _cella(ws, 2, c0, tr("Matrice (% in comune)")).font = Font(bold=True, color=BLU)
        ws.column_dimensions[get_column_letter(c0)].width = 15
        # intestazioni ruotate nella riga 3 (vuota per la tabella a sinistra):
        # cosi' l'intestazione della tabella resta di altezza normale
        for j, b in enumerate(isin, start=c0 + 1):
            c = _cella(ws, 3, j, b)
            c.font = Font(bold=True, size=8)
            c.alignment = Alignment(text_rotation=90, horizontal="center")
            ws.column_dimensions[get_column_letter(j)].width = 6
        ws.row_dimensions[3].height = 92
        for i, a in enumerate(isin, start=4):
            _cella(ws, i, c0, a).font = Font(bold=True, size=8)
            for j, b in enumerate(isin, start=c0 + 1):
                c = _cella(ws, i, j, 1.0 if a == b else valori.get((a, b), 0.0) / 100.0)
                c.number_format = "0%"
                c.font = Font(size=8, color=GRIGIO if a == b else "000000")
                c.alignment = Alignment(horizontal="center")
        area = (f"{get_column_letter(c0 + 1)}4:"
                f"{get_column_letter(c0 + len(isin))}{3 + len(isin)}")
        ws.conditional_formatting.add(area, ColorScaleRule(
            start_type="num", start_value=0, start_color="FFFFFF",
            mid_type="num", mid_value=0.25, mid_color="9DC3E6",
            end_type="num", end_value=1, end_color="1F4E79"))
    ws.freeze_panes = "A5"
    _stampa(ws)

    ws = wb.create_sheet(nome_foglio(FOGLIO_SOCIETA_PIU_ETF))
    _titolo(ws, tr("Società presenti in più ETF"),
            tr("Le stesse società comprate da ETF diversi: l'esposizione totale è la somma delle "
               "quote di ciascun ETF."))
    v = dati.valuta
    colonne = [(tr("Società"), None, 36), (tr("N. ETF"), "0", 8),
               (tr("Esposizione totale"), _fmt_valuta(v), 16),
               (tr("Peso nel portafoglio"), "0.000%", 12), (tr("Dettaglio per ETF"), None, 110)]
    righe = []
    for c in dati.res.companies:
        if c.etf_count < 2:
            continue
        per_etf: dict[str, float] = {}
        for x in c.contributions:
            k = x.etf_name or x.etf_isin
            per_etf[k] = per_etf.get(k, 0.0) + x.exposure
        dettaglio = "; ".join(f"{k}: {importo(val, v)}" for k, val in
                              sorted(per_etf.items(), key=lambda kv: -kv[1]))
        righe.append([c.name, c.etf_count, c.exposure, _pct(dati.peso(c.exposure)), dettaglio])
    scrivi.tabella(ws, 4, colonne, righe, nome="SocietaInPiuETF")
    ws.freeze_panes = "B5"
    _stampa(ws)


def _titoli(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    r = dati.res
    ws = wb.create_sheet(nome_foglio(FOGLIO_TITOLI))
    _titolo(ws, tr("Esposizione per titolo (share class)"),
            tr("Come {foglio}, ma con le diverse azioni della stessa società su righe separate.",
               foglio=nome_foglio(FOGLIO_AZIENDE)))
    v = dati.valuta
    colonne = [(tr("Titolo"), None, 38), (tr("Ticker"), None, 12), ("ISIN", None, 15),
               (tr("Share class"), None, 12), (tr("Paese"), None, 18), (tr("Settore"), None, 26),
               (tr("Tipo"), None, 14), (tr("Esposizione"), _fmt_valuta(v), 16),
               (tr("Peso nel portafoglio"), "0.000%", 12), (tr("N. ETF"), "0", 8)]
    righe = [[s.name, s.ticker, s.security_isin, s.share_class,
              tr_testo(paese_it(s.country)) or None, tr_testo(settore_it(s.sector)) or None,
              tr(TIPI_STRUMENTO.get(s.asset_type.value, s.asset_type.value)),
              s.exposure, _pct(dati.peso(s.exposure)), s.etf_count] for s in r.securities]
    scrivi.tabella(ws, 4, colonne, righe)
    ws.freeze_panes = "B5"
    _stampa(ws)


def _posizioni(wb, scrivi: _Foglio, dati: DatiReport, snapshots) -> None:
    ws = wb.create_sheet(nome_foglio(FOGLIO_POSIZIONI))
    _titolo(ws, tr("Le posizioni di ogni ETF"),
            tr("Ogni riga dei file pubblicati dagli emittenti. Esposizione = peso nell'ETF x "
               "importo investito; per gli ETF esclusi dall'analisi la colonna resta vuota."))
    v = dati.valuta
    etf = {e.isin: e for e in dati.etf}
    colonne = [(tr("ISIN ETF"), None, 15), ("ETF", None, 36), (tr("Titolo"), None, 38),
               (tr("ISIN titolo"), None, 15), (tr("Ticker"), None, 10), (tr("Paese"), None, 18),
               (tr("Settore"), None, 24), (tr("Tipo"), None, 14),
               (tr("Peso nell'ETF"), "0.0000%", 11),
               (tr("Esposizione"), _fmt_valuta(v), 15), (tr("Posizioni al"), "DD/MM/YYYY", 12),
               (tr("Scadenza"), "DD/MM/YYYY", 12), (tr("Cedola"), "0.000%", 9),
               (tr("Rating"), None, 9), (tr("Tipo di emittente"), None, 26)]
    righe = []
    for isin, snap in snapshots.items():
        e = etf.get(isin)
        incluso = e is not None and e.incluso
        for h in snap.holdings:
            categoria = getattr(h, "bond_sector", None)
            righe.append([isin, e.nome if e else isin, h.name, h.security_isin, h.ticker,
                          tr_testo(paese_it(h.country_normalized)) or h.country_raw or None,
                          tr_testo(settore_it(h.sector_normalized)) or h.sector_raw or None,
                          tr(TIPI_STRUMENTO.get(h.asset_type.value, h.asset_type.value)),
                          h.weight / 100.0,
                          (h.weight / 100.0 * e.importo) if incluso else None,
                          snap.holdings_date, getattr(h, "maturity", None),
                          _pct(getattr(h, "coupon", None)), getattr(h, "rating", None),
                          tr_testo(categoria_obbligazionaria_it(categoria)) if categoria
                          else None])
    scrivi.tabella(ws, 4, colonne, righe, nome="Posizioni")
    ws.freeze_panes = "D5"
    _stampa(ws)


def _fonti(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    ws = wb.create_sheet(nome_foglio(FOGLIO_FONTI))
    _titolo(ws, tr("Da dove vengono i dati"),
            tr("Posizioni al: data a cui si riferisce il file dell'emittente. Ultimo controllo: "
               "quando il programma ha verificato che non ci fosse nulla di più recente."))
    res_etf = {e.isin: e for e in dati.res.etfs}
    colonne = [("ETF", None, 42), ("ISIN", None, 15), (tr("Emittente"), None, 20),
               (tr("Metodo"), None, 44), (tr("Posizioni al"), "DD/MM/YYYY", 12),
               (tr("Scaricato il"), "DD/MM/YYYY HH:MM", 17),
               (tr("Ultimo controllo"), "DD/MM/YYYY HH:MM", 17),
               (tr("N. titoli"), "#,##0", 9), (tr("Somma dei pesi"), "0.00%", 11),
               (tr("Stato"), None, 24), (tr("Fonte"), None, 70)]
    righe = []
    for e in dati.etf:
        rep = res_etf.get(e.isin)
        righe.append([e.nome, e.isin, e.emittente, e.metodo or None, e.data_dati,
                      rep.download_timestamp if rep else None, e.ultimo_controllo,
                      e.n_titoli, _pct(e.somma_pesi), e.stato, e.fonte_url or None])
    scrivi.tabella(ws, 4, colonne, righe)
    for i, e in enumerate(dati.etf, start=5):
        if e.fonte_url.startswith("http"):
            c = _cella(ws, i, 11)
            c.hyperlink = e.fonte_url
            c.font = Font(color="0563C1", underline="single")
    ws.freeze_panes = "B5"
    _stampa(ws)


def _qualita(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    ws = wb.create_sheet(nome_foglio(FOGLIO_QUALITA))
    _titolo(ws, tr("Qualità dei dati"),
            tr("Il programma preferisce dichiarare un dato mancante piuttosto che stimarlo: ciò "
               "che non è classificato resta '{voce}'.", voce=tr_testo("Non classificato")))
    res_etf = {e.isin: e for e in dati.res.etfs}
    colonne = [("ISIN", None, 15), ("ETF", None, 40), (tr("Stato"), None, 24),
               (tr("Età (giorni)"), "0", 9),
               (tr("Somma dei pesi"), "0.00%", 11), (tr("Scomposizione affidabile"), None, 12),
               (tr("Contenuto del file"), None, 26), (tr("Copertura aziende"), "0.0%", 11),
               (tr("Copertura paesi"), "0.0%", 11), (tr("Copertura settori"), "0.0%", 11),
               (tr("Note tecniche"), None, 100)]
    righe = []
    for e in dati.etf:
        rep = res_etf.get(e.isin)
        paniere = rep.basket_kind.value if rep else "unknown"
        righe.append([e.isin, e.nome, e.stato, e.eta_giorni, _pct(e.somma_pesi),
                      tr("Sì") if e.incluso else tr("No"), tr(TIPI_PANIERE.get(paniere, paniere)),
                      _pct(e.copertura_aziende), _pct(e.copertura_paesi), _pct(e.copertura_settori),
                      accenti(" | ".join(e.avvisi_tecnici)) or None])
    ultima = scrivi.tabella(ws, 4, colonne, righe)
    for i in range(5, ultima + 1):
        _cella(ws, i, 11).alignment = Alignment(wrap_text=True, vertical="top")
    if dati.res.warnings:
        riga = ultima + 2
        _cella(ws, riga, 1, tr("Note sull'intero portafoglio")).font = Font(bold=True, color=BLU)
        for w in dati.res.warnings:
            riga += 1
            _cella(ws, riga, 1, accenti(tr_testo(w)))
    ws.freeze_panes = "C5"
    _stampa(ws)


def _ufficiali(wb, scrivi: _Foglio, dati: DatiReport) -> bool:
    righe = []
    nomi = {e.isin: e.nome for e in dati.etf}
    for isin, rip in dati.pubblicati.items():
        if rip is None:
            continue
        for dimensione, voci, traduci in (
                (tr("Componenti"), rip.componenti, lambda x: x),
                (tr("Paesi"), rip.paesi, lambda x: tr_testo(paese_it(x))),
                (tr("Settori"), rip.settori, lambda x: tr_testo(settore_it(x)))):
            for voce in voci:
                righe.append([isin, nomi.get(isin, isin), _tt(rip.riferimento), rip.data,
                              dimensione,
                              traduci(voce.etichetta or voce.etichetta_fonte) or voce.etichetta_fonte,
                              voce.percentuale / 100.0, tr("Sì") if rip.completa else tr("No"),
                              rip.fonte_url or None, rip.verificato_il])
    if not righe:
        return False
    ws = wb.create_sheet(nome_foglio(FOGLIO_UFFICIALI))
    _titolo(ws, tr("Ripartizioni pubblicate dagli emittenti"),
            tr("Dati del fondo o dell'indice come pubblicati, con la loro data. Servono al "
               "confronto: non sono sommati alle esposizioni del portafoglio."))
    colonne = [("ISIN", None, 15), ("ETF", None, 40), (tr("Riferimento"), None, 22),
               (tr("Data dei pesi"), "DD/MM/YYYY", 12), (tr("Dimensione"), None, 12),
               (tr("Voce"), None, 34), (tr("Peso"), "0.00%", 10),
               (tr("Elenco completo"), None, 10), (tr("Fonte"), None, 60),
               (tr("Ultimo controllo"), "DD/MM/YYYY HH:MM", 17)]
    scrivi.tabella(ws, 4, colonne, righe, nome="DatiUfficiali")
    ws.freeze_panes = "C5"
    _stampa(ws)
    return True


def _note(wb) -> None:
    ws = wb.create_sheet(nome_foglio(FOGLIO_NOTE))
    _titolo(ws, tr("Come leggere i numeri"))
    f = nome_foglio                      # i nomi dei fogli citati nei testi, come appaiono
    testi = [
        tr("Analisi look-through: ogni ETF è scomposto nei titoli che contiene, secondo il file "
           "delle posizioni pubblicato dall'emittente; le quote di tutti gli ETF vengono poi "
           "sommate."),
        tr("Le percentuali sono calcolate sul valore TOTALE del portafoglio e non sono riportate a "
           "100%: liquidità, derivati, parti non classificate e ETF esclusi restano visibili."),
        tr("ETF esclusi: gli ETF a replica sintetica o ibrida pubblicano un paniere che non "
           "descrive l'esposizione reale; per prudenza il loro importo non viene scomposto (vedi "
           "{portafoglio}).", portafoglio=f(FOGLIO_PORTAFOGLIO)),
        tr("Le date contano: ogni emittente pubblica con il proprio ritmo (giornaliero o "
           "mensile).") + " "
        + tr("'{posizioni_al}' è la data del dato, '{ultimo_controllo}' è quando il programma ha "
             "verificato la fonte.", posizioni_al=tr("Posizioni al"),
             ultimo_controllo=tr("Ultimo controllo")),
        tr("Paese e settore sono quelli dichiarati dagli emittenti. Dove un emittente non li "
           "pubblica, sono ripresi da quanto dichiarano altri emittenti per lo stesso titolo "
           "(abbinamento per ISIN), e indicati nella {qualita}. Nulla viene stimato.",
           qualita=f(FOGLIO_QUALITA)),
        tr("ETF obbligazionari (dalla 1.4.0): sono separati dagli azionari. {paesi}, {settori}, "
           "{aziende} e {sovrapposizioni} riguardano la parte azionaria; il foglio "
           "{obbligazioni} mostra la parte obbligazionaria (paese e tipo dell'emittente, "
           "scadenze, rating, valute). Il tipo di ETF è quello dichiarato dall'emittente (foglio "
           "{portafoglio}).", paesi=f(FOGLIO_PAESI), settori=f(FOGLIO_SETTORI),
           aziende=f(FOGLIO_AZIENDE), sovrapposizioni=f(FOGLIO_SOVRAPPOSIZIONI),
           obbligazioni=f(FOGLIO_OBBLIGAZIONI), portafoglio=f(FOGLIO_PORTAFOGLIO)),
        tr("Duration e rendimento NON sono calcolati dal programma: sono quelli dichiarati dagli "
           "emittenti per ogni ETF, pesati per l'importo. Vita residua e cedola media sono invece "
           "calcolate dalle scadenze e dalle cedole dei titoli; accanto a ogni media c'è la "
           "copertura (la quota di obbligazioni che ha il dato)."),
        tr("Obbligazioni dentro ETF azionari (rare) non hanno un settore GICS: compaiono come "
           "'{voce}'.", voce=tr_testo("Obbligazioni (settore non applicabile)")),
        tr("Sovrapposizioni: per ogni coppia di ETF si somma, società per società, il peso minore "
           "fra i due. Un valore alto indica che i due ETF comprano in buona parte le stesse "
           "cose."),
        tr("Questo documento non è una consulenza finanziaria: descrive il contenuto del "
           "portafoglio secondo i dati pubblicati dagli emittenti."),
    ]
    ws.column_dimensions["A"].width = 130
    for i, t in enumerate(testi, start=4):
        c = _cella(ws, i, 1, "•  " + t)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[i].height = 32
    _stampa(ws, orizzontale=False)


# ------------------------------------------------------------ dalla 1.5.0
def _costi_fattori(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    from app.analytics.costi import frase_costi
    c, f = dati.costi, dati.fattori
    v = dati.valuta
    ws = wb.create_sheet(nome_foglio(FOGLIO_COSTI))
    _titolo(ws, tr("Costi e fattori"),
            tr("TER dichiarato dagli emittenti e costo annuo sugli importi; dimensione, stile e "
               "valutazione (P/E, P/B) della parte azionaria."))
    riga = 4
    if c is not None:
        _cella(ws, riga, 1, accenti(tr_testo(frase_costi(c)))).font = Font(bold=True)
        riga += 1
        _cella(ws, riga, 1, tr("Il TER è già compreso nel valore della quota: non è una spesa "
                               "addebitata a parte. Non comprende broker, imposte e costi di "
                               "compravendita.")).font = Font(italic=True, color=GRIGIO)
        riga += 2
        colonne = [("ETF", None, 46), ("ISIN", None, 15), (tr("Importo"), _fmt_valuta(v), 16),
                   ("TER", "0.000%", 10), (tr("Costo annuo"), _fmt_valuta(v), 14),
                   (tr("Fonte del TER"), None, 36), (tr("Letto il"), "DD/MM/YYYY", 12)]
        righe = [[x.nome, x.isin, x.importo, _pct(x.ter), x.costo_annuo, accenti(_tt(x.fonte)),
                  x.letto_il.date() if hasattr(x.letto_il, "date") else x.letto_il]
                 for x in c.voci]
        riga = scrivi.tabella(ws, riga, colonne, righe, nome="Costi")
        riga += 1
        _cella(ws, riga, 1, tr("Totale")).font = Font(bold=True)
        t = _cella(ws, riga, 3, c.importo_totale)
        t.number_format = _fmt_valuta(v)
        if c.ter_medio is not None:
            t = _cella(ws, riga, 4, c.ter_medio / 100.0)
            t.number_format = "0.000%"
            t.font = Font(bold=True)
        t = _cella(ws, riga, 5, c.costo_annuo)
        t.number_format = _fmt_valuta(v)
        t.font = Font(bold=True)
        riga += 3
    if f is not None and f.etf:
        tot = f.totale_azionario
        for titolo, voci, nome in ((tr("Dimensione delle aziende"), f.dimensioni, "Dimensione"),
                                   (tr("Stile dell'indice"), f.stili, "Stile")):
            _cella(ws, riga, 1, titolo).font = Font(bold=True, size=12, color=BLU)
            colonne = [(tr("Voce"), None, 46), (tr("Parte azionaria"), _fmt_valuta(v), 16),
                       (tr("% della parte azionaria"), "0.0%", 12), ("ETF", None, 40)]
            righe = [[accenti(_tt(d.etichetta)), d.valore, _pct(d.pct_di(tot)), ", ".join(d.etf)]
                     for d in voci]
            inizio = riga + 1
            riga = scrivi.tabella(ws, inizio, colonne, righe, nome=nome) + 2
            if voci:
                n = min(10, len(voci))
                ws.add_chart(_grafico_barre(titolo, ws, 1, 3, inizio + 1, inizio + n,
                                            colore="7C3AED", larghezza=14,
                                            altezza=max(5.0, 0.6 * n + 2.5)), f"F{inizio}")
                riga = max(riga, inizio + 12)
        _cella(ws, riga, 1, tr("Valutazione (P/E, P/B) per ETF")).font = Font(bold=True, size=12,
                                                                            color=BLU)
        colonne = [("ETF", None, 46), ("ISIN", None, 15),
                   (tr("Parte azionaria"), _fmt_valuta(v), 16),
                   (tr("Indice"), None, 40), (trc("aziende", "Dimensione"), None, 26), (tr("Stile"), None, 24),
                   ("ESG", None, 6), ("P/E", "0.00", 8), ("P/B", "0.00", 8),
                   (tr("Tipo di P/E"), None, 40), (tr("Dati al"), "DD/MM/YYYY", 12)]
        righe = [[x.nome, x.isin, x.valore_azionario, x.indice, accenti(_tt(x.dimensione)),
                  accenti(_tt(x.stile)), tr("Sì") if x.esg else tr("No"), x.pe, x.pb,
                  accenti(tr_testo(x.tipo_pe or "")), x.data_pe] for x in f.etf]
        riga = scrivi.tabella(ws, riga + 1, colonne, righe, nome="Valutazione") + 2
        for val in f.valutazioni:
            parti = []
            if val.pe is not None:
                parti.append(tr("P/E {valore} (copertura {copertura})", valore=numero(val.pe, 1),
                                copertura=percentuale(f.copertura(val.valore_coperto_pe), 0)))
            if val.pb is not None:
                parti.append(tr("P/B {valore} (copertura {copertura})", valore=numero(val.pb, 2),
                                copertura=percentuale(f.copertura(val.valore_coperto_pb), 0)))
            _cella(ws, riga, 1, tr("Portafoglio, P/E {tipo}: {valori}",
                                   tipo=accenti(tr_testo(val.tipo)), valori=", ".join(parti))
                   ).font = Font(bold=True)
            riga += 1
        _cella(ws, riga, 1, tr("P/E e P/B del portafoglio: media armonica ponderata sugli euro, "
                               "solo fra valori dello stesso tipo. Dimensione e stile: dal nome "
                               "dell'indice dichiarato dall'emittente.")).font = Font(
            italic=True, color=GRIGIO)
    ws.freeze_panes = "A4"
    _stampa(ws)


def _aree(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    from app.analytics.aree import FONTE_MERCATI
    v = dati.valuta
    r = dati.res
    base = r.equity_base
    ws = wb.create_sheet(nome_foglio(FOGLIO_AREE))
    _titolo(ws, tr("Aree geografiche e mercati"),
            tr("Parte azionaria raggruppata per area geografica e per tipo di mercato (MSCI), "
               "dai paesi delle singole posizioni."))
    riga = 4
    for titolo, voci, nome, colore in ((tr("Aree geografiche"), dati.aree, "Aree", "2563EB"),
                                      (tr("Mercati (classificazione MSCI)"), dati.mercati,
                                       "Mercati", "0891B2")):
        _cella(ws, riga, 1, titolo).font = Font(bold=True, size=12, color=BLU)
        colonne = [(tr("Voce"), None, 40), (tr("Esposizione"), _fmt_valuta(v), 16),
                   (tr("% della parte azionaria"), "0.00%", 12), (tr("Paesi principali"), None, 70)]
        righe = [[_tt(x.etichetta), x.esposizione, _pct(x.pct_di(base)),
                  ", ".join(f"{tr_testo(paese_it(p))} "
                            f"{percentuale(100 * e / base if base else 0, 1)}"
                            for p, e in x.paesi[:6])] for x in voci]
        # senza paese, quindi senza area: a parte, perche' le quote sommino al 100%
        righe += [[accenti(tr_testo(e)), x, _pct(100 * x / base if base else 0.0),
                   tr("nessun paese")] for e, x in (dati.aree_resto or [])]
        inizio = riga + 1
        riga = scrivi.tabella(ws, inizio, colonne, righe, nome=nome) + 2
        if voci:
            n = min(9, len(voci))
            ws.add_chart(_grafico_barre(titolo, ws, 1, 3, inizio + 1, inizio + n, colore=colore,
                                        larghezza=14, altezza=max(5.0, 0.6 * n + 2.5)),
                         f"F{inizio}")
            riga = max(riga, inizio + 12)
    if dati.aree_obbligazioni and dati.ha_obbligazioni:
        b = dati.bond
        _cella(ws, riga, 1, tr("Parte obbligazionaria per area (paese dell'emittente)")).font = \
            Font(bold=True, size=12, color=BLU)
        colonne = [(tr("Voce"), None, 40), (tr("Esposizione"), _fmt_valuta(v), 16),
                   (tr("% della parte obbligazionaria"), "0.00%", 12)]
        righe = [[_tt(x.etichetta), x.esposizione, _pct(x.pct_di(b.valore))]
                 for x in dati.aree_obbligazioni]
        riga = scrivi.tabella(ws, riga + 1, colonne, righe, nome="AreeObbligazioni") + 2
    _cella(ws, riga, 1, accenti(tr_testo(FONTE_MERCATI))).font = Font(italic=True, color=GRIGIO)
    ws.freeze_panes = "A4"
    _stampa(ws)


def _obiettivi(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    e = dati.obiettivi
    v = dati.valuta
    ws = wb.create_sheet(nome_foglio(FOGLIO_OBIETTIVI))
    _titolo(ws, tr("Allocazione obiettivo"),
            tr("Obiettivi scelti dall'utente, scostamenti e importi per riallineare (tolleranza "
               "{tolleranza} punti).", tolleranza=numero(e.tolleranza, 1)) + " "
            + tr("Solo descrittivo: non è un consiglio di investimento."))
    riga = 4
    for c in e.confronti:
        _cella(ws, riga, 1, _tt(c.titolo)).font = Font(bold=True, size=12, color=BLU)
        colonne = [(tr("Voce"), None, 46), (tr("Attuale"), _fmt_valuta(v), 16),
                   (tr("Attuale %"), "0.00%", 11), (tr("Obiettivo %"), "0.00%", 11),
                   (tr("Scostamento (punti)"), "+0.00;-0.00;0.00", 12),
                   (tr("Euro per tornare all'obiettivo (+ aggiungere, - in eccesso)"),
                    _fmt_valuta(v), 22), (tr("Fuori tolleranza"), None, 10)]
        righe = [[_tt(x.etichetta), x.attuale, _pct(x.pct_attuale), _pct(x.pct_obiettivo),
                  x.scostamento, x.euro_per_obiettivo,
                  tr("Sì") if x.fuori_tolleranza(e.tolleranza) else tr("No")] for x in c.voci]
        riga = scrivi.tabella(ws, riga + 1, colonne, righe, nome="Obiettivi" + c.livello.title())
        for nota in c.note:
            riga += 1
            _cella(ws, riga, 1, accenti(tr_testo(nota))).font = Font(italic=True, color=GRIGIO)
        riga += 3
    ws.freeze_panes = "A4"
    _stampa(ws)


def _variazioni(wb, scrivi: _Foglio, dati: DatiReport) -> None:
    ws = wb.create_sheet(nome_foglio(FOGLIO_VARIAZIONI))
    vp = dati.variazioni
    _titolo(ws, tr("Cosa è cambiato"),
            tr("Confronto fra le analisi del {prima} e del {dopo} (percentuali)",
               prima=vp.giorno_prima, dopo=vp.giorno_dopo) if vp is not None else
            tr("Confronti fra composizioni successive degli ETF."))
    riga = 4
    if vp is not None:
        for titolo, voci, trad, nome in (
                (tr("Peso degli ETF nel portafoglio"), vp.pesi_etf, str, "VarETF"),
                (tr("Parti del portafoglio"), vp.parti, tr_testo, "VarParti"),
                (tr("Entrate fra le prime 10 aziende"), vp.entrate_primi, str, "VarEntrate"),
                (tr("Uscite dalle prime 10 aziende"), vp.uscite_primi, str, "VarUscite"),
                (tr("Aziende: variazioni di peso più grandi"), vp.aziende, str, "VarAziende"),
                (tr("Paesi"), vp.paesi, lambda x: tr_testo(paese_it(x)), "VarPaesi"),
                (tr("Settori"), vp.settori, lambda x: tr_testo(settore_it(x)), "VarSettori")):
            _cella(ws, riga, 1, titolo).font = Font(bold=True, size=12, color=BLU)
            colonne = [(tr("Voce"), None, 46), (tr("Prima"), "0.00%", 11),
                       (tr("Dopo"), "0.00%", 11),
                       (tr("Differenza (punti)"), "+0.00;-0.00;0.00", 12)]
            righe = [[trad(d.etichetta), _pct(d.prima), _pct(d.dopo), d.diff] for d in voci]
            riga = scrivi.tabella(ws, riga + 1, colonne, righe, nome=nome) + 2
    if dati.variazioni_etf:
        _cella(ws, riga, 1, tr("Dentro gli ETF: composizione nuova confrontata con la "
                               "precedente")).font = Font(bold=True, size=12, color=BLU)
        colonne = [("ETF", None, 46), ("ISIN", None, 15),
                   (tr("Composizione precedente del"), "DD/MM/YYYY", 14),
                   (tr("Composizione nuova del"), "DD/MM/YYYY", 14),
                   (tr("Titoli entrati"), "0", 9),
                   (tr("Titoli usciti"), "0", 9), (tr("Rotazione"), "0.00%", 10),
                   (tr("Entrati fra i primi 10"), None, 40), (tr("Usciti dai primi 10"), None, 40)]
        righe = []
        for isin, lista in dati.variazioni_etf.items():
            x = lista[0]
            righe.append([dati.nomi_etf.get(isin, isin), isin, x.data_prima, x.data_dopo,
                          x.entrati, x.usciti, _pct(x.rotazione),
                          ", ".join(m.nome for m in x.entrate_primi),
                          ", ".join(m.nome for m in x.uscite_primi)])
        scrivi.tabella(ws, riga + 1, colonne, righe, nome="VarDentroETF")
    ws.freeze_panes = "A4"
    _stampa(ws)


# ------------------------------------------------------------------ main
def export_excel(res: AnalysisResult, snapshots: dict[str, HoldingsSnapshot],
                 out_path: str | Path, *, published=None, controllo=None,
                 dati: DatiReport | None = None) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if dati is None:
        dati = costruisci_dati(res, ctl=controllo, pubblicati=published)
    wb = Workbook()
    wb.remove(wb.active)
    scrivi = _Foglio(wb, set())

    # I fogli di dati prima (i grafici del Riepilogo li citano), poi l'ordine finale.
    _controllo(wb, scrivi, dati)
    _portafoglio(wb, scrivi, dati)
    _aziende(wb, scrivi, dati)
    _ripartizione(wb, scrivi, dati, FOGLIO_PAESI, dati.paesi, dati.conf_paesi, "2563EB")
    _ripartizione(wb, scrivi, dati, FOGLIO_SETTORI, dati.settori, dati.conf_settori, "0891B2")
    if dati.ha_obbligazioni:
        _obbligazioni(wb, scrivi, dati)
    # dalla 1.5.0
    if dati.aree:
        _aree(wb, scrivi, dati)
    if dati.costi is not None or dati.fattori is not None:
        _costi_fattori(wb, scrivi, dati)
    if dati.ha_obiettivi:
        _obiettivi(wb, scrivi, dati)
    if dati.ha_variazioni:
        _variazioni(wb, scrivi, dati)
    _sovrapposizioni(wb, scrivi, dati)
    _contributi(wb, scrivi, dati)
    _titoli(wb, scrivi, dati)
    _posizioni(wb, scrivi, dati, snapshots)
    _fonti(wb, scrivi, dati)
    _qualita(wb, scrivi, dati)
    _ufficiali(wb, scrivi, dati)
    _note(wb)
    riepilogo = nome_foglio(FOGLIO_RIEPILOGO)
    fogli = [riepilogo] + wb.sheetnames
    _riepilogo(wb, dati, fogli)
    wb.move_sheet(riepilogo, offset=-(len(wb.sheetnames) - 1))
    wb.active = 0
    for ws in wb.worksheets:
        ws.sheet_view.tabSelected = ws.title == riepilogo
    wb.properties.title = testo_excel(tr("Analisi del portafoglio - {nome}",
                                         nome=dati.nome_portafoglio))
    wb.properties.creator = f"{NOME_PROGRAMMA} {APP_VERSION}"
    # Dalla 1.7.0: il programma non scrive formule. Un nome che inizia con "="
    # (per esempio arrivato dal file di un emittente) resta testo, non diventa
    # una formula o un collegamento attivo.
    disattiva_formule(wb)
    wb.save(out)
    return out
