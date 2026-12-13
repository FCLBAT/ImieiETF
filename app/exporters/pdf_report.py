"""Report PDF del portafoglio analizzato.

Un documento da leggere (o stampare) senza il programma: prima pagina con lo
stato dei dati, i numeri principali e le frasi chiave; poi composizione,
paesi, settori, società, sovrapposizioni fra ETF, stato dei dati con gli
avvisi, fonti e note. Grafici vettoriali, tabelle con intestazione ripetuta,
segnalibri per capitolo e "pagina X di Y".

Usa ReportLab (Python puro) e i font di sistema (Arial su Windows); se non li
trova ripiega sui font standard del PDF.
"""
from __future__ import annotations

import os
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urlparse

from reportlab.graphics.charts.doughnut import Doughnut
from reportlab.graphics.shapes import Drawing, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    BaseDocTemplate, CondPageBreak, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph,
    Spacer, Table, TableStyle,
)

from app.config import APP_VERSION, NOME_PROGRAMMA
from app.exporters.dati_report import (
    DIMENSIONI_OBBLIGAZIONARIE, DatiReport, nome_breve as _nome_breve,
)
from app.exporters.celle import senza_cartelle
from app.i18n import N_, tr, tr_testo, trn
from app.utils.formato import accenti, data, data_ora, importo, numero, percentuale

# ------------------------------------------------------------------ stile
BLU = colors.HexColor("#1F3864")
BLU_MEDIO = colors.HexColor("#2563EB")
GRIGIO = colors.HexColor("#5B6475")
GRIGIO_CHIARO = colors.HexColor("#D9DEE7")
RIGA_ALTERNA = colors.HexColor("#F3F6FB")
SFONDO_CARTA = colors.HexColor("#F1F5F9")
PALETTE = ["#2563EB", "#0891B2", "#7C3AED", "#DB2777", "#EA580C", "#16A34A", "#CA8A04",
           "#0D9488", "#DC2626", "#4F46E5", "#65A30D", "#9333EA", "#0284C7", "#C026D3",
           "#059669", "#B45309"]
GRIGIO_ALTRI = "#94A3B8"
LIV_SFONDO = {"ok": "#DCFCE7", "attenzione": "#FEF9C3", "problema": "#FEE2E2"}
LIV_TESTO = {"ok": "#15803D", "attenzione": "#A16207", "problema": "#B91C1C"}
LIV_TITOLO = {"ok": N_("TUTTO IN ORDINE"), "attenzione": N_("DA CONTROLLARE"),
              "problema": N_("PROBLEMI")}
PRIO_SFONDO = {0: "#FEE2E2", 1: "#FFEDD5", 2: "#FEF9C3", 3: "#F1F5F9"}
PRIO_TESTO = {0: "#B91C1C", 1: "#C2410C", 2: "#A16207", 3: "#475569"}

PAGINA = A4
MARGINE = 16 * mm
LARGHEZZA = PAGINA[0] - 2 * MARGINE

_FONT: tuple[str, str, str] | None = None


def _font() -> tuple[str, str, str]:
    """(normale, grassetto, corsivo): font TrueType di sistema, altrimenti Helvetica."""
    global _FONT
    if _FONT is not None:
        return _FONT
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
    cartella = Path(windir) / "Fonts"
    candidati = [
        (cartella / "arial.ttf", cartella / "arialbd.ttf", cartella / "ariali.ttf"),
        (cartella / "segoeui.ttf", cartella / "segoeuib.ttf", cartella / "segoeuii.ttf"),
        (Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
         Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
         Path("/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf")),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
         Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
         Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf")),
    ]
    for normale, grassetto, corsivo in candidati:
        if normale.exists() and grassetto.exists() and corsivo.exists():
            try:
                pdfmetrics.registerFont(TTFont("RptSans", str(normale)))
                pdfmetrics.registerFont(TTFont("RptSans-Bold", str(grassetto)))
                pdfmetrics.registerFont(TTFont("RptSans-Italic", str(corsivo)))
                pdfmetrics.registerFontFamily("RptSans", normal="RptSans", bold="RptSans-Bold",
                                              italic="RptSans-Italic",
                                              boldItalic="RptSans-Bold")
                _FONT = ("RptSans", "RptSans-Bold", "RptSans-Italic")
                return _FONT
            except Exception:                         # font illeggibile: si prova il successivo
                continue
    _FONT = ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique")
    return _FONT


def _pulisci(testo) -> str:
    """Testo sicuro per i Paragraph (e per i font standard, se in uso)."""
    t = senza_cartelle(accenti("" if testo is None else str(testo)))
    if _font()[0] == "Helvetica":
        t = t.encode("cp1252", "replace").decode("cp1252")
    return t


def _x(testo) -> str:
    return escape(_pulisci(testo), quote=False)


def _x_grezzo(testo) -> str:
    """Come _x, senza correggere gli accenti italiani: per i testi delle fonti (titoli
    delle notizie in altre lingue), che restano come li hanno scritti."""
    t = "" if testo is None else str(testo)
    if _font()[0] == "Helvetica":
        t = t.encode("cp1252", "replace").decode("cp1252")
    return escape(t, quote=False)


def _stili() -> dict[str, ParagraphStyle]:
    f, fb, fi = _font()
    base = ParagraphStyle("base", fontName=f, fontSize=9, leading=12.2, textColor=colors.black)
    return {
        "base": base,
        "piccolo": ParagraphStyle("piccolo", parent=base, fontSize=7.6, leading=9.6),
        "piccolo_g": ParagraphStyle("piccolo_g", parent=base, fontSize=7.6, leading=9.6,
                                    textColor=GRIGIO),
        "nota": ParagraphStyle("nota", parent=base, fontName=fi, fontSize=8, leading=10.5,
                               textColor=GRIGIO),
        "titolo": ParagraphStyle("titolo", parent=base, fontName=fb, fontSize=24, leading=28,
                                 textColor=BLU),
        "sottotitolo": ParagraphStyle("sottotitolo", parent=base, fontSize=11, leading=15,
                                      textColor=GRIGIO),
        "h1": ParagraphStyle("h1", parent=base, fontName=fb, fontSize=15, leading=19,
                             textColor=BLU, spaceBefore=2, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=base, fontName=fb, fontSize=10.5, leading=14,
                             textColor=BLU, spaceBefore=8, spaceAfter=3),
        "punto": ParagraphStyle("punto", parent=base, leftIndent=11, bulletIndent=1,
                                spaceAfter=3.5),
        "cella": ParagraphStyle("cella", parent=base, fontSize=7.6, leading=9.4),
        "cella_b": ParagraphStyle("cella_b", parent=base, fontName=fb, fontSize=7.6, leading=9.4),
        "intest": ParagraphStyle("intest", parent=base, fontName=fb, fontSize=7.6, leading=9.2,
                                 textColor=colors.white),
        "kpi_et": ParagraphStyle("kpi_et", parent=base, fontSize=7.6, leading=9.5, textColor=GRIGIO),
        "kpi_val": ParagraphStyle("kpi_val", parent=base, fontName=fb, fontSize=14, leading=17,
                                  textColor=colors.HexColor("#0F172A")),
        "kpi_sotto": ParagraphStyle("kpi_sotto", parent=base, fontSize=7.2, leading=9,
                                    textColor=GRIGIO),
        "banner": ParagraphStyle("banner", parent=base, fontSize=9.6, leading=13),
        "centro": ParagraphStyle("centro", parent=base, alignment=TA_CENTER),
    }


# --------------------------------------------------------------- tabelle
def _tabella(intestazione: list[str], righe: list[list], larghezze: list[float], st,
             *, destra: tuple[int, ...] = (), stili_extra: list | None = None,
             ripeti: bool = True) -> Table:
    f, fb, _ = _font()
    corpo = [[Paragraph(_x(h), st["intest"]) for h in intestazione]]
    for r in righe:
        corpo.append([c if not isinstance(c, str) else Paragraph(_x(c), st["cella"]) for c in r])
    t = Table(corpo, colWidths=larghezze, repeatRows=1 if ripeti else 0)
    stile = [
        ("FONT", (0, 0), (-1, -1), f, 7.6),
        ("BACKGROUND", (0, 0), (-1, 0), BLU),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, RIGA_ALTERNA]),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, GRIGIO_CHIARO),
        ("TOPPADDING", (0, 0), (-1, -1), 2.6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
    ]
    for c in destra:
        stile.append(("ALIGN", (c, 1), (c, -1), "RIGHT"))
    t.setStyle(TableStyle(stile + (stili_extra or [])))
    return t


def _etf_cella(nome: str, isin: str, emittente: str | None, st, grassetto: bool = True) -> Paragraph:
    """Nome dell'ETF su una riga, ISIN ed emittente sotto (senza ripetere l'ISIN)."""
    nome = nome or isin
    sotto = [x for x in ((isin if nome != isin else None),
                         (emittente if emittente and emittente != "-" else None)) if x]
    testo = f"<b>{_x(nome)}</b>" if grassetto else _x(nome)
    if sotto:
        testo += f"<br/><font color='#5B6475'>{_x(' · '.join(sotto))}</font>"
    return Paragraph(testo, st["cella"])


def _num(testo: str, st, grassetto=False) -> Paragraph:
    s = ParagraphStyle("n", parent=st["cella_b" if grassetto else "cella"], alignment=2)
    return Paragraph(_x(testo), s)


# ---------------------------------------------------------------- grafici
def _accorcia(testo: str, larghezza: float, font: str, corpo: float) -> str:
    testo = _pulisci(testo)
    if stringWidth(testo, font, corpo) <= larghezza:
        return testo
    while testo and stringWidth(testo + "…", font, corpo) > larghezza:
        testo = testo[:-1]
    return testo.rstrip() + "…"


def _barre(voci: list[tuple[str, float, float]], valuta: str, *, colore: str = "#2563EB",
           larghezza: float = LARGHEZZA, altezza_riga: float = 13.5,
           fmt=None) -> Drawing:
    """Barre orizzontali: etichetta, barra, "28,44%  39.817 EUR" (come nella finestra)."""
    f, fb, _ = _font()
    corpo = 7.6
    if not voci:
        d = Drawing(larghezza, 20)
        d.add(String(0, 6, _pulisci(tr("Nessun dato")), fontName=f, fontSize=corpo,
                     fillColor=GRIGIO))
        return d
    # barre grigie per "Altri (N)" e "Non classificato", in italiano o tradotti
    grigie = ("altri", "non classificat", tr("Altri").lower(),
              tr_testo("Non classificato").lower())
    etichette = [_pulisci(v[0]) for v in voci]
    lab_w = min(150.0, larghezza * 0.42, max(stringWidth(e, f, corpo) for e in etichette) + 6)
    val_w = 105.0 if fmt is None else 40.0
    x_barra = lab_w + 6
    max_barra = max(20.0, larghezza - x_barra - val_w)
    vmax = max((abs(v[1]) for v in voci), default=1.0) or 1.0
    h = altezza_riga * len(voci) + 4
    d = Drawing(larghezza, h)
    for i, (etichetta, pct, valore) in enumerate(voci):
        y = h - (i + 1) * altezza_riga
        grigio = etichetta.lower().startswith(grigie)
        col = colors.HexColor(GRIGIO_ALTRI if grigio else colore)
        d.add(String(lab_w, y + 3.2, _accorcia(etichetta, lab_w - 2, f, corpo), fontName=f,
                     fontSize=corpo, fillColor=colors.HexColor("#1E293B"), textAnchor="end"))
        w = max(1.2, max_barra * abs(pct) / vmax)
        d.add(Rect(x_barra, y + 1.6, w, altezza_riga - 4.4, fillColor=col, strokeColor=None))
        testo = fmt(pct, valore) if fmt else f"{percentuale(pct, 2)}   {importo(valore, valuta, 0)}"
        d.add(String(x_barra + w + 4, y + 3.2, testo, fontName=f, fontSize=corpo,
                     fillColor=colors.HexColor("#334155")))
    return d


def _ciambella(valori: list[float], diametro: float = 150, *,
               ultimo_grigio: bool = False) -> Drawing:
    d = Drawing(diametro + 10, diametro + 10)
    if not valori or sum(valori) <= 0:
        return d
    c = Doughnut()
    c.x, c.y, c.width, c.height = 5, 5, diametro, diametro
    c.data = valori
    c.labels = None
    c.innerRadiusFraction = 0.55
    c.slices.strokeColor = colors.white
    c.slices.strokeWidth = 1
    for i in range(len(valori)):
        grigio = ultimo_grigio and i == len(valori) - 1
        c.slices[i].fillColor = colors.HexColor(GRIGIO_ALTRI if grigio else PALETTE[i % len(PALETTE)])
    d.add(c)
    return d


#: ETF mostrati uno per uno nel grafico della composizione; gli altri in "Altri"
MAX_LEGENDA_ETF = 14


def _quadratino(colore: str) -> Drawing:
    d = Drawing(8, 8)
    d.add(Rect(0, 0, 7.5, 7.5, fillColor=colors.HexColor(colore), strokeColor=None))
    return d


def _con_altri(voci: list[tuple[str, float, float]], n: int) -> list[tuple[str, float, float]]:
    if len(voci) <= n:
        return voci
    resto = voci[n:]
    return voci[:n] + [(tr("Altri ({n})", n=len(resto)), sum(v[1] for v in resto),
                        sum(v[2] for v in resto))]


# --------------------------------------------------- impaginazione/pagine
class _Documento(BaseDocTemplate):
    """Segnalibri automatici per i titoli dei capitoli (pannello del lettore PDF)."""

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and flowable.style.name == "h1":
            testo = flowable.getPlainText()
            chiave = f"cap{id(flowable)}"
            self.canv.bookmarkPage(chiave)
            self.canv.addOutlineEntry(testo, chiave, level=0, closed=False)


def _crea_canvas(meta: dict):
    class _CanvasNumerato(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._pagine: list[dict] = []

        def showPage(self):                       # noqa: N802 (API ReportLab)
            self._pagine.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            totale = len(self._pagine)
            for stato in self._pagine:
                self.__dict__.update(stato)
                self._cornice(totale)
                super().showPage()
            super().save()

        def _cornice(self, totale: int) -> None:
            f, fb, _ = _font()
            n = self._pageNumber
            w, h = PAGINA
            self.saveState()
            self.setFillColor(GRIGIO)
            self.setFont(f, 7.5)
            if n > 1:
                self.drawString(MARGINE, h - 10 * mm, meta["intestazione"])
                self.drawRightString(w - MARGINE, h - 10 * mm, meta["data"])
                self.setStrokeColor(GRIGIO_CHIARO)
                self.setLineWidth(0.5)
                self.line(MARGINE, h - 11.5 * mm, w - MARGINE, h - 11.5 * mm)
            self.setStrokeColor(GRIGIO_CHIARO)
            self.line(MARGINE, 11.5 * mm, w - MARGINE, 11.5 * mm)
            self.drawString(MARGINE, 8 * mm, meta["piede"])
            self.drawRightString(w - MARGINE, 8 * mm,
                                 _pulisci(tr("Pagina {n} di {totale}", n=n, totale=totale)))
            self.restoreState()

    return _CanvasNumerato


# ---------------------------------------------------------------- sezioni
def _copertina(dati: DatiReport, st) -> list:
    r = dati.res
    v = dati.valuta
    f, fb, _ = _font()
    out = [Paragraph(_x(tr("Analisi del portafoglio")), st["titolo"]), Spacer(1, 2),
           Paragraph(f"{_x(dati.nome_portafoglio)} &nbsp;·&nbsp; "
                     + _x(tr("report del {data} alle {ora}", data=data(dati.generato),
                             ora=f"{dati.generato:%H:%M}")), st["sottotitolo"]),
           Spacer(1, 10)]

    # semaforo
    liv = dati.livello_generale
    if dati.ctl is not None:
        n = len(dati.ctl.etf)
        conta = dati.elenco_avvisi()
        if conta:
            frase = tr("{ok} ETF su {n} hanno dati aggiornati e controllati; avvisi: {elenco} "
                       "(capitolo «{capitolo}»).", ok=dati.ctl.n_ok, n=n,
                       elenco=conta, capitolo=tr("Stato dei dati e avvisi"))
        else:
            frase = tr("{ok} ETF su {n} hanno dati aggiornati e controllati.", ok=dati.ctl.n_ok,
                       n=n)
        titolo = tr(LIV_TITOLO[liv]) if liv in LIV_TITOLO else ""
        testo = f"<b>{_x(titolo)}</b> &nbsp; {_x(frase)}"
    else:
        testo = _x(tr("Stato dei dati non disponibile."))
    banner = Table([[Paragraph(testo, ParagraphStyle("b", parent=st["banner"],
                                                     textColor=colors.HexColor(LIV_TESTO.get(liv, "#000000"))))]],
                   colWidths=[LARGHEZZA])
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(LIV_SFONDO.get(liv, "#F1F5F9"))),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
    out += [banner, Spacer(1, 10)]

    # riquadri con i numeri principali
    quota_an = 100.0 * r.analysed_value / r.portfolio_value if r.portfolio_value else 0.0
    quota_es = 100.0 * r.excluded_value / r.portfolio_value if r.portfolio_value else 0.0
    paesi = dati.paesi_classificati()
    meta = dati.societa_per_meta()
    nd = tr("n.d.")
    date_txt = (f"{data(r.oldest_holdings_date)} - {data(r.newest_holdings_date)}"
                if r.oldest_holdings_date and r.newest_holdings_date else nd)
    riquadri = [
        (tr("Valore del portafoglio"), importo(r.portfolio_value, v),
         trn(len(dati.etf), "{n} ETF", "{n} ETF")),
        (tr("Scomposto nei titoli"), importo(r.analysed_value, v),
         tr("{quota} del totale", quota=percentuale(quota_an, 1))),
        (tr("Escluso"), importo(r.excluded_value, v),
         tr("{quota} del totale", quota=percentuale(quota_es, 1)) if r.excluded_value
         else tr("nessun ETF escluso")),
        (tr("Società diverse"), numero(r.n_companies, 0),
         tr("{n} titoli", n=numero(len(r.securities), 0))),
        (tr("Primo paese"), paesi[0].voce if paesi else nd,
         tr("{quota} del capitale", quota=percentuale(paesi[0].pct_capitale, 1)) if paesi else ""),
        (tr("Prime 10 società"), percentuale(dati.quota_prime(10), 1),
         tr("metà dell'esposizione in {n} società", n=meta) if meta else ""),
        (tr("Copertura paesi / settori"),
         f"{percentuale(r.coverage_country, 1)} / {percentuale(r.coverage_sector, 1)}",
         tr("aziende {copertura}", copertura=percentuale(r.coverage_company, 1))),
        (tr("Date delle posizioni"), date_txt, tr("dalla più vecchia alla più recente")),
    ]
    b = dati.bond
    if b is not None:
        tot = r.portfolio_value
        q_az = 100.0 * dati.valore_azionario / tot if tot else 0.0
        q_ob = 100.0 * b.valore / tot if tot else 0.0
        primo = next((x for x in dati.righe_obbligazioni("paesi")
                      if x.chiave != N_("Non classificato")), None)
        riquadri[3] = (tr("Società diverse (azioni)"), numero(r.n_companies, 0),
                       tr("{n} titoli", n=numero(len(r.securities), 0)))
        riquadri[4] = (tr("Primo paese (azioni)"), paesi[0].voce if paesi else nd,
                       tr("{quota} della parte azionaria",
                          quota=percentuale(paesi[0].pct_parte or 0.0, 1)) if paesi else "")
        riquadri[6] = (tr("Copertura paesi / settori"),
                       f"{percentuale(r.coverage_country, 1)} / {percentuale(r.coverage_sector, 1)}",
                       tr("sulla parte azionaria"))
        riquadri += [
            (tr("Parte azionaria"), importo(dati.valore_azionario, v),
             tr("{quota} del totale", quota=percentuale(q_az, 1))),
            (tr("Parte obbligazionaria"), importo(b.valore, v),
             tr("{quota} del totale, {n} ETF", quota=percentuale(q_ob, 1), n=len(b.etf))),
            (tr("Obbligazioni: primo paese"), primo.voce if primo else nd,
             tr("{quota} delle obbligazioni", quota=percentuale(primo.pct_obbligazioni, 1))
             if primo else ""),
            (tr("Duration media (dichiarata)"),
             tr("{anni} anni", anni=numero(b.duration_media, 1))
             if b.duration_media is not None else nd,
             tr("vita residua {anni} anni", anni=numero(b.vita_residua_media, 1))
             if b.vita_residua_media is not None else ""),
        ]
    celle = []
    for etichetta, valore, sotto in riquadri:
        val_st = st["kpi_val"]
        if stringWidth(_pulisci(valore), fb, 14) > LARGHEZZA / 4 - 14:
            val_st = ParagraphStyle("kv", parent=st["kpi_val"], fontSize=10.5, leading=14)
        celle.append([Paragraph(_x(etichetta), st["kpi_et"]), Paragraph(_x(valore), val_st),
                      Paragraph(_x(sotto), st["kpi_sotto"])])
    righe = [celle[i:i + 4] for i in range(0, len(celle), 4)]
    griglia = Table(righe, colWidths=[LARGHEZZA / 4] * 4)
    griglia.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SFONDO_CARTA),
        ("GRID", (0, 0), (-1, -1), 4, colors.white),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
    out += [griglia, Spacer(1, 12), Paragraph(_x(tr("In sintesi")), st["h2"])]
    for frase in dati.sintesi():
        out.append(Paragraph(_x(frase), st["punto"], bulletText="•"))
    # due grafici piccoli: dove sono e in cosa sono investiti i soldi
    meta_l = (LARGHEZZA - 14) / 2
    paesi_v = [(x.voce, x.pct_capitale, x.esposizione) for x in dati.paesi]
    settori_v = [(x.voce, x.pct_capitale, x.esposizione) for x in dati.settori]
    fmt = (lambda pct, _val: percentuale(pct, 1))
    if paesi_v or settori_v:
        if b is not None:
            tit_p, tit_s = (tr("Paesi principali (parte azionaria)"),
                            tr("Settori principali (parte azionaria)"))
        else:
            tit_p, tit_s = tr("Paesi principali"), tr("Settori principali")
        blocco = Table([[Paragraph(_x(tit_p), st["h2"]), Paragraph(_x(tit_s), st["h2"])],
                        [_barre(_con_altri(paesi_v, 7), v, larghezza=meta_l, fmt=fmt),
                         _barre(_con_altri(settori_v, 7), v, colore="#0891B2", larghezza=meta_l,
                                fmt=fmt)]],
                       colWidths=[meta_l + 14, meta_l])
        blocco.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                    ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        out += [Spacer(1, 4), KeepTogether([blocco])]
    out += [Spacer(1, 8), Paragraph(_x(tr(
        "Come leggere il report: le percentuali sono calcolate sul valore totale del portafoglio "
        "(non riportate a 100%); ogni dato ha la data indicata dall'emittente. Questo documento "
        "descrive il contenuto del portafoglio secondo i dati pubblicati e non è una consulenza "
        "finanziaria.")), st["nota"])]
    return out


def _composizione(dati: DatiReport, st) -> list:
    v = dati.valuta
    out = [Paragraph("1. " + _x(tr("Composizione del portafoglio")), st["h1"]),
           Paragraph(_x(tr("Gli ETF che possiedi, con l'importo inserito e il peso sul totale. "
                           "Gli ETF esclusi non vengono scomposti nei titoli (il motivo è "
                           "indicato).")), st["nota"]),
           Spacer(1, 6)]
    etf = sorted(dati.etf, key=lambda e: -e.importo)
    # Dalla 1.7.0 la legenda mostra i primi 14 ETF e raccoglie gli altri in
    # "Altri": con 45-55 ETF non stava in una pagina e il report non si creava.
    # L'elenco completo e' nella tabella qui sotto, che va a capo pagina.
    principali, resto = etf[:MAX_LEGENDA_ETF], etf[MAX_LEGENDA_ETF:]
    legenda = []
    for i, e in enumerate(principali):
        legenda.append([_quadratino(PALETTE[i % len(PALETTE)]),
                        Paragraph(_x(e.nome), st["piccolo"]),
                        _num(percentuale(e.pct_portafoglio, 1), st)])
    valori = [e.importo for e in principali]
    if resto:
        legenda.append([_quadratino(GRIGIO_ALTRI),
                        Paragraph(_x(tr("Altri {n} ETF (elenco completo nella tabella)",
                                        n=len(resto))), st["piccolo"]),
                        _num(percentuale(sum(e.pct_portafoglio for e in resto), 1), st)])
        valori.append(sum(e.importo for e in resto))
    tl = Table(legenda, colWidths=[12, LARGHEZZA - 190 - 12 - 46, 46])
    tl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 1.2),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2)]))
    blocco = Table([[_ciambella(valori, 160, ultimo_grigio=bool(resto)), tl]],
                   colWidths=[190, LARGHEZZA - 190])
    blocco.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    out += [blocco, Spacer(1, 10)]

    righe, extra = [], []
    for i, e in enumerate(etf, start=1):
        emittente = " · ".join(x for x in (e.emittente if e.emittente != "-" else "",
                                            e.classe) if x)
        righe.append([_etf_cella(e.nome, e.isin, emittente or None, st),
                      _num(importo(e.importo, v), st), _num(percentuale(e.pct_portafoglio, 1), st),
                      data(e.data_dati, tr("n.d.")),
                      e.stato,
                      tr("Sì") if e.incluso else tr("No: {motivo}", motivo=e.motivo_esclusione)])
        extra.append(("BACKGROUND", (4, i), (4, i), colors.HexColor(LIV_SFONDO.get(e.livello, "#F1F5F9"))))
        extra.append(("TEXTCOLOR", (4, i), (4, i), colors.HexColor(LIV_TESTO.get(e.livello, "#000000"))))
    righe.append([Paragraph("<b>" + _x(tr("Totale")) + "</b>", st["cella"]),
                  _num(importo(dati.valore, v), st, True),
                  _num(percentuale(100.0 if dati.valore else 0.0, 1), st, True), "", "", ""])
    out.append(_tabella(["ETF", tr("Importo"), tr("Peso"), tr("Dati al"), tr("Stato dei dati"),
                         tr("Scomposto")],
                        righe, [178, 72, 38, 50, 74, 92], st, destra=(1, 2),
                        stili_extra=extra))
    return out


def _ripartizione(dati: DatiReport, st, numero_cap: int, titolo: str, righe_dati, conf,
                  colore: str, spiegazione: str) -> list:
    v = dati.valuta
    out = [Paragraph(f"{numero_cap}. {_x(titolo)}", st["h1"]),
           Paragraph(_x(spiegazione), st["nota"]), Spacer(1, 6)]
    voci = [(x.voce, x.pct_capitale, x.esposizione) for x in righe_dati]
    out += [_barre(_con_altri(voci, 14), v, colore=colore), Spacer(1, 8)]
    ha_conf = any(x.emittente is not None for x in righe_dati)
    ha_parte = not ha_conf and any(x.pct_parte is not None for x in righe_dati)
    righe = []
    for x in righe_dati[:22]:
        riga = [x.voce, _num(importo(x.esposizione, v), st), _num(percentuale(x.pct_capitale, 2), st),
                _num(percentuale(x.pct_titoli, 2) if x.pct_titoli is not None else "-", st)]
        if ha_parte:
            riga.append(_num(percentuale(x.pct_parte, 2) if x.pct_parte is not None else "-", st))
        if ha_conf:
            riga += [_num(percentuale(x.emittente, 2) if x.emittente is not None else "", st),
                     _num(percentuale(x.programma, 2) if x.programma is not None else "", st),
                     _num(numero(x.differenza, 2, segno=True) if x.differenza is not None else "", st)]
        righe.append(riga)
    if len(righe_dati) > 22:
        resto = righe_dati[22:]
        riga = [trn(len(resto), "Un'altra voce", "Altre {n} voci"),
                _num(importo(sum(x.esposizione for x in resto), v), st),
                _num(percentuale(sum(x.pct_capitale for x in resto), 2), st), ""]
        if ha_parte:
            riga.append(_num(percentuale(sum(x.pct_parte or 0.0 for x in resto), 2), st))
        if ha_conf:
            riga += ["", "", ""]
        righe.append(riga)
    intest = [tr("Voce"), tr("Esposizione"), tr("% del capitale"), tr("% sui soli titoli")]
    larghezze = [274, 90, 70, 70]
    if ha_parte:
        intest.append(tr("% della parte azionaria"))
        larghezze = [214, 90, 70, 70, 60]
    if ha_conf:
        intest += [tr("Emittente (pubblicato)"), tr("Programma (stessi ETF)"),
                   tr("Differenza (punti)")]
        larghezze = [126, 76, 56, 56, 64, 66, 60]
    out.append(_tabella(intest, righe, larghezze, st, destra=tuple(range(1, len(intest)))))
    if conf is not None and getattr(conf, "disponibile", False):
        quando = (" " + tr("(dati dell'emittente al {data})", data=data(conf.data_max))
                  if conf.data_max else "")
        out += [Spacer(1, 4), Paragraph(_x(
            tr("Confronto con quanto pubblicano gli emittenti su {copertura} del capitale{quando}: "
               "scarto massimo {scarto} punti.", copertura=percentuale(conf.copertura, 1),
               quando=quando, scarto=numero(conf.scarto_massimo, 3)) + " "
            + tr("Le colonne Emittente e Programma sono calcolate sugli stessi ETF e sulla stessa "
                 "base (soli titoli di quegli ETF): vanno confrontate fra loro, non con la % del "
                 "capitale.")), st["nota"])]
    return out


def _obbligazioni(dati: DatiReport, st, n: int) -> list:
    """Capitolo della parte obbligazionaria (dalla 1.4.0)."""
    b = dati.bond
    v = dati.valuta
    tot = dati.valore
    quota = 100.0 * b.valore / tot if tot else 0.0
    testo = (tr("Gli ETF obbligazionari valgono {valore} ({quota} del portafoglio); scomposti nei "
                "singoli titoli {scomposto}.", valore=importo(b.valore, v),
                quota=percentuale(quota, 1), scomposto=importo(b.valore_analizzato, v)) + " "
             + tr("% delle obbligazioni: sulle sole obbligazioni, come le calcolano gli emittenti "
                  "(liquidità e derivati di copertura esclusi)."))
    out = [Paragraph(f"{n}. " + _x(tr("Obbligazioni")), st["h1"]),
           Paragraph(_x(testo), st["nota"]), Spacer(1, 6)]
    cifre = dati.cifre_obbligazioni()
    if cifre:
        righe = [[Paragraph(f"<b>{_x(a)}</b>", st["cella"]), Paragraph(_x(t), st["cella"])]
                 for a, t in cifre]
        out += [_tabella([tr("Misura"), tr("Valore e provenienza")], righe,
                         [130, LARGHEZZA - 130], st),
                Spacer(1, 8)]
    fmt = (lambda pct, val: f"{percentuale(pct, 1)}   {importo(val, v, 0)}")
    colori = {"paesi": "#B45309", "categorie": "#0D9488", "scadenze": "#4F46E5",
              "rating": "#16A34A", "valute": "#64748B"}
    for dimensione, titolo, _voce in DIMENSIONI_OBBLIGAZIONARIE:
        righe_dati = dati.righe_obbligazioni(dimensione)
        if not righe_dati:
            continue
        voci = [(x.voce, x.pct_obbligazioni, x.esposizione) for x in righe_dati]
        if dimensione in ("paesi", "categorie", "valute"):
            voci = _con_altri(voci, 12)
        out.append(KeepTogether([Paragraph(_x(tr(titolo)), st["h2"]),
                                 _barre(voci, v, colore=colori[dimensione], fmt=fmt)]))
        out.append(Spacer(1, 4))
    if b.note:
        out.append(Paragraph(_x(" ".join(tr_testo(x) for x in b.note)), st["nota"]))
    nd = tr("n.d.")
    if b.etf:
        out += [CondPageBreak(50 * mm), Paragraph(_x(tr("Gli ETF obbligazionari")), st["h2"])]
        righe = []
        for e in b.etf:
            righe.append([_etf_cella(e.nome, e.isin, None, st, grassetto=False),
                          _num(importo(e.importo, v, 0), st),
                          data(e.data_posizioni, nd),
                          _num(numero(e.vita_residua, 1) if e.vita_residua is not None else nd,
                               st),
                          _num(percentuale(e.cedola_media, 2) if e.cedola_media is not None
                               else nd, st),
                          _num(numero(e.duration, 2) if e.duration is not None else nd, st),
                          _num(percentuale(e.rendimento, 2) if e.rendimento is not None
                               else nd, st)])
        out.append(_tabella(["ETF", tr("Importo"), tr("Posizioni al"), tr("Vita residua (anni)"),
                             tr("Cedola media"), tr("Duration (dichiarata)"),
                             tr("Rendimento (dichiarato)")],
                            righe, [176, 62, 52, 52, 50, 56, 56], st, destra=(1, 3, 4, 5, 6)))
    if b.titoli:
        from app.exporters.excel_export import FOGLIO_TITOLI_OBB, nome_foglio
        out += [CondPageBreak(60 * mm),
                Paragraph(_x(tr("Le 15 obbligazioni maggiori (l'elenco completo è nel file Excel, "
                                "foglio {foglio})", foglio=nome_foglio(FOGLIO_TITOLI_OBB))),
                          st["h2"])]
        from app.analytics.normalization import paese_it
        righe = []
        for t in b.titoli[:15]:
            righe.append([Paragraph(_x(t.nome), st["piccolo"]),
                          tr_testo(paese_it(t.paese)) if t.paese else "-",
                          _num(percentuale(t.cedola, 3) if t.cedola is not None else "-", st),
                          data(t.scadenza, "-"),
                          t.rating or "-", _num(importo(t.esposizione, v, 0), st),
                          _num(percentuale(b.quota_titoli(t.esposizione), 2), st)])
        out.append(_tabella([tr("Obbligazione"), tr("Paese"), tr("Cedola"), tr("Scadenza"),
                             tr("Rating"), tr("Esposizione"), tr("% obblig.")], righe,
                            [170, 80, 44, 52, 40, 64, 54], st, destra=(2, 5, 6)))
    return out


def _societa(dati: DatiReport, st, n: int = 4) -> list:
    r = dati.res
    v = dati.valuta
    meta = dati.societa_per_meta()
    testo = tr("Sommando tutti gli ETF possiedi {n} società diverse.",
               n=numero(r.n_companies, 0)) + " "
    if meta:
        testo += tr("Le prime 10 pesano il {quota} del portafoglio; ne bastano {n} per arrivare a "
                    "metà dell'esposizione verso le società.",
                    quota=percentuale(dati.quota_prime(10), 1), n=numero(meta, 0))
    else:
        testo += tr("Le prime 10 pesano il {quota} del portafoglio.",
                    quota=percentuale(dati.quota_prime(10), 1))
    if dati.ha_obbligazioni:
        testo = tr("Parte azionaria.") + " " + testo
    out = [Paragraph(f"{n}. " + _x(tr("Le società")), st["h1"]),
           Paragraph(_x(testo), st["nota"]), Spacer(1, 6)]
    voci = [(c.name, dati.peso(c.exposure), c.exposure) for c in r.companies[:15]]
    out += [_barre(voci, v, colore="#7C3AED"), Spacer(1, 8)]
    righe = []
    from app.analytics.normalization import paese_it, settore_it
    for i, c in enumerate(r.companies[:30], start=1):
        righe.append([_num(str(i), st), c.name, tr_testo(paese_it(c.country)) or "-",
                      tr_testo(settore_it(c.sector)) or "-", _num(importo(c.exposure, v), st),
                      _num(percentuale(dati.peso(c.exposure), 2), st), _num(str(c.etf_count), st)])
    out.append(_tabella([tr("N."), tr("Società"), tr("Paese"), tr("Settore"), tr("Esposizione"),
                         tr("Peso"), "ETF"], righe,
                        [20, 150, 72, 104, 70, 46, 28], st, destra=(0, 4, 5, 6)))
    from app.exporters.excel_export import FOGLIO_AZIENDE, nome_foglio
    out += [Spacer(1, 4), Paragraph(_x(tr(
        "L'elenco completo di tutte le società è nel file Excel (foglio {foglio}).",
        foglio=nome_foglio(FOGLIO_AZIENDE))), st["nota"])]
    return out


def _sovrapposizioni(dati: DatiReport, st, n: int = 5) -> list:
    v = dati.valuta
    out = [Paragraph(f"{n}. " + _x(tr("Sovrapposizioni fra ETF")), st["h1"]), Paragraph(_x(tr(
        "Quanto contenuto hanno in comune due ETF: per ogni società presente in entrambi si somma "
        "il peso minore. 0% significa niente in comune; valori alti indicano che i due ETF comprano "
        "in buona parte le stesse cose.")), st["nota"]), Spacer(1, 6)]
    coppie = [s for s in dati.sovrapposizioni if s.quota >= 0.5][:12]
    if coppie:
        righe = []
        for s in coppie:
            righe.append([_etf_cella(s.nome_a, s.etf_a, None, st, grassetto=False),
                          _etf_cella(s.nome_b, s.etf_b, None, st, grassetto=False),
                          _num(percentuale(s.quota, 1), st, True), _num(numero(s.societa_comuni, 0), st)])
        out.append(_tabella(["ETF", "ETF", tr("In comune"), tr("Società in comune")], righe,
                            [190, 190, 56, 68], st, destra=(2, 3)))
    else:
        out.append(Paragraph(_x(tr("Gli ETF scomposti non hanno contenuto in comune.")),
                             st["base"]))
    multiple = dati.societa_in_piu_etf(10)
    if multiple:
        out += [Paragraph(_x(tr("Società presenti in più ETF (le 10 maggiori; l'elenco completo è "
                                "nel file Excel)")), st["h2"])]
        righe = []
        for c in multiple:
            per_etf: dict[str, float] = {}
            for x in c.contributions:
                k = _nome_breve(x.etf_name) if x.etf_name else x.etf_isin
                per_etf[k] = per_etf.get(k, 0.0) + x.exposure
            dettaglio = "; ".join(f"{k}: {importo(val, v, 0)}"
                                  for k, val in sorted(per_etf.items(), key=lambda kv: -kv[1]))
            righe.append([c.name, _num(str(c.etf_count), st), _num(importo(c.exposure, v), st),
                          Paragraph(_x(dettaglio), st["piccolo"])])
        out.append(_tabella([tr("Società"), "ETF", tr("Esposizione"), tr("Dettaglio per ETF")],
                            righe, [110, 28, 70, 296], st, destra=(1, 2)))
    return out


def _stato(dati: DatiReport, st, n: int = 6) -> list:
    from app.analytics.controllo import NOMI_PRIORITA
    out = [Paragraph(f"{n}. " + _x(tr("Stato dei dati e avvisi")), st["h1"]), Paragraph(_x(tr(
        "Per ogni ETF: a che data si riferiscono le posizioni pubblicate dall'emittente, quanti "
        "giorni hanno e quando il programma ha controllato la fonte l'ultima volta.")),
        st["nota"]), Spacer(1, 6)]
    if dati.ctl is None:
        return out + [Paragraph(_x(tr("Stato dei dati non disponibile.")), st["base"])]
    nd = tr("n.d.")
    righe, extra = [], []
    for i, s in enumerate(dati.ctl.etf, start=1):
        righe.append([_etf_cella(s.nome, s.isin, s.emittente, st),
                      data(s.data_dati, nd),
                      _num(tr("{n} gg", n=s.eta_giorni) if s.eta_giorni is not None else nd, st),
                      tr("mensile") if s.cadenza == "monthly" else tr("giornaliera"),
                      data_ora(s.ultimo_controllo, tr("mai")),
                      tr_testo(s.etichetta)])
        extra.append(("BACKGROUND", (5, i), (5, i), colors.HexColor(LIV_SFONDO[s.livello.value])))
        extra.append(("TEXTCOLOR", (5, i), (5, i), colors.HexColor(LIV_TESTO[s.livello.value])))
    out.append(_tabella(["ETF", tr("Dati al"), tr("Età"), tr("Pubblicazione"),
                         tr("Ultimo controllo"), tr("Stato")],
                        righe, [186, 50, 34, 64, 72, 98], st, destra=(2,), stili_extra=extra))
    out += [CondPageBreak(60 * mm), Paragraph(_x(tr("Avvisi, dal più grave")), st["h2"])]
    if not dati.ctl.avvisi:
        return out + [Paragraph(_x(tr("Nessun avviso: è tutto in ordine.")), st["base"])]
    righe, extra = [], []
    for i, a in enumerate(dati.ctl.avvisi, start=1):
        p = int(a.priorita)
        righe.append([Paragraph(f"<b>{_x(tr_testo(NOMI_PRIORITA[a.priorita]))}</b>",
                                ParagraphStyle("g", parent=st["cella"],
                                               textColor=colors.HexColor(PRIO_TESTO[p]))),
                      Paragraph(f"<b>{_x(tr_testo(a.titolo))}</b><br/>{_x(tr_testo(a.dettaglio))}"
                                # dalla 1.10.0: titoli delle notizie, come li ha scritti la fonte
                                + (f"<br/><i>{_x_grezzo(a.citazione)}</i>"
                                   if getattr(a, "citazione", "") else ""),
                                st["cella"]),
                      Paragraph(_x(tr_testo(a.azione)), st["cella"])])
        extra.append(("BACKGROUND", (0, i), (0, i), colors.HexColor(PRIO_SFONDO[p])))
    out.append(_tabella([tr("Gravità"), tr("Avviso"), tr("Cosa fare")], righe, [50, 280, 174], st,
                        stili_extra=extra + [("VALIGN", (0, 1), (-1, -1), "TOP")]))
    return out


def _fonti(dati: DatiReport, st, n: int = 7) -> list:
    out = [Paragraph(f"{n}. " + _x(tr("Fonti e note")), st["h1"]), Paragraph(_x(tr(
        "Ogni numero viene dal file delle posizioni pubblicato dall'emittente dell'ETF. I link "
        "portano alla fonte usata.")), st["nota"]), Spacer(1, 6)]
    nd = tr("n.d.")
    righe = []
    for e in dati.etf:
        if e.fonte_url.startswith("http"):
            dominio = urlparse(e.fonte_url).netloc or e.fonte_url
            fonte = Paragraph(f"<a href=\"{escape(e.fonte_url)}\" color=\"#2563EB\">"
                              f"{_x(dominio)}</a><br/>{_x(e.metodo)}", st["piccolo"])
        else:
            fonte = Paragraph(_x(e.metodo or tr("nessuna fonte automatica")), st["piccolo"])
        righe.append([_etf_cella(e.nome, e.isin, None, st, grassetto=False), e.emittente,
                      data(e.data_dati, nd),
                      _num(numero(e.n_titoli, 0), st), fonte])
    out.append(_tabella(["ETF", tr("Emittente"), tr("Posizioni al"), tr("Titoli"), tr("Fonte")],
                        righe, [160, 72, 50, 36, 186], st, destra=(3,)))
    # (titolo in grassetto, testo): i due pezzi si traducono separatamente
    note = [
        (tr("Look-through."), tr(
            "Ogni ETF è scomposto nei titoli che contiene; le quote di tutti gli ETF vengono "
            "sommate. Una società presente in più ETF compare una sola volta, con la somma.")),
        (tr("Percentuali."), tr(
            "Sono calcolate sul valore totale del portafoglio e non riportate a 100%: liquidità, "
            "derivati, parti non classificate ed ETF esclusi restano visibili.")),
        (tr("ETF esclusi."), tr(
            "Gli ETF a replica sintetica o ibrida pubblicano un paniere che non descrive "
            "l'esposizione reale: per prudenza il loro importo non viene scomposto.")),
        (tr("Date."), tr(
            "Ogni emittente pubblica con il proprio ritmo (giornaliero o mensile): le posizioni "
            "possono avere date diverse, sempre indicate.")),
        (tr("Paese e settore."), tr(
            "Sono quelli dichiarati dagli emittenti; dove mancano sono ripresi da quanto altri "
            "emittenti dichiarano per lo stesso titolo (abbinamento per ISIN). Nulla viene "
            "stimato.")),
        (tr("ETF obbligazionari."), tr(
            "Sono separati dagli azionari secondo la classe dichiarata dall'emittente: paesi, "
            "settori, società e sovrapposizioni riguardano la parte azionaria, il capitolo "
            "«{capitolo}» la parte obbligazionaria. Duration e rendimento sono quelli dichiarati "
            "dagli emittenti, pesati per l'importo; vita residua e cedola media sono calcolate "
            "dalle scadenze e dalle cedole dei titoli, sempre con la copertura.",
            capitolo=tr("Obbligazioni"))),
        (tr("Dettaglio completo."), tr(
            "Tutte le società, i titoli e le singole posizioni sono nel file Excel prodotto con "
            "«{comando}».", comando=tr("Esporta in CSV e XLSX"))),
        (tr("Avvertenza."), tr(
            "Questo report descrive il contenuto del portafoglio secondo i dati pubblicati dagli "
            "emittenti. Non è una consulenza finanziaria né una raccomandazione.")),
    ]
    out += [Paragraph(_x(tr("Note per la lettura")), st["h2"])]
    for titolo, testo in note:
        out.append(Paragraph(f"<b>{_x(titolo)}</b> {_x(testo)}", st["punto"], bulletText="•"))
    return out


def _righe_notizie(righe, st) -> Table:
    """Tabella dell'appendice: data, fonte (con la lingua), titolo con il link, cosa cita."""
    from app.notizie.fonti import LINGUE
    rosso = PRIO_TESTO[0]
    corpo = []
    for r in righe:
        lingua = LINGUE.get(r.lingua)
        fonte = _x_grezzo(r.fonte)
        if lingua:
            fonte += f"<br/><font color='#5B6475'>{_x(tr(lingua))}</font>"
        titolo = _x_grezzo(r.titolo)
        if (r.link or "").startswith(("http://", "https://")):
            titolo = f"<a href=\"{escape(r.link)}\" color=\"#2563EB\">{titolo}</a>"
        riguarda = _x_grezzo(r.riguarda)
        if r.chiusura:
            riguarda += f"<br/><font color='{rosso}'><b>{_x(tr('chiusura o fusione?'))}</b></font>"
        corpo.append([data(r.data.astimezone() if r.data else None),
                      Paragraph(fonte, st["piccolo"]), Paragraph(titolo, st["cella"]),
                      Paragraph(riguarda, st["cella"])])
    return _tabella([tr("Data"), tr("Fonte"), tr("Notizia"), tr("Riguarda")], corpo,
                    [50, 100, 254, 100], st, stili_extra=[("VALIGN", (0, 1), (-1, -1), "TOP")])


def _notizie(dati: DatiReport, st) -> list:
    """Dalla 1.10.0: appendice con le notizie sul portafoglio, dall'archivio locale delle
    notizie (nessuna richiesta in rete per il report)."""
    nr = dati.notizie
    finestra = tr("Notizie ETF")
    out = [Paragraph(_x(tr("Appendice: notizie sul portafoglio")), st["h1"]), Paragraph(_x(tr(
        "Notizie delle fonti della finestra «{finestra}» che citano un ETF del portafoglio "
        "(ultimi {giorni_etf} giorni) o la società che lo gestisce (ultimi {giorni_emittenti} "
        "giorni). Le fonti sono state lette l'ultima volta il {data}.", finestra=finestra,
        giorni_etf=nr.giorni_etf, giorni_emittenti=nr.giorni_emittenti,
        data=data_ora(nr.lette_il.astimezone() if nr.lette_il else None, tr("n.d.")))) + " "
        + _x(tr("I titoli sono quelli pubblicati dalle fonti, nella loro lingua; il link porta "
                "all'articolo. Il programma non verifica il contenuto delle notizie.")),
        st["nota"]), Spacer(1, 6)]
    sezioni = (
        (tr("Notizie che citano i tuoi ETF"), nr.sugli_etf, nr.altre_etf,
         tr("Nessuna notizia degli ultimi {giorni} giorni cita i tuoi ETF.",
            giorni=nr.giorni_etf)),
        (tr("Notizie che citano i loro emittenti"), nr.sugli_emittenti, nr.altre_emittenti,
         tr("Nessuna notizia degli ultimi {giorni} giorni cita gli emittenti dei tuoi ETF.",
            giorni=nr.giorni_emittenti)),
    )
    for titolo, righe, altre, vuoto in sezioni:
        out.append(Paragraph(_x(titolo), st["h2"]))
        if not righe:
            out.append(Paragraph(_x(vuoto), st["base"]))
            continue
        out.append(_righe_notizie(righe, st))
        if altre:
            out.append(Paragraph(_x(trn(
                altre, "Un'altra notizia più vecchia non è mostrata: è nella finestra «{finestra}».",
                "Altre {n} notizie più vecchie non sono mostrate: sono nella finestra «{finestra}».",
                finestra=finestra)), st["nota"]))
        if any(r.chiusura for r in righe):
            out.append(Paragraph(_x(tr(
                "«{segno}»: la notizia parla di chiusura, liquidazione o fusione e cita l'ETF. Può "
                "riguardare un altro fondo citato nello stesso articolo: verifica sul sito "
                "dell'emittente.", segno=tr("chiusura o fusione?"))), st["nota"]))
    return out


def _aree_costi(dati: DatiReport, st, n: int) -> list:
    """Dalla 1.5.0: aree e mercati, costi, fattori, obiettivi in un capitolo."""
    from app.analytics.costi import frase_costi
    v = dati.valuta
    r = dati.res
    base = r.equity_base
    out = [Paragraph(f"{n}. " + _x(tr("Aree, costi e obiettivi")), st["h1"])]
    if dati.aree:
        testo = tr("Paesi delle aziende raggruppati per area geografica e per tipo di mercato "
                   "(classificazione MSCI in vigore).")
        if dati.ha_obbligazioni:
            testo = tr("Parte azionaria.") + " " + testo
        out += [Paragraph(_x(tr("Aree geografiche e mercati")), st["h2"]),
                Paragraph(_x(testo), st["nota"]), Spacer(1, 4)]
        resto = [(tr_testo(e), 100 * x / base if base else 0.0, x)
                 for e, x in (dati.aree_resto or [])]
        out.append(_barre([(tr_testo(a.etichetta), a.pct_di(base), a.esposizione)
                           for a in dati.aree] + resto, v, colore="#2563EB"))
        if dati.mercati:
            out += [Spacer(1, 6), _barre([(tr_testo(a.etichetta), a.pct_di(base), a.esposizione)
                                          for a in dati.mercati] + resto, v, colore="#0891B2")]
        if resto:
            out.append(Paragraph(_x(tr("Liquidità, derivati ed ETF non analizzati non hanno un "
                                       "paese: sono mostrati a parte, non attribuiti a un'area.")),
                                 st["nota"]))
    c = dati.costi
    if c is not None:
        out += [Paragraph(_x(tr("Costi dei fondi (TER)")), st["h2"]),
                Paragraph(_x(tr_testo(frase_costi(c))) + " " + _x(tr(
                    "Il TER è già compreso nel valore della quota; non comprende broker, imposte "
                    "e costi di compravendita.")), st["nota"]),
                Spacer(1, 4)]
        righe = [[_etf_cella(x.nome, x.isin, None, st, grassetto=False),
                  _num(importo(x.importo, v), st),
                  _num(tr("non pubblicato") if x.ter is None else percentuale(x.ter, 3), st),
                  _num("-" if x.costo_annuo is None else importo(x.costo_annuo, v), st),
                  Paragraph(_x(tr_testo(x.fonte)), st["piccolo"])] for x in c.voci]
        out.append(_tabella(["ETF", tr("Importo"), "TER", tr("Costo annuo"), tr("Fonte del TER")],
                            righe, [180, 72, 56, 66, 130], st, destra=(1, 2, 3)))
    f = dati.fattori
    if f is not None and f.etf:
        tot = f.totale_azionario
        out += [Paragraph(_x(tr("Dimensione e stile delle aziende")), st["h2"]), Paragraph(_x(tr(
            "Dal nome dell'indice replicato, come lo dichiara l'emittente, secondo il regolamento "
            "pubblico del fornitore dell'indice.")), st["nota"]), Spacer(1, 4),
            _barre([(tr_testo(d.etichetta), d.pct_di(tot), d.valore) for d in f.dimensioni], v,
                   colore="#7C3AED"), Spacer(1, 6),
            _barre([(tr_testo(d.etichetta), d.pct_di(tot), d.valore) for d in f.stili], v,
                   colore="#DB2777")]
        for val in f.valutazioni:
            pezzi = []
            if val.pe is not None:
                pezzi.append(tr("P/E {valore} (copertura {copertura})", valore=numero(val.pe, 1),
                                copertura=percentuale(f.copertura(val.valore_coperto_pe), 0)))
            if val.pb is not None:
                pezzi.append(tr("P/B {valore} (copertura {copertura})", valore=numero(val.pb, 2),
                                copertura=percentuale(f.copertura(val.valore_coperto_pb), 0)))
            if pezzi:
                out.append(Paragraph(_x(tr("Valutazione, P/E {tipo}: {valori} - media armonica "
                                           "ponderata.", tipo=tr_testo(val.tipo),
                                           valori=", ".join(pezzi))), st["base"]))
    e = dati.obiettivi
    if dati.ha_obiettivi:
        out += [Paragraph(_x(tr("Rispetto agli obiettivi")), st["h2"]), Paragraph(_x(
            tr("Obiettivi scelti dall'utente; tolleranza {tolleranza} punti.",
               tolleranza=numero(e.tolleranza, 1)) + " "
            + tr("Solo descrittivo: non è un consiglio di investimento.")), st["nota"]),
            Spacer(1, 4)]
        for conf in e.confronti:
            righe = []
            for x in conf.voci:
                eur = x.euro_per_obiettivo
                righe.append([tr_testo(x.etichetta), _num(percentuale(x.pct_attuale, 1), st),
                              _num("" if x.pct_obiettivo is None else percentuale(x.pct_obiettivo, 1), st),
                              _num("" if x.scostamento is None else numero(x.scostamento, 1, segno=True),
                                   st, x.fuori_tolleranza(e.tolleranza)),
                              _num("" if eur is None else
                                   (("+" if eur > 0 else "-") + importo(abs(eur), v, 0)), st)])
            out += [Paragraph(_x(tr_testo(conf.titolo)), st["base"]),
                    _tabella([tr("Voce"), tr("Attuale"), tr("Obiettivo"), tr("Scostamento (punti)"),
                              tr("Per tornare all'obiettivo")], righe, [190, 60, 60, 90, 104], st,
                             destra=(1, 2, 3, 4)), Spacer(1, 6)]
    return out


# ------------------------------------------------------------------ main
def genera_report_pdf(dati: DatiReport, out_path: str | Path) -> Path:
    """Scrive il report e restituisce il percorso del file."""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    st = _stili()
    tmp = out.with_name(out.name + ".tmp")
    doc = _Documento(str(tmp), pagesize=PAGINA, leftMargin=MARGINE, rightMargin=MARGINE,
                     topMargin=16 * mm, bottomMargin=16 * mm,
                     title=tr("Analisi del portafoglio - {nome}", nome=dati.nome_portafoglio),
                     author=f"{NOME_PROGRAMMA} {APP_VERSION}",
                     subject=tr("Analisi look-through del portafoglio di ETF"),
                     creator=f"{NOME_PROGRAMMA} {APP_VERSION}")
    cornice = Frame(MARGINE, 16 * mm, LARGHEZZA, PAGINA[1] - 32 * mm, id="corpo",
                    leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate(id="pagina", frames=[cornice])])
    storia: list = []
    storia += _copertina(dati, st)
    storia += [PageBreak()] + _composizione(dati, st)
    parte = (tr("Parte azionaria: gli ETF obbligazionari sono nel capitolo «{capitolo}».",
                capitolo=tr("Obbligazioni")) + " " if dati.ha_obbligazioni else "")
    storia += [PageBreak()] + _ripartizione(
        dati, st, 2, tr("Paesi"), dati.paesi, dati.conf_paesi, "#2563EB",
        parte + tr("Dove sono le società in cui investi, secondo le posizioni effettive degli ETF "
                   "(non il domicilio del fondo). % del capitale: sull'intero portafoglio. % sui "
                   "soli titoli: come la calcolano gli emittenti."))
    storia += [PageBreak()] + _ripartizione(
        dati, st, 3, tr("Settori"), dati.settori, dati.conf_settori, "#0891B2",
        parte + tr("Settori secondo la classificazione GICS. «{voce}» è la parte per cui la "
                   "fonte non dichiara nulla.", voce=tr_testo("Non classificato")))
    n = 4
    if dati.ha_obbligazioni:
        storia += [PageBreak()] + _obbligazioni(dati, st, n)
        n += 1
    storia += [PageBreak()] + _societa(dati, st, n)
    storia += [PageBreak()] + _sovrapposizioni(dati, st, n + 1)
    n += 2
    # dalla 1.5.0: aree, costi, fattori, obiettivi
    if (dati.aree or (dati.costi is not None and dati.costi.ter_medio is not None)
            or dati.ha_obiettivi):
        storia += [PageBreak()] + _aree_costi(dati, st, n)
        n += 1
    storia += [PageBreak()] + _stato(dati, st, n)
    storia += [PageBreak()] + _fonti(dati, st, n + 1)
    # dalla 1.10.0: appendice con le notizie (solo se le fonti sono state lette almeno una volta)
    if getattr(dati, "notizie", None) is not None:
        storia += [PageBreak()] + _notizie(dati, st)
    meta = {"intestazione": _pulisci(tr("Analisi del portafoglio - {nome}",
                                        nome=dati.nome_portafoglio)),
            "data": data_ora(dati.generato),
            "piede": f"{NOME_PROGRAMMA} {APP_VERSION}"}
    # Dalla 1.7.0 il file temporaneo non resta accanto al report se qualcosa
    # va storto (per esempio il PDF di prima e' aperto in un visualizzatore).
    try:
        doc.build(storia, canvasmaker=_crea_canvas(meta))
        os.replace(tmp, out)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return out
