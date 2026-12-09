"""Versione 1.12.0: licenze nei programmi distribuiti e regole della build.

Il programma è MIT (decisione dell'autore per la 1.12.0; prima GPL v3) e contiene Qt
e PySide6 (LGPL v3), Python e altre librerie libere: chi lo riceve deve ricevere anche
avvisi e testi delle licenze. Qui si controlla che i pezzi restino coerenti fra loro
quando cambia una versione o una libreria:

* LICENSE: il testo MIT standard, con la riga di copyright decisa;
* THIRD_PARTY_NOTICES.txt: cita ogni libreria che build.spec mette nel programma,
  con la versione fissata in requirements-versioni.txt, e le frasi che le licenze
  chiedono (avviso LGPL per Qt, riconoscimento chiesto da xlrd, indirizzi del
  codice sorgente); con la MIT non c'è più il permesso aggiuntivo della GPL;
* cartella licenze: i testi ci sono e sono quelli ufficiali, compresa la GPL v3
  (licenze/GPL-3.0.txt), che la LGPL richiama e chiede di accompagnare a Qt;
* build.spec: porta le licenze nell'eseguibile, lascia fuori i font di ReportLab
  che non si possono ridistribuire e le tabelle CMap di pdfminer, esclude
  setuptools, e si ferma se entra una libreria senza licenza;
* installatore: licenze accanto al programma e «lingua già scelta» per un utente
  nuovo; tools/crea_installatore.bat sistema i dati di versione dell'installatore;
* finestre «Informazioni sul programma» e «Licenze», costruite senza schermo.

Nessuna rete, nessun file di tests/fixtures; le impostazioni stanno in una cartella
temporanea (ETFPA_DATA_DIR), mai nel registro di Windows.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import ast
import hashlib
import importlib.util
import os
import re
from importlib import metadata
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

from app import i18n  # noqa: E402
from app.config import APP_NAME, APP_VERSION, NOME_PROGRAMMA  # noqa: E402
from app.gui import licenze_dialog  # noqa: E402
from app.gui.licenze_dialog import (  # noqa: E402
    LicenzeDialog, avviso_licenze, documenti_licenze, finestra_informazioni,
    mostra_informazioni, testi_licenze,
)

RADICE = Path(__file__).resolve().parents[2]
SPEC = RADICE / "build.spec"
AVVISI = RADICE / "THIRD_PARTY_NOTICES.txt"
ISS = RADICE / "installer" / "ImieiETF.iss"
CREA_INSTALLATORE = RADICE / "tools" / "crea_installatore.bat"
STRUMENTO_VERSIONE = RADICE / "tools" / "taglia_versione_installatore.py"

#: impronta del testo ufficiale della LGPL v3 (https://www.gnu.org/licenses/lgpl-3.0.txt)
SHA256_LGPL3 = "e3a994d82e644b03a792a930f574002658412f62407f5fee083f2555c5f23118"
#: impronta del testo ufficiale della GPL v3 (https://www.gnu.org/licenses/gpl-3.0.txt): era
#: il file LICENSE fino alla scelta della MIT, ora è licenze/GPL-3.0.txt
SHA256_GPL3 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
#: la riga di copyright decisa dall'autore (nessun nome di persona; dalla 1.13.0 con il
#: nome ImieiETF)
COPYRIGHT_MIT = "Copyright (c) 2026 the ImieiETF authors"
#: il testo MIT standard (opensource.org/license/mit), dopo la riga di copyright
PARAGRAFI_MIT = (
    "Permission is hereby granted, free of charge, to any person obtaining a copy of this "
    "software and associated documentation files (the \"Software\"), to deal in the Software "
    "without restriction, including without limitation the rights to use, copy, modify, "
    "merge, publish, distribute, sublicense, and/or sell copies of the Software, and to "
    "permit persons to whom the Software is furnished to do so, subject to the following "
    "conditions:",
    "The above copyright notice and this permission notice shall be included in all copies "
    "or substantial portions of the Software.",
    "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, "
    "INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A "
    "PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT "
    "HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF "
    "CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR "
    "THE USE OR OTHER DEALINGS IN THE SOFTWARE.",
)
#: l'avviso della finestra «Informazioni sul programma» (chiave dei cataloghi)
AVVISO_MIT = ("Software libero a codice aperto con licenza MIT, senza alcuna garanzia. Usa le "
              "librerie Qt e PySide6 (© The Qt Company Ltd e altri autori) secondo la licenza "
              "GNU LGPL versione 3, Python e altri componenti liberi: premi «Licenze» per "
              "l'elenco, i testi delle licenze e gli indirizzi del codice sorgente.")
#: l'avviso di prima, con la GPL: nessun codice lo usa più e i cataloghi non lo hanno più
AVVISO_GPL = ("Software libero distribuito con licenza GNU GPL versione 3, senza alcuna "
              "garanzia. Usa le librerie Qt e PySide6 (© The Qt Company Ltd e altri autori) "
              "secondo la licenza GNU LGPL versione 3, Python e altri componenti liberi: "
              "premi «Licenze» per l'elenco, i testi delle licenze e gli indirizzi del "
              "codice sorgente.")
#: il solo indirizzo di posta ammesso: lo impone la licenza di xlrd
POSTA_XLRD = "david@giffin.org"
FONT_TENUTI = {"vera.ttf", "verabd.ttf", "verait.ttf", "verabi.ttf",
               "bitstream-vera-license.txt"}
TESTO_PULSANTE = "Licenze"
TESTO_INTRODUZIONE = ("Licenze del programma e dei componenti di altri autori che contiene. "
                      "I testi sono nella lingua originale.")


# ---------------------------------------------------------------------------
# strumenti
# ---------------------------------------------------------------------------

def _normale(nome: str) -> str:
    return re.sub(r"[-_.]+", "-", nome).lower()


def _versioni_fissate() -> dict[str, str]:
    """{nome normalizzato: versione} da requirements-versioni.txt."""
    versioni = {}
    for riga in (RADICE / "requirements-versioni.txt").read_text(encoding="utf-8").splitlines():
        riga = riga.split("#")[0].strip()
        if "==" in riga:
            nome, versione = riga.split("==", 1)
            versioni[_normale(nome.strip())] = versione.strip()
    return versioni


def _nomi_fissati() -> dict[str, str]:
    """{nome normalizzato: nome come è scritto} da requirements-versioni.txt."""
    nomi = {}
    for riga in (RADICE / "requirements-versioni.txt").read_text(encoding="utf-8").splitlines():
        riga = riga.split("#")[0].strip()
        if "==" in riga:
            nomi[_normale(riga.split("==", 1)[0].strip())] = riga.split("==", 1)[0].strip()
    return nomi


def _versioni_negli_avvisi(nome: str, avvisi: str) -> list[str]:
    """Le versioni con cui gli avvisi citano una libreria («nome versione»)."""
    modello = r"[-_.]".join(re.escape(p) for p in re.split(r"[-_.]", nome))
    return re.findall(rf"(?i)(?<![\w.-]){modello} (\d+(?:\.\d+)*)", avvisi)


def _albero_spec() -> ast.Module:
    return ast.parse(SPEC.read_text(encoding="utf-8"))


def _valore_spec(nome: str):
    """Il valore letterale assegnato a `nome` nella build.spec."""
    for nodo in _albero_spec().body:
        if isinstance(nodo, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == nome for t in nodo.targets):
            return ast.literal_eval(nodo.value)
    raise AssertionError(f"build.spec non definisce {nome}")


def _da_scartare():
    """La funzione _da_scartare della build.spec, con le sue regole, pronta da chiamare
    (la build.spec intera non si può eseguire fuori da PyInstaller)."""
    servono = {"_SCARTA_FILE", "_SCARTA_PREFISSI", "_SCARTA_CARTELLE", "_TRADUZIONI_TENUTE",
               "_FONT_RL_TENUTI"}
    corpo = []
    for nodo in _albero_spec().body:
        if isinstance(nodo, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id in servono for t in nodo.targets):
            corpo.append(nodo)
        elif isinstance(nodo, ast.FunctionDef) and nodo.name == "_da_scartare":
            corpo.append(nodo)
    spazio: dict = {}
    exec(compile(ast.Module(body=corpo, type_ignores=[]), "build.spec", "exec"), spazio)
    return spazio["_da_scartare"]


def _iss() -> str:
    return ISS.read_text(encoding="utf-8-sig")


def _voci(riga: str) -> dict[str, str]:
    """Una riga di Inno Setup («Nome: valore; Nome: valore») come dizionario."""
    voci = {}
    for pezzo in riga.split(";"):
        if ":" in pezzo:
            nome, valore = pezzo.split(":", 1)
            voci[nome.strip()] = valore.strip().strip('"')
    return voci


@pytest.fixture(autouse=True)
def _ambiente(tmp_path, monkeypatch):
    """Impostazioni in una cartella nuova e programma in italiano."""
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "dati"))
    i18n.imposta_lingua("it")
    yield
    i18n.imposta_lingua("it")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


# ---------------------------------------------------------------------------
# THIRD_PARTY_NOTICES.txt
# ---------------------------------------------------------------------------

class TestAvvisi:
    def test_ogni_libreria_della_build_con_la_versione_fissata(self):
        avvisi = AVVISI.read_text(encoding="utf-8")
        fissate = _versioni_fissate()
        for libreria in _valore_spec("LIBRERIE_CON_LICENZA"):
            nome = _normale(libreria)
            assert nome in fissate, f"{libreria} non ha la versione in requirements-versioni.txt"
            assert fissate[nome] in _versioni_negli_avvisi(libreria, avvisi), (
                f"THIRD_PARTY_NOTICES.txt deve citare {libreria} {fissate[nome]}")

    def test_nessuna_versione_diversa_da_quelle_fissate(self):
        avvisi = AVVISI.read_text(encoding="utf-8")
        fissate, nomi = _versioni_fissate(), _nomi_fissati()
        for nome, versione in fissate.items():
            for citata in _versioni_negli_avvisi(nomi[nome], avvisi):
                assert citata == versione, (
                    f"gli avvisi citano {nomi[nome]} {citata}, la versione fissata è {versione}")

    def test_le_librerie_citate_sono_quelle_che_la_build_include(self):
        """Né una libreria in più (non distribuita) né una in meno (senza avviso)."""
        avvisi = AVVISI.read_text(encoding="utf-8")
        citate = {nome for nome, scritto in _nomi_fissati().items()
                  if _versioni_negli_avvisi(scritto, avvisi)}
        assert citate == {_normale(n) for n in _valore_spec("LIBRERIE_CON_LICENZA")}

    def test_qt_e_pyside_con_versione_e_indirizzi_dei_sorgenti(self):
        avvisi = AVVISI.read_text(encoding="utf-8")
        fissate = _versioni_fissate()
        versione = fissate["pyside6-essentials"]
        assert fissate["shiboken6"] == versione
        minore = ".".join(versione.split(".")[:2])
        assert f"version {versione}." in avvisi
        assert f"https://download.qt.io/archive/qt/{minore}/{versione}/single/" in avvisi
        assert (f"https://download.qt.io/official_releases/QtForPython/pyside6/"
                f"PySide6-{versione}-src/") in avvisi
        # l'avviso che la LGPL chiede: le librerie sono usate e sono coperte dalla LGPL
        for frase in ("This program uses the Qt libraries",
                      "GNU Lesser General Public License, version 3",
                      "licenze/LGPL-3.0.txt", "Copyright (C) The Qt Company Ltd.",
                      "you may replace",
                      # la GPL v3 che la LGPL richiama: non è più il file LICENSE
                      "the GNU GPL version 3 it refers to is licenze/GPL-3.0.txt"):
            assert frase in avvisi, frase
        assert "it refers to is the file LICENSE" not in avvisi

    def test_frasi_chieste_dalle_licenze(self):
        avvisi = AVVISI.read_text(encoding="utf-8")
        for frase in (
                # la licenza del programma, con le parole decise (inglese e italiano)
                f"{NOME_PROGRAMMA} is free and open-source software under the MIT License "
                "(file LICENSE), without any warranty.",
                f"{NOME_PROGRAMMA} è software libero a codice aperto con licenza MIT "
                "(file LICENSE), senza alcuna garanzia.",
                # la licenza del lavoro di David Giffin dentro xlrd chiede questa frase
                f"This product includes software developed by David Giffin <{POSTA_XLRD}>.",
                "licenze/Python-LICENSE.txt",
                "Bitstream Vera",
                "https://pypi.org/project/<name>/<version>/#files"):
            assert frase in avvisi, frase
        # il programma non contiene più setuptools: non va dichiarato
        assert "setuptools" not in avvisi.lower()

    def test_con_la_mit_niente_permesso_aggiuntivo_e_niente_gpl_per_il_programma(self):
        """Il permesso aggiuntivo (articolo 7 della GPL) per xlrd e per le librerie di
        Visual C++ serviva solo con la GPL: con la MIT si toglie. Le librerie di altri
        autori restano con le loro licenze e i loro avvisi."""
        avvisi = AVVISI.read_text(encoding="utf-8")
        assert "Additional permission" not in avvisi and "section 7" not in avvisi
        assert "General Public License, version 3 (file LICENSE)" not in avvisi
        assert "(GNU GPL versione 3)" not in avvisi
        # la GPL compare solo come testo richiamato dalla LGPL e per il bootloader di PyInstaller
        for riga in avvisi.splitlines():
            if re.search(r"(?<!L)GPL|General Public License", riga):
                assert ("LGPL" in riga or "Lesser General Public License" in riga
                        or riga.startswith("PyInstaller ")), riga
        # componenti di altri autori ancora dichiarati, con i loro avvisi
        for nome in ("xlrd 2.0.1", "Microsoft Visual C++ runtime", "Qt for Python",
                     "Python 3.12 - PSF License Agreement"):
            assert nome in avvisi, nome

    def test_il_nome_del_programma_e_quello_visibile(self):
        """Gli avvisi cominciano con il nome visibile del programma (NOME_PROGRAMMA):
        se il nome cambia, il test lo ricorda."""
        prima = AVVISI.read_text(encoding="utf-8").splitlines()[0]
        assert prima.startswith(f"{NOME_PROGRAMMA} - third-party notices")

    def test_indirizzo_del_codice_sorgente(self):
        """Il segnaposto finché il repository non esiste (lo sostituisce il flusso di
        rilascio con l'indirizzo vero), oppure un indirizzo di GitHub scritto per intero."""
        righe = [r for r in AVVISI.read_text(encoding="utf-8").splitlines()
                 if r.startswith("Source code: ")]
        assert len(righe) == 1
        # dalla 1.13.0 il repository si chiama ImieiETF, come il programma
        assert re.fullmatch(
            r"Source code: https://github\.com/(<utente>/ImieiETF"
            r"|[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+)", righe[0])
        # una sola forma del segnaposto: è quella che il flusso di rilascio sa sostituire
        avvisi = AVVISI.read_text(encoding="utf-8")
        assert avvisi.count("<utente>") == avvisi.count("github.com/<utente>/ImieiETF")

    def test_nessuna_traccia_di_un_pc(self):
        for percorso in (AVVISI, SPEC, ISS, CREA_INSTALLATORE,
                         RADICE / "app" / "gui" / "licenze_dialog.py"):
            testo = percorso.read_text(encoding="utf-8-sig")
            assert not re.search(r"(?i)[a-z]:\\users\\", testo), percorso.name
            posta = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", testo))
            assert posta <= ({POSTA_XLRD} if percorso == AVVISI else set()), percorso.name


class TestTestiDelleLicenze:
    def test_licenza_mit(self):
        """LICENSE: il testo MIT standard, in inglese, con la riga di copyright decisa e
        senza nomi di persona; nessuna traccia della GPL di prima."""
        dati = (RADICE / "LICENSE").read_bytes()
        assert dati.isascii() and b"\r" not in dati and not dati.startswith(b"\xef\xbb\xbf")
        testo = dati.decode("ascii")
        righe = testo.splitlines()
        assert righe[0] == "MIT License"
        assert righe[2] == COPYRIGHT_MIT
        assert testo.count("Copyright") == 1
        paragrafi = [" ".join(p.split()) for p in testo.split("\n\n")]
        assert paragrafi[:2] == ["MIT License", COPYRIGHT_MIT]
        assert paragrafi[2:] == list(PARAGRAFI_MIT)
        assert "GNU" not in testo and "General Public License" not in testo

    def test_gpl_3_testo_ufficiale(self):
        """La GPL v3 resta fra i testi distribuiti: la LGPL v3 di Qt e PySide6 la richiama
        e chiede di consegnarne una copia (articolo 4)."""
        dati = (RADICE / "licenze" / "GPL-3.0.txt").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(dati).hexdigest() == SHA256_GPL3
        testo = dati.decode("utf-8")
        assert "GNU GENERAL PUBLIC LICENSE" in testo
        assert "Version 3, 29 June 2007" in testo

    def test_lgpl_3_testo_ufficiale(self):
        dati = (RADICE / "licenze" / "LGPL-3.0.txt").read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(dati).hexdigest() == SHA256_LGPL3
        testo = dati.decode("utf-8")
        assert "GNU LESSER GENERAL PUBLIC LICENSE" in testo
        assert "Version 3, 29 June 2007" in testo

    def test_licenza_di_python(self):
        testo = (RADICE / "licenze" / "Python-LICENSE.txt").read_text(encoding="utf-8")
        assert "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2" in testo
        assert "Python Software Foundation" in testo

    def test_ogni_libreria_distribuisce_la_propria_licenza(self):
        """La build copia le licenze dalla cartella .dist-info di ogni libreria: qui si
        scopre prima, senza compilare, se una libreria nuova non ne ha."""
        for libreria in _valore_spec("LIBRERIE_CON_LICENZA"):
            try:
                dist = metadata.distribution(libreria)
            except metadata.PackageNotFoundError:
                pytest.skip(f"{libreria} non è installata in questo ambiente")
            trovati = []
            for f in dist.files or []:
                parti = str(f).replace("\\", "/").split("/")
                if parti[0].endswith(".dist-info") and (
                        "licenses" in parti[1:-1] or (len(parti) == 2 and parti[-1].upper().startswith(
                            ("LICEN", "COPYING", "NOTICE", "AUTHORS")))):
                    trovati.append(parti[-1])
            assert trovati, f"{libreria}: nessun file di licenza nella cartella .dist-info"


# ---------------------------------------------------------------------------
# build.spec
# ---------------------------------------------------------------------------

class TestBuildSpec:
    def test_porta_le_licenze_nell_eseguibile(self):
        spec = SPEC.read_text(encoding="utf-8")
        assert 'for _nome in ("LICENSE", "THIRD_PARTY_NOTICES.txt"):' in spec
        # la GPL v3 entra perché la richiama la LGPL di Qt, non perché sia la licenza
        # del programma (che è la MIT del file LICENSE)
        assert ('for _nome in ("GPL-3.0.txt", "LGPL-3.0.txt", "Python-LICENSE.txt"):'
                in spec)
        assert '"licenze/" + _dist.metadata["Name"]' in spec
        # se un file di licenza manca la build si ferma, non prosegue senza
        blocco = spec[spec.index('for _nome in ("LICENSE"'):spec.index("excludes = [")]
        assert blocco.count("raise SystemExit") >= 3
        for nome in ("LICENSE", "THIRD_PARTY_NOTICES.txt", "licenze/GPL-3.0.txt",
                     "licenze/LGPL-3.0.txt", "licenze/Python-LICENSE.txt"):
            assert (RADICE / nome).is_file(), nome
        assert not _da_scartare()("licenze\\GPL-3.0.txt")

    def test_librerie_con_licenza(self):
        librerie = _valore_spec("LIBRERIE_CON_LICENZA")
        assert len(librerie) == len({_normale(n) for n in librerie})
        for attesa in ("requests", "certifi", "openpyxl", "reportlab", "pdfminer.six", "xlrd",
                       "cryptography", "pillow", "pyinstaller"):
            assert attesa in librerie
        # Qt for Python non è in elenco: il suo pacchetto porta solo la licenza
        # commerciale, qui vale la LGPL v3 che sta in licenze/LGPL-3.0.txt
        assert not {"pyside6", "pyside6-essentials", "shiboken6"} & {_normale(n) for n in librerie}

    def test_solo_i_font_bitstream_vera_di_reportlab(self):
        assert _valore_spec("_FONT_RL_TENUTI") == FONT_TENUTI
        spec = SPEC.read_text(encoding="utf-8")
        assert 'datas += collect_data_files("reportlab")' not in spec
        scarta = _da_scartare()
        for nome in ("_a______.pfb", "cob_____.pfb", "sy______.pfb", "zd______.pfb",
                     "callig15.pfb", "callig15.afm", "DarkGardenMK.pfb", "DarkGardenMK.afm",
                     "DarkGarden.sfd", "hb-test.ttf", "00readme.txt"):
            assert scarta(f"reportlab\\fonts\\{nome}"), nome
            assert scarta(f"reportlab/fonts/{nome}"), nome
        for nome in ("Vera.ttf", "VeraBd.ttf", "VeraIt.ttf", "VeraBI.ttf",
                     "bitstream-vera-license.txt"):
            assert not scarta(f"reportlab\\fonts\\{nome}"), nome
        # la licenza dei font resta anche fra le licenze
        assert not scarta("licenze\\reportlab\\bitstream-vera-license.txt")
        # e la build si rifiuta di proseguire se un font Type 1 arriva da un'altra strada
        assert '.endswith((".pfb", ".afm"))' in spec

    def test_niente_tabelle_cmap_di_pdfminer(self):
        scarta = _da_scartare()
        assert scarta("pdfminer\\cmap\\UniJIS-UCS2-H.json.gz")
        assert scarta("pdfminer/cmap/README.txt")
        assert not scarta("pdfminer\\__init__.py")
        assert not scarta("licenze\\pdfminer.six\\LICENSE")

    def test_le_regole_di_prima_restano(self):
        scarta = _da_scartare()
        assert scarta("PySide6\\opengl32sw.dll")
        assert scarta("PySide6\\translations\\qtbase_ja.qm")
        for tenuto in ("PySide6\\plugins\\platforms\\qwindows.dll", "PySide6\\Qt6OpenGL.dll",
                       "PySide6\\translations\\qtbase_de.qm", "certifi\\cacert.pem",
                       "LICENSE", "THIRD_PARTY_NOTICES.txt", "licenze\\LGPL-3.0.txt"):
            assert not scarta(tenuto), tenuto

    def test_setuptools_resta_fuori(self):
        esclusi = _valore_spec("excludes")
        for nome in ("setuptools", "_distutils_hack", "pkg_resources"):
            assert nome in esclusi, nome
        # scritti fra gli esclusi fanno fermare PyInstaller con un errore (provato)
        assert "backports" not in esclusi and "distutils" not in esclusi

    def test_si_ferma_se_entra_una_libreria_senza_licenza(self):
        spec = SPEC.read_text(encoding="utf-8")
        controllo = spec[spec.index("_di_chi = _md.packages_distributions()"):
                         spec.index("pyz = PYZ(")]
        assert "list(a.pure) + list(a.binaries)" in controllo
        assert "LIBRERIE_CON_LICENZA" in controllo and "_QT_PER_PYTHON" in controllo
        assert "if _senza_licenza:" in controllo and "raise SystemExit" in controllo


# ---------------------------------------------------------------------------
# installatore e strumenti di compilazione
# ---------------------------------------------------------------------------

class TestInstallatore:
    def test_il_file_resta_utf8_con_bom_e_fine_riga_di_windows(self):
        dati = ISS.read_bytes()
        assert dati.startswith(b"\xef\xbb\xbf")
        assert dati.count(b"\n") == dati.count(b"\r\n")

    def test_installa_le_licenze_accanto_al_programma(self):
        iss = _iss()
        for riga in (
                'Source: "..\\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; '
                'Flags: ignoreversion',
                'Source: "..\\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion',
                'Source: "{#Sorgente}\\_internal\\licenze\\*"; DestDir: "{app}\\licenze"; '
                'Flags: ignoreversion recursesubdirs createallsubdirs',
                # aggiornamento: via le licenze di librerie che non ci sono più
                'Type: filesandordirs; Name: "{app}\\licenze"'):
            assert riga in iss.splitlines(), riga

    def test_a_un_utente_nuovo_scrive_lingua_e_lingua_gia_scelta(self):
        righe = [_voci(r) for r in _iss().splitlines() if r.startswith("Root: HKCU;")]
        assert [r["ValueName"] for r in righe] == ["lingua", "lingua_chiesta"]
        lingua, chiesta = righe
        assert chiesta["ValueType"] == "string" and chiesta["ValueData"] == "true"
        assert lingua["ValueData"] == "{language}"
        # stesso posto e stesse condizioni: solo utente nuovo, solo se il valore non c'è
        for voce in ("Root", "Subkey", "Flags", "Check"):
            assert chiesta[voce] == lingua[voce], voce
        assert chiesta["Flags"] == "createvalueifdoesntexist"
        assert chiesta["Check"] == "UtenteNuovo"
        # è proprio la chiave che il programma legge (registro: società\programma\gruppo)
        gruppo, valore = i18n.CHIAVE_LINGUA_CHIESTA.split("/")
        assert chiesta["Subkey"] == rf"Software\{APP_NAME}\{APP_NAME}\{gruppo}"
        assert chiesta["ValueName"] == valore
        assert i18n.CHIAVE_IMPOSTAZIONI == f"{gruppo}/{lingua['ValueName']}"

    def test_il_programma_riconosce_il_valore_scritto_dall_installatore(self):
        """Con «lingua» e «lingua_chiesta» come le scrive l'installatore, il programma
        non chiede la lingua all'apertura."""
        cartella = Path(os.environ["ETFPA_DATA_DIR"])
        cartella.mkdir(parents=True, exist_ok=True)
        assert not i18n.lingua_chiesta()
        (cartella / "impostazioni.ini").write_text(
            "[interfaccia]\nlingua=fr\nlingua_chiesta=true\n", encoding="utf-8")
        assert i18n.lingua_chiesta()

    def test_utente_nuovo_si_decide_una_volta_sola(self):
        """La prima riga di [Registry] crea la chiave: se «utente nuovo» si ricalcolasse
        per la seconda riga, lingua_chiesta non verrebbe mai scritta."""
        iss = _iss()
        funzione = re.search(r"function UtenteNuovo: Boolean;\s*begin(.*?)end;", iss, re.S)
        assert funzione and "RegKeyExists" not in funzione.group(1)
        assert "Result := UtenteNuovoAllAvvio;" in funzione.group(1)
        avvio = re.search(r"function InitializeSetup: Boolean;\s*begin(.*?)end;", iss, re.S)
        assert avvio
        assert ("UtenteNuovoAllAvvio := not RegKeyExists(HKCU, "
                "'Software\\ETFPortfolioAnalyzer\\ETFPortfolioAnalyzer');") in avvio.group(1)
        assert "Result := True;" in avvio.group(1)
        assert iss.index("UtenteNuovoAllAvvio: Boolean;") < avvio.start()

    def test_crea_installatore_sistema_i_dati_di_versione(self):
        dati = CREA_INSTALLATORE.read_bytes()
        assert dati.isascii()
        assert dati.count(b"\n") == dati.count(b"\r\n")
        bat = dati.decode("ascii")
        nome = re.search(r'#define AppNome "([^"]+)"', _iss()).group(1)
        chiamata = ('"%PY%" tools\\taglia_versione_installatore.py '
                    '"dist\\ImieiETF_Setup_%VER%.exe" '
                    f'--nome "{nome}" --versione %VER%')
        assert chiamata in bat
        # solo se lo strumento c'è, dopo Inno Setup, e un errore ferma tutto
        assert bat.index('"%ISCC%" /Q') < bat.index(
            'if exist "tools\\taglia_versione_installatore.py" (') < bat.index(chiamata)
        dopo = bat[bat.index(chiamata):]
        assert dopo.index("if errorlevel 1 (") < dopo.index("exit /b 1") < dopo.index("FATTO:")
        if STRUMENTO_VERSIONE.is_file():
            strumento = STRUMENTO_VERSIONE.read_text(encoding="utf-8")
            assert '"--nome"' in strumento and '"--versione"' in strumento

    def test_esegui_tutto_non_conta_piu_i_provider(self):
        testo = (RADICE / "ESEGUI_TUTTO.bat").read_text(encoding="ascii")
        assert "sette provider" not in testo
        assert testo.count("provider obbligatori") >= 3


# ---------------------------------------------------------------------------
# finestre
# ---------------------------------------------------------------------------

class TestDocumenti:
    def test_dai_sorgenti_si_leggono_i_documenti_del_progetto(self):
        titoli = [titolo for titolo, _ in documenti_licenze()]
        assert titoli[:5] == ["THIRD_PARTY_NOTICES.txt", "LICENSE", "GPL-3.0.txt",
                              "LGPL-3.0.txt", "Python-LICENSE.txt"]
        testi = dict(testi_licenze())
        assert testi["LICENSE"].startswith("MIT License")
        assert "GNU GENERAL PUBLIC LICENSE" not in testi["LICENSE"]
        assert "GNU GENERAL PUBLIC LICENSE" in testi["GPL-3.0.txt"]
        assert "GNU LESSER GENERAL PUBLIC LICENSE" in testi["LGPL-3.0.txt"]
        assert "This program uses the Qt libraries" in testi["THIRD_PARTY_NOTICES.txt"]

    def test_ordine_come_nell_eseguibile(self, tmp_path, monkeypatch):
        """Nell'eseguibile ci sono anche le licenze di ogni libreria, una cartella l'una."""
        for nome in ("LICENSE", "THIRD_PARTY_NOTICES.txt", "licenze/Python-LICENSE.txt",
                     "licenze/LGPL-3.0.txt", "licenze/GPL-3.0.txt", "licenze/xlrd/LICENSE",
                     "licenze/requests/NOTICE", "licenze/requests/LICENSE",
                     "licenze/Pillow/LICENSE"):
            (tmp_path / nome).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / nome).write_text(f"testo di {nome}", encoding="utf-8")
        (tmp_path / "licenze" / "certifi").mkdir()          # cartella vuota: nessun documento
        monkeypatch.setattr(licenze_dialog, "resource_path", lambda rel: tmp_path / rel)
        assert [t for t, _ in documenti_licenze()] == [
            "THIRD_PARTY_NOTICES.txt", "LICENSE", "GPL-3.0.txt", "LGPL-3.0.txt",
            "Python-LICENSE.txt", "Pillow/LICENSE", "requests/LICENSE", "requests/NOTICE",
            "xlrd/LICENSE"]
        assert dict(testi_licenze())["requests/NOTICE"] == "testo di licenze/requests/NOTICE"

    def test_un_file_mancante_o_illeggibile_non_ferma_gli_altri(self, tmp_path, monkeypatch):
        (tmp_path / "LICENSE").write_bytes(b"licenza con un byte non valido: \xff fine")
        monkeypatch.setattr(licenze_dialog, "resource_path", lambda rel: tmp_path / rel)
        testi = testi_licenze()
        assert [t for t, _ in testi] == ["LICENSE"]
        assert testi[0][1].startswith("licenza con un byte non valido") and "fine" in testi[0][1]


class TestFinestraLicenze:
    def test_elenco_e_testo(self, app):
        finestra = LicenzeDialog()
        try:
            assert finestra.windowTitle() == TESTO_PULSANTE
            titoli = [finestra.elenco.item(i).text() for i in range(finestra.elenco.count())]
            assert titoli == [t for t, _ in testi_licenze()] and len(titoli) >= 4
            # si apre sugli avvisi, che dicono che cosa c'è nel programma
            assert finestra.elenco.currentRow() == 0
            assert "third-party notices" in finestra.testo.toPlainText()
            assert finestra.testo.isReadOnly()
            finestra.elenco.setCurrentRow(titoli.index("LICENSE"))
            assert finestra.testo.toPlainText().startswith("MIT License")
            finestra.elenco.setCurrentRow(titoli.index("GPL-3.0.txt"))
            assert "GNU GENERAL PUBLIC LICENSE" in finestra.testo.toPlainText()
            finestra.elenco.setCurrentRow(titoli.index("LGPL-3.0.txt"))
            assert "GNU LESSER GENERAL PUBLIC LICENSE" in finestra.testo.toPlainText()
            assert TESTO_INTRODUZIONE in [e.text() for e in finestra.findChildren(QLabel)]
        finally:
            finestra.deleteLater()

    def test_sta_nello_schermo(self, app):
        finestra = LicenzeDialog()
        try:
            disponibile = app.primaryScreen().availableGeometry()
            assert finestra.width() <= disponibile.width()
            assert finestra.height() <= disponibile.height()
        finally:
            finestra.deleteLater()

    def test_senza_documenti_non_si_rompe(self, app, tmp_path, monkeypatch):
        monkeypatch.setattr(licenze_dialog, "resource_path", lambda rel: tmp_path / rel)
        finestra = LicenzeDialog()
        try:
            assert finestra.elenco.count() == 0 and finestra.testo.toPlainText() == ""
        finally:
            finestra.deleteLater()


class TestFinestraInformazioni:
    def test_avviso_sulle_licenze(self):
        avviso = avviso_licenze()
        assert avviso == AVVISO_MIT
        for parola in ("Software libero a codice aperto con licenza MIT",
                       "senza alcuna garanzia", "Qt", "PySide6", "The Qt Company Ltd",
                       "GNU LGPL versione 3", "Python", "«Licenze»", "codice sorgente"):
            assert parola in avviso, parola
        assert "GNU GPL" not in avviso

    @pytest.mark.parametrize("lingua, parole", [
        ("en", ("Free and open-source software under the MIT License, without any warranty.",
                "GNU LGPL version 3", "“Licences”")),
        ("fr", ("Logiciel libre et open source sous licence MIT, sans aucune garantie.",
                "sous licence GNU LGPL version 3", "cliquez sur « Licences »")),
        ("de", ("Freie Open-Source-Software unter der MIT-Lizenz, ohne jede Gewährleistung.",
                "Das Programm verwendet", "GNU LGPL Version 3", "„Lizenzen“")),
        ("es", ("Software libre y de código abierto con licencia MIT, sin ninguna garantía.",
                "GNU LGPL versión 3", "«Licencias»")),
    ])
    def test_avviso_tradotto_in_ogni_lingua(self, lingua, parole):
        """L'avviso nuovo è in ogni catalogo; il pulsante citato ha il nome tradotto
        del pulsante vero («Licenze»)."""
        i18n.imposta_lingua(lingua)
        avviso = avviso_licenze()
        assert avviso != AVVISO_MIT
        for parola in parole:
            assert parola in avviso, parola
        assert "GPL" not in avviso.replace("GNU LGPL", "")
        pulsante = i18n.tr(TESTO_PULSANTE)
        assert pulsante in avviso

    def test_l_avviso_con_la_gpl_non_c_e_piu(self):
        """Nessun codice usa più l'avviso con la GPL: i cataloghi e l'elenco dei testi da
        tradurre non lo tengono."""
        import json
        for lingua in ("en", "fr", "de", "es"):
            catalogo = json.loads((RADICE / "resources" / "i18n" / f"{lingua}.json")
                                  .read_text(encoding="utf-8"))
            assert AVVISO_GPL not in catalogo, lingua
            assert AVVISO_MIT in catalogo, lingua
        elenco = RADICE / "traduzioni" / "testi.json"
        if elenco.is_file():
            testo = elenco.read_text(encoding="utf-8-sig")
            assert AVVISO_GPL not in testo
            assert json.dumps(AVVISO_MIT, ensure_ascii=False)[1:-1] in testo

    def test_pulsante_licenze_e_chiusura_come_prima(self, app):
        box, licenze = finestra_informazioni(None, "Informazioni", "<h3>Programma</h3><p>x</p>")
        try:
            assert box.windowTitle() == "Informazioni"
            assert "Programma" in box.text()
            assert licenze.text() == TESTO_PULSANTE
            assert box.buttonRole(licenze) == QMessageBox.ButtonRole.ActionRole
            ok = box.button(QMessageBox.StandardButton.Ok)
            assert ok is not None and len(box.buttons()) == 2
            # Invio ed Esc (e la X) chiudono senza aprire le licenze
            assert box.defaultButton() == ok and box.escapeButton() == ok
            box.show()
            licenze.click()
            assert box.clickedButton() == licenze
        finally:
            box.deleteLater()

    @pytest.mark.parametrize("premuto, aperte", [("licenze", 1), ("ok", 0)])
    def test_le_licenze_si_aprono_solo_dal_loro_pulsante(self, monkeypatch, premuto, aperte):
        pulsanti = {"licenze": object(), "ok": object()}
        viste = []

        class Finta:
            def exec(self):
                viste.append("informazioni")

            def clickedButton(self):
                return pulsanti[premuto]

        class FinteLicenze:
            def __init__(self, parent=None):
                self.parent = parent

            def exec(self):
                viste.append("licenze")

        monkeypatch.setattr(licenze_dialog, "finestra_informazioni",
                            lambda parent, titolo, html: (Finta(), pulsanti["licenze"]))
        monkeypatch.setattr(licenze_dialog, "LicenzeDialog", FinteLicenze)
        mostra_informazioni(None, "Informazioni", "<p>x</p>")
        assert viste == ["informazioni"] + ["licenze"] * aperte

    def test_la_finestra_principale_usa_avviso_e_pulsante(self):
        """Dalla 1.13.0 il testo della finestra lo prepara testo_informazioni() di
        app/gui/main_window.py; on_informazioni lo mostra con il pulsante «Licenze»."""
        sorgente = (RADICE / "app" / "gui" / "main_window.py").read_text(encoding="utf-8")
        albero = ast.parse(sorgente)
        metodo = next(
            ast.get_source_segment(sorgente, nodo)
            for classe in albero.body if isinstance(classe, ast.ClassDef)
            for nodo in classe.body
            if isinstance(nodo, ast.FunctionDef) and nodo.name == "on_informazioni")
        assert "mostra_informazioni(self, *testo_informazioni())" in metodo
        assert "QMessageBox.about" not in metodo
        testo = next(ast.get_source_segment(sorgente, nodo) for nodo in albero.body
                     if isinstance(nodo, ast.FunctionDef) and nodo.name == "testo_informazioni")
        # i testi di prima restano, l'avviso sulle licenze sta prima del rimando alla guida
        assert (testo.index('tr("Non è una consulenza finanziaria.")')
                < testo.index("avviso_licenze()")
                < testo.index('tr("Guida completa: tasto F1.")'))
        # il nome visibile (NOME_PROGRAMMA), non quello tecnico (APP_NAME)
        assert 'tr("Informazioni su {app}", app=NOME_PROGRAMMA)' in testo
        assert 'f"<h3>{NOME_PROGRAMMA} {APP_VERSION}</h3>"' in testo
        assert "APP_NAME" not in testo and "APP_NAME" not in metodo


class TestAutodiagnosiDelleLicenze:
    """main.py --selftest-gui: controlla che i documenti ci siano e che LICENSE sia la MIT."""

    @staticmethod
    def _selftest():
        import main
        return main._selftest_licenze

    def test_con_i_documenti_del_progetto(self, app):
        esito = self._selftest()()
        assert esito.startswith("licenze: ") and esito.endswith("programma con licenza MIT")
        assert int(esito.split()[1]) >= 5

    def test_se_license_fosse_ancora_la_gpl_si_ferma(self, app, monkeypatch):
        """Un eseguibile compilato con il LICENSE di prima (GPL) non passa l'autodiagnosi."""
        veri = testi_licenze()
        finti = [(t, "GNU GENERAL PUBLIC LICENSE\nVersion 3" if t == "LICENSE" else s)
                 for t, s in veri]
        monkeypatch.setattr(licenze_dialog, "testi_licenze", lambda: finti)
        with pytest.raises(RuntimeError, match="MIT"):
            self._selftest()()

    def test_se_manca_la_gpl_richiamata_dalla_lgpl_si_ferma(self, app, monkeypatch):
        finti = [(t, s) for t, s in testi_licenze() if t != "GPL-3.0.txt"]
        monkeypatch.setattr(licenze_dialog, "testi_licenze", lambda: finti)
        with pytest.raises(RuntimeError):
            self._selftest()()

    def test_usa_il_nome_visibile(self):
        sorgente = (RADICE / "main.py").read_text(encoding="utf-8")
        albero = ast.parse(sorgente)
        funzione = next(n for n in albero.body
                        if isinstance(n, ast.FunctionDef) and n.name == "_selftest_licenze")
        codice = ast.get_source_segment(sorgente, funzione)
        assert "finestra_informazioni(None, NOME_PROGRAMMA, avviso_licenze())" in codice
        assert '"GPL-3.0.txt"' in codice and '"MIT License"' in codice


class TestTestiDaTradurre:
    def test_i_testi_nuovi_sono_fra_quelli_da_tradurre(self):
        strumento = RADICE / "tools" / "estrai_testi.py"
        if not strumento.is_file():
            pytest.skip("tools/estrai_testi.py non presente in questo albero")
        spec = importlib.util.spec_from_file_location("estrai_testi_licenze", strumento)
        modulo = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modulo)
        testi, errori = modulo.estrai()
        assert not [e for e in errori if "licenze_dialog.py" in e]
        for testo in (TESTO_PULSANTE, TESTO_INTRODUZIONE, avviso_licenze()):
            assert any(posto.startswith("app/gui/licenze_dialog.py:")
                       for posto in testi.get(testo, [])), testo
