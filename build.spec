# -*- mode: python ; coding: utf-8 -*-
"""Specifica PyInstaller per ImieiETF.exe (Windows 10/11).

Uso:
    pyinstaller --clean --noconfirm build.spec

Risultato:
    dist/ImieiETF.exe   (singolo file, funziona senza Python installato)

Dalla 1.8.0, con la variabile d'ambiente ETFPA_BUILD_CARTELLA=1:
    <distpath>/ImieiETF/ImieiETF.exe + _internal/
    (versione "a cartella": si avvia più in fretta perché non si scompatta a
    ogni avvio; è quella che l'installatore copia nel PC, vedi
    installer/ImieiETF.iss). Conviene darle un --distpath diverso: con
    --distpath dist_cartella il risultato è dist_cartella/ImieiETF/ImieiETF.exe,
    la cartella che l'installatore prende se non gliene viene indicata un'altra.
Entrambe portano i dati di versione di Windows (Proprietà > Dettagli).
Fino alla 1.12.0 l'eseguibile si chiamava ETFPortfolioAnalyzer.exe: dalla 1.13.0
il file si chiama come il programma, ImieiETF (NOME_ESEGUIBILE, più sotto), mentre
il nome tecnico APP_NAME di app/config.py, con la cartella dei dati, non cambia.

Note tecniche risolte in questo file:
  * hidden imports dei moduli caricati dinamicamente (provider, exporter, GUI);
  * certifi incluso, altrimenti le richieste HTTPS falliscono nell'EXE;
  * plugin Qt (platforms, styles) raccolti da PySide6;
  * moduli Qt inutili esclusi per ridurre la dimensione;
  * sqlite3 e' nella libreria standard e viene incluso automaticamente;
  * i percorsi delle risorse passano da app.config.resource_path (sys._MEIPASS);
  * dalla 1.12.0 il programma porta con sé le licenze (LICENSE,
    THIRD_PARTY_NOTICES.txt, cartella licenze) e contiene solo librerie che
    hanno licenza e avviso: se ne entra una nuova la build si ferma e lo dice.
"""
import sys
import os
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
ROOT = Path(SPECPATH)

if sys.platform == "win32":
    # Non raccogliere DLL omonime da altri programmi presenti nel PATH.
    # Gli hook Qt aggiungono autonomamente i percorsi della wheel installata.
    windows_dir = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    os.environ["PATH"] = os.pathsep.join(str(p) for p in (
        Path(sys.executable).parent, Path(sys.base_prefix),
        Path(sys.base_prefix) / "DLLs", windows_dir / "System32", windows_dir))

hiddenimports = []
# I provider sono istanziati dal registry: PyInstaller non li vede con l'analisi
# statica se in futuro venissero caricati dinamicamente.
hiddenimports += collect_submodules("app.providers")
hiddenimports += collect_submodules("app.exporters")
hiddenimports += collect_submodules("app.analytics")
hiddenimports += collect_submodules("app.gui")
hiddenimports += collect_submodules("app.emittente")
hiddenimports += collect_submodules("app.importazione")   # 1.5.0: file del broker
hiddenimports += collect_submodules("app.catalogo")       # 1.6.0: catalogo/inventario ETF
hiddenimports += collect_submodules("app.notizie")        # 1.7.0: notizie dalle fonti verificate
hiddenimports += ["urllib.robotparser", "xml.etree.ElementTree", "email.utils"]
# 1.5.0: xlrd legge i file XLS (Excel 97-2003) di HSBC e di alcuni broker; e'
# importato solo quando serve, quindi l'analisi statica potrebbe non vederlo.
hiddenimports += collect_submodules("xlrd")
# pdfminer.six carica i propri moduli per nome (encodings CMap, layout):
# senza questo l'EXE legge le pagine HTML ma non i PDF dei report mensili.
hiddenimports += collect_submodules("pdfminer")
# ReportLab (report PDF): font standard e grafici caricati per nome.
hiddenimports += collect_submodules("reportlab.pdfbase")
hiddenimports += collect_submodules("reportlab.graphics.charts")
hiddenimports += [
    "sqlite3",
    "encodings.idna",
    "openpyxl.cell._writer",     # richiesto da openpyxl in write-only mode
    "PySide6.QtSvg",             # usato dal tema Fusion per alcune icone
]

datas = []
datas += collect_data_files("certifi")          # cacert.pem
# pdfminer porta con se' 7,5 MB di tabelle CMap per i PDF in cinese, giapponese
# e coreano. I documenti che il programma legge (schede MSCI e report mensili
# Amundi) non ne usano nessuna: verificato il 25/10/2026 su 21 PDF reali e di
# nuovo il 07/12/2026 sui PDF dei test (zero tabelle richieste, risultati
# identici con e senza). Senza i file, un eventuale PDF con quelle codifiche
# perde solo i caratteri asiatici (pdfminer non si ferma). Qui non si aggiunge
# nessun file di dati di pdfminer, ma non basta: le tabelle le raccoglie
# comunque «hook-pdfminer» di pyinstaller-hooks-contrib, e infatti fino alla
# 1.11.0 finivano nel programma. Le toglie davvero _da_scartare, più sotto.
#
# ReportLab: della sua cartella «fonts» restano solo i font liberi Bitstream
# Vera con la loro licenza. Gli altri file sono font Type 1 (.pfb) di Adobe e
# Monotype «All Rights Reserved», senza licenza che ne consenta la
# ridistribuzione, e font di prova: servono solo a renderPM (immagini bitmap),
# che il programma non usa. Il report PDF usa Arial o Segoe di Windows oppure i
# font standard del PDF (Helvetica), le cui metriche sono moduli Python.
_FONT_RL_TENUTI = {"vera.ttf", "verabd.ttf", "verait.ttf", "verabi.ttf",
                   "bitstream-vera-license.txt"}
_dati_reportlab = [(src, dest) for src, dest in collect_data_files("reportlab")
                   if not dest.replace("\\", "/").lower().endswith("reportlab/fonts")
                   or Path(src).name.lower() in _FONT_RL_TENUTI]
datas += _dati_reportlab
icon_path = ROOT / "resources" / "app.ico"
if icon_path.exists():
    datas.append((str(icon_path), "resources"))
# Guida all'uso (HTML + immagini), aperta dal pulsante "Guida" / F1.
# Dalla 1.9.0 una per lingua: guida.html (italiano) e guida_<lingua>.html, con
# le schermate nella cartella img (italiano) e img_<lingua>.
guida_dir = ROOT / "resources" / "guida"
if guida_dir.exists():
    for html in sorted(guida_dir.glob("guida*.html")):
        datas.append((str(html), "resources/guida"))
    for cartella in sorted(guida_dir.glob("img*")):
        for img in sorted(cartella.glob("*.png")):
            datas.append((str(img), f"resources/guida/{cartella.name}"))

# 1.9.0: traduzioni dell'interfaccia (resources/i18n/<lingua>.json, vedi app/i18n).
for catalogo in sorted((ROOT / "resources" / "i18n").glob("*.json")):
    datas.append((str(catalogo), "resources/i18n"))

# 1.5.0: confini dei paesi per la mappa del mondo (Natural Earth, dominio
# pubblico), semplificati da tools/genera_mappa.py.
mappa = ROOT / "resources" / "mappa" / "mondo.json"
if mappa.exists():
    datas.append((str(mappa), "resources/mappa"))

# Traduzioni dei testi standard di Qt (menu del tasto destro, finestre di
# sistema) nelle lingue del programma (dalla 1.9.0 non solo l'italiano; Qt e'
# gia' in inglese). I pulsanti delle nostre finestre li traduce app/i18n.
try:
    import PySide6
    for _l in ("it", "fr", "de", "es"):
        qm = Path(PySide6.__file__).parent / "translations" / f"qtbase_{_l}.qm"
        if qm.exists():
            datas.append((str(qm), "PySide6/translations"))
except Exception:
    pass

# ---------------------------------------------------------------------------
# 1.12.0 - licenze. Il programma è MIT (file LICENSE; fino alla preparazione
# della 1.12.0 era GPL v3) e contiene Qt e PySide6 (LGPL v3), Python e altre
# librerie libere: chi riceve il programma deve ricevere anche gli avvisi e i
# testi delle licenze. Si leggono da Aiuto > Informazioni sul programma >
# Licenze (app/gui/licenze_dialog.py). La LGPL richiama la GPL v3 e chiede che
# il suo testo accompagni le librerie: è licenze/GPL-3.0.txt, che non è la
# licenza del programma. Se un file manca la build si ferma: meglio nessun
# eseguibile che un eseguibile senza licenze.
for _nome in ("LICENSE", "THIRD_PARTY_NOTICES.txt"):
    if not (ROOT / _nome).is_file():
        raise SystemExit(f"[build.spec] manca il file {_nome}: senza le licenze "
                         "il programma non si può distribuire.")
    datas.append((str(ROOT / _nome), "."))
for _nome in ("GPL-3.0.txt", "LGPL-3.0.txt", "Python-LICENSE.txt"):
    if not (ROOT / "licenze" / _nome).is_file():
        raise SystemExit(f"[build.spec] manca il file licenze/{_nome}: senza le "
                         "licenze il programma non si può distribuire.")
    datas.append((str(ROOT / "licenze" / _nome), "licenze"))

# Le librerie che finiscono nel programma (le stesse di THIRD_PARTY_NOTICES.txt).
# Di ognuna si copiano i file di licenza che la libreria stessa distribuisce
# nella propria cartella .dist-info: così il testo è sempre quello della
# versione davvero usata. Qt for Python (PySide6, shiboken6) non è in elenco di
# proposito: il suo pacchetto contiene solo la licenza commerciale, mentre qui
# si usa secondo la LGPL v3, il cui testo è licenze/LGPL-3.0.txt.
from importlib import metadata as _md

LIBRERIE_CON_LICENZA = (
    "requests", "urllib3", "certifi", "charset-normalizer", "idna", "openpyxl",
    "et_xmlfile", "reportlab", "pdfminer.six", "cryptography", "cffi", "xlrd",
    "pillow", "pyinstaller", "pyinstaller-hooks-contrib",
)
_QT_PER_PYTHON = {"pyside6", "pyside6-essentials", "pyside6-addons", "shiboken6"}


def _nome_normale(nome):
    return re.sub(r"[-_.]+", "-", nome).lower()


for _libreria in LIBRERIE_CON_LICENZA:
    _dist = _md.distribution(_libreria)
    _trovati = 0
    for _f in _dist.files or []:
        _parti = str(_f).replace("\\", "/").split("/")
        if not _parti[0].endswith(".dist-info"):
            continue
        if "licenses" in _parti[1:-1]:
            _sotto = _parti[_parti.index("licenses", 1) + 1:-1]
        elif len(_parti) == 2 and _parti[-1].upper().startswith(
                ("LICEN", "COPYING", "NOTICE", "AUTHORS")):
            _sotto = []
        else:
            continue
        _percorso = Path(_dist.locate_file(_f))
        if _percorso.is_file():
            datas.append((str(_percorso),
                          "/".join(["licenze/" + _dist.metadata["Name"]] + _sotto)))
            _trovati += 1
    if not _trovati:
        raise SystemExit(f"[build.spec] la libreria {_libreria} non ha file di licenza "
                         "nella propria cartella .dist-info: la build si ferma.")
# La licenza dei font Bitstream Vera (gli unici font di ReportLab che restano).
datas += [(src, "licenze/reportlab") for src, dest in _dati_reportlab
          if Path(src).name.lower() == "bitstream-vera-license.txt"]

excludes = [
    # 1.12.0 - setuptools e i suoi compagni non servono al programma: entravano
    # solo perché urllib3 prova un «from backports import zstd» facoltativo e
    # PyInstaller risolve «backports» dentro setuptools, trascinandosi dietro
    # una libreria la cui versione non è fissata in requirements-versioni.txt
    # e che non ha avviso di licenza. Senza, urllib3 lavora come fuori dall'EXE.
    # «backports» e «distutils» NON vanno scritti qui: PyInstaller li tratta come
    # altri nomi di parti di setuptools e, se li trova esclusi, si ferma con un
    # errore. Escluso setuptools, spariscono da soli.
    "setuptools", "_distutils_hack", "pkg_resources",
    # Qt non usato: riduce l'EXE di parecchie decine di MB
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.QtQuick", "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.Qt3DRender",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtBluetooth",
    "PySide6.QtNfc", "PySide6.QtPositioning", "PySide6.QtSensors", "PySide6.QtCharts",
    "PySide6.QtDataVisualization", "PySide6.QtSerialPort", "PySide6.QtTest",
    "PySide6.QtDesigner", "PySide6.QtUiTools",
    # ATTENZIONE - NON escludere shiboken6 ne' QtOpenGL:
    # shiboken6 e' il ponte C++/Python su cui poggia TUTTO PySide6, e QtWidgets
    # su Windows carica QtOpenGL. Escludendoli l'eseguibile continuava a
    # funzionare in modalita' --cli (che non importa Qt) ma NON apriva la
    # finestra: sintomo osservato il 14/09/2026, doppio clic senza effetto.
    # librerie non necessarie
    "matplotlib", "scipy", "tkinter", "PyQt5", "PyQt6", "IPython", "notebook",
    "pytest", "playwright", "selenium",
    # 1.3.2 - la rete passa da requests, non da Qt
    "PySide6.QtNetwork",
    # 1.3.2 - Pillow serve a ReportLab (lo importa sempre), ma il report e'
    # tutto vettoriale: niente formati AVIF/WebP, profili colore, Tk o Qt.
    "PIL._avif", "PIL.AvifImagePlugin", "PIL._webp", "PIL.WebPImagePlugin",
    "PIL._imagingcms", "PIL.ImageCms", "PIL._imagingtk", "PIL.ImageTk", "PIL.ImageQt",
]

a = Analysis(
    ["main.py"],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Python e Qt possono distribuire versioni diverse dello stesso runtime MSVC.
# Windows carica prima la copia nella radice del bundle: scegli la versione
# piu' recente gia' raccolta anche per quella destinazione.
if sys.platform == "win32":
    import pefile

    # Windows 10/11 fornisce UCRT e gli API set. Copie trovate casualmente
    # nel PATH (es. librerie di altri programmi) possono essere obsolete
    # e far fallire l'import di Qt con "procedura specificata" mancante.
    a.binaries = [(dest, source, kind) for dest, source, kind in a.binaries
                  if Path(dest).name.lower() != "ucrtbase.dll"
                  and not Path(dest).name.lower().startswith(("api-ms-win-", "ext-ms-win-"))]

    def runtime_version(path):
        with pefile.PE(path, fast_load=True) as pe:
            pe.parse_data_directories(
                directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
            info = pe.VS_FIXEDFILEINFO[0]
            return info.FileVersionMS, info.FileVersionLS

    for runtime in ("vcruntime140.dll", "vcruntime140_1.dll"):
        candidates = [source for dest, source, kind in a.binaries
                      if Path(dest).name.lower() == runtime]
        if candidates:
            newest = max(candidates, key=runtime_version)
            a.binaries = [(dest, newest if Path(dest).name.lower() == runtime else source, kind)
                          for dest, source, kind in a.binaries]

# ---------------------------------------------------------------------------
# 1.3.2 - eseguibile piu' leggero. Gli hook di PySide6 includono plugin e
# librerie che una finestra QtWidgets non usa; ogni MB in meno e' un MB in meno
# da scompattare in %TEMP% a ogni avvio. Verificato con --selftest-gui, con la
# finestra vera (Windows) e con export Excel/PDF dall'eseguibile.
# NON toccare: Qt6OpenGL (QtWidgets lo carica su Windows), shiboken6, qwindows,
# qoffscreen (serve a --selftest-gui), qsvg/qsvgicon (icone del tema Fusion),
# qico/qjpeg/qgif (immagini comuni), le DLL di Python e di SSL (HTTPS).
_SCARTA_FILE = {
    "opengl32sw.dll",            # 20 MB: OpenGL via software, la finestra non usa OpenGL
    "qt6pdf.dll", "qpdf.dll",    # plugin per aprire PDF come immagini
    "qt6network.dll",            # rete di Qt (il programma usa requests)
    "qdirect2d.dll", "qminimal.dll",
    "qwebp.dll", "qtiff.dll", "qicns.dll", "qtga.dll", "qwbmp.dll",
}
_SCARTA_PREFISSI = ("qt6quick", "qt6qml", "qt6virtualkeyboard")   # QML / tastiera virtuale
_SCARTA_CARTELLE = ("plugins/platforminputcontexts", "plugins/tls",
                    "plugins/networkinformation", "plugins/generic")
_TRADUZIONI_TENUTE = {f"{t}_{l}.qm" for t in ("qtbase", "qt") for l in ("it", "fr", "de", "es")}


def _da_scartare(dest):
    d = dest.replace("\\", "/").lower()
    nome = d.rsplit("/", 1)[-1]
    if nome in _SCARTA_FILE or nome.startswith(_SCARTA_PREFISSI):
        return True
    if any(c in d for c in _SCARTA_CARTELLE):
        return True
    if "pyside6/translations/" in d and nome not in _TRADUZIONI_TENUTE:
        return True
    # 1.12.0 - le tabelle CMap di pdfminer (7,9 MB, le aggiunge il suo hook) e i
    # font di ReportLab senza licenza di ridistribuzione: vedi sopra, ai «datas».
    if "pdfminer/cmap/" in d:
        return True
    if "reportlab/fonts/" in d and nome not in _FONT_RL_TENUTI:
        return True
    return False


_prima = len(a.binaries) + len(a.datas)
a.binaries = [x for x in a.binaries if not _da_scartare(x[0])]
a.datas = [x for x in a.datas if not _da_scartare(x[0])]
print(f"[build.spec] file esclusi per alleggerire l'eseguibile: "
      f"{_prima - len(a.binaries) - len(a.datas)}")

# 1.12.0 - controllo delle licenze sul contenuto vero dell'eseguibile: ogni
# libreria che PyInstaller ha raccolto deve essere fra quelle di cui si portano
# licenza e avviso (oppure Qt for Python, che ha la sua sezione). Così una
# libreria entrata per caso, com'era successo con setuptools, ferma la build
# invece di essere distribuita senza licenza.
_di_chi = _md.packages_distributions()
_raccolte = set()
for _voce in list(a.pure) + list(a.binaries):
    _primo = _voce[0].replace("\\", "/").split("/")[0].split(".")[0]
    _raccolte.update(_nome_normale(n) for n in _di_chi.get(_primo, ()))
_senza_licenza = sorted(_raccolte - {_nome_normale(n) for n in LIBRERIE_CON_LICENZA}
                        - _QT_PER_PYTHON)
if _senza_licenza:
    raise SystemExit(
        "[build.spec] nell'eseguibile sono entrate librerie senza licenza e senza avviso: "
        + ", ".join(_senza_licenza) + ". Vanno escluse (elenco «excludes») oppure aggiunte "
        "a LIBRERIE_CON_LICENZA, a THIRD_PARTY_NOTICES.txt e a requirements-versioni.txt.")
if any(x[0].lower().endswith((".pfb", ".afm")) for x in a.datas):
    raise SystemExit("[build.spec] fra i file ci sono font Type 1 (.pfb/.afm): "
                     "non si possono ridistribuire, la build si ferma.")
print(f"[build.spec] librerie con licenza nell'eseguibile: {', '.join(sorted(_raccolte))}")

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

#: 1.13.0 - nome del file eseguibile (ImieiETF.exe) e della cartella della versione
#: a cartella: è il nome del programma, una parola sola. Lo ripetono l'installatore,
#: i file .bat e il flusso di GitHub, che cercano il file con questo nome.
NOME_ESEGUIBILE = "ImieiETF"


# ---------------------------------------------------------------------------
# 1.8.0 - dati di versione di Windows (Proprietà > Dettagli, Gestione attività,
# SmartScreen). Ricavati da app/config.py: nessun dato personale, nessun nome di
# persona o di società. Dalla 1.12.0 anche il nome visibile (NOME_PROGRAMMA,
# l'unico punto che lo scrive): SignPath confronta ProductName con le sue
# configurazioni (distribuzione/signpath).
def _versione_windows():
    import re
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
        VSVersionInfo,
    )
    testo = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
    versione = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"', testo, re.M).group(1)
    nome = re.search(r'^NOME_PROGRAMMA\s*=\s*"([^"]+)"', testo, re.M).group(1)
    numeri =tuple((int(x) for x in (versione.split(".") + ["0", "0", "0"])[:4]))
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numeri, prodvers=numeri, mask=0x3F, flags=0x0, OS=0x40004,
                          fileType=0x1, subtype=0x0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable("041004B0", [
                StringStruct("CompanyName", nome),
                StringStruct("FileDescription", nome + " - analisi look-through "
                                                       "di portafogli di ETF UCITS"),
                StringStruct("FileVersion", versione),
                StringStruct("InternalName", NOME_ESEGUIBILE),
                StringStruct("OriginalFilename", NOME_ESEGUIBILE + ".exe"),
                StringStruct("ProductName", nome),
                StringStruct("ProductVersion", versione),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0410, 1200])]),
        ])


VERSIONE_WINDOWS = _versione_windows() if sys.platform == "win32" else None
#: 1.8.0 - versione "a cartella" per l'installatore (vedi docstring)
A_CARTELLA = os.environ.get("ETFPA_BUILD_CARTELLA", "").strip() in ("1", "si", "yes", "true")

_OPZIONI_EXE = dict(
    name=NOME_ESEGUIBILE,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                 # UPX puo' far scattare falsi positivi antivirus
    upx_exclude=[],
    console=False,             # applicazione con interfaccia grafica
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(icon_path) if icon_path.exists() else None,
    version=VERSIONE_WINDOWS,
)

if A_CARTELLA:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **_OPZIONI_EXE)
    coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False,
                   upx_exclude=[], name=NOME_ESEGUIBILE)
else:
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        runtime_tmpdir=None,
        **_OPZIONI_EXE,
    )
