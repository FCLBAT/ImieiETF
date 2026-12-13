"""Kit di distribuzione gratuita (dalla 1.11.0, rivisto nella 1.12.0; dalla 1.13.0
con il nome ImieiETF): flusso di GitHub, firma SignPath e pacchetto MSIX.

Il kit vive in .github/workflows/rilascio.yml, in distribuzione/ e in
tools/taglia_versione_installatore.py. Questi test non firmano nulla, non
installano nulla e non usano la rete: controllano che i pezzi restino coerenti
fra loro e con il programma (nome e versione nei dati dell'eseguibile, che
SignPath Foundation confronta con la configurazione), anche quando cambia la
versione, e che il flusso arrivi in fondo anche su un repository appena
pubblicato, senza alcuna impostazione.

Dalla 1.14.0 il repository ha un secondo flusso, la sentinella settimanale
(.github/workflows/sentinella.yml, con tools/sentinella.py): qui se ne controllano i
dati personali, i rimandi e i permessi, insieme a quelli del rilascio; il resto in
test_versione_1_14_0_sentinella.py.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)

import contextlib
import importlib.util
import io
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from app.config import APP_NAME, APP_VERSION, NOME_PROGRAMMA

RADICE = Path(__file__).resolve().parents[2]
DISTRIBUZIONE = RADICE / "distribuzione"
FLUSSI = RADICE / ".github" / "workflows"
FLUSSO = FLUSSI / "rilascio.yml"
# dalla 1.14.0: la sentinella settimanale delle fonti automatiche
SENTINELLA = FLUSSI / "sentinella.yml"
STRUMENTO_SENTINELLA = RADICE / "tools" / "sentinella.py"
STRUMENTO = RADICE / "tools" / "taglia_versione_installatore.py"
INSTALLATORE = RADICE / "installer" / "ImieiETF.iss"
NS_SIGNPATH = "{http://signpath.io/artifact-configuration/v1}"
NS_APPX = "{http://schemas.microsoft.com/appx/manifest/foundation/windows10}"
FRASE_SIGNPATH = ("Free code signing provided by [SignPath.io](https://about.signpath.io), "
                  "certificate by [SignPath Foundation](https://signpath.org)")
# il nome visibile del programma: è scritto una volta sola, in app/config.py. Il kit lo
# ripete (configurazioni di SignPath, manifesto MSIX, flusso, installatore) e questi
# test controllano che sia lo stesso
NOME_PRODOTTO = NOME_PROGRAMMA
# frasi decise dall'autore per la 1.12.0 (licenza, aiuto dell'IA, proposte di modifica)
LICENZA_EN = "free and open-source software under the MIT License, without any warranty"
LICENZA_IT = "software libero a codice aperto con licenza MIT, senza alcuna garanzia"
IA_EN = ("This program is developed with the help of an artificial intelligence (AI) "
         "assistant. Every version is tested by the author and by the automated tests "
         "before it is published.")
IA_IT = ("Questo programma è sviluppato con l'aiuto di un assistente di intelligenza "
         "artificiale (IA). Ogni versione è provata dall'autore e dai test automatici prima "
         "di essere pubblicata.")
PROPOSTE_EN = ("Pull requests are turned off: this repository is a copy of the project "
               "folder, so changes are never merged on GitHub. To propose a change, open an "
               "issue (you may attach a patch). Useful changes are brought into the project "
               "and published with the next version.")
PROPOSTE_IT = ("Le pull request sono disattivate: questo repository è una copia della "
               "cartella del progetto, quindi le modifiche non vengono mai unite su GitHub. "
               "Per proporre una modifica apri una segnalazione (issue), allegando se vuoi "
               "una patch. Le modifiche utili vengono riportate nel progetto e pubblicate con "
               "la versione successiva.")
# segnaposto del nome utente di GitHub in CODE_SIGNING_POLICY.md. Composto a pezzi: la
# copia pubblicata (PREPARA_REPOSITORY.bat) lo sostituisce in ogni file di testo, e
# questo file deve restare uguale
SEGNAPOSTO_UTENTE = "TUO" + "_UTENTE"
# file del kit che non sono testo: il controllo dei dati personali non li legge
ESTENSIONI_NON_DI_TESTO = (".png", ".jpg", ".jpeg", ".ico", ".msix", ".pdf", ".zip")

# --- i passi del flusso, nell'ordine, con la condizione che li accende ------------
SEMPRE = None
CON_FIRMA = "env.FIRMA == 'true'"
SOLO_RILASCIO = "env.RILASCIO == 'true'"
CON_STORE = "vars.STORE_IDENTITY_NAME != ''"
PACCHETTO_STORE = "vars.STORE_IDENTITY_NAME != '' && env.PROVA_FIRMA != 'true'"
TAG_O_FIRMA = "github.ref_type == 'tag' || env.FIRMA == 'true'"
PASSI = [
    ("Fine riga come sul PC (nessuna conversione)", SEMPRE),
    ("Codice", SEMPRE),
    ("Pagina sulla firma con il nome utente", TAG_O_FIRMA),
    ("Firma di prova richiesta, ma SignPath non è configurato",
     "env.PROVA_FIRMA == 'true' && env.FIRMA != 'true'"),
    ("Impostazioni di SignPath", CON_FIRMA),
    ("Python 3.12", SEMPRE),
    ("Dipendenze (versioni collaudate)", SEMPRE),
    ("Versione del programma", SEMPRE),
    ("Release già presenti per questo tag", SOLO_RILASCIO),
    ("Variabili del Microsoft Store", CON_STORE),
    ("Test automatici (senza rete)", SEMPRE),
    ("Avvisi di licenza con l'indirizzo vero del codice", SEMPRE),
    ("Note di rilascio", SEMPRE),
    ("Eseguibile portatile e versione a cartella", SEMPRE),
    ("Prova degli eseguibili", SEMPRE),
    ("Programmi da firmare", CON_FIRMA),
    ("Carica i programmi da firmare", CON_FIRMA),
    ("Firma dei programmi (SignPath Foundation, da approvare)", CON_FIRMA),
    ("Programmi firmati al loro posto", CON_FIRMA),
    ("Installatore (Inno Setup)", SEMPRE),
    ("Dati di versione dell'installatore (senza gli spazi di Inno Setup)", SEMPRE),
    ("Prova dell'installatore (installa, avvia, disinstalla)", SEMPRE),
    ("Installatore da firmare", CON_FIRMA),
    ("Carica l'installatore da firmare", CON_FIRMA),
    ("Firma dell'installatore (SignPath Foundation, da approvare)", CON_FIRMA),
    ("Installatore firmato al suo posto", CON_FIRMA),
    ("Programmi della corsa", SEMPRE),
    ("Bozza della release su GitHub", SOLO_RILASCIO),
    ("Pacchetto MSIX per il Microsoft Store", PACCHETTO_STORE),
    ("Carica il pacchetto MSIX (da inviare in Partner Center)", PACCHETTO_STORE),
]

# Azioni usate dal flusso e input che ciascuna accetta (letti nelle pagine ufficiali
# delle azioni il 07/12/2026): un input scritto male verrebbe ignorato in silenzio.
# Dalla 1.14.0 il flusso le indica con l'impronta del codice e la versione accanto.
AZIONE = re.compile(r"(?m)^        uses: ([\w./-]+)@[0-9a-f]{40}  # (v\d+)\.[\d.]+$")
AZIONI = {
    "actions/checkout@v7": {"persist-credentials"},
    "actions/setup-python@v7": {"python-version"},
    "actions/upload-artifact@v7": {"name", "path", "if-no-files-found", "retention-days",
                                   "compression-level", "overwrite", "include-hidden-files",
                                   "archive"},
    "signpath/github-action-submit-signing-request@v3": {
        "connector-url", "api-token", "organization-id", "project-slug",
        "signing-policy-slug", "artifact-configuration-slug", "github-artifact-id",
        "github-token", "parameters", "wait-for-completion",
        "wait-for-completion-timeout-in-seconds", "service-unavailable-timeout-in-seconds",
        "download-signed-artifact-timeout-in-seconds", "output-artifact-directory",
        "skip-decompress"},
}


def _testo(percorso: Path) -> str:
    return percorso.read_text(encoding="utf-8")


def _passi(flusso: str) -> list[tuple[str, str]]:
    """I passi del flusso, nell'ordine: (nome, testo del passo)."""
    pezzi = re.split(r"(?m)^      - name: ", flusso)[1:]
    return [(pezzo.split("\n", 1)[0].strip(), pezzo) for pezzo in pezzi]


def _passo(nome: str) -> str:
    return dict(_passi(_testo(FLUSSO)))[nome]


def _condizione(passo: str) -> str | None:
    trovata = re.search(r"(?m)^        if: (.+)$", passo)
    return trovata.group(1).strip() if trovata else None


def _posizione(nome: str) -> int:
    return [n for n, _ in PASSI].index(nome)


def _modulo(percorso: Path):
    """Carica uno script del kit come modulo, senza scrivere il file compilato (.pyc):
    una cartella __pycache__ dentro distribuzione/ verrebbe letta come testo dal
    controllo dei dati personali al lancio successivo dei test."""
    spec = importlib.util.spec_from_file_location(percorso.stem, percorso)
    modulo = importlib.util.module_from_spec(spec)
    scrive_pyc = sys.dont_write_bytecode
    sys.dont_write_bytecode = True          # niente __pycache__ dentro distribuzione/ e tools/
    try:
        spec.loader.exec_module(modulo)
    finally:
        sys.dont_write_bytecode = scrive_pyc
    return modulo


def _si_legge_come_testo(percorso: Path) -> bool:
    """No per immagini e archivi, e per ciò che sta in una cartella __pycache__ (lasciata
    da un lancio senza PYTHONDONTWRITEBYTECODE)."""
    return (percorso.suffix.lower() not in ESTENSIONI_NON_DI_TESTO
            and "__pycache__" not in percorso.parts)


def _file_di_testo_del_kit() -> list[Path]:
    """I file del kit letti come testo dal controllo dei dati personali: tutto ciò che
    sta in distribuzione/ (anche i file che restano sul PC, quando ci sono), tranne
    quelli che _si_legge_come_testo esclude."""
    file_kit = [RADICE / "CODE_SIGNING_POLICY.md", RADICE / "PRIVACY.md", FLUSSO, STRUMENTO,
                SENTINELLA, STRUMENTO_SENTINELLA,
                *sorted(p for p in DISTRIBUZIONE.rglob("*") if p.is_file())]
    return [p for p in file_kit if _si_legge_come_testo(p)]


def _eseguibile_finto(riempito: bool) -> tuple[bytes, int, int]:
    """Un eseguibile di Windows ridotto all'osso (intestazioni, una sezione di risorse
    con i soli dati di versione, altri dati in coda). Con riempito=True i testi sono
    allungati con spazi come fa Inno Setup. Restituisce i byte, la posizione dei dati
    di versione e la loro lunghezza."""
    def nodo(chiave, valore=b"", figli=b"", caratteri=None):
        corpo = chiave.encode("utf-16-le") + b"\0\0"
        corpo += b"\0" * (-(6 + len(corpo)) % 4) + valore
        if figli:
            corpo += b"\0" * (-(6 + len(corpo)) % 4) + figli
        binario = caratteri is None and bool(valore)
        dati = struct.pack("<HHH", 6 + len(corpo),
                           len(valore) if caratteri is None else caratteri,
                           0 if binario else 1) + corpo
        return dati + b"\0" * (-len(dati) % 4)

    def stringa(nome, testo, larghezza):
        if riempito:
            testo = testo.ljust(larghezza)
        return nodo(nome, (testo + "\0").encode("utf-16-le"), caratteri=len(testo) + 1)

    tabella = nodo("000004b0", figli=b"".join((
        stringa("Comments", "This installation was built with Inno Setup.", 0),
        stringa("LegalCopyright", "", 100),
        stringa("ProductName", NOME_PRODOTTO, 60),
        stringa("ProductVersion", APP_VERSION, 50))))
    versione = nodo("VS_VERSION_INFO", struct.pack("<I", 0xFEEF04BD) + b"\0" * 48,
                    nodo("StringFileInfo", figli=tabella))
    risorse = b"".join((
        struct.pack("<IIHHHH", 0, 0, 0, 0, 0, 1), struct.pack("<II", 16, 0x80000000 | 24),
        struct.pack("<IIHHHH", 0, 0, 0, 0, 0, 1), struct.pack("<II", 1, 0x80000000 | 48),
        struct.pack("<IIHHHH", 0, 0, 0, 0, 0, 1), struct.pack("<II", 0, 72),
        struct.pack("<IIII", 0x1000 + 88, len(versione), 0, 0), versione))
    opzionale = bytearray(224)
    struct.pack_into("<H", opzionale, 0, 0x10B)
    struct.pack_into("<II", opzionale, 96 + 2 * 8, 0x1000, len(risorse))
    sezione = b".rsrc\0\0\0" + struct.pack("<IIII", len(risorse), 0x1000, len(risorse), 0x200)
    testa = (b"MZ" + b"\0" * 58 + struct.pack("<I", 64) + b"PE\0\0"
             + struct.pack("<HHIIIHH", 0x14C, 1, 0, 0, 0, 224, 0x102)
             + bytes(opzionale) + sezione.ljust(40, b"\0"))
    coda = bytes(range(256)) * 4
    return testa.ljust(0x200, b"\0") + risorse + coda, 0x200 + 88, len(versione)


class TestPagineRichieste(unittest.TestCase):
    def test_licenza_mit(self):
        """Dalla 1.12.0 il programma è MIT (scelta dell'autore); la GPL v3 resta solo come
        testo richiamato dalla LGPL di Qt, in licenze/GPL-3.0.txt."""
        testo = _testo(RADICE / "LICENSE")
        self.assertTrue(testo.startswith("MIT License\n"))
        self.assertIn("Copyright (c) 2026 the ImieiETF authors", testo)
        self.assertIn('THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND', testo)
        self.assertNotIn("GNU GENERAL PUBLIC LICENSE", testo)
        self.assertIn("GNU GENERAL PUBLIC LICENSE", _testo(RADICE / "licenze" / "GPL-3.0.txt"))

    def test_politica_di_firma_con_la_frase_esatta(self):
        testo = _testo(RADICE / "CODE_SIGNING_POLICY.md")
        self.assertIn(FRASE_SIGNPATH, testo)
        for parola in ("Committers and reviewers", "Approvers", "Privacy policy", "PRIVACY.md"):
            self.assertIn(parola, testo)

    def test_politica_di_firma_nomina_chi_ricopre_i_ruoli(self):
        """I ruoli che SignPath legge sono collegamenti al profilo GitHub di chi pubblica,
        sempre la stessa persona. Nella cartella del progetto c'è il segnaposto; nella
        copia pubblicata da PREPARA_REPOSITORY.bat c'è il nome utente vero: il test vale
        in tutti e due i posti."""
        testo = _testo(RADICE / "CODE_SIGNING_POLICY.md")
        persone = re.findall(r"\[([^\]]+)\]\(https://github\.com/([^)\s]*)\)", testo)
        self.assertEqual(len(persone), 4, persone)           # due ruoli, due lingue
        self.assertEqual(len(set(persone)), 1, persone)
        nome, profilo = persone[0]
        self.assertEqual(nome, profilo)
        if nome != SEGNAPOSTO_UTENTE:                         # nella copia pubblicata
            self.assertRegex(nome, r"^[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$")
            self.assertLessEqual(len(nome), 39)
            self.assertNotIn(SEGNAPOSTO_UTENTE, testo)
        # le proposte di altri non si uniscono su GitHub, e si dice chi prova le versioni
        # e che il programma è scritto con l'aiuto dell'IA (frasi decise dall'autore)
        piano = " ".join(testo.split())
        for frase in (PROPOSTE_EN, PROPOSTE_IT, IA_EN, IA_IT):
            self.assertIn(frase, piano)
        # nessuno promette di rileggere il codice riga per riga
        self.assertNotRegex(piano, r"(?i)reviewed by the maintainer|before they are merged"
                                   r"|line by line|riga per riga")

    def test_readme_collega_licenza_privacy_e_firma(self):
        testo = _testo(RADICE / "README.md")
        for collegamento in ("(LICENSE)", "(PRIVACY.md)", "(CODE_SIGNING_POLICY.md)"):
            self.assertIn(collegamento, testo)

    def test_readme_licenza_mit_e_aiuto_dell_ia(self):
        """Il README dice la licenza (MIT) e l'aiuto dell'IA con le frasi decise, in inglese
        e in italiano; la GPL non è più la licenza del programma."""
        piano = " ".join(_testo(RADICE / "README.md").split())
        for frase in (f"{NOME_PROGRAMMA} is {LICENZA_EN}.", f"{NOME_PROGRAMMA} è {LICENZA_IT}.",
                      IA_EN, IA_IT, PROPOSTE_EN, PROPOSTE_IT):
            self.assertIn(frase, piano)
        self.assertNotRegex(piano, r"(?i)GNU (GPL|General Public License),? (version|versione) 3")
        self.assertNotRegex(piano, r"(?i)line by line|riga per riga")

    def test_informativa_privacy_cita_i_dati_locali_e_l_isin(self):
        testo = _testo(RADICE / "PRIVACY.md")
        for parola in (r"%LOCALAPPDATA%\ETFPortfolioAnalyzer",
                       r"HKCU\Software\ETFPortfolioAnalyzer", "ISIN", "robots.txt",
                       "ecb.europa.eu", "etf.deutsche-am.com"):
            self.assertIn(parola, testo)
        # nessun riferimento a fonti tolte o non più interrogate come automatiche
        self.assertNotIn("Lipper", testo)

    def test_nessun_dato_personale_nel_kit(self):
        for percorso in _file_di_testo_del_kit():
            with self.subTest(file=percorso.name):
                testo = _testo(percorso)
                self.assertNotRegex(testo, r"[A-Za-z]:\\Users\\", "percorso di un PC")
                # ammessi solo gli indirizzi che non sono di una persona: quelli di
                # SignPath e quelli di esempio (gli stessi di tools/prepara_repository.py)
                self.assertNotRegex(
                    testo,
                    r"[\w.+-]+@(?!(?:signpath\.org|signpath\.io|users\.noreply\.github\.com"
                    r"|example\.com|example\.org)\b)[\w-]+\.[\w.]+",
                    "indirizzo di posta")

    def test_i_file_compilati_e_le_immagini_non_sono_letti_come_testo(self):
        """Un .pyc lasciato in distribuzione/ da un lancio senza PYTHONDONTWRITEBYTECODE,
        e le schermate dello Store (PNG, distribuzione/store/schermate/<lingua>/), non
        devono fermare il controllo dei dati personali."""
        for finto in ("store/schermate/it/1.png", "store/schermate/en/2.PNG",
                      "msix/__pycache__/crea_loghi.cpython-312.pyc"):
            self.assertFalse(_si_legge_come_testo(DISTRIBUZIONE / finto), finto)
        for vero in ("NOTE_RILASCIO.md", "store/scheda_it.md", "msix/crea_loghi.py"):
            self.assertTrue(_si_legge_come_testo(DISTRIBUZIONE / vero), vero)
        letti = set(_file_di_testo_del_kit())
        schermate = DISTRIBUZIONE / "store" / "schermate"
        if not schermate.is_dir():
            return                      # non c'è ancora, o è la copia pubblicata (resta sul PC)
        for percorso in sorted(p for p in schermate.rglob("*") if p.is_file()):
            with self.subTest(file=percorso.relative_to(DISTRIBUZIONE).as_posix()):
                if percorso.suffix.lower() == ".png":
                    self.assertNotIn(percorso, letti)
                    self.assertEqual(percorso.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
                elif percorso in letti:
                    _testo(percorso)    # ogni altro file lì dentro si legge come testo

    def test_caricare_uno_script_del_kit_non_lascia_file_compilati(self):
        with tempfile.TemporaryDirectory() as cartella:
            script = Path(cartella) / "script_di_prova.py"
            script.write_text("VALORE = 42\n", encoding="utf-8")
            scrive_pyc = sys.dont_write_bytecode
            sys.dont_write_bytecode = False      # come un lancio senza PYTHONDONTWRITEBYTECODE
            try:
                self.assertEqual(_modulo(script).VALORE, 42)
            finally:
                sys.dont_write_bytecode = scrive_pyc
            self.assertFalse((Path(cartella) / "__pycache__").exists())

    def test_il_kit_pubblico_non_rimanda_a_file_che_restano_sul_pc(self):
        """Flusso, configurazioni, script e strumento vanno nel repository pubblico:
        chi li legge non deve trovare rimandi a documenti che lì non ci sono."""
        pubblici = [FLUSSO, STRUMENTO, SENTINELLA, STRUMENTO_SENTINELLA,
                    *sorted((DISTRIBUZIONE / "signpath").glob("*.xml")),
                    *(DISTRIBUZIONE / "msix" / nome
                      for nome in ("AppxManifest.xml", "crea_msix.ps1", "crea_loghi.py"))]
        for percorso in pubblici:
            testo = _testo(percorso)
            with self.subTest(file=percorso.name):
                for rimando in ("FIRMA_E_STORE", "distribuzione/guida", "distribuzione\\guida",
                                "distribuzione/store", "distribuzione\\store", "docs/CONSEGNA"):
                    self.assertNotIn(rimando, testo)

    def test_le_librerie_usate_dal_kit_sono_dichiarate(self):
        """crea_loghi.py e il test dei loghi usano Pillow: va dichiarato, non lasciato
        alla fortuna che lo installi un'altra libreria."""
        requisiti = _testo(RADICE / "requirements.txt")
        self.assertRegex(requisiti, r"(?mi)^pillow\b")
        self.assertRegex(_testo(RADICE / "requirements-versioni.txt"), r"(?mi)^pillow==")


class TestFlusso(unittest.TestCase):
    """Il flusso di GitHub: struttura, ordine dei passi e condizioni."""

    def test_passi_e_condizioni(self):
        trovati = [(nome, _condizione(passo)) for nome, passo in _passi(_testo(FLUSSO))]
        self.assertEqual(trovati, PASSI)

    def test_i_flussi_del_repository_e_i_loro_permessi(self):
        """Due flussi (dalla 1.14.0): il rilascio e la sentinella settimanale. Ognuno
        chiede soltanto i permessi che gli servono; un flusso nuovo va aggiunto qui, dopo
        averne controllato permessi e occasioni in cui parte."""
        self.assertEqual(sorted(p.name for p in FLUSSI.iterdir()),
                         ["rilascio.yml", "sentinella.yml"])
        attesi = {
            # bozza della release; SignPath legge gli artifact della corsa
            "rilascio.yml": {"contents": "write", "actions": "read"},
            # legge il codice; apre, commenta e chiude le segnalazioni «Sentinella: ...»
            "sentinella.yml": {"contents": "read", "issues": "write"},
        }
        for nome, permessi in attesi.items():
            testo = _testo(FLUSSI / nome)
            with self.subTest(flusso=nome):
                blocco = re.search(r"(?m)^permissions:\n((?:  .+\n)+)", testo)
                self.assertIsNotNone(blocco)
                self.assertEqual(dict(re.findall(r"(?m)^  ([a-z-]+): ([a-z]+)", blocco.group(1))),
                                 permessi)
                # un solo blocco di permessi, per tutto il flusso
                self.assertEqual(len(re.findall(r"(?m)^\s*permissions:", testo)), 1)
                self.assertNotIn("write-all", testo)
                self.assertNotIn("pull_request_target", testo)
        # la sentinella non parte per i push né per le pull request
        eventi = re.search(r"(?ms)^on:\n(.*?)^\S", _testo(SENTINELLA)).group(1)
        self.assertEqual(re.findall(r"(?m)^  ([a-z_]+):", eventi),
                         ["schedule", "workflow_dispatch"])

    def test_struttura_del_file(self):
        grezzo = FLUSSO.read_bytes()
        self.assertFalse(grezzo.startswith(b"\xef\xbb\xbf"), "il file non deve avere il BOM")
        self.assertNotIn(b"\t", grezzo, "YAML non ammette tabulazioni nei rientri")
        testo = grezzo.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(testo.count("${{"), testo.count("}}"))
        for nome, passo in _passi(testo):
            with self.subTest(passo=nome):
                chiavi = re.findall(r"(?m)^        ([a-z-]+):", passo)
                self.assertEqual(len(chiavi), len(set(chiavi)), "chiave ripetuta")
                self.assertLessEqual(set(chiavi), {"if", "id", "uses", "with", "run", "shell",
                                                   "env", "timeout-minutes"})
                # ogni passo fa una cosa sola: un comando oppure un'azione
                self.assertEqual(("run" in chiavi) + ("uses" in chiavi), 1)
                if "run" in chiavi:
                    self.assertRegex(passo, r"(?m)^        shell: (pwsh|cmd)$")
                    self.assertRegex(passo, r"(?m)^        run: \|\n          \S")
        try:
            import yaml         # non è fra le dipendenze: se c'è, si controlla anche con lui
        except ImportError:
            return
        dati = yaml.safe_load(testo)
        self.assertEqual([p["name"] for p in dati["jobs"]["rilascio"]["steps"]],
                         [nome for nome, _ in PASSI])

    def test_azioni_alle_versioni_correnti_e_input_esistenti(self):
        """Le azioni vecchie girano su Node 20, che GitHub ha tolto dalle sue macchine."""
        usate = set()
        for nome, passo in _passi(_testo(FLUSSO)):
            if "uses:" not in passo:
                continue
            azione = AZIONE.search(passo)
            self.assertIsNotNone(azione, nome)
            azione = f"{azione[1]}@{azione[2]}"
            usate.add(azione)
            with self.subTest(passo=nome):
                self.assertIn(azione, AZIONI)
                dati = re.findall(r"(?m)^          ([a-z-]+):", passo)
                self.assertLessEqual(set(dati), AZIONI[azione])
        self.assertEqual(usate, set(AZIONI))
        # l'artifact deve restare uno zip: le configurazioni SignPath partono da <zip-file>
        self.assertNotIn("archive:", _testo(FLUSSO))

    def test_i_rimandi_ai_passi_puntano_a_un_passo_precedente(self):
        visti = set()
        for nome, passo in _passi(_testo(FLUSSO)):
            with self.subTest(passo=nome):
                for rimando in re.findall(r"steps\.([\w-]+)\.outputs", passo):
                    self.assertIn(rimando, visti)
            identificativo = re.search(r"(?m)^        id: (\S+)$", passo)
            if identificativo:
                visti.add(identificativo.group(1))
        self.assertEqual(visti, {"versione", "carica-programmi", "carica-installatore"})

    def test_senza_impostazioni_niente_firma_niente_store_niente_release(self):
        """Prima corsa su un repository appena pubblicato: nessuna variabile e nessun
        segreto. Tutto ciò che li usa deve essere spento da una condizione, così la
        corsa arriva ai programmi non firmati."""
        flusso = _testo(FLUSSO)
        self.assertIn("FIRMA: ${{ vars.SIGNPATH_ORGANIZATION_ID != '' && ", flusso)
        self.assertIn("RILASCIO: ${{ github.ref_type == 'tag' && ", flusso)
        for nome, passo in _passi(flusso):
            condizione = _condizione(passo)
            with self.subTest(passo=nome):
                if "secrets." in passo or "vars.SIGNPATH" in passo or "signpath/" in passo:
                    self.assertEqual(condizione, CON_FIRMA)
                if "vars.STORE_" in passo:
                    self.assertIn(condizione, (CON_STORE, PACCHETTO_STORE))
                if "gh release create" in passo or "GH_TOKEN" in passo:
                    self.assertEqual(condizione, SOLO_RILASCIO)
        # i programmi della corsa si caricano sempre, firmati o no
        programmi = _passo("Programmi della corsa")
        self.assertIn("dist/ImieiETF.exe", programmi)
        self.assertIn("dist/ImieiETF_Setup_*.exe", programmi)
        self.assertIn("if-no-files-found: error", programmi)

    def test_i_file_arrivano_senza_conversione_dei_fine_riga(self):
        """Sulle macchine di GitHub git converte i fine riga per impostazione
        predefinita: il flusso lo spegne prima di scaricare il codice."""
        self.assertEqual(PASSI[1][0], "Codice")
        self.assertIn("git config --global core.autocrlf false", _passi(_testo(FLUSSO))[0][1])

    def test_i_test_non_toccano_dati_e_registro_della_macchina(self):
        passo = _passo("Test automatici (senza rete)")
        self.assertIn("QT_QPA_PLATFORM: offscreen", passo)
        self.assertIn("ETFPA_DATA_DIR: ${{ runner.temp }}", passo)
        self.assertIn("python -m pytest tests/unit -p no:cacheprovider", passo)
        self.assertNotIn("--ignore", passo)
        self.assertNotIn("--deselect", passo)

    def test_i_controlli_sulle_impostazioni_vengono_prima_della_build(self):
        """Un valore mancante deve fermare la corsa subito, non dopo build e firme."""
        build = _posizione("Eseguibile portatile e versione a cartella")
        for nome in ("Pagina sulla firma con il nome utente",
                     "Firma di prova richiesta, ma SignPath non è configurato",
                     "Impostazioni di SignPath", "Release già presenti per questo tag",
                     "Variabili del Microsoft Store", "Avvisi di licenza con l'indirizzo vero del codice",
                     "Note di rilascio"):
            self.assertLess(_posizione(nome), build, nome)
        impostazioni = _passo("Impostazioni di SignPath")
        self.assertIn("SIGNPATH_PROJECT_SLUG", impostazioni)
        self.assertIn("SIGNPATH_API_TOKEN", impostazioni)

    def test_la_pagina_sulla_firma_non_ha_piu_il_segnaposto(self):
        """Corsa con il tag o con la firma: se CODE_SIGNING_POLICY.md nomina ancora il
        segnaposto (cartella pubblicata senza PREPARA_REPOSITORY.bat), la corsa si ferma
        subito, prima di compilare e di chiedere firme. Il passo si esegue davvero con
        Windows PowerShell, su cartelle finte: con il segnaposto, con un nome vero, senza
        la pagina."""
        passo = _passo("Pagina sulla firma con il nome utente")
        self.assertEqual(_condizione(passo), TAG_O_FIRMA)
        # il segnaposto è scritto a pezzi anche qui: la copia pubblicata lo sostituirebbe
        self.assertNotIn(SEGNAPOSTO_UTENTE, passo)
        self.assertIn("'TUO' + '_UTENTE'", passo)
        powershell = shutil.which("powershell")
        if not powershell:
            self.skipTest("Windows PowerShell non disponibile: il passo non si può eseguire")
        corpo = passo.split("        run: |\n", 1)[1]
        script = "\n".join(riga[10:] for riga in corpo.splitlines())
        messaggio_attesa = (f"CODE_SIGNING_POLICY.md contiene ancora {SEGNAPOSTO_UTENTE}: la "
                            "cartella pubblicata non è stata preparata con "
                            "PREPARA_REPOSITORY.bat. Rilancialo con --cambia-utente, invia la "
                            "modifica e fai una corsa nuova.")
        with tempfile.TemporaryDirectory() as cartella:
            radice = Path(cartella)
            # con il BOM Windows PowerShell 5.1 legge bene le lettere accentate
            (radice / "passo.ps1").write_text(script + "\n", encoding="utf-8-sig")
            # come GitHub: un errore ferma il passo; il messaggio esce intero e in UTF-8
            lancio = radice / "lancio.ps1"
            lancio.write_text(
                "$ErrorActionPreference = 'Stop'\n"
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8\n"
                "try { . (Join-Path $PSScriptRoot 'passo.ps1') }\n"
                "catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }\n"
                "exit 0\n", encoding="utf-8-sig")

            def esegui(contenuto: str | None) -> tuple[int, str]:
                repo = radice / "repo"
                shutil.rmtree(repo, ignore_errors=True)
                repo.mkdir()
                if contenuto is not None:
                    (repo / "CODE_SIGNING_POLICY.md").write_text(contenuto, encoding="utf-8")
                esito = subprocess.run(
                    [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                     "-File", str(lancio)],
                    cwd=repo, capture_output=True, timeout=120)
                uscita = (esito.stdout + esito.stderr).decode("utf-8", "replace")
                if esito.returncode and "PSSecurityException" in uscita:
                    self.skipTest("su questo PC l'esecuzione degli script PowerShell è bloccata")
                return esito.returncode, uscita.strip()

            codice, uscita = esegui(f"Approvers: [{SEGNAPOSTO_UTENTE}]"
                                    f"(https://github.com/{SEGNAPOSTO_UTENTE})\n")
            self.assertEqual((codice, uscita), (1, messaggio_attesa))
            codice, uscita = esegui("Approvers: [prova-nome](https://github.com/prova-nome)\n")
            self.assertEqual((codice, uscita), (0, ""))
            codice, uscita = esegui(None)
            self.assertEqual(codice, 1)
            self.assertTrue(uscita.startswith("Manca il file CODE_SIGNING_POLICY.md"), uscita)

    def test_firma_di_prova_mai_release_mai_store(self):
        flusso = _testo(FLUSSO)
        self.assertRegex(flusso, r"(?m)^      firma_di_prova:\n(?:.*\n)?        type: boolean\n"
                                 r"        default: false$")
        self.assertIn("PROVA_FIRMA: ${{ github.event_name == 'workflow_dispatch' "
                      "&& inputs.firma_di_prova == true }}", flusso)
        self.assertIn("!(github.event_name == 'workflow_dispatch' && inputs.firma_di_prova == true)",
                      next(r for r in flusso.splitlines() if r.startswith("  RILASCIO:")))
        policy = next(r for r in flusso.splitlines() if r.startswith("  POLICY_FIRMA:"))
        self.assertIn("vars.SIGNPATH_TEST_POLICY_SLUG || 'test-signing'", policy)
        self.assertIn("vars.SIGNPATH_SIGNING_POLICY_SLUG || 'release-signing'", policy)
        for nome in ("Firma dei programmi (SignPath Foundation, da approvare)",
                     "Firma dell'installatore (SignPath Foundation, da approvare)"):
            self.assertIn("signing-policy-slug: '${{ env.POLICY_FIRMA }}'", _passo(nome))
        # il certificato di prova non è attendibile: basta che la firma ci sia
        for nome in ("Programmi firmati al loro posto", "Installatore firmato al suo posto"):
            passo = _passo(nome)
            self.assertIn("$env:PROVA_FIRMA -eq 'true'", passo)
            self.assertIn("$firma.Status -eq 'Valid'", passo)
        # file riconoscibili come «da non distribuire»
        self.assertIn("'-FIRMA-DI-PROVA'", _passo("Programmi della corsa"))

    def test_la_release_porta_note_e_avvisi_di_licenza(self):
        passo = _passo("Bozza della release su GitHub")
        self.assertIn("gh release create", passo)
        self.assertIn("--draft", passo)
        self.assertIn("--notes-file note_release.md", passo)
        for allegato in ('"dist/ImieiETF_Setup_$v.exe"', '"dist/ImieiETF.exe"',
                         '"THIRD_PARTY_NOTICES.txt"', '"LICENSE"'):
            self.assertIn(allegato, passo)
        for nome in ("LICENSE", "THIRD_PARTY_NOTICES.txt"):
            self.assertTrue((RADICE / nome).is_file(), nome)

    def test_gli_avvisi_ricevono_l_indirizzo_vero_del_codice(self):
        """Nel repository gli avvisi di licenza portano un segnaposto al posto
        dell'indirizzo del codice: il flusso lo sostituisce prima della build, e si
        ferma se ne resta uno scritto in un'altra forma."""
        passo = _passo("Avvisi di licenza con l'indirizzo vero del codice")
        segnaposto = "github.com/<utente>/ImieiETF"
        self.assertIn(f"'{segnaposto}'", passo)
        self.assertIn('"github.com/$env:GITHUB_REPOSITORY"', passo)
        self.assertIn("$nuovo.Contains('<utente>')", passo)
        self.assertLess(_posizione("Test automatici (senza rete)"),
                        _posizione("Avvisi di licenza con l'indirizzo vero del codice"))
        avvisi = _testo(RADICE / "THIRD_PARTY_NOTICES.txt")
        self.assertNotIn("<utente>", avvisi.replace(segnaposto, "github.com/esempio/progetto"))

    def test_le_note_di_rilascio_non_lasciano_segnaposto(self):
        note = _testo(DISTRIBUZIONE / "NOTE_RILASCIO.md")
        passo = _passo("Note di rilascio")
        for segnaposto in sorted(set(re.findall(r"\{[A-Z_]+\}", note))):
            self.assertIn(f".Replace('{segnaposto}', ", passo, segnaposto)
        # un segnaposto dimenticato ferma la corsa prima della build
        self.assertIn(r"-cmatch '\{[A-Z_]+\}'", passo)
        # i file collegati dalle note esistono
        for collegato in sorted(set(re.findall(r"/blob/\{TAG\}/([\w./-]+)", note))):
            self.assertTrue((RADICE / collegato.rstrip(".")).is_file(), collegato)
        # firmati o no, le note lo dicono
        self.assertIn(FRASE_SIGNPATH, passo)
        self.assertIn("NON sono firmati", passo)
        self.assertIn("NOT digitally signed", passo)


class TestConfigurazioniSignPath(unittest.TestCase):
    def _pe_file(self, nome: str) -> list[ET.Element]:
        radice = ET.parse(DISTRIBUZIONE / "signpath" / nome).getroot()
        self.assertEqual(radice.tag, NS_SIGNPATH + "artifact-configuration")
        parametri = [p.get("name") for p in radice.iter(NS_SIGNPATH + "parameter")]
        self.assertEqual(parametri, ["version"])
        zip_file = radice.find(NS_SIGNPATH + "zip-file")
        self.assertIsNotNone(zip_file, "l'artifact di GitHub è sempre uno zip")
        pe = list(zip_file.iter(NS_SIGNPATH + "pe-file"))
        for elemento in pe:
            self.assertEqual(elemento.get("product-name"), NOME_PRODOTTO)
            self.assertEqual(elemento.get("product-version"), "${version}")
            self.assertIsNotNone(elemento.find(NS_SIGNPATH + "authenticode-sign"))
        return pe

    def test_programmi(self):
        percorsi = sorted(p.get("path") for p in self._pe_file(
            "artifact-configuration-programmi.xml"))
        self.assertEqual(percorsi, ["cartella/ImieiETF.exe",
                                    "portatile/ImieiETF.exe"])

    def test_installatore(self):
        percorsi = [p.get("path") for p in self._pe_file(
            "artifact-configuration-installatore.xml")]
        self.assertEqual(percorsi, ["ImieiETF_Setup.exe"])
        # la configurazione dice con che cosa si tolgono gli spazi di Inno Setup
        self.assertIn("tools/taglia_versione_installatore.py",
                      _testo(DISTRIBUZIONE / "signpath" / "artifact-configuration-installatore.xml"))
        self.assertTrue(STRUMENTO.is_file())

    def test_nome_e_versione_degli_eseguibili_corrispondono(self):
        """SignPath Foundation rifiuta la firma se ProductName/ProductVersion
        dell'eseguibile non sono quelli dichiarati nella configurazione."""
        spec = _testo(RADICE / "build.spec")
        # la build.spec legge il nome da app/config.py, come la versione: un solo posto
        self.assertIn('StringStruct("ProductName", nome)', spec)
        self.assertIn('StringStruct("ProductVersion", versione)', spec)
        modello = re.search(r"re\.search\(r'(\^NOME_PROGRAMMA[^']+)'", spec)
        self.assertIsNotNone(modello, "build.spec non legge NOME_PROGRAMMA da app/config.py")
        letto = re.search(modello.group(1), _testo(RADICE / "app" / "config.py"), re.M)
        self.assertEqual(letto.group(1), NOME_PRODOTTO)
        iss = _testo(INSTALLATORE)
        self.assertIn(f'#define AppNome "{NOME_PRODOTTO}"', iss)
        self.assertIn("VersionInfoProductName={#AppNome}", iss)
        self.assertIn("VersionInfoProductVersion={#AppVer}", iss)

    def test_il_flusso_accorcia_i_dati_di_versione_dell_installatore(self):
        """Inno Setup riempie di spazi i dati di versione dell'installatore
        (ProductName 60 caratteri, ProductVersion 50) e SignPath li confronta alla
        lettera: il flusso li accorcia dopo Inno Setup e prima della firma, anche
        nella corsa di prova (nessuna condizione «if»)."""
        flusso = _testo(FLUSSO)
        inno = flusso.index("installer\\ImieiETF.iss")
        taglia = flusso.index("python tools/taglia_versione_installatore.py")
        firma = flusso.index("- name: Installatore da firmare")
        self.assertLess(inno, taglia)
        self.assertLess(taglia, firma)
        passo = _passo("Dati di versione dell'installatore (senza gli spazi di Inno Setup)")
        self.assertIsNone(_condizione(passo))
        self.assertIn(f'--nome "{NOME_PRODOTTO}" --versione $v', passo)
        self.assertIn("$LASTEXITCODE -ne 0", passo)
        # controprova con Windows, che legge i dati come li leggerà SignPath
        self.assertIn(f"$dati.ProductName -cne '{NOME_PRODOTTO}'", passo)
        self.assertIn("$dati.ProductVersion -cne $v", passo)

    def test_l_installatore_ritoccato_viene_provato_prima_delle_firme(self):
        """Lo strumento scrive dentro l'installatore: prima di chiedere una firma il
        flusso lo installa, avvia il programma installato e lo disinstalla."""
        nome = "Prova dell'installatore (installa, avvia, disinstalla)"
        self.assertEqual(_posizione(nome), _posizione(
            "Dati di versione dell'installatore (senza gli spazi di Inno Setup)") + 1)
        self.assertLess(_posizione(nome), _posizione("Installatore da firmare"))
        passo = _passo(nome)
        self.assertIsNone(_condizione(passo))
        self.assertRegex(passo, r"(?m)^        timeout-minutes: \d+$")
        for pezzo in ("'/VERYSILENT'", "'/SUPPRESSMSGBOXES'", "'/NORESTART'", "'/CURRENTUSER'",
                      "$env:RUNNER_TEMP", "--selftest-gui", "unins000.exe",
                      "lingua_chiesta -ne 'true'", "lingua da chiedere all'apertura: no"):
            self.assertIn(pezzo, passo)

    def test_la_prova_dell_installatore_trova_un_utente_nuovo(self):
        """La riga di comando salva la lingua al primo avvio: nella prova degli eseguibili
        lo fa in una cartella di prova, non nel registro della macchina. Così la prova
        dell'installatore trova davvero un utente nuovo e controlla la novità della
        1.12.0: l'installatore scrive la lingua con cui è stato lanciato e «lingua già
        scelta» (lingua_chiesta), e il programma installato non richiede la lingua
        all'apertura (riga dell'autodiagnosi)."""
        eseguibili = _passo("Prova degli eseguibili")
        con_cartella = eseguibili.index('set "ETFPA_DATA_DIR=%RUNNER_TEMP%\\')
        riga_di_comando = eseguibili.index("--cli --providers")
        senza_cartella = eseguibili.index('set "ETFPA_DATA_DIR="')
        self.assertLess(con_cartella, riga_di_comando)
        self.assertLess(riga_di_comando, senza_cartella)
        # le autodiagnosi restano come prima: ognuna con la sua cartella temporanea
        self.assertLess(senza_cartella, eseguibili.index("--selftest-gui"))

        passo = _passo("Prova dell'installatore (installa, avvia, disinstalla)")
        # il programma installato deve leggere le impostazioni vere della macchina
        self.assertNotIn("ETFPA_DATA_DIR", passo)
        self.assertLess(passo.index(f"if (Test-Path 'HKCU:\\Software\\{APP_NAME}')"),
                        passo.index("Start-Process $setup"))
        # dopo l'installazione: la lingua controllata è quella con cui si lancia l'installatore
        lingua = re.search(r"'/LANG=(\w+)'", passo).group(1)
        letta = passo.index(f"'HKCU:\\Software\\{APP_NAME}\\{APP_NAME}\\interfaccia'")
        self.assertLess(passo.index('Write-Host "Installato in $dove"'), letta)
        self.assertLess(letta, passo.index("--selftest-gui"))
        self.assertIn(f"$interfaccia.lingua -ne '{lingua}'", passo)
        self.assertIn("$interfaccia.lingua_chiesta -ne 'true'", passo)
        # ...che sono la chiave, i nomi e i valori scritti dall'installatore
        iss = _testo(INSTALLATORE)
        self.assertIn(f'Name: "{lingua}";', iss)
        sottochiave = f'Subkey: "Software\\{APP_NAME}\\{APP_NAME}\\interfaccia"; ValueType: string; '
        self.assertIn(sottochiave + 'ValueName: "lingua"; ValueData: "{language}"', iss)
        self.assertIn(sottochiave + 'ValueName: "lingua_chiesta"; ValueData: "true"', iss)
        # dopo l'avvio riuscito: la riga dell'autodiagnosi, prima della disinstallazione.
        # Il testo è tutto ASCII: si trova in qualunque codifica dell'uscita
        cercato = "lingua da chiedere all'apertura: no"
        self.assertTrue(cercato.isascii())
        controllo = passo.index(f'Select-String -LiteralPath $esito -SimpleMatch "{cercato}" -Quiet')
        self.assertLess(passo.index("if ($codice -ne 0)"), controllo)
        self.assertLess(controllo, passo.index("unins000.exe"))
        # è la riga che scrive l'autodiagnosi del programma (main.py, _selftest_1120)
        programma = _testo(RADICE / "main.py")
        self.assertIn("lingua da chiedere all'apertura: {da_chiedere}", programma)
        self.assertRegex(programma, r'da_chiedere = "sì" if \w+ else "no"')

    def test_lo_strumento_toglie_gli_spazi_senza_spostare_nulla(self):
        originale, inizio, lunghezza = _eseguibile_finto(riempito=True)
        modulo = _modulo(STRUMENTO)
        with tempfile.TemporaryDirectory() as cartella:
            percorso = Path(cartella) / "Setup.exe"
            percorso.write_bytes(originale)
            self.assertEqual(len(modulo.leggi_versione(percorso)["ProductName"]), 60)
            self.assertEqual(len(modulo.leggi_versione(percorso)["ProductVersion"]), 50)
            argomenti = [str(percorso), "--nome", NOME_PRODOTTO, "--versione", APP_VERSION]
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(modulo.main(argomenti), 0)
                dopo = percorso.read_bytes()
                self.assertEqual(modulo.main(argomenti), 0)          # rieseguirlo non cambia nulla
                self.assertEqual(percorso.read_bytes(), dopo)
                self.assertEqual(modulo.main(argomenti[:-1] + ["0.0.0"]), 1)
            letti = modulo.leggi_versione(percorso)
        self.assertEqual(letti["ProductName"], NOME_PRODOTTO)
        self.assertEqual(letti["ProductVersion"], APP_VERSION)
        self.assertEqual(letti["LegalCopyright"], "")
        self.assertEqual(letti["Comments"], "This installation was built with Inno Setup.")
        # stessa dimensione, e cambia solo la risorsa di versione
        self.assertEqual(len(dopo), len(originale))
        self.assertNotEqual(dopo, originale)
        self.assertEqual(dopo[:inizio], originale[:inizio])
        self.assertEqual(dopo[inizio + lunghezza:], originale[inizio + lunghezza:])

    def test_lo_strumento_lascia_stare_cio_che_non_deve_toccare(self):
        """Un programma con i testi già senza spazi in coda (per esempio quelli fatti da
        PyInstaller) resta identico; un file che non è un eseguibile dà un errore
        chiaro e non viene modificato."""
        modulo = _modulo(STRUMENTO)
        originale, _, _ = _eseguibile_finto(riempito=False)
        with tempfile.TemporaryDirectory() as cartella:
            percorso = Path(cartella) / "Programma.exe"
            percorso.write_bytes(originale)
            self.assertEqual(modulo.taglia(percorso), [])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(modulo.main([str(percorso), "--nome", NOME_PRODOTTO,
                                              "--versione", APP_VERSION]), 0)
            self.assertEqual(percorso.read_bytes(), originale)
            finto = Path(cartella) / "non_eseguibile.exe"
            finto.write_bytes(b"non sono un eseguibile")
            with self.assertRaises(ValueError):
                modulo.taglia(finto)
            self.assertEqual(finto.read_bytes(), b"non sono un eseguibile")

    def test_il_flusso_usa_le_due_configurazioni_e_i_percorsi_giusti(self):
        flusso = _testo(FLUSSO)
        self.assertIn("artifact-configuration-slug: 'programmi'", flusso)
        self.assertIn("artifact-configuration-slug: 'installatore'", flusso)
        self.assertIn("da_firmare/portatile", flusso)
        self.assertIn("da_firmare/cartella", flusso)
        self.assertIn("da_firmare_2\\ImieiETF_Setup.exe", flusso)
        self.assertIn("signpath/github-action-submit-signing-request@", flusso)
        # SignPath Foundation: build solo su macchine di GitHub
        self.assertIn("runs-on: windows-latest", flusso)
        self.assertNotIn("self-hosted", flusso)
        # il segreto non compare mai in chiaro
        self.assertIn("${{ secrets.SIGNPATH_API_TOKEN }}", flusso)
        # ogni richiesta firma l'artifact caricato dal passo subito prima, e aspetta
        for firma, carica, uscita in (
                ("Firma dei programmi (SignPath Foundation, da approvare)",
                 "carica-programmi", "firmati"),
                ("Firma dell'installatore (SignPath Foundation, da approvare)",
                 "carica-installatore", "firmati_2")):
            passo = _passo(firma)
            self.assertIn(f"github-artifact-id: '${{{{ steps.{carica}.outputs.artifact-id }}}}'", passo)
            self.assertIn("wait-for-completion: true", passo)
            self.assertIn(f"output-artifact-directory: '{uscita}'", passo)
            self.assertIn('version: "${{ steps.versione.outputs.versione }}"', passo)
            self.assertIn(f"id: {carica}", _passi(flusso)[_posizione(firma) - 1][1])
        # SignPath legge gli artifact della corsa; la bozza della release va scritta
        self.assertRegex(flusso, r"(?m)^permissions:\n  contents: write\b.*\n  actions: read\b")

    def test_il_flusso_ricava_la_versione_come_build_spec(self):
        flusso = _testo(FLUSSO)
        modello = re.search(r"-Pattern '([^']+)'", flusso).group(1)
        riga = next(r for r in _testo(RADICE / "app" / "config.py").splitlines()
                    if r.startswith("APP_VERSION"))
        trovato = re.match(modello, riga)
        self.assertIsNotNone(trovato)
        self.assertEqual(trovato.group(1), APP_VERSION)

    def test_note_di_rilascio_con_segnaposto(self):
        note = _testo(DISTRIBUZIONE / "NOTE_RILASCIO.md")
        for segnaposto in ("{VERSIONE}", "{REPO}", "{TAG}"):
            self.assertIn(segnaposto, note)
        self.assertIn("NOTE_RILASCIO.md", _testo(FLUSSO))


class TestPacchettoMsix(unittest.TestCase):
    SEGNAPOSTO = {"IDENTITY_NAME", "PUBLISHER", "VERSIONE", "DISPLAY_NAME", "PUBLISHER_DISPLAY_NAME"}

    def test_manifest(self):
        testo = _testo(DISTRIBUZIONE / "msix" / "AppxManifest.xml")
        self.assertEqual(set(re.findall(r"\{\{([A-Z_]+)\}\}", testo)), self.SEGNAPOSTO)
        radice = ET.fromstring(testo)
        # l'ordine degli elementi è fissato dallo schema del manifest
        self.assertEqual([figlio.tag.replace(NS_APPX, "") for figlio in radice],
                         ["Identity", "Properties", "Dependencies", "Resources",
                          "Applications", "Capabilities"])
        app = radice.find(f"{NS_APPX}Applications/{NS_APPX}Application")
        self.assertEqual(app.get("Executable"), "ImieiETF.exe")
        self.assertEqual(app.get("EntryPoint"), "Windows.FullTrustApplication")
        lingue = [r.get("Language") for r in radice.iter(NS_APPX + "Resource")]
        self.assertEqual(lingue, ["it-IT", "en-US", "fr-FR", "de-DE", "es-ES"])
        for prefisso in radice.get("IgnorableNamespaces").split():
            self.assertIn(f"xmlns:{prefisso}=", testo)

    def test_un_solo_pacchetto_con_la_sola_capacita_runfulltrust(self):
        """Il pacchetto per lo Store è uno solo e non chiede «unvirtualizedResources»,
        che Microsoft riserva ad altri usi: è il programma a riconoscere da solo di
        essere un'app dello Store."""
        testo = _testo(DISTRIBUZIONE / "msix" / "AppxManifest.xml")
        radice = ET.fromstring(testo)
        capacita = [(c.tag.split("}")[1], c.get("Name")) for c in radice.find(NS_APPX + "Capabilities")]
        self.assertEqual(capacita, [("Capability", "internetClient"), ("Capability", "runFullTrust")])
        self.assertIn('<rescap:Capability Name="runFullTrust" />', testo)
        self.assertNotIn("desktop6", testo)
        self.assertNotIn("DATI-CONDIVISI", testo)
        self.assertNotIn("MIN_VERSION", testo)
        script = _testo(DISTRIBUZIONE / "msix" / "crea_msix.ps1")
        self.assertNotIn("DatiSeparati", script)
        self.assertNotIn("MIN_VERSION", script)
        self.assertNotIn("STORE_DATI_SEPARATI", _testo(FLUSSO))

    def test_versione_minima_di_windows(self):
        """Windows 10 1809 (build 17763): la versione minima di Qt 6, e non serve di più
        perché il manifest non usa elementi più recenti."""
        radice = ET.fromstring(_testo(DISTRIBUZIONE / "msix" / "AppxManifest.xml"))
        famiglia = radice.find(f"{NS_APPX}Dependencies/{NS_APPX}TargetDeviceFamily")
        self.assertEqual(famiglia.get("Name"), "Windows.Desktop")
        self.assertEqual(famiglia.get("MinVersion"), "10.0.17763.0")
        minima = tuple(int(n) for n in famiglia.get("MinVersion").split("."))
        provata = tuple(int(n) for n in famiglia.get("MaxVersionTested").split("."))
        self.assertLessEqual(minima, provata)

    def test_script_versione_a_quattro_numeri(self):
        script = _testo(DISTRIBUZIONE / "msix" / "crea_msix.ps1")
        self.assertIn('$versione4 = "$Versione.0"', script)
        self.assertIn("makeappx", script.lower())
        # lo script gira anche con Windows PowerShell 5.1: solo caratteri ASCII
        self.assertTrue(script.isascii())
        # ogni segnaposto del manifest ha il suo valore nello script
        for segnaposto in self.SEGNAPOSTO:
            self.assertIn("'{{" + segnaposto + "}}'", script)

    def test_il_flusso_passa_allo_script_opzioni_che_esistono(self):
        script = _testo(DISTRIBUZIONE / "msix" / "crea_msix.ps1")
        parametri = set(re.findall(r"(?m)^\s+(?:\[Parameter\([^)]*\)\] )?\[(?:string|switch)\] \$(\w+)",
                                   script))
        passo = _passo("Pacchetto MSIX per il Microsoft Store")
        opzioni = set(re.findall(r"(?m)^            (\w+)\s+= ", passo))
        self.assertEqual(opzioni, {"Cartella", "Versione", "IdentityName", "Publisher",
                                   "PublisherDisplayName", "DisplayName", "Uscita"})
        self.assertLessEqual(opzioni, parametri)
        self.assertIn("./distribuzione/msix/crea_msix.ps1 @opzioni", passo)
        obbligatori = set(re.findall(r"\[Parameter\(Mandatory = \$true\)\] \[string\] \$(\w+)", script))
        self.assertLessEqual(obbligatori, opzioni)

    def test_il_pacchetto_msix_non_puo_bloccare_la_release(self):
        """Il pacchetto è l'ultima cosa che il flusso fa: se fallisce la corsa resta
        rossa (nessun «continue-on-error»), ma i programmi e la bozza della release
        ci sono già. I valori di Partner Center si controllano prima della build."""
        flusso = _testo(FLUSSO)
        self.assertLess(flusso.index("- name: Variabili del Microsoft Store"),
                        flusso.index("- name: Firma dei programmi"))
        self.assertLess(flusso.index("- name: Bozza della release su GitHub"),
                        flusso.index("- name: Pacchetto MSIX per il Microsoft Store"))
        self.assertLess(_posizione("Variabili del Microsoft Store"),
                        _posizione("Eseguibile portatile e versione a cartella"))
        self.assertLess(_posizione("Programmi della corsa"),
                        _posizione("Pacchetto MSIX per il Microsoft Store"))
        self.assertEqual([nome for nome, _ in PASSI[-2:]],
                         ["Pacchetto MSIX per il Microsoft Store",
                          "Carica il pacchetto MSIX (da inviare in Partner Center)"])
        self.assertNotIn("continue-on-error", flusso)
        controllo = _passo("Variabili del Microsoft Store")
        for variabile in ("STORE_IDENTITY_NAME", "STORE_PUBLISHER", "STORE_PUBLISHER_DISPLAY_NAME"):
            self.assertIn(f"{variabile}: ${{{{ vars.{variabile} }}}}", controllo)
        self.assertIn("-notmatch '^CN='", controllo)

    def test_loghi(self):
        from PIL import Image

        modulo = _modulo(DISTRIBUZIONE / "msix" / "crea_loghi.py")
        with tempfile.TemporaryDirectory() as cartella:
            creati = modulo.crea_loghi(RADICE / "resources" / "app.ico", Path(cartella))
            dimensioni = {}
            for percorso in creati:
                with Image.open(percorso) as immagine:
                    dimensioni[percorso.name] = immagine.size
                    self.assertEqual(immagine.mode, "RGBA")
        self.assertEqual(dimensioni, {"StoreLogo.png": (50, 50),
                                      "Square44x44Logo.png": (44, 44),
                                      "Square150x150Logo.png": (150, 150),
                                      "Wide310x150Logo.png": (310, 150)})
        manifest = _testo(DISTRIBUZIONE / "msix" / "AppxManifest.xml")
        for nome in dimensioni:
            self.assertIn("Assets\\" + nome, manifest)

    def test_icona_per_la_scheda_dello_store(self):
        """I loghi del pacchetto arrivano a 150 pixel: per la scheda dello Store serve
        un'icona 300 x 300 a tutto lato, da caricare a mano. Sta accanto al pacchetto,
        non dentro."""
        from PIL import Image

        modulo = _modulo(DISTRIBUZIONE / "msix" / "crea_loghi.py")
        with tempfile.TemporaryDirectory() as cartella:
            percorso = modulo.crea_icona_scheda(RADICE / "resources" / "app.ico", Path(cartella))
            self.assertEqual(percorso.name, "StoreIcon300.png")
            self.assertEqual(sorted(p.name for p in Path(cartella).iterdir()), ["StoreIcon300.png"])
            with Image.open(percorso) as immagine:
                self.assertEqual(immagine.format, "PNG")
                self.assertEqual(immagine.size, (300, 300))
                self.assertEqual(immagine.mode, "RGBA")
                # a tutto lato: il disegno tocca (quasi) i bordi, non è un'icona piccola al centro
                sinistra, alto, destra, basso = immagine.getchannel("A").getbbox()
                self.assertLessEqual(max(sinistra, alto, 300 - destra, 300 - basso), 30)
        self.assertNotIn("StoreIcon300", _testo(DISTRIBUZIONE / "msix" / "AppxManifest.xml"))
        script = _testo(DISTRIBUZIONE / "msix" / "crea_msix.ps1")
        self.assertIn("--scheda $icona $uscitaVera", script)
        self.assertIn("msix/StoreIcon300.png",
                      _passo("Carica il pacchetto MSIX (da inviare in Partner Center)"))

    def test_lo_script_prepara_la_cartella_del_pacchetto(self):
        """Esegue davvero crea_msix.ps1 fino a un passo da MakeAppx (-SoloLayout), su
        una cartella finta: manifest compilato, loghi e programma al loro posto."""
        powershell = shutil.which("powershell")
        if not powershell:
            self.skipTest("Windows PowerShell non disponibile: lo script non si può eseguire")
        with tempfile.TemporaryDirectory() as cartella:
            programma = Path(cartella) / "programma di prova"
            (programma / "_internal").mkdir(parents=True)
            (programma / "ImieiETF.exe").write_bytes(b"finto")
            (programma / "_internal" / "libreria.txt").write_text("finta", encoding="utf-8")
            temporanei = Path(cartella) / "temporanei"
            temporanei.mkdir()
            # la cartella del pacchetto nasce nei file temporanei: qui, così non resta nulla
            ambiente = dict(os.environ, TEMP=str(temporanei), TMP=str(temporanei))
            esito = subprocess.run(
                [powershell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(DISTRIBUZIONE / "msix" / "crea_msix.ps1"),
                 "-Cartella", str(programma), "-Versione", APP_VERSION,
                 "-IdentityName", "12345Prova.ImieiETF",
                 "-Publisher", "CN=01234567-89AB-CDEF-0123-456789ABCDEF",
                 "-PublisherDisplayName", "Prova & figli",
                 "-Uscita", str(Path(cartella) / "uscita"),
                 "-Python", sys.executable, "-SoloLayout"],
                capture_output=True, env=ambiente, timeout=300)
            uscita = (esito.stdout + esito.stderr).decode("utf-8", "replace")
            if esito.returncode and "PSSecurityException" in uscita:
                self.skipTest("su questo PC l'esecuzione degli script PowerShell è bloccata")
            self.assertEqual(esito.returncode, 0, uscita)
            self.assertIn("Cartella del pacchetto pronta", uscita)
            pacchetti = list(temporanei.glob("etfpa-msix-*"))
            self.assertEqual(len(pacchetti), 1, uscita)
            pacchetto = pacchetti[0]
            self.assertEqual((pacchetto / "ImieiETF.exe").read_bytes(), b"finto")
            self.assertTrue((pacchetto / "_internal" / "libreria.txt").is_file())
            self.assertEqual(sorted(p.name for p in (pacchetto / "Assets").iterdir()),
                             ["Square150x150Logo.png", "Square44x44Logo.png",
                              "StoreLogo.png", "Wide310x150Logo.png"])
            # -SoloLayout si ferma prima dell'icona per la scheda e di MakeAppx
            self.assertFalse((Path(cartella) / "uscita").exists())
            grezzo = (pacchetto / "AppxManifest.xml").read_bytes()
        self.assertFalse(grezzo.startswith(b"\xef\xbb\xbf"))
        manifest = grezzo.decode("utf-8")
        self.assertNotIn("{{", manifest)
        self.assertNotIn("<!--", manifest)      # i commenti del modello non vanno nel pacchetto
        radice = ET.fromstring(manifest)
        identita = radice.find(NS_APPX + "Identity")
        self.assertEqual(identita.get("Name"), "12345Prova.ImieiETF")
        self.assertEqual(identita.get("Publisher"), "CN=01234567-89AB-CDEF-0123-456789ABCDEF")
        self.assertEqual(identita.get("Version"), APP_VERSION + ".0")
        proprieta = radice.find(NS_APPX + "Properties")
        self.assertEqual(proprieta.find(NS_APPX + "DisplayName").text, NOME_PRODOTTO)
        self.assertEqual(proprieta.find(NS_APPX + "PublisherDisplayName").text, "Prova & figli")


if __name__ == "__main__":
    unittest.main()
