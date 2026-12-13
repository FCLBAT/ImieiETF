"""La guida 1.5.0 (riscritta da capo) corrisponde al programma.

Ogni prova legge il codice sorgente o le costanti del programma e controlla che
la guida dica la stessa cosa: nomi dei pulsanti e delle schede, colonne,
riquadri, scorciatoie, valori iniziali delle impostazioni, soglie, fogli Excel e
file CSV. Se un giorno cambia il programma e non la guida (o viceversa), queste
prove falliscono.

In fondo le prove dei comportamenti descritti dalla guida e sistemati durante la
riscrittura (copie del simulatore, file .xls nell'import manuale, pausa per sito,
quote su un ETF gia' presente, ricerca nella guida, "Applica" del simulatore).
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import re
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

RADICE = Path(__file__).resolve().parents[2]
GUIDA = RADICE / "resources" / "guida" / "guida.html"
FIX = RADICE / "tests" / "fixtures"


def _sorgente(rel: str) -> str:
    return (RADICE / rel).read_text(encoding="utf-8")


def _norm(t: str) -> str:
    """Testo confrontabile: accenti come apostrofi, spazi semplici, niente tag."""
    t = re.sub(r"<[^>]+>", " ", t)
    for a, b in (("à", "a'"), ("è", "e'"), ("é", "e'"), ("ì", "i'"), ("ò", "o'"), ("ù", "u'"),
                 ("&amp;", "&"), ("&gt;", ">"), ("&lt;", "<"), ("«", '"'), ("»", '"')):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t)


class _Guida(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = GUIDA.read_text(encoding="utf-8")
        cls.testo = _norm(cls.html)

    def capitolo(self, ancora: str) -> str:
        """Testo (normalizzato) del capitolo con id=ancora, fino al capitolo seguente."""
        i = self.html.index(f'<h2 id="{ancora}">')
        j = self.html.find("<h2 ", i + 10)
        return _norm(self.html[i:j if j > 0 else None])

    def assertNelTesto(self, frase: str, dove: str | None = None):
        testo = self.testo if dove is None else dove
        self.assertTrue(_norm(frase) in testo, frase)


class TestStruttura(_Guida):
    def test_indice_a_parti_coincide_con_i_capitoli(self):
        capitoli = re.findall(r'<h2 id="([^"]+)">(\d+)\. ', self.html)
        self.assertGreaterEqual(len(capitoli), 37)
        self.assertEqual([int(n) for _i, n in capitoli], list(range(1, len(capitoli) + 1)))
        indice = self.html[self.html.index('<h2 id="indice">'):self.html.index("<!-- fine indice -->")]
        self.assertEqual(re.findall(r'href="#([^"]+)"', indice), [i for i, _n in capitoli])
        numero = {i: int(n) for i, n in capitoli}
        for anc, n in re.findall(r'href="#([^"]+)">(\d+)\. ', indice):
            self.assertEqual(numero[anc], int(n), anc)
        # sette parti, nell'ordine dell'indice
        parti = re.findall(r"<b>([A-G])\. [A-Z ]+</b></span>", self.html)
        self.assertEqual(parti, list("ABCDEFG"))

    def test_rimandi_capitolo_n_giusti(self):
        capitoli = dict(re.findall(r'<h2 id="([^"]+)">(\d+)\. ', self.html))
        sezioni = {"fonti-e-ripiego": "aggiornare", "aree": "paesi", "mappa": "paesi",
                   "faq-amundi": "faq",
                   # 1.12.0: sezioni del capitolo 2
                   "lingua-avvio": "installazione", "licenze": "installazione"}
        for anc, cap in sezioni.items():                 # ogni sezione sta in quel capitolo
            i = self.html.index(f'<h2 id="{cap}">')
            self.assertIn(f'id="{anc}"', self.html[i:self.html.find("<h2 ", i + 10)], anc)
        for anc, n in re.findall(r'href="#([^"]+)">capitolo (\d+)</a>', self.html):
            cap = capitoli.get(anc) or capitoli[sezioni[anc]]
            self.assertEqual(cap, n, anc)

    def test_ogni_immagine_esiste_ed_e_nel_programma(self):
        immagini = re.findall(r'<img[^>]+src="([^"]+)"', self.html)
        self.assertGreaterEqual(len(immagini), 34)
        for src in immagini:
            self.assertTrue((GUIDA.parent / src).exists(), src)
        # e ogni immagine della cartella e' usata (nessun file dimenticato)
        usate = {Path(s).name for s in immagini}
        for f in (GUIDA.parent / "img").glob("*.png"):
            self.assertIn(f.name, usate, f.name)

    def test_le_immagini_vengono_dal_generatore(self):
        gen = _sorgente("tools/genera_immagini_guida.py")
        for src in re.findall(r'<img[^>]+src="img/([^"]+)\.png"', self.html):
            if src == "report_pdf":            # rasterizzata dal PDF, fuori dal generatore
                continue
            self.assertTrue(f'"{src}.png"' in gen or f'"{src}"' in gen
                            or src.startswith("scheda_"), src)

    def test_qtextbrowser_compatibile(self):
        # niente costrutti che il visualizzatore della guida non mostra
        for vietato in ("<details", "<summary", "display:flex", "display: flex", "<script",
                        "position:", "<svg"):
            self.assertNotIn(vietato, self.html)


class TestPulsantiSchedeColonne(_Guida):
    def test_ogni_pulsante_con_il_suo_tasto(self):
        src = _sorgente("app/gui/main_window.py")
        tasti = {"Del": "Canc", "Ctrl+Shift+Del": "Ctrl+Maiusc+Canc"}
        tabella = self.capitolo("barra")
        scorciatoie = self.capitolo("tasti")
        # dalla 1.9.0 i testi sono dentro tr("...")
        for nome, corpo in re.findall(r'act\((?:tr\()?"([^"]+)"\)?,(.*?)\)\n', src, re.S):
            self.assertNelTesto(f"{nome}", tabella)
            m = re.search(r'"((?:Ctrl|F\d|Del)[^"]*)"\s*$', corpo.strip())
            if m:
                tasto = tasti.get(m.group(1), m.group(1).replace("Shift", "Maiusc"))
                riga = re.search(re.escape(_norm(nome)) + r" (\S+)", tabella)
                self.assertIsNotNone(riga, nome)
                self.assertEqual(riga.group(1), tasto, nome)
                self.assertIn(tasto, scorciatoie, nome)

    def test_ogni_scheda_e_sotto_scheda(self):
        for rel in ("app/gui/main_window.py", "app/gui/schede_150.py", "app/gui/schede_160.py",
                    "app/gui/scheda_etf_dialog.py"):
            for titolo in re.findall(r'addTab\([\w.]+, (?:tr\()?"([^"]+)"\)', _sorgente(rel)):
                self.assertNelTesto(titolo)
        # sotto-schede con titolo calcolato
        for t in ("Tipi di investimento", "Aree geografiche (azioni)", "Singoli ETF",
                  "ETF obbligazionari", "Tipo di emittente", "Scadenze", "Rating", "Valute"):
            self.assertNelTesto(t)

    def test_tutti_i_riquadri_della_dashboard(self):
        src = _sorgente("app/gui/main_window.py")
        blocco = src[src.index("titles = ["):src.index("for i, (k, t) in enumerate(titles)")]
        titoli = re.findall(r'\("\w+", (?:tr\()?"([^"]+)"\)', blocco)
        self.assertEqual(len(titoli), 18)
        dashboard = self.html[self.html.index('<h2 id="dashboard">'):self.html.index('<h2 id="avvisi">')]
        etichette = set()
        for cella in re.findall(r"<tr><td>(.*?)</td>", dashboard):
            parti = _norm(cella).strip().split(" / ")
            primo = parti[0].split()[0]
            etichette.add(parti[0])
            etichette.update(f"{primo} {p}" for p in parti[1:])
        for t in titoli:
            self.assertIn(_norm(t.split(" (")[0]), {e.split(" (")[0] for e in etichette}, t)

    def test_colonne_della_tabella_portafoglio(self):
        src = _sorgente("app/gui/main_window.py")
        blocco = src[src.index("self.pf_model = ObjectTableModel(["):src.index("self.pf_model.set_row_color")]
        colonne = re.findall(r'Column\((?:tr\()?"([^"]+)"', blocco)
        self.assertEqual(len(colonne), 16)          # dalla 1.6.0: Ticker, Replica, Composizione, Qualita'
        cap = self.capitolo("portafoglio")
        for c in colonne:
            self.assertIn(_norm(c), cap, c)
        stati = re.findall(r'FetchStatus\.\w+: (?:N_\()?"([^"]+)"', src)
        for s in stati + ["Dalla cache locale", "da aggiornare"]:
            self.assertIn(_norm(s), cap, s)

    def test_testi_delle_finestre(self):
        casi = {
            "app/gui/dialogs.py": ["Cerca nella guida", "Precedente", "Successivo", "Indietro",
                                   "Torna all'indice", "Mostra l'ETF nel portafoglio",
                                   "Le cifre senza «q» sono", "Riga delle intestazioni",
                                   "Imposta manualmente la data delle holdings", "Scegli file...",
                                   "Conserva l'ultimo file originale scaricato"],
            "app/gui/simulatore_dialog.py": ["Aggiungi", "Togli selezionato",
                                             "Ripristina com'è oggi", "Simula",
                                             "Applica al portafoglio...", "Simulato"],
            "app/gui/importa_broker_dialog.py": ["Scegli file...", "Riga di intestazione",
                                                 "Numeri scritti con", "Importo di ogni ETF",
                                                 "Nel portafoglio", "Seleziona tutto",
                                                 "dal controvalore del file (euro)",
                                                 "dalle quote x NAV ufficiale (si aggiorna da solo)",
                                                 "sostituisci tutto il portafoglio (con copia di sicurezza)"],
            "app/gui/obiettivi_dialog.py": ["Usa questi obiettivi", "Riempi con la situazione di oggi",
                                            "Togli tutti gli obiettivi", "Tolleranza"],
            "app/gui/schede_150.py": ["Imposta obiettivi...", "Nuovo versamento da ripartire (EUR)",
                                      "Calcola", "Parte azionaria (paese delle aziende)",
                                      "Parte obbligazionaria (paese degli emittenti)",
                                      "Composizione precedente", "Dal versamento",
                                      "Per tornare all'obiettivo", "Scostamento (punti)"],
            # dalla 1.11.0 la spunta «Aggiornamento automatico ogni 24 ore» e «Aggiorna
            # indici ora» non si mostrano (nessun emittente ha più tabelle automatiche)
            "app/gui/main_window.py": ["Copia URL della fonte", "Apri cartella file scaricati",
                                       "Mostra i grafici",
                                       "Cerca nel portafoglio", "Apri il file Excel",
                                       "Apri il report", "Apri la cartella"],
            "app/gui/scheda_etf_dialog.py": ["Apri la pagina dell'emittente",
                                             "Dati da altri emittenti"],
        }
        testo = self.testo.lower()
        for rel, frasi in casi.items():
            src = _sorgente(rel)
            for f in frasi:
                self.assertIn(f.split(" (")[0].rstrip("."), src, (rel, f))
                self.assertTrue(_norm(f.rstrip(".")).lower() in testo, (rel, f))
        # la spunta del controllo all'avvio, parola per parola
        src = _sorgente("app/gui/main_window.py")
        m = re.search(r'QCheckBox\((?:tr\()?"(All\'avvio[^"]+)"\s*"([^"]+)"\)', src)
        self.assertNelTesto(m.group(1) + m.group(2))

    def test_filtri_degli_avvisi(self):
        src = _sorgente("app/gui/dialogs.py")
        blocco = src[src.index("_FILTRI = ["):src.index("def __init__", src.index("_FILTRI = ["))]
        filtri = re.findall(r'\((?:N_\()?"([^"]+)"\)?, (?:None|\{)', blocco)
        self.assertEqual(len(filtri), 6)
        cap = self.capitolo("avvisi").lower()
        for testo in filtri:
            self.assertIn(testo.lower(), cap, testo)


class TestValoriEdescrizioni(_Guida):
    def test_impostazioni_con_i_valori_iniziali(self):
        from app.config import Settings
        s = Settings()
        cap = self.capitolo("impostazioni")
        src = _sorgente("app/gui/dialogs.py")
        src = src[src.index("class SettingsDialog"):src.index("class ProviderMatrixDialog")]
        etichette = re.findall(r'f\.addRow\((?:tr\()?"([^"]+):"\)?, self\.\w+\)', src)
        self.assertEqual(len(etichette), 9)          # 1.8.0: + Formato CSV; 1.9.0: + Lingua
        # 1.8.0: la spunta delle notizie, parola per parola
        self.assertIn(_norm("Con «Aggiorna dati» leggi anche le notizie ETF"), cap)
        for etichetta in etichette:
            if "Fonti mensili" in etichetta:
                continue
            self.assertIn(_norm(etichetta), cap, etichetta)
        self.assertIn("Fonti mensili (Vanguard) - verde fino a / giallo fino a", cap)
        f = s.freshness
        self.assertIn(f"({f.green_max_days} giorni)", cap)
        self.assertIn(f"({f.yellow_max_days} giorni)", cap)
        self.assertIn(f"({f.monthly_green_max_days} e {f.monthly_yellow_max_days} giorni)", cap)
        self.assertIn(f"({int(s.http_timeout)} secondi)", cap)
        self.assertIn(f"({s.http_retries})", cap)
        self.assertIn(f"({int(s.rate_limit_per_host)} secondo)", cap)
        self.assertTrue(s.keep_raw_files)
        self.assertIn("(attivo)", cap)

    def test_stati_soglie_e_ore(self):
        from app.analytics.controllo import CONTROLLO_MAX_ORE, ETICHETTE
        from app.config import Settings
        f = Settings().freshness
        cap = self.capitolo("stati")
        for e in ETICHETTE.values():
            self.assertIn(_norm(e), cap, e)
        self.assertIn(f"fino a {f.green_max_days} giorni", cap)
        self.assertIn(f"fra {f.green_max_days + 1} e {f.yellow_max_days} giorni", cap)
        self.assertIn(f"fra {f.monthly_green_max_days + 1} e {f.monthly_yellow_max_days}", cap)
        self.assertIn(f"fino a {f.monthly_green_max_days} giorni", cap)
        self.assertIn(f"ultime {int(CONTROLLO_MAX_ORE)} ore", cap)

    def test_avvisi_tutti_con_la_gravita_giusta(self):
        from app.analytics.controllo import CATEGORIE, NOMI_PRIORITA
        cap = self.capitolo("avvisi")
        for n in NOMI_PRIORITA.values():
            self.assertIn(n, cap)
        for c in set(CATEGORIE.values()):
            self.assertIn(_norm(c), cap, c)
        from app.analytics.controllo import Priorita
        src = _sorgente("app/analytics/controllo.py")
        tabella = cap[cap.index("Tutti gli avvisi"):]
        # la gravita' di ciascun tipo, letta dal codice, e' quella scritta nella guida
        for tipo in ("non_supportato", "errore", "non_raggiunta", "escluso", "copertura",
                     "ricostruiti", "somma_pesi", "mensile", "versione", "in_ritardo",
                     "da_ricontrollare", "data_ignota"):
            m = re.search(r'"' + tipo + r'"[^)]*?Priorita\.(\w+)', src, re.S)
            self.assertIsNotNone(m, tipo)
            grav = NOMI_PRIORITA[getattr(Priorita, m.group(1))]
            self.assertTrue(re.search(re.escape(_norm(CATEGORIE[tipo])) + " " + grav
                                      + r"(?: o \w+)? ", tabella), (tipo, grav))
        self.assertIn("sotto il 97% o sopra il 103%", cap)
        self.assertIn("Oltre 5 punti", cap)

    def test_costanti_del_programma_citate(self):
        from app.analytics.obiettivi import TOLLERANZA_PREDEFINITA
        from app.analytics.valutazione import GIORNI_MASSIMI_CAMBIO, GIORNI_MASSIMI_NAV
        from app.database.store import GIORNI_CONSERVAZIONE, Store
        from app.emittente.profilo import ORE_VALIDITA, ORE_VALIDITA_NAV
        from app.service import AppService
        quote = self.capitolo("quote")
        self.assertNelTesto(f"più di {GIORNI_MASSIMI_NAV} giorni", quote)
        self.assertNelTesto(f"dei {GIORNI_MASSIMI_CAMBIO} giorni precedenti", quote)
        auto = self.capitolo("automatico")
        self.assertNelTesto(f"più di {int(AppService.ORE_CONTROLLO_AVVIO)} ore", auto)
        self.assertNelTesto(f"da {GIORNI_CONSERVAZIONE} giorni", auto)
        self.assertNelTesto(f"le {AppService.COPIE_MASSIME} più recenti", auto)
        self.assertNelTesto(f"vecchia di {AppService.GIORNI_COPIE} giorni", auto)
        self.assertNelTesto(f"{Store.GIORNI_STORICO} giorni", auto)
        self.assertNelTesto(f"per {Store.GIORNI_STORICO} giorni", self.capitolo("variazioni"))
        agg = self.capitolo("aggiornare")
        self.assertNelTesto(f"più di {int(ORE_VALIDITA)} ore", agg)
        self.assertNelTesto(f"più di {int(ORE_VALIDITA_NAV)} ore", agg)
        self.assertNelTesto(f"({int(TOLLERANZA_PREDEFINITA)} punti", self.capitolo("obiettivi"))
        righe = re.search(r"RIGHE_INIZIALI = (\d+)", _sorgente("app/gui/main_window.py")).group(1)
        self.assertNelTesto(f"({righe} righe)", self.capitolo("portafoglio"))
        # il registro: 1 MB + 1 copia = 2 MB
        self.assertIn("maxBytes=1_000_000, backupCount=1", _sorgente("app/service.py"))
        self.assertIn("non supera 2 MB", auto)

    def test_obbligazioni_aree_mappa_fattori(self):
        from app.analytics.aree import AREE, MERCATI
        from app.analytics.fattori import STILE_MERCATO
        from app.analytics.normalization import CATEGORIE_OBBLIGAZIONARIE, FASCE_SCADENZA, RATING_CLASSI
        soglie = re.search(r"SOGLIE = \[([^\]]+)\]", _sorgente("app/gui/mappa.py")).group(1)
        ob = self.capitolo("obbligazioni")
        for _lo, _hi, et in FASCE_SCADENZA:
            self.assertIn(_norm(et.replace(" anni", "")).lower().split()[0], ob.lower(), et)
        self.assertIn(", ".join(RATING_CLASSI), ob)
        for v in CATEGORIE_OBBLIGAZIONARIE.values():
            parola = _norm(v).split(" - ")[-1].split(" (")[0].lower()
            self.assertIn(parola, ob.lower(), v)
        pa = self.capitolo("paesi")
        for a in AREE:
            self.assertIn(_norm(a).replace(" (escluso Giappone)", " escluso il Giappone"), pa, a)
        for m in MERCATI:
            self.assertIn(m.split()[-1] if "frontiera" not in m else "di frontiera e altri", pa, m)
        self.assertIn("fino a 0,5%, 0,5-2%, 2-5%, 5-15%, oltre 15%", pa)
        self.assertEqual(soglie, "0.5, 2.0, 5.0, 15.0")
        self.assertIn("Mercato (pesi per capitalizzazione)".split(" (")[0].lower(),
                      self.capitolo("costi").lower())
        self.assertTrue(STILE_MERCATO.startswith("Mercato"))
        self.assertIn("ottobre 2026", pa)
        from app.analytics.aree import FONTE_MERCATI
        self.assertIn("ottobre 2026", FONTE_MERCATI)

    def test_tipi_di_p_e_come_nel_programma(self):
        from app.emittente.profilo import TIPO_PE_ATTESO, TIPO_PE_INDICE, TIPO_PE_STORICO
        cap = self.capitolo("costi")
        for tipo in (TIPO_PE_STORICO, TIPO_PE_ATTESO, TIPO_PE_INDICE,
                     "non indicato dall'emittente"):
            self.assertNelTesto(tipo, cap)

    def test_fogli_excel_e_file_csv(self):
        src = _sorgente("app/exporters/excel_export.py")
        from app.exporters.excel_export import NOMI_FOGLI
        self.assertNotIn('create_sheet("', src)       # 1.9.0: nomi tradotti con nome_foglio()
        cap = self.capitolo("esportare")
        for f in NOMI_FOGLI:
            self.assertIn(_norm(f), cap, f)
        from app.exporters import csv_export
        for f in csv_export.CSV_FILES + csv_export.CSV_OBBLIGAZIONI + csv_export.CSV_150:
            self.assertIn(f, cap, f)
        for f in ("controllo.csv", "dati_emittente.csv", "LEGGIMI_export.txt"):
            self.assertIn(f, cap)
            self.assertIn(f, _sorgente("app/exporters/csv_export.py") + _sorgente("app/service.py"))

    def test_capitoli_del_report(self):
        src = _sorgente("app/exporters/pdf_report.py")
        titoli = re.findall(r'Paragraph\(f?"(?:\{\w+\}|\d)\. "\s*\+\s*_x\(tr\("([^"]+)"\)\)', src)
        cap = self.capitolo("report")
        self.assertEqual(len(titoli), 7)
        for t in titoli:
            self.assertIn(_norm(t), cap, t)
        self.assertIn("Report portafoglio AAAA-MM-GG.pdf", cap)
        self.assertIn('tr("Report portafoglio {data}.pdf"', _sorgente("app/gui/main_window.py"))

    def test_fonti_verificate_e_emittenti(self):
        from app.providers.registry import VERIFICATION_MATRIX
        cap = self.capitolo("emittenti") + self.capitolo("verificate")
        for r in VERIFICATION_MATRIX:
            nome = r.provider.split(" /")[0].split(" (")[0].replace(" ETF", "")
            nome = {"iShares": "iShares", "Amundi": "Amundi", "Xtrackers": "Xtrackers",
                    "SPDR": "SPDR", "Fidelity International": "Fidelity",
                    "UBS": "UBS", "HSBC Asset Management": "HSBC",
                    "J.P. Morgan Asset Management": "J.P. Morgan"}.get(nome, nome)
            self.assertIn(nome, cap, r.provider)
        # Vanguard e' l'unico mensile, come nel codice
        from app.config import PUBLICATION_CADENCE
        self.assertEqual(PUBLICATION_CADENCE, {"Vanguard": "monthly"})
        self.assertIn("Vanguard una volta al mese", self.capitolo("concetti"))


class TestFrasiRichieste(_Guida):
    """Frasi chieste dalle prove delle versioni precedenti, raccolte qui."""

    def test_frasi(self):
        from app.config import APP_VERSION
        for f in (f"Versione {APP_VERSION}.", "Avvio rapido", "Pulizia automatica", "30 giorni",
                  "ultima versione", "doppio clic", "Il programma non contiene i tuoi dati",
                  "robots.txt", "non stima mai", "media armonica", "solo descrittivo",
                  "Applica al portafoglio", "getProductsData", "Report mensile",
                  "ultimi tre mesi", "ultimo report valido", "Aggiornamento non completato",
                  "L'analisi non cambia"):
            self.assertNelTesto(f)
        self.assertIn("img/divisore.png", self.html)
        self.assertIn("p.img { line-height: 100%; }", self.html)


class TestGuida1120(_Guida):
    """1.12.0: scelta della lingua all'apertura, licenze, edizione del Microsoft Store,
    segnalazioni e avviso sui marchi, con i testi esatti del programma."""

    def sezione(self, ancora: str) -> str:
        """Testo (normalizzato) della sezione <h3 id=ancora>, fino al titolo seguente."""
        i = self.html.index(f'<h3 id="{ancora}">')
        fine = [k for k in (self.html.find("<h3", i + 5), self.html.find("<h2 ", i)) if k > 0]
        return _norm(self.html[i:min(fine)])

    def test_novita_della_1_12_0_sotto_la_1_13_0(self):
        # dalla 1.13.0 la voce della 1.12.0 è la seconda del riquadro, sotto quella
        # della 1.13.0 (tests/unit/test_versione_1_13_0_guide.py)
        i = self.html.index('<td class="box" bgcolor="#ecfdf5">')
        riquadro = _norm(self.html[i:self.html.index("</td>", i)])
        inizio = riquadro.index("Novita' della 1.12.0 (07/12/2026).")
        self.assertLess(riquadro.index("Novita' della 1.13.0 (08/12/2026)."), inizio)
        nuova = riquadro[inizio:riquadro.index("Novita' della 1.11.0")]
        for frase in ("lingua", "Mostra questa scelta a ogni avvio", "Licenze", "8 MB",
                      "Microsoft Store", "icona"):
            self.assertIn(frase, nuova, frase)

    def test_scelta_della_lingua_all_apertura(self):
        from app.gui import lingua_dialog as L
        from app.i18n import LINGUE
        sez = self.sezione("lingua-avvio")
        self.assertIn('src="img/scelta_lingua.png"', self.html)
        # i testi della finestra, parola per parola
        for testo in (L.TESTO_CASELLA, L.TESTO_CONFERMA, L.INVITI["it"], *LINGUE.values()):
            self.assertIn(_norm(testo), sez, testo)
        for frase in ("prima volta", "una volta sola", "installatore", "doppio clic", "Invio",
                      "Esc", "non registra la scelta", "senza riavviare",
                      "ricompare alla prossima"):
            self.assertIn(_norm(frase), sez, frase)
        # la casella delle Impostazioni, parola per parola, nel capitolo delle Impostazioni
        src = _sorgente("app/gui/dialogs.py")
        m = re.search(r'self\.chiedi_lingua = QCheckBox\(tr\("([^"]+)"\)\)', src)
        self.assertIsNotNone(m)
        impostazioni = self.capitolo("impostazioni")
        self.assertIn(_norm(m.group(1)), impostazioni)
        self.assertIn(_norm(L.TESTO_CASELLA), impostazioni)
        self.assertIn("Riavvia adesso", impostazioni)        # il cambio da qui vuole il riavvio
        # chi aggiorna: la 1.12.0 chiede la lingua una volta
        self.assertNelTesto("alla prima apertura chiede solo la lingua, una volta",
                            self.capitolo("installazione"))

    def test_licenze(self):
        from app.gui import licenze_dialog as D
        sez = self.sezione("licenze")
        self.assertIn('box.addButton(tr("Licenze")', _sorgente("app/gui/licenze_dialog.py"))
        self.assertIn("pulsante Licenze", sez)
        self.assertIn(_norm("Aiuto > Informazioni sul programma"), sez)
        for nome in D.DOCUMENTI_PRINCIPALI + (D.CARTELLA_LICENZE,):
            self.assertIn(nome, sez, nome)
        # accanto al programma installato, con i nomi che usa l'installatore
        iss = _sorgente("installer/ImieiETF.iss")
        self.assertIn('DestName: "LICENSE.txt"', iss)
        self.assertIn('Source: "..\\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"', iss)
        self.assertIn('DestDir: "{app}\\licenze"', iss)
        for nome in ("LICENSE.txt", "THIRD_PARTY_NOTICES.txt"):
            self.assertIn(nome, sez, nome)
        self.assertIn("in inglese", sez)
        # la finestra principale (Aiuto > Informazioni sul programma) rimanda qui
        i = self.html.index('<h2 id="finestra">')
        self.assertIn('<a href="#licenze">', self.html[i:self.html.index("<h2 ", i + 10)])

    def test_edizione_del_microsoft_store(self):
        from app.config import APP_NAME, ensure_dirs
        dati = self.capitolo("dati")
        # al condizionale: l'edizione dello Store non è ancora pubblicata
        self.assertIn("Se installi il programma dal Microsoft Store", dati)
        self.assertIn('"LocalCache" / APP_NAME', _sorgente("app/config.py"))
        self.assertIn("LocalCache\\" + APP_NAME, dati)
        # «risali di due cartelle»: il pulsante apre <dati>\cache\raw
        self.assertIn('ensure_dirs()["raw"]', _sorgente("app/gui/main_window.py"))
        self.assertIn('tr("Apri cartella file scaricati")', _sorgente("app/gui/main_window.py"))
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ,
                                                                 {"ETFPA_DATA_DIR": d}):
            cartelle = ensure_dirs()
            self.assertEqual(cartelle["raw"].parent.parent, cartelle["base"])
        for frase in ("Fonti dati", "Apri cartella file scaricati", "risali di due cartelle",
                      "impostazioni.ini", "Documenti", "senza chiedere",
                      "non condividono dati"):
            self.assertIn(_norm(frase), dati, frase)
        # le finestre «Salva» usano cartella_salvataggi, «Carica portafoglio» la cartella portfolios
        self.assertIn("cartella_salvataggi(", _sorgente("app/gui/catalogo_dialog.py"))
        self.assertIn('str(ensure_dirs()["portfolios"])', _sorgente("app/gui/main_window.py"))
        self.assertIn("Documenti", self.capitolo("salvare"))
        self.assertIn("senza chiedere", self.capitolo("installazione"))

    def test_segnalare_un_problema(self):
        faq = self.capitolo("faq")
        # la versione: finestra delle informazioni e barra di stato (in basso a destra)
        self.assertIn(_norm("Aiuto > Informazioni sul programma"), faq)
        self.assertIn("in basso a destra", faq)
        self.assertIn("self.status.addPermanentWidget(self.build_label)",
                      _sorgente("app/gui/main_window.py"))
        # il registro: il nome del file è quello di app/service.py, e non si allega intero
        self.assertIn('logs / "app.log"', _sorgente("app/service.py"))
        for frase in ("app.log", "ISIN", "account di Windows", "non allegarlo per intero",
                      "righe dell'errore"):
            self.assertIn(_norm(frase), faq, frase)
        self.assertNotIn("allegalo a una segnalazione", self.testo)
        self.assertIn("account di Windows", self.capitolo("dati"))
        # come CONTRIBUTING.md
        self.assertIn("*Aiuto > Informazioni sul programma*", _sorgente("CONTRIBUTING.md"))

    def test_aggiornamenti_marchi_e_cose_non_piu_vere(self):
        self.assertIn("Il programma non si aggiorna da solo", self.capitolo("installazione"))
        limiti = self.capitolo("limiti")
        self.assertIn(_norm("ImieiETF è un progetto indipendente: non è affiliato, "
                            "sponsorizzato né approvato dagli emittenti dei fondi"), limiti)
        self.assertIn("marchi dei rispettivi titolari", limiti)
        # file tolti dal progetto e cartella che non fa parte di ciò che si scarica
        for tolto in ("AVVIA_PROGRAMMA", "AGGIORNA_FIXTURE", "Documentazione"):
            self.assertNotIn(tolto, self.html)
        # l'icona della guida nel menu Start, con il nome che le dà l'installatore
        # (1.13.0: il programma si chiama ImieiETF, il file dell'installatore ImieiETF.iss)
        iss = _sorgente("installer/ImieiETF.iss")
        self.assertIn('#define AppNome "ImieiETF"', iss)
        self.assertIn("it.NomeGuida=Guida", iss)
        self.assertIn("{#AppNome} - {cm:NomeGuida}", iss)
        self.assertIn("ImieiETF - Guida", self.testo)


class TestGuida1140(_Guida):
    """1.14.0: avviso di versione nuova e «Segnala un problema», con i testi esatti del
    programma (le cinque guide: tests/unit/test_versione_1_14_0_guide.py)."""

    #: testi dell'interfaccia (decisione D5) che la guida riporta parola per parola
    TESTI = ("Controlla aggiornamenti…", "Segnala un problema…", "Segnala un problema",
             "Controlla una volta al giorno se c'è una versione nuova",
             "Il programma chiede a GitHub solo il numero dell'ultima versione: "
             "non invia nessun dato.",
             "Versione nuova disponibile", "Apri la pagina di download", "Non ora",
             "Salta questa versione",
             "Non è stato possibile controllare se c'è una versione nuova. Riprova più tardi.",
             "In questa edizione gli aggiornamenti arrivano dal Microsoft Store.",
             "Prima di inviare controlla il testo: la segnalazione è pubblica.")

    def test_testi_del_programma_nella_guida(self):
        # i sorgenti del programma, con le stringhe spezzate su più righe riunite
        sorgenti = re.sub(r'"\s*\n\s*"', "", "".join(
            p.read_text(encoding="utf-8") for p in sorted((RADICE / "app").rglob("*.py"))))
        for testo in self.TESTI:
            self.assertIn(testo, sorgenti, testo)
            self.assertNelTesto(testo)

    def test_dove_la_guida_ne_parla(self):
        installazione = self.capitolo("installazione")
        # il programma avvisa, ma non si aggiorna da solo
        self.assertIn("Il programma non si aggiorna da solo", installazione)
        self.assertNelTesto("Il programma non scarica e non installa nulla da solo", installazione)
        for pulsante in ("Apri la pagina di download", "Non ora", "Salta questa versione"):
            self.assertNelTesto(pulsante, installazione)
        self.assertNelTesto("Controlla una volta al giorno se c'è una versione nuova",
                            self.capitolo("impostazioni"))
        avvisi = self.capitolo("avvisi")
        for frase in ("Segnala un problema", "pubblica", "account GitHub", "Report a vulnerability",
                      "ultimi dati salvati", "Import manuale"):
            self.assertNelTesto(frase, avvisi)
        dati = self.capitolo("dati")
        for frase in ("GitHub", "numero dell'ultima versione", "Modalità offline",
                      "Microsoft Store"):
            self.assertNelTesto(frase, dati)


class TestGuideDecisioniAutore(unittest.TestCase):
    """1.12.0, decisioni dell'autore, in tutte e cinque le guide: licenza MIT al posto della
    GPL (i componenti di altri autori restano con le loro licenze), aiuto dell'intelligenza
    artificiale dichiarato con la frase stabilita, nome visibile del programma nei titoli
    (dalla 1.13.0 ImieiETF), esempi che non mostrano mai l'elenco di un portafoglio vero."""

    GUIDE = {"it": GUIDA, **{lingua: GUIDA.parent / f"guida_{lingua}.html"
                             for lingua in ("en", "fr", "de", "es")}}
    #: la licenza del programma, nella forma breve di ogni lingua
    LICENZA = {
        "it": "software libero a codice aperto con licenza MIT, senza alcuna garanzia",
        "en": "free and open-source software under the MIT License, without any warranty",
        "fr": "logiciel libre et open source sous licence MIT, sans aucune garantie",
        "de": "freie Open-Source-Software unter der MIT-Lizenz, ohne jede Gewährleistung",
        "es": "software libre y de código abierto con licencia MIT, sin ninguna garantía",
    }
    #: italiano e inglese: le frasi decise dall'autore, parola per parola;
    #: francese, tedesco e spagnolo: la loro traduzione fedele
    FRASI_IA = {
        "it": "Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
              "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici "
              "prima di essere pubblicata.",
        "en": "This program is developed with the help of an artificial intelligence (AI) "
              "assistant. Every version is tested by the author and by the automated tests "
              "before it is published.",
        "fr": "Ce programme est développé avec l'aide d'un assistant d'intelligence "
              "artificielle (IA). Chaque version est testée par l'auteur et par les tests "
              "automatiques avant d'être publiée.",
        "de": "Dieses Programm wird mithilfe eines Assistenten für künstliche Intelligenz (KI) "
              "entwickelt. Jede Version wird vor der Veröffentlichung vom Autor und durch die "
              "automatischen Tests geprüft.",
        "es": "Este programa se desarrolla con la ayuda de un asistente de inteligencia "
              "artificial (IA). Cada versión es probada por el autor y por las pruebas "
              "automáticas antes de publicarse.",
    }

    @staticmethod
    def _testo(pezzo: str) -> str:
        """Testo semplice: niente tag, entità sciolte (&nbsp; compreso), spazi semplici."""
        import html
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", pezzo)))

    def _guide(self):
        for lingua, percorso in self.GUIDE.items():
            yield lingua, percorso.read_text(encoding="utf-8")

    def _sezione_licenze(self, pagina: str) -> str:
        i = pagina.index('<h3 id="licenze">')
        return self._testo(pagina[i:pagina.index("<h2 ", i)])

    def test_licenza_mit_e_componenti_con_le_loro_licenze(self):
        for lingua, pagina in self._guide():
            with self.subTest(lingua=lingua):
                sez = self._sezione_licenze(pagina)
                self.assertIn(self.LICENZA[lingua], sez)
                # la GPL non è più la licenza del programma; Qt e PySide6 restano LGPL v3
                self.assertIsNone(re.search(r"(?<!L)GPL", pagina))
                for nome in ("LGPL", "Qt", "PySide6", "Python", "THIRD_PARTY_NOTICES.txt",
                             "LICENSE.txt", "licenze"):
                    self.assertIn(nome, sez, nome)
                # con la MIT il permesso aggiuntivo per xlrd e Visual C++ non serve più
                self.assertNotIn("xlrd", pagina)

    def test_aiuto_dell_intelligenza_artificiale_dichiarato(self):
        for lingua, pagina in self._guide():
            with self.subTest(lingua=lingua):
                self.assertIn(self.FRASI_IA[lingua], self._sezione_licenze(pagina))

    def test_nome_del_programma_nei_titoli(self):
        # il nome visibile sta in un punto solo del programma; le guide, che si aprono
        # anche con il browser, lo ripetono e devono restare uguali
        from app import config
        nome = getattr(config, "NOME_PROGRAMMA", None)
        if nome is None:
            nome = re.search(r'#define AppNome "([^"]+)"',
                             _sorgente("installer/ImieiETF.iss")).group(1)
        for lingua, pagina in self._guide():
            with self.subTest(lingua=lingua):
                titolo = re.search(r"<title>([^<]+)</title>", pagina).group(1)
                h1 = re.search(r"<h1>([^<]+)</h1>", pagina).group(1)
                self.assertTrue(titolo.endswith(" - " + nome), titolo)
                self.assertTrue(h1.startswith(nome + " - "), h1)
                # il nome tecnico (APP_NAME, non cambia) resta solo nei nomi di file e
                # cartelle: la cartella dei dati, la chiave del registro e, dalla 1.13.0,
                # il vecchio ETFPortfolioAnalyzer.exe che chi aggiorna può cancellare
                for x in re.finditer("ETFPortfolioAnalyzer", pagina):
                    self.assertTrue(pagina[x.end()] in "_." or pagina[x.start() - 1] == "\\",
                                    pagina[x.start() - 40:x.end() + 10])

    def test_esempi_senza_un_portafoglio_vero(self):
        """Pochi ISIN negli esempi, e gli ETF sono tutti del portafoglio dimostrativo
        (ETF molto diffusi e importi tondi); l'altro è l'azione dell'esempio sui CSV."""
        import json
        demo = {p["isin"] for p in
                json.loads(_sorgente("tools/portafoglio_dimostrativo.json"))["positions"]}
        for lingua, pagina in self._guide():
            with self.subTest(lingua=lingua):
                isin = set(re.findall(r"\b[A-Z]{2}[A-Z0-9]{9}\d\b", pagina))
                self.assertLessEqual(len(isin), 3, sorted(isin))
                self.assertLessEqual(isin - {"US0378331005"}, demo, sorted(isin))


# ------------------------------------------------------------ comportamenti
class TestComportamentiDescritti(unittest.TestCase):
    def test_copie_del_simulatore_pulite_come_quelle_di_rimuovi_tutti(self):
        from app.service import AppService
        with tempfile.TemporaryDirectory() as d:
            vecchio = os.environ.get("ETFPA_DATA_DIR")
            os.environ["ETFPA_DATA_DIR"] = d
            try:
                from app.config import ensure_dirs
                cartella = ensure_dirs()["portfolios"]
                for k in range(5):
                    (cartella / f"portafoglio prima della simulazione 2026-10-2{k} 10.00.00.json"
                     ).write_text("{}")
                    (cartella / f"portafoglio prima della rimozione 2026-10-2{k} 10.00.00.json"
                     ).write_text("{}")
                vecchia = cartella / "portafoglio prima della simulazione 2026-09-01 10.00.00.json"
                vecchia.write_text("{}")
                t = time.time() - 40 * 86400
                os.utime(vecchia, (t, t))
                svc = AppService.__new__(AppService)
                self.assertEqual(svc.pulisci_copie_rimozione(), 2 + 3)
                self.assertEqual(len(list(cartella.glob("portafoglio prima della simulazione*"))), 3)
                self.assertEqual(len(list(cartella.glob("portafoglio prima della rimozione*"))), 3)
                self.assertFalse(vecchia.exists())
            finally:
                if vecchio is None:
                    os.environ.pop("ETFPA_DATA_DIR", None)
                else:
                    os.environ["ETFPA_DATA_DIR"] = vecchio

    def test_import_manuale_legge_xls_con_la_data(self):
        from datetime import date
        from app.providers.manual import ManualProvider, read_table
        righe, formato = read_table(FIX / "hsbc_holdings_IE00B4X9L533.xls")
        self.assertEqual(formato, "xls")
        snap = ManualProvider.import_file("IE00B4X9L533", FIX / "hsbc_holdings_IE00B4X9L533.xls")
        self.assertEqual(snap.n_holdings, 1311)
        self.assertAlmostEqual(sum(h.weight for h in snap.holdings), 100.0, places=2)
        self.assertEqual(snap.holdings_date, date(2026, 10, 23))
        self.assertEqual(snap.holdings[0].security_isin, "US0378331005")

    def test_import_manuale_legge_tabella_html(self):
        from app.providers.manual import ManualProvider
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "posizioni.xls"
            p.write_text("<html><body><table><tr><td>As of</td><td>27/10/2026</td></tr>"
                         "<tr><th>Name</th><th>ISIN</th><th>Weight (%)</th></tr>"
                         "<tr><td>Apple Inc</td><td>US0378331005</td><td>60,5</td></tr>"
                         "<tr><td>Microsoft Corp</td><td>US5949181045</td><td>39,5</td></tr>"
                         "</table></body></html>", encoding="utf-8")
            snap = ManualProvider.import_file("IE00B4L5Y983", p)
        self.assertEqual(snap.n_holdings, 2)
        self.assertAlmostEqual(sum(h.weight for h in snap.holdings), 100.0)

    def test_apri_la_pagina_dell_emittente_solo_con_una_pagina_vera(self):
        from app.analytics.scheda_etf import apribile_nel_browser, costruisci_scheda, e_pagina_web
        from app.emittente.profilo import ProfiloETF
        from app.models.core import ETFMetadata
        from app.providers import amundi, hsbc, jpmorgan, ubs, vanguard, xtrackers
        for servizio in (amundi.API_URL, jpmorgan.PRODUCT_DATA_URL, xtrackers.META_API,
                         ubs.GRAPHQL_URL, vanguard.GRAPHQL_URL, hsbc.HOLDINGS_URL):
            self.assertFalse(e_pagina_web(servizio), servizio)
        self.assertFalse(apribile_nel_browser(amundi.API_URL))
        self.assertFalse(apribile_nel_browser(ubs.GRAPHQL_URL))
        self.assertTrue(apribile_nel_browser(jpmorgan.PRODUCT_DATA_URL))
        pagina = hsbc.PAGINA_FONDO.format(isin="ie00b4x9l533")
        self.assertTrue(e_pagina_web(pagina))
        s = costruisci_scheda("LU1681043599", importo=1000.0,
                              meta=ETFMetadata(isin="LU1681043599", name="Amundi"),
                              profilo=ProfiloETF(isin="LU1681043599", fonte_url=amundi.API_URL))
        self.assertIsNone(s.pagina_web)
        s = costruisci_scheda("IE00B4X9L533", importo=1000.0,
                              meta=ETFMetadata(isin="IE00B4X9L533", name="HSBC",
                                               product_page_url=pagina))
        self.assertEqual(s.pagina_web, pagina)

    def test_nome_dell_indice_senza_marcature_html(self):
        # visto nell'immagine della guida (Costi e fattori > Valutazione): SPDR scrive
        # il marchio registrato con <sup>, e la tabella mostrava i tag
        from app.emittente.profilo import da_pagina_spdr, nome_pulito
        self.assertEqual(nome_pulito("S&P 500<sup>®</sup> Index"), "S&P 500® Index")
        self.assertEqual(nome_pulito("MSCI World"), "MSCI World")
        html = ('<script>var x = {"index-name":{"label":"Index","value":'
                '"S&P 500<sup>®</sup> Index"}};</script>')
        prof = da_pagina_spdr(html, "IE00BH4GPZ28", "https://www.ssga.com/x")
        if prof.indice is not None:          # dipende dal formato interno della pagina
            self.assertNotIn("<", prof.indice)

    def test_pausa_del_sito_resta_la_piu_lunga(self):
        from app.networking.http import RateLimiter
        lim = RateLimiter(1.0)
        lim.set_host_interval("www.assetmanagement.hsbc.co.uk", 2.0)
        self.assertEqual(lim.interval_for("www.assetmanagement.hsbc.co.uk"), 2.0)
        lim.min_interval = 5.0              # Impostazioni cambiate a programma aperto
        self.assertEqual(lim.interval_for("www.assetmanagement.hsbc.co.uk"), 5.0)
        self.assertEqual(lim.interval_for("altro.example"), 5.0)

    def test_quote_su_etf_gia_presente_non_azzerano_l_importo(self):
        from app.models.core import Portfolio, PortfolioPosition
        from app.service import AppService
        svc = AppService.__new__(AppService)
        svc.portfolio = Portfolio([PortfolioPosition("IE00B4L5Y983", 9000.0)])
        svc.last_result = None
        svc.add_position("IE00B4L5Y983", 0.0, quote=100.0)
        p = svc.portfolio.positions[0]
        self.assertEqual((p.amount, p.quote), (9000.0, 100.0))
        svc.add_position("IE00B4L5Y983", 8000.0)          # di nuovo in euro: quote tolte
        self.assertEqual((p.amount, p.quote), (8000.0, None))


# ------------------------------------------------------------ interfaccia
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    QT = True
except Exception:                                      # pragma: no cover
    QT = False


@unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
class TestFinestraGuida(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_ricerca_con_invio_va_avanti(self):
        from app.gui.dialogs import GuidaDialog
        d = GuidaDialog()
        d.show()
        QApplication.processEvents()
        d.cerca.setFocus()
        d.cerca.setText("Rimuovi tutti")
        QTest.keyClick(d.cerca, Qt.Key.Key_Return)
        primo = d.browser.textCursor().selectionStart()
        self.assertTrue(d.browser.textCursor().hasSelection())
        QTest.keyClick(d.cerca, Qt.Key.Key_Return)
        secondo = d.browser.textCursor().selectionStart()
        self.assertGreater(secondo, primo)          # Invio = occorrenza successiva
        self.assertTrue(d.trova(indietro=True))
        self.assertEqual(d.browser.textCursor().selectionStart(), primo)
        d.cerca.setText("parolachenoncesiste")
        self.assertFalse(d.trova())
        self.assertEqual(d.esito_ricerca.text(), "non trovato")
        self.assertTrue(d.isVisible())               # Invio non chiude la guida
        d.close()

    def test_indietro_dopo_un_collegamento(self):
        from PySide6.QtCore import QUrl
        from app.gui.dialogs import GuidaDialog
        d = GuidaDialog()
        self.assertFalse(d.btn_indietro.isEnabled())
        d.browser.setSource(QUrl(d.browser.source().toString() + "#tasti"))
        QApplication.processEvents()
        self.assertTrue(d.btn_indietro.isEnabled())
        d.close()

    def test_guida_nuova_si_apre_una_volta_dopo_l_aggiornamento(self):
        from app.gui.dialogs import EDIZIONE_GUIDA
        from app.config import APP_VERSION
        self.assertEqual(EDIZIONE_GUIDA, APP_VERSION)
        self.assertIn(f'guida_vista_{{EDIZIONE_GUIDA}}', _sorgente("app/gui/main_window.py"))


if QT:
    from tests.unit.test_versione_1_5_0 import TestServizio150

    @unittest.skipUnless(QT, "PySide6 non installato in questo ambiente")
    class TestSimulatoreDescritto(TestServizio150):
        def setUp(self):
            super().setUp()
            from app.gui.main_window import MainWindow
            self.app = QApplication.instance() or QApplication([])
            os.environ["ETFPA_NO_AUTOLOAD"] = "1"
            self.win = MainWindow(self.svc)
            self.win._on_analysed(self.svc.analyse())

        def tearDown(self):
            self.win._busy = False
            self.win.close()
            super().tearDown()

        def test_applica_solo_cio_che_e_stato_simulato(self):
            from app.gui.simulatore_dialog import SimulatoreDialog
            d = SimulatoreDialog(self.svc, self.win.pool, self.win)
            d.tabella.item(1, 3).setText("0")
            pos, _e = d.posizioni()
            d._posizioni = pos
            d._fatto(self.svc.simula(pos, offline=True))
            self.assertTrue(d.btn_applica.isEnabled())
            originale = d.tabella.item(0, 3).text()
            d.tabella.item(0, 3).setText("7.000,00")       # cambiato dopo la simulazione
            self.assertFalse(d.btn_applica.isEnabled())
            self.assertIn("Simula", d.stato.text())
            d.tabella.item(0, 3).setText(originale)
            self.assertTrue(d.btn_applica.isEnabled())
            d.close()

        def test_invio_nell_importo_aggiunge_senza_simulare(self):
            from app.gui.simulatore_dialog import SimulatoreDialog
            d = SimulatoreDialog(self.svc, self.win.pool, self.win)
            d.show()
            QApplication.processEvents()
            righe = d.tabella.rowCount()
            d.nuovo_isin.setText("IE00B5BMR087")
            d.nuovo_importo.setText("1.000")
            with mock.patch.object(d, "simula") as simula:
                d.nuovo_importo.setFocus()
                QTest.keyClick(d.nuovo_importo, Qt.Key.Key_Return)
                simula.assert_not_called()
            self.assertEqual(d.tabella.rowCount(), righe)   # ISIN gia' presente: aggiornato
            self.assertFalse(any(b.isDefault() for b in (d.btn_simula, d.btn_applica)))
            d.close()


if __name__ == "__main__":
    unittest.main()
