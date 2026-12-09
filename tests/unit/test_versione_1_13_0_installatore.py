"""1.13.0: il programma si chiama ImieiETF. Installatore, script di compilazione e kit di
distribuzione usano il nome nuovo (eseguibile ImieiETF.exe, installatore
ImieiETF_Setup_<versione>.exe, pacchetto ImieiETF_<versione>_x64.msix); il nome tecnico
ETFPortfolioAnalyzer (APP_NAME: cartella dei dati, chiave del registro) e l'AppId
dell'installatore restano quelli di prima, così chi aggiorna non perde nulla.

Chi aggiorna da una versione con il nome di prima: l'installatore toglie il vecchio
eseguibile e le vecchie icone ([InstallDelete]) e ricrea le icone con il nome nuovo.

Nessuna compilazione e nessuna installazione: questi test leggono i file. La prova vera
dell'installatore (con i file finti lasciati da una versione precedente) la fa il flusso
di GitHub, nel passo «Prova dell'installatore».
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)

import fnmatch
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from app.config import APP_NAME, NOME_PROGRAMMA

RADICE = Path(__file__).resolve().parents[2]
ISS = RADICE / "installer" / "ImieiETF.iss"
FLUSSO = RADICE / ".github" / "workflows" / "rilascio.yml"
NOTE = RADICE / "distribuzione" / "NOTE_RILASCIO.md"
SIGNPATH = RADICE / "distribuzione" / "signpath"
MSIX = RADICE / "distribuzione" / "msix"
SCRIPT_BAT = ("build.bat", "ESEGUI_TUTTO.bat", "COMPILA_SU_QUESTO_PC.bat",
              "tools/crea_installatore.bat")
NS_SIGNPATH = "{http://signpath.io/artifact-configuration/v1}"
NS_APPX = "{http://schemas.microsoft.com/appx/manifest/foundation/windows10}"

NOME = "ImieiETF"
NOME_DI_PRIMA = "ETF Portfolio Analyzer"
NOMI_DI_PRIMA = ("ETFPortfolioAnalyzer", NOME_DI_PRIMA, "etf-" + "portfolio-analyzer")
# il nome tecnico: non cambia mai (cartella dei dati, registro)
NOME_TECNICO = "ETFPortfolioAnalyzer"
APP_ID = "AppId={{8C1F2B7E-5A4D-4F3B-9E2A-6D1C0B7A9E41}"
CHIAVE = "Software\\ETFPortfolioAnalyzer\\ETFPortfolioAnalyzer"
# le quattro righe che tolgono ciò che ha lasciato una versione con il nome di prima
RIGHE_NOME_DI_PRIMA = (
    'Type: files; Name: "{app}\\ETFPortfolioAnalyzer.exe"',
    'Type: files; Name: "{autoprograms}\\ETF Portfolio Analyzer.lnk"',
    'Type: files; Name: "{autoprograms}\\ETF Portfolio Analyzer - *.lnk"',
    'Type: files; Name: "{autodesktop}\\ETF Portfolio Analyzer.lnk"',
)
# le righe che c'erano già e devono restare
RIGHE_DI_SEMPRE = (
    'Type: filesandordirs; Name: "{app}\\_internal"',
    'Type: filesandordirs; Name: "{app}\\licenze"',
    'Type: files; Name: "{autoprograms}\\{#AppNome} - *.lnk"',
)


def _iss() -> str:
    return ISS.read_text(encoding="utf-8-sig")


def _definizione(nome: str) -> str:
    trovata = re.search(rf'(?m)^\s*#define {nome} "([^"]*)"$', _iss())
    assert trovata, f"#define {nome} non trovato"
    return trovata.group(1)


def _sezione(nome: str) -> list[str]:
    """Le righe di una sezione dell'installatore, senza commenti e righe vuote."""
    righe, dentro = [], False
    for riga in _iss().splitlines():
        if re.match(r"^\[\w+\]\s*$", riga):
            dentro = riga.strip() == f"[{nome}]"
            continue
        if dentro and riga.strip() and not riga.lstrip().startswith(";"):
            righe.append(riga)
    return righe


def _espandi(testo: str) -> str:
    """Come il preprocessore di Inno Setup: AppNome e AppExe al posto dei segnaposto."""
    for nome in ("AppNome", "AppExe"):
        testo = testo.replace("{#" + nome + "}", _definizione(nome))
    return testo


def _icone(radice: str) -> set[str]:
    """I file .lnk che l'installatore crea in {autoprograms} o {autodesktop}, in tutte
    le lingue, con il nome scritto in AppNome."""
    nomi_guida = dict(re.findall(r"(?m)^(\w\w)\.NomeGuida=(.+)$", _iss()))
    assert set(nomi_guida) == {"it", "en", "fr", "de", "es"}, nomi_guida
    icone = set()
    for riga in _sezione("Icons"):
        trovata = re.match(r'Name: "\{' + radice + r'\}\\([^"]+)"', riga)
        if not trovata:
            continue
        nome = _espandi(trovata.group(1))
        for testo in (nomi_guida.values() if "{cm:NomeGuida}" in nome else ("",)):
            icone.add(nome.replace("{cm:NomeGuida}", testo) + ".lnk")
    return icone


def _corrisponde(nome: str, modello: str) -> bool:
    """Il carattere jolly di [InstallDelete], senza distinguere le maiuscole (Windows)."""
    return fnmatch.fnmatchcase(nome.lower(), modello.lower())


def _senza(testo: str, ammessi: tuple[str, ...]) -> str:
    for ammesso in ammessi:
        testo = testo.replace(ammesso, "")
    return testo


class TestNomeNuovo(unittest.TestCase):
    def test_nome_visibile_ed_eseguibile(self):
        self.assertEqual(NOME_PROGRAMMA, NOME)
        self.assertEqual(_definizione("AppNome"), NOME_PROGRAMMA)
        self.assertEqual(_definizione("AppExe"), f"{NOME}.exe")
        self.assertEqual(_definizione("Sorgente"), "..\\dist_cartella\\ImieiETF")
        setup = _sezione("Setup")
        self.assertIn("OutputBaseFilename=ImieiETF_Setup_{#AppVer}", setup)
        # installazioni nuove: ...\Programs\ImieiETF (per un solo utente) o Program Files
        self.assertIn("DefaultDirName={autopf}\\{#AppNome}", setup)
        self.assertIn("AppName={#AppNome}", setup)
        self.assertIn("VersionInfoProductName={#AppNome}", setup)
        self.assertIn("UninstallDisplayIcon={app}\\{#AppExe}", setup)
        run = _sezione("Run")
        self.assertTrue(run and all("{app}\\{#AppExe}" in r for r in run), run)

    def test_il_file_dell_installatore_ha_il_nome_nuovo(self):
        self.assertTrue(ISS.is_file())
        self.assertFalse((RADICE / "installer" / "ETFPortfolioAnalyzer.iss").exists())
        self.assertEqual(sorted(p.name for p in (RADICE / "installer").glob("*.iss")),
                         ["ImieiETF.iss"])

    def test_il_nome_tecnico_non_cambia(self):
        """Cartella dei dati, chiave del registro e AppId: chi aggiorna non perde nulla."""
        self.assertEqual(APP_NAME, NOME_TECNICO)
        self.assertIn(APP_ID, _sezione("Setup"))
        registro = _sezione("Registry")
        self.assertEqual(len(registro), 2, registro)
        for riga in registro:
            self.assertIn(f'Root: HKCU; Subkey: "{CHIAVE}\\interfaccia";', riga)
        codice = "\n".join(_sezione("Code"))
        self.assertIn(f"RegKeyExists(HKCU, '{CHIAVE}')", codice)
        self.assertIn("ExpandConstant('{localappdata}\\ETFPortfolioAnalyzer')", codice)
        self.assertIn("RegDeleteKeyIncludingSubkeys(HKCU, 'Software\\ETFPortfolioAnalyzer')",
                      codice)
        # la domanda alla disinstallazione resta (predefinito: no)
        self.assertIn("MB_DEFBUTTON2", codice)

    def test_il_nome_di_prima_solo_dove_serve(self):
        """Fuori dai commenti il nome di prima resta solo nel nome tecnico (registro,
        cartella dei dati) e nelle righe che tolgono i file di una versione precedente."""
        for riga in _iss().splitlines():
            if riga.lstrip().startswith(";") or not any(n in riga for n in NOMI_DI_PRIMA):
                continue
            with self.subTest(riga=riga):
                ammessa = (riga in RIGHE_NOME_DI_PRIMA
                           or (riga.startswith("Root: HKCU;") and CHIAVE in riga)
                           or "'Software\\ETFPortfolioAnalyzer" in riga
                           or "'{localappdata}\\ETFPortfolioAnalyzer'" in riga)
                self.assertTrue(ammessa)


class TestChiAggiorna(unittest.TestCase):
    """Chi aggiorna da una versione con il nome di prima (fino alla 1.12.0)."""

    def test_install_delete_toglie_eseguibile_e_icone_di_prima(self):
        righe = _sezione("InstallDelete")
        for riga in RIGHE_NOME_DI_PRIMA + RIGHE_DI_SEMPRE:
            self.assertIn(riga, righe)
        self.assertEqual(len(righe), len(set(righe)), righe)
        # nessuna di queste righe può toccare i dati: stanno fuori dalla cartella del
        # programma, in %LOCALAPPDATA%\ETFPortfolioAnalyzer
        for riga in righe:
            self.assertNotIn("{localappdata}", riga)
            self.assertNotIn("{userappdata}", riga)

    def test_i_caratteri_jolly_colpiscono_solo_cio_che_devono(self):
        """«{#AppNome} - *.lnk» toglie le guide di una lingua scelta prima, non l'icona
        del programma; le righe con il nome di prima tolgono tutte le icone di allora e
        nessuna di quelle nuove."""
        nuove = _icone("autoprograms")
        nomi_guida = set(re.findall(r"(?m)^\w\w\.NomeGuida=(.+)$", _iss()))
        # programma + guida (in inglese e in francese la guida ha lo stesso nome)
        self.assertEqual(len(nuove), 1 + len(nomi_guida), nuove)
        self.assertIn(f"{NOME}.lnk", nuove)
        vecchie = {n.replace(NOME, NOME_DI_PRIMA, 1) for n in nuove}
        modelli = {}
        for riga in _sezione("InstallDelete"):
            trovata = re.match(r'Type: files; Name: "\{autoprograms\}\\([^"]+)"$', riga)
            if trovata:
                modelli[trovata.group(1)] = _espandi(trovata.group(1))
        self.assertEqual(set(modelli), {"{#AppNome} - *.lnk", f"{NOME_DI_PRIMA}.lnk",
                                        f"{NOME_DI_PRIMA} - *.lnk"})
        guide_nuove = {n for n in nuove if n != f"{NOME}.lnk"}
        tolte_nuove = {n for n in nuove for m in modelli.values() if _corrisponde(n, m)}
        self.assertEqual(tolte_nuove, guide_nuove)
        tolte_vecchie = {n for n in vecchie for m in modelli.values() if _corrisponde(n, m)}
        self.assertEqual(tolte_vecchie, vecchie)
        # sul desktop: il nome di prima va via, quello nuovo si crea (se scelto)
        desktop = _icone("autodesktop")
        self.assertEqual(desktop, {f"{NOME}.lnk"})
        self.assertIn('Type: files; Name: "{autodesktop}\\ETF Portfolio Analyzer.lnk"',
                      _sezione("InstallDelete"))
        self.assertIn('Name: "{autodesktop}\\{#AppNome}"; Filename: "{app}\\{#AppExe}"; '
                      'Tasks: desktopicon', _sezione("Icons"))

    def test_cartella_e_scelte_dell_installazione_precedente(self):
        """UsePreviousAppDir e UsePreviousTasks restano al valore predefinito (yes): la
        cartella dell'installazione precedente resta quella, e l'icona sul desktop si
        ricrea con il nome nuovo se era stata scelta."""
        setup = _sezione("Setup")
        for direttiva in ("UsePreviousAppDir", "UsePreviousTasks", "UsePreviousSetupType"):
            for riga in setup:
                if riga.lower().startswith(direttiva.lower() + "="):
                    self.assertEqual(riga.split("=", 1)[1].strip().lower(), "yes", riga)
        commenti = _iss()
        self.assertIn("UsePreviousAppDir", commenti)
        self.assertIn("UsePreviousTasks", commenti)


class TestScriptEFlusso(unittest.TestCase):
    def test_gli_script_di_compilazione_usano_il_nome_nuovo(self):
        for nome in SCRIPT_BAT:
            with self.subTest(file=nome):
                dati = (RADICE / nome).read_bytes()
                self.assertTrue(dati.isascii())
                self.assertEqual(dati.count(b"\n"), dati.count(b"\r\n"))
                testo = dati.decode("ascii")
                for vecchio in NOMI_DI_PRIMA:
                    self.assertNotIn(vecchio, testo)
                self.assertIn("ImieiETF.exe", testo)
                if nome != "tools/crea_installatore.bat":
                    self.assertIn('tasklist /fi "IMAGENAME eq ImieiETF.exe"', testo)
        bat = (RADICE / "tools" / "crea_installatore.bat").read_text(encoding="ascii")
        self.assertIn(" installer\\ImieiETF.iss", bat)
        self.assertIn('set "CARTELLA=%LAVORO%\\cartella\\ImieiETF"', bat)
        self.assertIn('if not exist "dist\\ImieiETF_Setup_%VER%.exe" (', bat)
        self.assertIn(f'--nome "{_definizione("AppNome")}" --versione %VER%', bat)
        strumento = (RADICE / "tools" / "taglia_versione_installatore.py").read_text(
            encoding="utf-8")
        for vecchio in NOMI_DI_PRIMA:
            self.assertNotIn(vecchio, strumento)

    def test_il_flusso_usa_il_nome_nuovo(self):
        flusso = FLUSSO.read_text(encoding="utf-8")
        self.assertNotIn("ETFPortfolioAnalyzer.iss", flusso)
        self.assertIn('"/DSorgente=$PWD\\cartella\\ImieiETF" "/DUscita=$PWD\\dist" '
                      "installer\\ImieiETF.iss", flusso)
        for pezzo in ("dist\\ImieiETF.exe --cli --providers",
                      "cartella\\ImieiETF\\ImieiETF.exe --selftest-gui",
                      '"dist\\ImieiETF_Setup_$v.exe" --nome "ImieiETF" --versione $v',
                      "$dati.ProductName -cne 'ImieiETF'",
                      '--title "ImieiETF $v"',
                      "name: ImieiETF-${{ steps.versione.outputs.versione }}",
                      "STORE_DISPLAY_NAME: ${{ vars.STORE_DISPLAY_NAME || 'ImieiETF' }}",
                      "Cartella             = 'cartella/ImieiETF'",
                      "$testo.Replace('github.com/<utente>/ImieiETF', "):
            self.assertIn(pezzo, flusso)
        # il nome di prima resta solo nella chiave del registro (nome tecnico) e nei file
        # finti della prova di chi aggiorna
        ammessi = ("'HKCU:\\Software\\ETFPortfolioAnalyzer\\ETFPortfolioAnalyzer\\interfaccia'",
                   "'HKCU:\\Software\\ETFPortfolioAnalyzer'", "'ETFPortfolioAnalyzer.exe'",
                   "'ETF Portfolio Analyzer.lnk'", "'ETF Portfolio Analyzer - Guide.lnk'")
        resto = _senza(flusso, ammessi)
        for vecchio in NOMI_DI_PRIMA:
            self.assertNotIn(vecchio, resto)

    def test_la_prova_dell_installatore_cerca_il_nome_nuovo_e_toglie_quello_vecchio(self):
        flusso = FLUSSO.read_text(encoding="utf-8")
        passo = flusso[flusso.index("- name: Prova dell'installatore"):]
        passo = passo[:passo.index("\n      - name: ", 1)]
        for pezzo in ('Test-Path "$dove\\ImieiETF.exe"', '"`"$dove\\ImieiETF.exe`" --selftest-gui',
                      "Join-Path $menu 'ImieiETF.lnk'",
                      "if (Test-Path 'HKCU:\\Software\\ETFPortfolioAnalyzer')"):
            self.assertIn(pezzo, passo)
        # i file finti di una versione precedente si creano prima dell'installazione e
        # devono essere spariti subito dopo
        creati = passo.index("Set-Content -LiteralPath $f")
        installa = passo.index("Start-Process $setup")
        controllo = passo.index("$rimasti = @($vecchi | Where-Object")
        self.assertLess(passo.index("if (Test-Path 'HKCU:"), creati)
        self.assertLess(creati, installa)
        self.assertLess(installa, controllo)
        self.assertLess(controllo, passo.index("--selftest-gui"))
        # e sono proprio i nomi che l'installatore toglie (installazione di prova in inglese)
        lingua = re.search(r"'/LANG=(\w+)'", passo).group(1)
        guida = dict(re.findall(r"(?m)^(\w\w)\.NomeGuida=(.+)$", _iss()))[lingua]
        finti = re.findall(r"Join-Path \$(dove|menu|scrivania) '([^']+)'", passo)
        posti = {"dove": "{app}", "menu": "{autoprograms}", "scrivania": "{autodesktop}"}
        vecchi = [(posti[p], n) for p, n in finti if n != "ImieiETF.lnk"]
        self.assertEqual(vecchi, [("{app}", "ETFPortfolioAnalyzer.exe"),
                                  ("{autoprograms}", "ETF Portfolio Analyzer.lnk"),
                                  ("{autoprograms}", f"ETF Portfolio Analyzer - {guida}.lnk"),
                                  ("{autodesktop}", "ETF Portfolio Analyzer.lnk")])
        modelli = [re.match(r'Type: files; Name: "(\{\w+\})\\([^"]+)"$', r).groups()
                   for r in RIGHE_NOME_DI_PRIMA]
        for posto, nome in vecchi:
            with self.subTest(file=nome):
                self.assertTrue(any(p == posto and _corrisponde(nome, m) for p, m in modelli))


class TestSignPathEMsix(unittest.TestCase):
    def _pe_file(self, nome: str) -> list[ET.Element]:
        radice = ET.parse(SIGNPATH / nome).getroot()
        return list(radice.iter(NS_SIGNPATH + "pe-file"))

    def test_signpath_e_flusso_coerenti(self):
        flusso = FLUSSO.read_text(encoding="utf-8")
        programmi = self._pe_file("artifact-configuration-programmi.xml")
        self.assertEqual(sorted(p.get("path") for p in programmi),
                         ["cartella/ImieiETF.exe", "portatile/ImieiETF.exe"])
        for pe in programmi:
            # il flusso rimette al loro posto proprio i file che SignPath ha firmato
            self.assertIn(f"Copy-Item firmati/{pe.get('path')} ", flusso)
        installatore = self._pe_file("artifact-configuration-installatore.xml")
        self.assertEqual([p.get("path") for p in installatore], ["ImieiETF_Setup.exe"])
        self.assertIn("da_firmare_2\\ImieiETF_Setup.exe", flusso)
        self.assertIn("Copy-Item firmati_2\\ImieiETF_Setup.exe $setup", flusso)
        for pe in programmi + installatore:
            self.assertEqual(pe.get("product-name"), NOME)
        for percorso in sorted(SIGNPATH.glob("*.xml")):
            with self.subTest(file=percorso.name):
                testo = percorso.read_text(encoding="utf-8")
                for vecchio in NOMI_DI_PRIMA:
                    self.assertNotIn(vecchio, testo)
        self.assertIn("installer/ImieiETF.iss",
                      (SIGNPATH / "artifact-configuration-installatore.xml").read_text(
                          encoding="utf-8"))

    def test_msix_con_il_nome_nuovo_e_i_dati_di_sempre(self):
        testo = (MSIX / "AppxManifest.xml").read_text(encoding="utf-8")
        app = ET.fromstring(testo).find(f"{NS_APPX}Applications/{NS_APPX}Application")
        self.assertEqual(app.get("Id"), NOME)
        self.assertEqual(app.get("Executable"), f"{NOME}.exe")
        # nel manifest il nome di prima resta solo nel commento sulla cartella dei dati
        self.assertNotIn(NOME_TECNICO, _senza(testo, ("LocalCache/ETFPortfolioAnalyzer",)))
        self.assertNotIn(NOME_DI_PRIMA, testo)
        script = (MSIX / "crea_msix.ps1").read_text(encoding="utf-8")
        for pezzo in ('[string] $DisplayName = "ImieiETF"', "Join-Path $Cartella 'ImieiETF.exe'",
                      '"ImieiETF_${Versione}_x64.msix"', "-Cartella cartella/ImieiETF ",
                      "-IdentityName 12345Nome.ImieiETF "):
            self.assertIn(pezzo, script)
        for percorso in (MSIX / "crea_msix.ps1", MSIX / "crea_loghi.py"):
            testo = percorso.read_text(encoding="utf-8")
            for vecchio in NOMI_DI_PRIMA:
                self.assertNotIn(vecchio, testo, percorso.name)


class TestNoteDiRilascio(unittest.TestCase):
    def test_file_con_il_nome_nuovo_e_nota_per_chi_aggiorna(self):
        note = NOTE.read_text(encoding="utf-8")
        self.assertTrue(note.startswith("## ImieiETF {VERSIONE}\n"))
        italiano, inglese = note.split("\n### English\n")
        for parte in (italiano, inglese):
            for pezzo in ("| `ImieiETF_Setup_{VERSIONE}.exe` |", "| `ImieiETF.exe` |",
                          "`ETFPortfolioAnalyzer.exe`"):
                self.assertIn(pezzo, parte)
        # il nome di prima compare solo nei due paragrafi per chi aggiorna
        righe = [r for r in note.splitlines() if any(n in r for n in NOMI_DI_PRIMA)]
        self.assertEqual(len(righe), 2, righe)
        self.assertTrue(righe[0].startswith("**Se avevi una versione con il nome di prima.**"))
        self.assertTrue(righe[1].startswith("**If you had a version with the old name.**"))
        for riga in righe:
            self.assertIn("1.12.0", riga)


if __name__ == "__main__":
    unittest.main()
