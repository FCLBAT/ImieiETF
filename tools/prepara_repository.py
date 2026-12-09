"""Prepara la cartella da pubblicare su GitHub (il repository pubblico di ImieiETF).

La cartella di lavoro del progetto NON si pubblica così com'è: contiene anche file
che devono restare sul PC (copie di documenti degli emittenti usate dai test,
documenti di lavoro e di consegna, istruzioni per l'autore, eseguibili). Questo
strumento crea, e poi tiene aggiornata, una cartella SEPARATA con dentro soltanto
i file che ``.gitignore`` non esclude: è quella la cartella che si apre con GitHub
Desktop. ``.gitignore`` è l'unica fonte delle regole (lo stesso file lo leggono
git e ``tests/conftest.py``).

Uso, di norma con un doppio clic su PREPARA_REPOSITORY.bat:

    python tools/prepara_repository.py --chiedi            chiede la cartella e il nome
                                                           utente di GitHub la prima
                                                           volta, mostra che cosa cambia
                                                           e chiede conferma
    python tools/prepara_repository.py --chiedi --cambia-utente
                                                           chiede di nuovo il nome utente
    python tools/prepara_repository.py <cartella> --utente NOME
                                                           senza domande
    python tools/prepara_repository.py <cartella> --utente NOME --simula
                                                           non scrive nulla
    python tools/prepara_repository.py --elenco            solo l'elenco dei file

Che cosa fa, in ordine:

1. legge ``.gitignore`` con le regole di git (una riga che comincia con uno spazio
   viene rifiutata: git non la applicherebbe);
2. legge, senza mai modificarli, i portafogli salvati su questo PC dal programma (i
   file .json della cartella ``portfolios`` dei dati: versione classica, edizione del
   Microsoft Store e cartella indicata da ETFPA_DATA_DIR, se c'è) e ne tiene
   l'impronta (ISIN e importi) soltanto in memoria. Se un file da pubblicare contiene
   un gruppo di ISIN di uno stesso portafoglio, o alcuni suoi importi vicino ai suoi
   ISIN, si ferma senza copiare nulla: il messaggio dice quale file e perché, con i
   soli conteggi, mai gli ISIN o gli importi. Le soglie sono scritte più sotto, accanto
   a ``cerca_portafogli``. Questo controllo viene prima del successivo, che mostra il
   testo trovato: così un file con dati di un portafoglio non arriva mai sullo schermo;
3. controlla che nei file del progetto da pubblicare non ci siano il nome utente di
   Windows, il nome del computer, percorsi di un profilo utente, indirizzi IP di una
   rete locale o indirizzi di posta: se ne trova si ferma, con file, riga e solo il
   testo trovato (mai la riga intera), senza copiare nulla;
4. nella copia, e mai nel progetto, scrive il nome utente di GitHub di chi pubblica al
   posto del segnaposto ``SEGNAPOSTO_UTENTE`` (oggi in CODE_SIGNING_POLICY.md). Senza
   un nome utente non pubblica nulla che contenga il segnaposto. Se il nome utente di
   GitHub è uguale al nome dell'account di Windows o del computer lo dice e chiede
   conferma: è una scelta di chi pubblica, non un errore;
5. copia nella destinazione i file nuovi o cambiati e toglie quelli che il progetto
   non ha più (uno specchio), senza mai toccare la cartella ``.git`` né i file che
   git ignora, salvo quelli che questo strumento aveva copiato e che .gitignore ora
   esclude: quelli li toglie (git, che li ha già nel repository, li terrebbe anche con
   la regola nuova) e il riepilogo li elenca a parte. Il confronto si fa con il
   contenuto che il file deve avere nella copia, cioè già con il nome utente al posto
   del segnaposto. Una copia scaricata da GitHub (Clone) di questo progetto si
   aggiorna anche senza il promemoria dell'ultima preparazione;
6. ciò che nella destinazione era stato cambiato a mano, o non viene dal progetto,
   viene prima messo da parte in una cartella accanto, mai cancellato;
7. stampa il riepilogo e i passi successivi in GitHub Desktop.

La cartella del repository e il nome utente di GitHub sono ricordati fuori dal
progetto, in %LOCALAPPDATA%\\ETFPortfolioAnalyzer-repository (cartella_del_repository.txt
e utente_github.txt); la variabile ETFPA_MEMORIA_REPOSITORY sceglie un'altra cartella
(la usano i test). Quella cartella, come la cartella dei dati che il punto 2 legge, porta
il nome TECNICO del programma (ETFPortfolioAnalyzer, APP_NAME in app/config.py), che non
cambia con il nome visibile ImieiETF della 1.13.0: chi la usava la ritrova com'era.

Codici di uscita: 0 fatto; 1 errore imprevisto, risposta mancante o copia interrotta a
metà (un file della destinazione non si può scrivere: si rilancia); 2 destinazione o
regole non valide; 3 dati del PC nei file da pubblicare; 4 la destinazione contiene
file estranei; 5 file oltre 100 MB; 6 annullato; 7 manca il nome utente di GitHub, o non
è scritto bene; 8 il nome utente di GitHub è uguale al nome dell'account di Windows o
del computer e non è stato confermato (--conferma-nome-uguale); 9 dati di un portafoglio
salvato su questo PC nei file da pubblicare.

Solo libreria standard: funziona con il Python del PC, senza l'ambiente del programma.
"""
from __future__ import annotations

import argparse
import bisect
import getpass
import hashlib
import io
import json
import math
import os
import platform
import re
import shutil
import stat
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
#: il nome del repository su GitHub (dalla 1.13.0, come il programma): la cartella proposta
#: la prima volta è Documenti\GitHub\ImieiETF
NOME_CONSIGLIATO = "ImieiETF"

#: promemoria scritto nella destinazione: che cosa è stato copiato l'ultima volta.
#: .gitignore lo esclude, quindi resta sul PC e non finisce su GitHub.
NOME_PROMEMORIA = ".prepara_repository.json"

MB = 1024 * 1024


def _nome_programma() -> str:
    """Il nome visibile del programma, letto dall'unico punto in cui è scritto
    (NOME_PROGRAMMA in app/config.py), senza importare il programma."""
    try:
        testo = (RADICE / "app" / "config.py").read_text(encoding="utf-8")
    except OSError:
        testo = ""
    trovato = re.search(r'^NOME_PROGRAMMA\s*=\s*"([^"]+)"', testo, re.M)
    return trovato.group(1) if trovato else "ImieiETF"
LIMITE_AVVISO = 50 * MB       # GitHub avvisa per i file oltre 50 MiB...
LIMITE_RIFIUTO = 100 * MB     # ...e rifiuta quelli oltre 100 MiB

# esiti di uscita (0 = fatto)
ESITO_DESTINAZIONE = 2        # destinazione non valida o regole non leggibili
ESITO_TRACCE = 3              # dati del PC o indirizzi di posta nei file da pubblicare
ESITO_ESTRANEI = 4            # la destinazione non è una cartella preparata da qui
ESITO_FILE_GRANDE = 5         # un file supera il limite di GitHub
ESITO_ANNULLATO = 6           # l'autore ha risposto di no
ESITO_UTENTE = 7              # manca il nome utente di GitHub, o non è scritto bene
ESITO_NOME_DEL_PC = 8         # nome utente di GitHub uguale a un nome del PC, non confermato
ESITO_PORTAFOGLIO = 9         # dati di un portafoglio salvato su questo PC nei file da pubblicare

#: segnaposto del nome utente di GitHub nei documenti pubblici (CODE_SIGNING_POLICY.md):
#: nel progetto resta; nella copia da pubblicare diventa il nome utente vero. È composto
#: a pezzi perché la copia lo sostituisce in ogni file di testo, anche in questo.
SEGNAPOSTO_UTENTE = "TUO" + "_UTENTE"

#: forma dei nomi utente di GitHub (docs.github.com, «Username considerations for
#: external authentication»): solo lettere e cifre senza accenti e trattini, al massimo
#: 39 caratteri, niente trattino all'inizio, alla fine o due di seguito
_NOME_GITHUB = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
LUNGHEZZA_MASSIMA_UTENTE = 39
REGOLA_NOME_UTENTE = (
    "Un nome utente di GitHub ha da 1 a 39 caratteri: lettere senza accenti, cifre e\n"
    "  trattini (-); non comincia e non finisce con un trattino e non ha due trattini di\n"
    "  seguito.")


class Rifiuto(Exception):
    """Lo strumento si ferma; il messaggio dice perché.

    Di norma si ferma prima di cambiare qualsiasi cosa. L'unica eccezione è la copia
    interrotta a metà (un file della destinazione aperto in un altro programma, o una
    copia che non risulta identica all'originale): il
    messaggio allora dice «aggiornata solo in parte» e che basta rilanciare.
    """

    def __init__(self, messaggio: str, codice: int = ESITO_DESTINAZIONE):
        super().__init__(messaggio)
        self.codice = codice


# ---------------------------------------------------------------------------
# .gitignore letto come lo legge git (gitignore(5); dir.c e wildmatch.c di git)
# ---------------------------------------------------------------------------

_CLASSI_POSIX = {
    "alnum": "a-zA-Z0-9", "alpha": "a-zA-Z", "digit": "0-9", "lower": "a-z",
    "upper": "A-Z", "xdigit": "0-9A-Fa-f", "space": r"\s", "blank": r" \t",
    "punct": re.escape("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~"),
}


def _senza_spazi_finali(riga: str) -> str:
    """Gli spazi finali non contano, salvo quelli preceduti da una barra rovesciata.

    È la funzione trim_trailing_spaces di git. Gli spazi INIZIALI invece restano:
    per git fanno parte del nome, quindi una riga che comincia con uno spazio non
    esclude ciò che sembra.
    """
    ultimo_spazio = None
    i = 0
    while i < len(riga):
        c = riga[i]
        if c == " ":
            if ultimo_spazio is None:
                ultimo_spazio = i
        else:
            if c == "\\":
                i += 1
                if i >= len(riga):
                    return riga
            ultimo_spazio = None
        i += 1
    return riga if ultimo_spazio is None else riga[:ultimo_spazio]


def _classe(modello: str, i: int) -> tuple[str | None, int]:
    """Da una ``[`` in posizione i: (espressione, posizione dopo ``]``).

    Se la parentesi non si chiude il modello non è valido: (None, i).
    """
    j = i + 1
    nega = j < len(modello) and modello[j] in "!^"
    if nega:
        j += 1
    corpo: list[str] = []
    primo = True
    while j < len(modello):
        c = modello[j]
        if c == "]" and not primo:
            # come in wildmatch.c, una classe non corrisponde mai alla barra
            return "(?!/)[" + ("^" if nega else "") + "".join(corpo) + "]", j + 1
        primo = False
        if c == "\\" and j + 1 < len(modello):
            corpo.append(re.escape(modello[j + 1]))
            j += 2
            continue
        if modello.startswith("[:", j):
            fine = modello.find(":]", j + 2)
            if fine > 0:
                classe = _CLASSI_POSIX.get(modello[j + 2:fine])
                if classe is None:
                    return None, i
                corpo.append(classe)
                j = fine + 2
                continue
        corpo.append("-" if c == "-" else re.escape(c))
        j += 1
    return None, i


def _in_espressione(modello: str) -> str | None:
    """Traduce un modello di .gitignore in un'espressione regolare.

    ``*`` e ``?`` non attraversano la barra; ``**`` vale «zero o più cartelle» solo
    quando occupa da solo un tratto del percorso (``**/a``, ``a/**/b``, ``a/**``),
    altrimenti è un asterisco normale. None = modello non valido (per git non
    corrisponde a nulla).
    """
    pezzi: list[str] = []
    i, n = 0, len(modello)
    while i < n:
        c = modello[i]
        if c == "\\":
            if i + 1 >= n:
                return None
            pezzi.append(re.escape(modello[i + 1]))
            i += 2
        elif c == "*":
            j = i
            while j < n and modello[j] == "*":
                j += 1
            tratto_intero = (j - i >= 2 and (i == 0 or modello[i - 1] == "/")
                             and (j == n or modello[j] == "/"))
            if tratto_intero and j == n:
                pezzi.append(".*")
                i = j
            elif tratto_intero:
                pezzi.append("(?:.*/)?")
                i = j + 1
            else:
                pezzi.append("[^/]*")
                i = j
        elif c == "?":
            pezzi.append("[^/]")
            i += 1
        elif c == "[":
            classe, dopo = _classe(modello, i)
            if classe is None:
                return None
            pezzi.append(classe)
            i = dopo
        else:
            pezzi.append(re.escape(c))
            i += 1
    return "".join(pezzi)


@dataclass(frozen=True)
class Regola:
    """Una riga di .gitignore."""
    numero: int                 # numero di riga nel file
    testo: str                  # la riga com'è scritta
    nega: bool                  # comincia con "!": riammette
    solo_cartelle: bool         # finisce con "/": vale solo per le cartelle
    solo_nome: bool             # senza barre: vale per il nome, a qualunque livello
    espressione: re.Pattern | None

    def corrisponde(self, percorso: str, cartella: bool) -> bool:
        if self.espressione is None or (self.solo_cartelle and not cartella):
            return False
        bersaglio = percorso.rsplit("/", 1)[-1] if self.solo_nome else percorso
        return self.espressione.fullmatch(bersaglio) is not None


class RegoleGitignore:
    """Le regole di un file .gitignore, applicate come le applica git.

    * vince l'ultima riga che corrisponde; ``!`` riammette;
    * un file dentro una cartella esclusa resta escluso anche se una riga con ``!``
      lo nomina («It is not possible to re-include a file if a parent directory of
      that file is excluded»);
    * su Windows, come git (core.ignoreCase), maiuscole e minuscole non contano.
    """

    def __init__(self, testo: str, ignora_maiuscole: bool | None = None):
        if ignora_maiuscole is None:
            ignora_maiuscole = os.name == "nt"
        self.ignora_maiuscole = ignora_maiuscole
        self.regole: list[Regola] = []
        #: righe che cominciano con uno spazio o una tabulazione: quasi certamente
        #: un errore (per esempio un "#" tolto lasciando lo spazio che lo seguiva)
        self.righe_sospette: list[tuple[int, str]] = []
        opzioni = re.DOTALL | (re.IGNORECASE if ignora_maiuscole else 0)
        for numero, riga in enumerate(testo.lstrip("\ufeff").split("\n"), 1):
            if riga.endswith("\r"):
                riga = riga[:-1]
            if not riga or riga.startswith("#"):
                continue
            modello = _senza_spazi_finali(riga)
            if not modello:
                continue
            if riga[0] in " \t":
                self.righe_sospette.append((numero, riga))
            nega = modello.startswith("!")
            if nega:
                modello = modello[1:]
            solo_cartelle = modello.endswith("/")
            if solo_cartelle:
                modello = modello[:-1]
            solo_nome = "/" not in modello
            if modello.startswith("/"):
                modello = modello[1:]
            if not modello:
                continue
            tradotto = _in_espressione(modello)
            self.regole.append(Regola(
                numero, riga, nega, solo_cartelle, solo_nome,
                re.compile(tradotto, opzioni) if tradotto is not None else None))

    @classmethod
    def da_file(cls, percorso: Path, ignora_maiuscole: bool | None = None) -> "RegoleGitignore":
        return cls(Path(percorso).read_text(encoding="utf-8"), ignora_maiuscole)

    def regola_che_decide(self, percorso: str, cartella: bool = False) -> Regola | None:
        """L'ultima riga che corrisponde a questo percorso (senza guardare le cartelle sopra)."""
        for regola in reversed(self.regole):
            if regola.corrisponde(percorso, cartella):
                return regola
        return None

    def _escluso_qui(self, percorso: str, cartella: bool) -> bool:
        regola = self.regola_che_decide(percorso, cartella)
        return regola is not None and not regola.nega

    def esclude(self, percorso: str, cartella: bool = False) -> bool:
        """True se git ignorerebbe questo percorso (relativo alla cartella di .gitignore)."""
        parti = [p for p in str(percorso).replace("\\", "/").split("/") if p and p != "."]
        if not parti:
            return False
        for i in range(1, len(parti)):
            if self._escluso_qui("/".join(parti[:i]), True):
                return True
        return self._escluso_qui("/".join(parti), cartella)


def elenca_file(cartella: Path, regole: RegoleGitignore) -> list[str]:
    """I file che git metterebbe nel repository, come percorsi relativi con ``/``.

    Le cartelle ``.git`` non si guardano mai; le cartelle escluse non si aprono.
    """
    cartella = Path(cartella)
    trovati: list[str] = []
    for corrente, sottocartelle, nomi in os.walk(cartella):
        relativa = Path(corrente).relative_to(cartella).as_posix()
        prefisso = "" if relativa == "." else relativa + "/"
        sottocartelle[:] = sorted(
            d for d in sottocartelle
            if d != ".git" and not regole._escluso_qui(prefisso + d, True))
        for nome in sorted(nomi):
            if nome != ".git" and not regole._escluso_qui(prefisso + nome, False):
                trovati.append(prefisso + nome)
    return sorted(trovati)


# ---------------------------------------------------------------------------
# Controllo prima di pubblicare: niente dati del PC né indirizzi di posta
# ---------------------------------------------------------------------------

_POSTA = re.compile(r"[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
_PROFILO_WINDOWS = re.compile(r"[A-Za-z]:[\\/]{1,2}Users[\\/]{1,2}([A-Za-z0-9._\-]{2,40})",
                              re.IGNORECASE)
_PROFILO_UNIX = re.compile(r"(?<![A-Za-z0-9._\-/])/(?:home|Users)/([A-Za-z0-9._\-]{2,40})/")
_COMPUTER_DI_SERIE = re.compile(r"\b(?:DESKTOP|LAPTOP)-[A-Z0-9]{6,}\b")
# indirizzi delle reti di casa e d'ufficio (RFC 1918) e quelli assegnati da soli (169.254)
_IP_LOCALE = re.compile(
    r"(?<![\d.])(?:10\.\d{1,3}|192\.168|169\.254|172\.(?:1[6-9]|2\d|3[01]))"
    r"\.\d{1,3}\.\d{1,3}(?![\d.])")

#: nomi che in un percorso sono un esempio, non una persona
NOMI_GENERICI = frozenset({
    "public", "default", "tuonome", "nome", "nomeutente", "utente", "username", "user",
    "you", "name", "runner", "runneradmin"})

#: indirizzi che possono comparire: contatti pubblici di servizio ed esempi
POSTA_AMMESSA = ("@signpath.org", "@signpath.io", "@users.noreply.github.com",
                 "@example.com", "@example.org")

#: avvisi di licenza di altri autori, da riprodurre così come sono: gli indirizzi che
#: quegli autori hanno scritto nei loro avvisi di copyright non sono dati di chi pubblica
#: (LICENSE no: dalla 1.12.0 è la licenza MIT del progetto, non un avviso di altri, e un
#: indirizzo scritto lì sarebbe quello di chi pubblica)
FILE_CON_AVVISI_DI_TERZI = ("THIRD_PARTY_NOTICES.txt", "licenze/")

_IMMAGINI = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".bmp", ".webp")
_FINALI_NON_POSTA = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico")


@dataclass(frozen=True)
class Traccia:
    file: str
    riga: int                   # 0 = file non di testo; -1 = nel nome del file
    che_cosa: str
    testo: str                  # solo il testo trovato, mai la riga intera ("" se non è testo)

    def __str__(self) -> str:
        dove = ("nel nome del file" if self.riga < 0
                else f"riga {self.riga}" if self.riga else "file non di testo")
        return f"{self.file}, {dove}: {self.che_cosa}: {self.testo}"


def ambiente_del_pc() -> dict:
    """Nome utente, nome del computer e cartelle del profilo del PC in uso."""
    utenti = {os.environ.get("USERNAME"), os.environ.get("USER")}
    try:
        utenti.add(getpass.getuser())
    except Exception:                                    # noqa: BLE001
        pass
    computer = {os.environ.get("COMPUTERNAME"), platform.node()}
    profili = {os.environ.get("USERPROFILE"), os.environ.get("HOME")}
    try:
        profili.add(str(Path.home()))
    except Exception:                                    # noqa: BLE001
        pass
    return {"utenti": sorted(u for u in utenti if u),
            "computer": sorted(c for c in computer if c),
            "profili": sorted(p for p in profili if p)}


def _parola(nome: str) -> re.Pattern:
    # il trattino basso separa le parole: nei nomi dei file e negli identificatori del
    # progetto è il separatore più usato (appunti_<nome>.txt, backup_<computer>)
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(nome) + r"(?![A-Za-z0-9])",
                      re.IGNORECASE)


def _e_un_avviso_di_terzi(file: str) -> bool:
    return file.startswith(FILE_CON_AVVISI_DI_TERZI)


def _posta_ammessa(indirizzo: str, degli_avvisi: frozenset[str] = frozenset()) -> bool:
    minuscolo = indirizzo.lower()
    return (minuscolo.endswith(_FINALI_NON_POSTA)        # nomi tipo "icona@2x.png"
            or minuscolo.endswith(POSTA_AMMESSA) or minuscolo in degli_avvisi)


def _dentro_un_archivio(dati: bytes):
    """Il contenuto dei file compressi dentro .xlsx, .docx e .zip.

    I file di Office tengono lì i metadati (autore, ultimo salvataggio, percorsi):
    nei byte del file, compressi, non si leggerebbero.
    """
    if not dati.startswith(b"PK"):
        return
    try:
        with zipfile.ZipFile(io.BytesIO(dati)) as archivio:
            for membro in archivio.infolist()[:2000]:
                if membro.file_size <= 20 * MB:
                    yield archivio.read(membro)
    except (zipfile.BadZipFile, OSError, RuntimeError, ValueError, NotImplementedError):
        return


def cerca_tracce(cartella: Path, file: list[str], ambiente: dict | None = None) -> list[Traccia]:
    """Dati del PC, indirizzi IP locali e indirizzi di posta nei file elencati (e nei loro nomi)."""
    ambiente = ambiente_del_pc() if ambiente is None else ambiente
    utenti = [u for u in ambiente.get("utenti", ())
              if len(u) >= 3 and u.lower() not in NOMI_GENERICI]
    computer = [c for c in ambiente.get("computer", ()) if len(c) >= 3]
    profili = [p.replace("\\", "/").rstrip("/").lower() for p in ambiente.get("profili", ())
               if len(p.replace("\\", "/").strip("/")) >= 4]
    # il profilo di un utente dal nome generico (le macchine di GitHub) non è una traccia
    profili = [p for p in profili if p.rsplit("/", 1)[-1] not in NOMI_GENERICI]
    cercati = ([(_parola(u), "nome utente di Windows", len(u)) for u in utenti]
               + [(_parola(c), "nome del computer", len(c)) for c in computer])
    # gli indirizzi scritti negli avvisi di licenza di altri autori sono ammessi anche
    # dove quegli avvisi vengono citati (per esempio nel test che controlla che ci siano)
    indirizzi: set[str] = set()
    for nome in file:
        if _e_un_avviso_di_terzi(nome):
            avviso = (Path(cartella) / nome).read_bytes().decode("utf-8", errors="replace")
            indirizzi.update(i.lower() for i in _POSTA.findall(avviso))
    degli_avvisi = frozenset(indirizzi)
    tracce: list[Traccia] = []

    def esamina(nome: str, numero: int, riga: str, binario: bool, immagine: bool) -> None:
        # nel messaggio va solo il testo trovato, mai la riga intera: nella stessa riga
        # potrebbero esserci altri dati (per esempio ISIN e importi di un portafoglio)
        for espressione, che_cosa, lunghezza in cercati:
            # nei file non di testo un nome di tre o quattro lettere si trova anche per caso
            if binario and lunghezza < 5:
                continue
            trovato = espressione.search(riga)
            if trovato:
                tracce.append(Traccia(nome, numero, che_cosa,
                                      "" if binario else trovato.group(0)))
        trovato = None if binario else _COMPUTER_DI_SERIE.search(riga)
        if trovato:
            tracce.append(Traccia(nome, numero, "nome di un computer", trovato.group(0)))
        if not binario:
            for trovato in _IP_LOCALE.finditer(riga):
                if trovato.group(0) != "10.0.0.0":       # è una versione di Windows, non un PC
                    tracce.append(Traccia(nome, numero, "indirizzo IP di una rete locale",
                                          trovato.group(0)))
        piana = riga.replace("\\\\", "\\").replace("\\", "/").lower()
        profilo = next((p for p in profili if p in piana), None)
        if profilo:
            tracce.append(Traccia(nome, numero, "cartella del profilo utente di questo PC",
                                  "" if binario else profilo))
        for trovato in list(_PROFILO_WINDOWS.finditer(riga)) + list(_PROFILO_UNIX.finditer(riga)):
            if trovato.group(1).lower() not in NOMI_GENERICI:
                tracce.append(Traccia(nome, numero, "percorso di un profilo utente",
                                      trovato.group(0)[:100]))
        if not immagine:
            for trovato in _POSTA.finditer(riga):
                if not _posta_ammessa(trovato.group(0), degli_avvisi):
                    tracce.append(Traccia(nome, numero, "indirizzo di posta", trovato.group(0)))

    for nome in file:
        esamina(nome, -1, nome, False, True)             # anche il nome del file conta
        dati = (Path(cartella) / nome).read_bytes()
        immagine = nome.lower().endswith(_IMMAGINI)
        if immagine or b"\0" in dati[:8192]:
            esamina(nome, 0, dati.decode("latin-1"), True, immagine)
            if b"\0" in dati[:8192]:                     # testo a 16 bit (UTF-16)
                esamina(nome, 0, dati.replace(b"\0", b"").decode("latin-1"), True, immagine)
            for contenuto in _dentro_un_archivio(dati):
                esamina(nome, 0, contenuto.decode("latin-1"), True, False)
            continue
        for numero, riga in enumerate(dati.decode("utf-8", errors="replace").splitlines(), 1):
            esamina(nome, numero, riga, False, False)
    return sorted(set(tracce), key=lambda t: (t.file, t.riga, t.che_cosa, t.testo))


# ---------------------------------------------------------------------------
# Controllo prima di pubblicare: nessun dato dei portafogli salvati su questo PC
# ---------------------------------------------------------------------------

#: il portafoglio dimostrativo è pubblico per scelta: il suo file non si controlla, e un
#: portafoglio salvato fatto quasi solo dei suoi ETF (per esempio caricato per le
#: schermate, con un ETF in più o in meno) non è un dato personale
PORTAFOGLIO_DIMOSTRATIVO = "tools/portafoglio_dimostrativo.json"

# Le soglie. Un gruppo di ISIN che ricompare in un file dice di chi è quel portafoglio
# se è abbastanza grande. Fa eccezione solo un catalogo, cioè un file con centinaia di
# ISIN (un catalogo di migliaia di ETF li contiene quasi tutti): lì il gruppo conta solo
# se non è una parte trascurabile dell'elenco. Gli importi contano solo vicino agli ISIN
# dello stesso portafoglio: da soli sono cifre qualunque.
MINIMO_POSIZIONI = 4          # i portafogli con meno ETF fuori dal dimostrativo non si
                              # riconoscono da un gruppo
MINIMO_ISIN_DEL_GRUPPO = 4    # ISIN di uno stesso portafoglio salvato in un solo file...
SOGLIA_CATALOGO = 200         # ...e se il file ha da 200 ISIN distinti in su (un catalogo)...
QUOTA_DEL_GRUPPO = 0.20       # ...che siano anche almeno il 20% degli ISIN distinti del file
MINIMO_IMPORTI = 3            # importi di uno stesso portafoglio salvato in un solo file...
RIGHE_VICINE = 3              # ...ciascuno entro 3 righe da un ISIN di quel portafoglio...
CARATTERI_VICINI = 500        # ...e a non più di 500 caratteri (file su una riga sola)
IMPORTO_MINIMO = 10.0         # cifre più piccole (1, 2, 5...) si trovano dappertutto
LIMITE_FILE_PORTAFOGLIO = 20 * MB

# un ISIN: 2 lettere, 9 lettere o cifre, 1 cifra (anche scritto in minuscolo)
_ISIN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z]{2}[A-Za-z0-9]{9}[0-9](?![A-Za-z0-9])")
# un importo come lo scrive una persona o un programma: 12345, 12345.5, 12345,50,
# 12.345, 12.345,50, 12,345.50, 12 345,50, 12'345.50 (al massimo due decimali)
_IMPORTO_CON_MIGLIAIA = re.compile(
    r"(?<![\w.,])\d{1,3}(?P<separatore>[.,'   ])\d{3}(?:(?P=separatore)\d{3})*"
    r"(?:[.,]\d{1,2})?(?![\w]|[.,]\d)")
_IMPORTO_SEMPLICE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d{1,2})?(?![\w]|[.,]\d)")
_DECIMALI = re.compile(r"[.,](\d{1,2})$")


class ImprontaPortafoglio:
    """Ciò che il controllo sa di un portafoglio salvato: ISIN e importi (in centesimi).

    Resta in memoria: non si scrive e non si stampa mai, nemmeno nei messaggi di
    errore dei test (la sua rappresentazione dice solo quanti ETF ha).
    """
    __slots__ = ("isin", "importi")

    def __init__(self, isin, importi=()):
        self.isin = frozenset(isin)
        self.importi = frozenset(importi)

    def __eq__(self, altro) -> bool:
        return (isinstance(altro, ImprontaPortafoglio) and self.isin == altro.isin
                and self.importi == altro.importi)

    def __hash__(self) -> int:
        return hash((self.isin, self.importi))

    def __repr__(self) -> str:
        return f"ImprontaPortafoglio({len(self.isin)} ETF, {len(self.importi)} importi)"


def impronta_del_portafoglio(dati) -> ImprontaPortafoglio | None:
    """L'impronta di un portafoglio come lo salva il programma
    (``{"positions": [{"isin": ..., "amount": ...}, ...]}``); None se non lo è."""
    posizioni = dati.get("positions") if isinstance(dati, dict) else None
    if not isinstance(posizioni, list):
        return None
    isin: set[str] = set()
    importi: set[int] = set()
    for posizione in posizioni:
        if not isinstance(posizione, dict):
            continue
        codice = str(posizione.get("isin") or "").strip().upper()
        if not _ISIN.fullmatch(codice):
            continue
        isin.add(codice)
        try:
            importo = float(posizione.get("amount"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(importo) and importo >= IMPORTO_MINIMO:
            importi.add(round(importo * 100))
    return ImprontaPortafoglio(isin, importi)


def cartelle_dei_portafogli(locale: str | Path | None = None) -> list[Path]:
    """Le cartelle ``portfolios`` dei dati del programma su questo PC, solo se esistono.

    Versione classica: %LOCALAPPDATA%\\ETFPortfolioAnalyzer. Edizione del Microsoft
    Store: %LOCALAPPDATA%\\Packages\\<pacchetto>\\LocalCache\\ETFPortfolioAnalyzer
    (e, se Windows non dà il nome del pacchetto, %LOCALAPPDATA%\\ETFPortfolioAnalyzerStore:
    vedi user_data_dir in app/config.py). In più, per prima, la cartella dei dati
    indicata da ETFPA_DATA_DIR, che nel programma ha la precedenza. Senza LOCALAPPDATA
    nessuna. Non crea nulla.
    """
    if locale is None:
        locale = os.environ.get("LOCALAPPDATA")
    if not locale:
        return []
    base = Path(locale)
    candidate = [base / "ETFPortfolioAnalyzer" / "portfolios",
                 base / "ETFPortfolioAnalyzerStore" / "portfolios"]
    scelta = os.environ.get("ETFPA_DATA_DIR")
    if scelta:
        candidate.insert(0, Path(scelta) / "portfolios")
    try:
        if (base / "Packages").is_dir():
            candidate += sorted(base.glob("Packages/*/LocalCache/ETFPortfolioAnalyzer/portfolios"))
    except OSError:
        pass
    trovate = []
    viste: set[str] = set()
    for cartella in candidate:
        # la stessa cartella scritta in due modi (ETFPA_DATA_DIR uguale a quella
        # classica) si legge una volta sola
        chiave = os.path.normcase(os.path.abspath(cartella))
        if chiave in viste:
            continue
        viste.add(chiave)
        try:
            if cartella.is_dir():
                trovate.append(cartella)
        except OSError:
            pass
    return trovate


def leggi_portafogli_salvati(locale: str | Path | None = None
                             ) -> tuple[list[ImprontaPortafoglio], int]:
    """(impronte dei portafogli salvati sul PC, quanti file sono stati letti).

    Legge soltanto: nessun file viene scritto, spostato o modificato. I file che non si
    leggono, o che non sono un portafoglio, si saltano in silenzio.
    """
    impronte: list[ImprontaPortafoglio] = []
    letti = 0
    for cartella in cartelle_dei_portafogli(locale):
        try:
            file = sorted(cartella.glob("*.json"))
        except OSError:
            continue
        for percorso in file:
            try:
                if not percorso.is_file() or percorso.stat().st_size > LIMITE_FILE_PORTAFOGLIO:
                    continue
                dati = json.loads(percorso.read_bytes().decode("utf-8-sig"))
            except (OSError, ValueError):
                continue
            letti += 1
            impronta = impronta_del_portafoglio(dati)
            if impronta is not None and impronta.isin and impronta not in impronte:
                impronte.append(impronta)
    return impronte, letti


def isin_del_dimostrativo(origine: Path) -> frozenset[str]:
    """Gli ISIN del portafoglio dimostrativo del progetto (vuoto se non c'è)."""
    try:
        dati = json.loads((Path(origine) / PORTAFOGLIO_DIMOSTRATIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    impronta = impronta_del_portafoglio(dati)
    return impronta.isin if impronta is not None else frozenset()


def portafogli_da_confrontare(impronte: list[ImprontaPortafoglio],
                              dimostrativo: frozenset[str]) -> list[ImprontaPortafoglio]:
    """I portafogli che hanno almeno MINIMO_POSIZIONI ETF fuori dal portafoglio
    dimostrativo, con TUTTE le loro impronte.

    Un portafoglio fatto quasi solo di ETF del dimostrativo (pubblici per scelta: per
    esempio il dimostrativo con un ETF in più o in meno) non si riconosce e non si
    confronta. Gli altri si confrontano con tutti i loro ISIN, anche quelli in comune
    con il dimostrativo: fanno parte del gruppo che li riconosce."""
    return [i for i in impronte if len(i.isin - dimostrativo) >= MINIMO_POSIZIONI]


@dataclass(frozen=True)
class DatoDiPortafoglio:
    """Un file da pubblicare con dati di un portafoglio salvato: solo conteggi."""
    file: str
    isin_del_portafoglio: int     # ISIN distinti del file che sono di quel portafoglio
    isin_nel_file: int            # ISIN distinti del file
    importi: int                  # importi di quel portafoglio vicino ai suoi ISIN
    gruppo: bool                  # gli ISIN sono un gruppo riconoscibile
    per_importi: bool             # gli importi sono abbastanza da riconoscerlo

    def __str__(self) -> str:
        motivi = []
        if self.gruppo:
            motivi.append(f"{self.isin_del_portafoglio} dei {self.isin_nel_file} ISIN del file "
                          "sono di uno stesso portafoglio salvato")
        if self.per_importi:
            motivi.append(f"{self.importi} importi di uno stesso portafoglio salvato, vicino "
                          "ai suoi ISIN")
        return f"{self.file}: " + "; ".join(motivi)


def _testi_del_file(nome: str, dati: bytes):
    """Il contenuto leggibile di un file: il testo, oppure per i file non di testo i byte
    letti come testo (anche a 16 bit) e i file compressi dentro .xlsx, .docx e .zip."""
    if _e_testo(nome, dati):
        yield dati.decode("utf-8", errors="replace")
        return
    yield dati.decode("latin-1")
    if b"\0" in dati[:8192]:
        yield dati.replace(b"\0", b"").decode("latin-1")
    for contenuto in _dentro_un_archivio(dati):
        yield contenuto.decode("latin-1")


def _in_centesimi(numero: str) -> int:
    decimali = _DECIMALI.search(numero)
    intero = numero[:decimali.start()] if decimali else numero
    centesimi = int(decimali.group(1).ljust(2, "0")) if decimali else 0
    return int("".join(c for c in intero if c.isdigit())) * 100 + centesimi


def _importi_nel_testo(testo: str, cercati: frozenset[int]):
    """(posizione, centesimi) degli importi del testo che sono fra quelli cercati."""
    for espressione in (_IMPORTO_CON_MIGLIAIA, _IMPORTO_SEMPLICE):
        for trovato in espressione.finditer(testo):
            valore = _in_centesimi(trovato.group(0))
            if valore in cercati:
                yield trovato.start(), valore


def cerca_portafogli(cartella: Path, file: list[str],
                     impronte: list[ImprontaPortafoglio]) -> list[DatoDiPortafoglio]:
    """I file da pubblicare che contengono dati di uno dei portafogli salvati.

    Un file viene segnalato se, per uno stesso portafoglio:

    * contiene almeno MINIMO_ISIN_DEL_GRUPPO dei suoi ISIN. Solo in un catalogo, cioè
      un file con almeno SOGLIA_CATALOGO ISIN distinti, devono essere anche almeno il
      QUOTA_DEL_GRUPPO degli ISIN distinti del file; oppure
    * contiene almeno MINIMO_IMPORTI dei suoi importi, ciascuno entro RIGHE_VICINE righe
      (e CARATTERI_VICINI caratteri) da un suo ISIN.

    Il file del portafoglio dimostrativo non si controlla. Il risultato ha solo conteggi.
    """
    if not impronte:
        return []
    tutti_gli_isin = frozenset().union(*(i.isin for i in impronte))
    tutti_gli_importi = frozenset().union(*(i.importi for i in impronte))
    trovati: list[DatoDiPortafoglio] = []
    for nome in file:
        if nome == PORTAFOGLIO_DIMOSTRATIVO:
            continue
        testi = list(_testi_del_file(nome, (Path(cartella) / nome).read_bytes()))
        # per ogni testo: dove sono gli ISIN dei portafogli salvati (posizione, ISIN)
        isin_del_file: set[str] = set()
        posizioni: list[list[tuple[int, str]]] = []
        for testo in testi:
            dove: list[tuple[int, str]] = []
            for trovato in _ISIN.finditer(testo):
                codice = trovato.group(0)
                maiuscolo = codice.upper()
                # gli ISIN veri si scrivono in maiuscolo: le parole minuscole di 12
                # caratteri non contano fra gli ISIN del file, salvo che siano di un
                # portafoglio salvato
                if codice == maiuscolo or maiuscolo in tutti_gli_isin:
                    isin_del_file.add(maiuscolo)
                if maiuscolo in tutti_gli_isin:
                    dove.append((trovato.start(), maiuscolo))
            posizioni.append(dove)
        if not isin_del_file & tutti_gli_isin:
            continue
        # ISIN e importi dei portafogli con il numero di riga, solo nei testi che servono:
        # (posizione, riga, ISIN) e (posizione, riga, centesimi)
        righe_e_importi = []
        for testo, dove in zip(testi, posizioni):
            if not dove:
                continue
            capi = [a_capo.start() for a_capo in re.finditer("\n", testo)]
            righe_e_importi.append((
                [(p, bisect.bisect_right(capi, p), codice) for p, codice in dove],
                [(p, bisect.bisect_right(capi, p), valore)
                 for p, valore in _importi_nel_testo(testo, tutti_gli_importi)]))
        peggiore: DatoDiPortafoglio | None = None
        for impronta in impronte:
            comuni = isin_del_file & impronta.isin
            if not comuni:
                continue
            # la quota vale solo per i cataloghi: in un file normale bastano 4 ISIN
            gruppo = (len(comuni) >= MINIMO_ISIN_DEL_GRUPPO
                      and (len(isin_del_file) < SOGLIA_CATALOGO
                           or len(comuni) >= QUOTA_DEL_GRUPPO * len(isin_del_file)))
            vicini: set[int] = set()
            for dove, importi in righe_e_importi:
                suoi = [(p, riga) for p, riga, codice in dove if codice in impronta.isin]
                if not suoi:
                    continue
                inizi = [p for p, _riga in suoi]
                for p, riga, valore in importi:
                    if valore not in impronta.importi or valore in vicini:
                        continue
                    da = bisect.bisect_left(inizi, p - CARATTERI_VICINI)
                    a = bisect.bisect_right(inizi, p + CARATTERI_VICINI)
                    if any(abs(suoi[k][1] - riga) <= RIGHE_VICINE for k in range(da, a)):
                        vicini.add(valore)
            per_importi = len(vicini) >= MINIMO_IMPORTI
            if not (gruppo or per_importi):
                continue
            candidato = DatoDiPortafoglio(nome, len(comuni), len(isin_del_file), len(vicini),
                                          gruppo, per_importi)
            if peggiore is None or ((candidato.gruppo, candidato.per_importi,
                                     candidato.isin_del_portafoglio, candidato.importi)
                                    > (peggiore.gruppo, peggiore.per_importi,
                                       peggiore.isin_del_portafoglio, peggiore.importi)):
                peggiore = candidato
        if peggiore is not None:
            trovati.append(peggiore)
    return trovati


def _messaggio_portafogli(trovati: list[DatoDiPortafoglio]) -> str:
    return (
        "Nei file da pubblicare ci sono dati che coincidono con un portafoglio salvato su "
        "questo PC\n  (nella cartella dei dati del programma). Non è stato copiato nulla.\n"
        + "\n".join("    " + str(t) for t in trovati[:60])
        + (f"\n    ... e altri {len(trovati) - 60}" if len(trovati) > 60 else "")
        + "\n  NON PUBBLICARE. Passa questo messaggio, così com'è, all'assistente che ti "
        "prepara le versioni\n  del programma: toglierà quei dati dai file del progetto. "
        "Il messaggio contiene solo\n  nomi di file e conteggi, né ISIN né importi.")


# ---------------------------------------------------------------------------
# Il nome utente di GitHub: nella copia al posto del segnaposto, mai nel progetto
# ---------------------------------------------------------------------------

#: che cosa del PC può avere lo stesso nome: (come si dice «il nome di...», chi è)
_NOMI_DEL_PC = {"utenti": ("dell'account di Windows", "l'account di Windows"),
                "computer": ("del computer", "il computer")}


def pulisci_nome_utente(testo: str) -> str:
    """Il nome utente come si scrive di solito: senza spazi, virgolette e ``@`` iniziale;
    se è stato incollato l'indirizzo del profilo (github.com/NOME) resta solo il nome."""
    nome = testo.strip().strip("\"'").strip()
    profilo = re.search(r"github\.com/+([^/?#\s]+)", nome, re.IGNORECASE)
    if profilo:
        nome = profilo.group(1)
    return nome.lstrip("@").strip().rstrip("/")


def nome_utente_valido(nome: str | None) -> bool:
    """True se ``nome`` ha la forma di un nome utente di GitHub."""
    return (bool(nome) and len(nome) <= LUNGHEZZA_MASSIMA_UTENTE
            and _NOME_GITHUB.fullmatch(nome) is not None)


def nome_uguale_al_pc(nome: str, ambiente: dict) -> str:
    """'utenti' o 'computer' se il nome utente di GitHub è uguale, senza badare alle
    maiuscole, al nome dell'account di Windows o del computer; '' altrimenti."""
    minuscolo = (nome or "").lower()
    for chiave in ("utenti", "computer"):
        if minuscolo and any(minuscolo == n.lower() for n in ambiente.get(chiave, ()) if n):
            return chiave
    return ""


def _e_testo(nome: str, dati: bytes) -> bool:
    return not nome.lower().endswith(_IMMAGINI) and b"\0" not in dati[:8192]


def file_con_segnaposto(cartella: Path, file: list[str]) -> list[str]:
    """I file di testo che contengono il segnaposto del nome utente di GitHub."""
    cercato = SEGNAPOSTO_UTENTE.encode("ascii")
    trovati = []
    for nome in file:
        dati = (Path(cartella) / nome).read_bytes()
        if cercato in dati and _e_testo(nome, dati):
            trovati.append(nome)
    return trovati


def con_il_nome_utente(dati: bytes, utente: str) -> bytes:
    """I byte del file con il nome utente al posto del segnaposto: il resto (codifica,
    fine riga, BOM) resta identico."""
    return dati.replace(SEGNAPOSTO_UTENTE.encode("ascii"), utente.encode("ascii"))


# ---------------------------------------------------------------------------
# Lo specchio
# ---------------------------------------------------------------------------

@dataclass
class Esito:
    origine: Path
    destinazione: Path
    simulazione: bool
    versione: str
    file: list[str] = field(default_factory=list)       # tutto ciò che viene pubblicato
    byte: int = 0
    nuovi: list[str] = field(default_factory=list)
    cambiati: list[str] = field(default_factory=list)
    tolti: list[str] = field(default_factory=list)
    #: file copiati da qui l'ultima volta che ora .gitignore esclude: sono anche fra i
    #: tolti, ma restano nella storia del repository su GitHub (il riepilogo lo dice)
    ora_esclusi: list[str] = field(default_factory=list)
    uguali: int = 0
    #: file della destinazione messi da parte prima di sostituirli o toglierli:
    #: cambiati a mano dopo l'ultima preparazione, oppure non venuti dal progetto
    messi_da_parte: list[str] = field(default_factory=list)
    cartella_messi_da_parte: Path | None = None
    grandi: list[tuple[str, int]] = field(default_factory=list)   # oltre 50 MiB
    prima_volta: bool = True
    ultima_preparazione: str = ""                        # "il 06/12/2026 (versione 1.11.0)"
    ha_git: bool = False
    #: nome utente di GitHub scritto al posto del segnaposto, e in quali file
    utente_github: str = ""
    con_segnaposto: list[str] = field(default_factory=list)
    #: 'utenti' o 'computer' se il nome utente di GitHub è uguale a un nome del PC
    #: (accade solo dopo una conferma esplicita)
    nome_uguale_al_pc: str = ""
    #: controllo dei portafogli salvati su questo PC: file letti, portafogli confrontati
    portafogli_letti: int = 0
    portafogli_confrontati: int = 0

    @property
    def cambiamenti(self) -> int:
        return len(self.nuovi) + len(self.cambiati) + len(self.tolti)


def _impronta(percorso: Path) -> str:
    h = hashlib.sha256()
    with open(percorso, "rb") as f:
        for blocco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blocco)
    return h.hexdigest()


def _dentro(interna: Path, esterna: Path) -> bool:
    """True se ``interna`` è ``esterna`` o sta dentro ``esterna``."""
    # realpath: stessa risposta anche passando da un collegamento o da un nome breve
    a = os.path.normcase(os.path.realpath(interna))
    b = os.path.normcase(os.path.realpath(esterna))
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)


def versione_del_programma(origine: Path) -> str:
    try:
        testo = (Path(origine) / "app" / "config.py").read_text(encoding="utf-8")
    except OSError:
        return ""
    trovata = re.search(r'^APP_VERSION = "([^"]+)"', testo, re.MULTILINE)
    return trovata.group(1) if trovata else ""


def controlla_destinazione(origine: Path, destinazione: Path) -> None:
    """La destinazione deve essere una cartella diversa dal progetto, né dentro né sopra."""
    if destinazione.exists() and not destinazione.is_dir():
        raise Rifiuto(f"{destinazione} è un file, non una cartella.")
    if _dentro(destinazione, origine):
        raise Rifiuto(
            "La cartella del repository non può essere la cartella del progetto né una "
            "sua sottocartella: scegline una fuori, per esempio Documenti\\GitHub\\"
            f"{NOME_CONSIGLIATO}.")
    if _dentro(origine, destinazione):
        raise Rifiuto(
            "La cartella scelta contiene la cartella del progetto: lo specchio la "
            "svuoterebbe. Scegli una cartella dedicata, per esempio Documenti\\GitHub\\"
            f"{NOME_CONSIGLIATO}.")


def _leggi_promemoria(destinazione: Path) -> dict | None:
    try:
        dati = json.loads((destinazione / NOME_PROMEMORIA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dati if isinstance(dati, dict) and isinstance(dati.get("file"), dict) else None


def _rendi_scrivibile(percorso: Path) -> None:
    try:
        os.chmod(percorso, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def _copia(sorgente: Path, arrivo: Path) -> None:
    arrivo.parent.mkdir(parents=True, exist_ok=True)
    if arrivo.exists():
        _rendi_scrivibile(arrivo)
    shutil.copyfile(sorgente, arrivo)                    # byte per byte, nessuna conversione


def _scrivi_byte(dati: bytes, arrivo: Path) -> None:
    arrivo.parent.mkdir(parents=True, exist_ok=True)
    if arrivo.exists():
        _rendi_scrivibile(arrivo)
    arrivo.write_bytes(dati)


def _messaggio_senza_utente(con_segnaposto: list[str]) -> str:
    return (
        f"Nei file da pubblicare c'è il segnaposto {SEGNAPOSTO_UTENTE} ("
        + ", ".join(con_segnaposto[:5]) + (", ..." if len(con_segnaposto) > 5 else "")
        + "),\n  che nella cartella del repository diventa il tuo nome utente di GitHub,\n"
        "  ma il nome utente non è stato indicato. Non è stato copiato nulla.\n"
        "  Fai doppio clic su PREPARA_REPOSITORY.bat: la prima volta chiede il nome utente "
        "e poi lo ricorda.\n  Da riga di comando aggiungi --utente seguito dal nome utente "
        "di GitHub.")


def _messaggio_nome_uguale(utente: str, quale: str) -> str:
    di_chi, chi = _NOMI_DEL_PC[quale]
    return (
        f"Il nome utente di GitHub «{utente}» è uguale al nome {di_chi} di questo PC.\n"
        "  Nella cartella del repository comparirebbe nei file pubblici: chi li legge "
        f"saprebbe anche come si chiama {chi}.\n"
        "  Non è un errore, è una tua scelta. Se ti va bene, rilancia aggiungendo "
        "--conferma-nome-uguale;\n  altrimenti usa un nome utente di GitHub diverso.")


def _voce_sicura(relativo: str) -> bool:
    """True se una voce del promemoria è un percorso relativo semplice: niente «..»,
    niente percorsi assoluti o con l'unità, niente cartella .git né il promemoria
    stesso. Il promemoria è un file che si può cambiare a mano: lo specchio non deve
    mai toccare file fuori dalla cartella del repository o di git."""
    parti = relativo.replace("\\", "/").split("/")
    return (bool(relativo) and not os.path.isabs(relativo) and ":" not in relativo
            and all(p not in ("", ".", "..") for p in parti)
            and not any(p.lower() == ".git" for p in parti)
            and relativo.lower() != NOME_PROMEMORIA.lower())


def _file_dell_errore(errore: OSError, destinazione: Path, in_corso: str) -> str:
    """Il file che non si è potuto scrivere, come percorso dentro la cartella del
    repository se sta lì (altrimenti per intero)."""
    nome = getattr(errore, "filename", None)
    if isinstance(nome, (str, os.PathLike)):
        try:
            return Path(os.path.abspath(nome)).relative_to(destinazione).as_posix()
        except ValueError:
            return str(nome)
    return in_corso or "un file"


def _messaggio_copia_interrotta(file: str) -> str:
    return (
        f"La cartella del repository è stata aggiornata solo in parte: {file}\n"
        "  è aperto in un altro programma o non si può scrivere. Chiudi quel programma "
        "(o aspetta\n  che OneDrive finisca di sincronizzare), non fare commit in GitHub "
        "Desktop e rilancia\n  PREPARA_REPOSITORY.bat: riprende da dove si è fermato. "
        "Dopo, la scheda «Changes» può\n  elencare più file di quelli del riepilogo (anche "
        "quelli copiati adesso): è normale,\n  fai il commit di tutti.")


def _togli_cartelle_vuote(destinazione: Path, relativi: list[str]) -> None:
    """Toglie le cartelle rimaste vuote dopo aver tolto dei file (mai la destinazione)."""
    cartelle = {p for r in relativi for p in (destinazione / r).parents
                if _dentro(p, destinazione) and p != destinazione}
    for cartella in sorted(cartelle, key=lambda p: len(p.parts), reverse=True):
        try:
            cartella.rmdir()                             # riesce solo se è vuota
        except OSError:
            pass


def prepara(origine: Path, destinazione: Path, simula: bool = False,
            ambiente: dict | None = None, adesso: datetime | None = None,
            utente: str | None = None, nome_uguale_confermato: bool = False,
            portafogli: list[ImprontaPortafoglio] | None = None) -> Esito:
    """Crea o aggiorna la cartella da pubblicare. Solleva Rifiuto se non si può.

    ``utente``: nome utente di GitHub da scrivere, nella copia, al posto del segnaposto.
    Serve se un file da pubblicare contiene il segnaposto; senza, non si copia nulla.
    ``nome_uguale_confermato``: chi pubblica ha confermato che il nome utente di GitHub
    può essere uguale al nome dell'account di Windows o del computer.
    ``portafogli``: le impronte dei portafogli da cercare nei file; None (di norma) =
    quelli salvati su questo PC, letti da ``leggi_portafogli_salvati``.
    """
    origine = Path(origine).resolve()
    destinazione = Path(os.path.abspath(destinazione))
    adesso = adesso or datetime.now()
    ambiente = ambiente_del_pc() if ambiente is None else ambiente
    file_regole = origine / ".gitignore"
    if not file_regole.is_file():
        raise Rifiuto(f"Manca {file_regole}: senza le regole non so che cosa non va pubblicato.")
    controlla_destinazione(origine, destinazione)
    regole = RegoleGitignore.da_file(file_regole)
    if regole.righe_sospette:
        righe = "\n".join(f"    riga {n}: «{t}»" for n, t in regole.righe_sospette)
        raise Rifiuto(
            ".gitignore ha righe che cominciano con uno spazio: git non le applica e i "
            "file che dovrebbero restare sul PC verrebbero pubblicati.\n" + righe
            + "\nTogli lo spazio iniziale (la riga deve cominciare con il primo carattere "
            "del nome) e riprova.")
    if not regole.esclude(NOME_PROMEMORIA):
        raise Rifiuto(f"In .gitignore manca la riga /{NOME_PROMEMORIA}: senza, il promemoria "
                      "di questo strumento finirebbe su GitHub.")

    esito = Esito(origine, destinazione, simula, versione_del_programma(origine))
    esito.file = elenca_file(origine, regole)
    if not esito.file:
        raise Rifiuto("Con le regole di .gitignore non resta nessun file da pubblicare.")
    dimensioni = {r: (origine / r).stat().st_size for r in esito.file}
    esito.byte = sum(dimensioni.values())
    esito.grandi = sorted(((r, d) for r, d in dimensioni.items() if d > LIMITE_AVVISO),
                          key=lambda x: -x[1])
    troppo = [(r, d) for r, d in esito.grandi if d > LIMITE_RIFIUTO]
    if troppo:
        raise Rifiuto(
            "GitHub non accetta file più grandi di 100 MB:\n"
            + "\n".join(f"    {r} ({d / MB:.0f} MB)" for r, d in troppo)
            + "\nToglili dal progetto o aggiungili a .gitignore.", ESITO_FILE_GRANDE)

    # --- nessun dato dei portafogli salvati su questo PC (letti soltanto, mai scritti).
    # Viene PRIMA del controllo dei dati del PC: quel messaggio mostra il testo trovato,
    # e un file con dati di un portafoglio deve fermarsi qui, con i soli conteggi
    if portafogli is None:
        portafogli, esito.portafogli_letti = leggi_portafogli_salvati()
    else:
        esito.portafogli_letti = len(portafogli)
    confrontati = portafogli_da_confrontare(list(portafogli), isin_del_dimostrativo(origine))
    esito.portafogli_confrontati = len(confrontati)
    con_dati = cerca_portafogli(origine, esito.file, confrontati)
    if con_dati:
        raise Rifiuto(_messaggio_portafogli(con_dati), ESITO_PORTAFOGLIO)

    # il controllo si fa sui file del progetto, dove c'è ancora il segnaposto: il nome
    # utente di GitHub, scelto da chi pubblica, non è un dato del PC (vedi sotto)
    tracce = cerca_tracce(origine, esito.file, ambiente)
    if tracce:
        raise Rifiuto(
            "Nei file da pubblicare ci sono dati del PC o indirizzi di posta. Non è stato "
            "copiato nulla.\n" + "\n".join("    " + str(t) for t in tracce[:60])
            + (f"\n    ... e altri {len(tracce) - 60}" if len(tracce) > 60 else "")
            + "\nCorreggi quei file nel progetto (o escludili in .gitignore) e riprova.",
            ESITO_TRACCE)

    # --- il nome utente di GitHub al posto del segnaposto, solo nella copia
    if utente is not None and not nome_utente_valido(utente):
        raise Rifiuto(f"«{utente}» non è un nome utente di GitHub valido.\n  "
                      + REGOLA_NOME_UTENTE, ESITO_UTENTE)
    esito.utente_github = utente or ""
    esito.con_segnaposto = file_con_segnaposto(origine, esito.file)
    contenuti: dict[str, bytes] = {}
    if esito.con_segnaposto:
        if not utente:
            raise Rifiuto(_messaggio_senza_utente(esito.con_segnaposto), ESITO_UTENTE)
        quale = nome_uguale_al_pc(utente, ambiente)
        if quale and not nome_uguale_confermato:
            raise Rifiuto(_messaggio_nome_uguale(utente, quale), ESITO_NOME_DEL_PC)
        esito.nome_uguale_al_pc = quale
        contenuti = {r: con_il_nome_utente((origine / r).read_bytes(), utente)
                     for r in esito.con_segnaposto}

    # --- che cosa c'è già nella destinazione
    promemoria = _leggi_promemoria(destinazione) if destinazione.is_dir() else None
    scritti = promemoria["file"] if promemoria else {}
    presenti = elenca_file(destinazione, regole) if destinazione.is_dir() else []
    # file copiati da qui l'ultima volta che ora .gitignore esclude: git li tiene nel
    # repository anche con una regola nuova (gitignore(5): «Files already tracked by Git
    # are not affected»); lo specchio li toglie. Solo voci del promemoria che restano
    # dentro la destinazione, mai nella cartella .git né il promemoria stesso. Anche
    # quelli che un giro interrotto ha già tolto (il promemoria è ancora quello di prima):
    # l'avviso non deve perdersi; si tolgono solo quelli che esistono ancora
    elencati = set(presenti)
    esito.ora_esclusi = sorted(
        r for r in scritti
        if isinstance(r, str) and r not in elencati and _voce_sicura(r)
        and _dentro(destinazione / r, destinazione)
        and ((destinazione / r).is_file() or regole.esclude(r)))
    presenti = sorted(elencati | {r for r in esito.ora_esclusi if (destinazione / r).is_file()})
    esito.ha_git = (destinazione / ".git").exists()
    esito.prima_volta = promemoria is None
    if promemoria:
        quando = str(promemoria.get("quando", ""))[:10]
        try:
            quando = datetime.strptime(quando, "%Y-%m-%d").strftime("%d/%m/%Y")
        except ValueError:
            pass
        versione = promemoria.get("versione") or "?"
        esito.ultima_preparazione = f"il {quando} (versione {versione})"

    da_pubblicare = set(esito.file)
    estranei = sorted(r for r in presenti if r not in da_pubblicare and r not in scritti)
    # una copia scaricata da GitHub (Clone) di questo progetto, per esempio su un PC nuovo:
    # il promemoria non c'è (resta sul PC che l'ha scritto), e i file che il progetto non
    # ha più sono nella storia di git. Si mettono da parte e si tolgono come gli altri
    clone_del_progetto = (esito.ha_git
                          and (destinazione / "tools" / "prepara_repository.py").is_file())
    if estranei and promemoria is None and not clone_del_progetto:
        raise Rifiuto(
            f"La cartella {destinazione} contiene già file che non vengono dal progetto, "
            "per esempio:\n" + "\n".join("    " + r for r in estranei[:10])
            + (f"\n    ... e altri {len(estranei) - 10}" if len(estranei) > 10 else "")
            + "\nNon sembra la cartella del repository: scegline una vuota o nuova "
            "(lo specchio toglie ciò che non viene dal progetto).", ESITO_ESTRANEI)

    # impronta del contenuto che il file deve avere NELLA COPIA (con il nome utente al
    # posto del segnaposto): con questa si decide se un file della destinazione è già
    # giusto, se è stato cambiato a mano, e la si scrive nel promemoria
    impronte = {r: (hashlib.sha256(contenuti[r]).hexdigest() if r in contenuti
                    else _impronta(origine / r)) for r in esito.file}
    da_parte: list[str] = []
    for relativo in presenti:
        attuale = _impronta(destinazione / relativo)
        if relativo in da_pubblicare:
            if attuale == impronte[relativo]:
                esito.uguali += 1
                continue
            esito.cambiati.append(relativo)
        else:
            esito.tolti.append(relativo)
        # il file sta per essere sostituito o tolto: se non è quello scritto l'ultima
        # volta (cambiato a mano, o mai scritto da qui) prima lo si mette da parte
        if scritti.get(relativo) != attuale:
            da_parte.append(relativo)
    esito.nuovi = sorted(da_pubblicare - set(presenti))
    esito.messi_da_parte = sorted(da_parte)
    if da_parte:
        esito.cartella_messi_da_parte = (
            destinazione.parent / (destinazione.name + "_file_messi_da_parte")
            / adesso.strftime("%Y-%m-%d_%H%M%S"))
    if simula:
        return esito

    # --- applica. Se un file non si può scrivere (aperto in un altro programma, OneDrive
    # che sincronizza) la copia si ferma a metà: il messaggio lo dice e basta rilanciare,
    # perché il promemoria resta quello di prima e i file già copiati risultano uguali
    in_corso = ""
    try:
        for relativo in da_parte:
            in_corso = relativo
            _copia(destinazione / relativo, esito.cartella_messi_da_parte / relativo)
        for relativo in esito.nuovi + esito.cambiati:
            in_corso = relativo
            if relativo in contenuti:
                _scrivi_byte(contenuti[relativo], destinazione / relativo)
            else:
                _copia(origine / relativo, destinazione / relativo)
            if _impronta(destinazione / relativo) != impronte[relativo]:
                # alcuni file sono già scritti: stesso messaggio della copia interrotta
                raise Rifiuto(_messaggio_copia_interrotta(relativo), 1)
        for relativo in esito.tolti:
            in_corso = relativo
            _rendi_scrivibile(destinazione / relativo)
            (destinazione / relativo).unlink()
        _togli_cartelle_vuote(destinazione, esito.tolti)
        in_corso = NOME_PROMEMORIA
        destinazione.mkdir(parents=True, exist_ok=True)
        (destinazione / NOME_PROMEMORIA).write_text(json.dumps({
            "strumento": "tools/prepara_repository.py",
            "nota": "Promemoria dell'ultima preparazione: resta sul PC (.gitignore lo esclude).",
            "quando": adesso.strftime("%Y-%m-%dT%H:%M:%S"),
            "versione": esito.versione,
            "utente_github": esito.utente_github,
            "con_il_nome_utente": esito.con_segnaposto,
            "file": impronte,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError as errore:
        raise Rifiuto(_messaggio_copia_interrotta(
            _file_dell_errore(errore, destinazione, in_corso)), 1) from errore
    return esito


# ---------------------------------------------------------------------------
# Riepilogo e riga di comando
# ---------------------------------------------------------------------------

def _elenco(titolo: str, nomi: list[str], quanti: int = 12) -> list[str]:
    if not nomi:
        return []
    righe = [f"  {titolo}: {len(nomi)}"]
    righe += [f"      {n}" for n in nomi[:quanti]]
    if len(nomi) > quanti:
        righe.append(f"      ... e altri {len(nomi) - quanti}")
    return righe


def _riga_dei_portafogli(esito: Esito) -> str:
    """Che cosa ha fatto il controllo dei portafogli: tre casi distinti, perché «nessun
    portafoglio trovato» non vuol dire che il portafoglio sia stato controllato."""
    n = esito.portafogli_confrontati
    if n:
        return (f"  Portafogli salvati su questo PC: {n} confrontat{'o' if n == 1 else 'i'} "
                "con i file da pubblicare,\n  nessun gruppo di loro ISIN o importi nei file.")
    if not esito.portafogli_letti:
        return ("  Portafogli salvati su questo PC: nessuno trovato, quindi nessun confronto.\n"
                "  Se il tuo portafoglio è salvato su un altro PC, prepara la cartella da "
                "quel PC.")
    return ("  Portafogli salvati su questo PC: nessuno da confrontare (non contano quelli "
            f"con\n  meno di {MINIMO_POSIZIONI} ETF fuori dal portafoglio dimostrativo).")


def testo_riepilogo(esito: Esito, anteprima: bool = False) -> str:
    """Il riepilogo in italiano semplice, con i passi successivi in GitHub Desktop.

    ``anteprima``: è la simulazione che precede la domanda «Procedo con la copia?».
    """
    sim = esito.simulazione
    righe = ["", "=" * 70,
             ("  ANTEPRIMA: ecco che cosa sta per essere fatto (ancora nulla di scritto)"
              if sim and anteprima
              else "  SIMULAZIONE: non è stato scritto nulla" if sim
              else "  CARTELLA DEL REPOSITORY PRONTA"),
             "=" * 70,
             f"  Cartella:  {esito.destinazione}",
             f"  Contenuto: {len(esito.file)} file, {esito.byte / MB:.1f} MB"
             + (f" (versione {esito.versione})" if esito.versione else ""),
             "  Controllo dei dati personali: nessun nome utente, nome del computer, "
             "percorso del PC,",
             "  indirizzo IP locale o indirizzo di posta nei file del progetto da pubblicare.",
             _riga_dei_portafogli(esito)]
    if esito.con_segnaposto:
        nomi = ", ".join(esito.con_segnaposto[:5]) + (
            f" e altri {len(esito.con_segnaposto) - 5}" if len(esito.con_segnaposto) > 5 else "")
        righe += [f"  Nome utente di GitHub: {esito.utente_github}. "
                  + ("Verrebbe scritto" if sim else "È scritto")
                  + f" al posto di {SEGNAPOSTO_UTENTE}",
                  f"  solo nella cartella del repository, non nel progetto, in: {nomi}",
                  "  (per cambiarlo: PREPARA_REPOSITORY.bat --cambia-utente)"]
        if esito.nome_uguale_al_pc:
            righe.append(f"  Il nome utente di GitHub è uguale al nome "
                         f"{_NOMI_DEL_PC[esito.nome_uguale_al_pc][0]} di questo PC: "
                         "lo hai confermato tu.")
    righe.append("")
    if esito.prima_volta and not (esito.cambiati or esito.tolti):
        righe.append(("  Prima preparazione: verrebbero copiati " if sim
                      else "  Prima preparazione: copiati ") + f"{len(esito.nuovi)} file.")
    elif not esito.cambiamenti:
        righe.append("  Nessuna differenza rispetto all'ultima preparazione"
                     + (f" ({esito.ultima_preparazione})" if esito.ultima_preparazione else "")
                     + ": la cartella era già aggiornata.")
    else:
        righe.append("  Che cosa " + ("cambierebbe" if sim else "è cambiato")
                     + (f" dall'ultima preparazione, {esito.ultima_preparazione}:"
                        if esito.ultima_preparazione else " rispetto a ciò che c'era:"))
        righe += _elenco("file nuovi", esito.nuovi)
        righe += _elenco("file cambiati", esito.cambiati)
        righe += _elenco("file tolti (il progetto non li ha più)", esito.tolti)
        righe.append(f"  file rimasti uguali: {esito.uguali}")
    if esito.ora_esclusi:
        righe += ["", "  ATTENZIONE: questi file erano pubblicati e ora .gitignore li esclude: "
                  "sono tolti",
                  "  dalla cartella del repository, ma restano nella storia del repository su "
                  "GitHub.",
                  "  Passa questo elenco all'assistente."]
        righe += [f"      - {n}" for n in esito.ora_esclusi]
    if esito.messi_da_parte:
        righe += ["", "  ATTENZIONE: questi file della cartella del repository erano stati "
                  "cambiati a mano,",
                  "  oppure non venivano dal progetto. " + (
                      "Verrebbero riportati" if sim else "Sono stati riportati")
                  + " alla versione del progetto",
                  "  (o tolti); la versione che c'era " + ("verrebbe" if sim else "è stata")
                  + " salvata, senza cancellare nulla, in:",
                  f"      {esito.cartella_messi_da_parte}"]
        righe += [f"      - {n}" for n in esito.messi_da_parte[:12]]
        if len(esito.messi_da_parte) > 12:
            righe.append(f"      ... e altri {len(esito.messi_da_parte) - 12}")
        righe.append("  Se una di quelle modifiche serve ancora, rifalla nella cartella del "
                     "progetto e rilancia.")
    if esito.grandi:
        righe += ["", "  ATTENZIONE: file oltre 50 MB (GitHub li accetta con un avviso, "
                  "oltre 100 MB li rifiuta):"]
        righe += [f"      {r} ({d / MB:.0f} MB)" for r, d in esito.grandi]
    righe.append("")
    if sim:
        if not anteprima:
            righe.append("  Per fare davvero la copia rilancia senza --simula.")
    elif not esito.ha_git:
        righe += [
            "  PASSI SUCCESSIVI (prima pubblicazione; i dettagli e i controlli da fare sono",
            "  nella guida per chi pubblica, distribuzione/guida/1_github.md):",
            "   1. Apri GitHub Desktop: menu File > Add local repository... e scegli la",
            f"      cartella {esito.destinazione}",
            "   2. Compare l'avviso che la cartella non è ancora un repository: fai clic",
            "      sulle parole «create a repository».",
            "   3. Nella finestra «Create a new repository» non cambiare nulla (README senza",
            "      spunta, Git ignore: None, License: None: quei file ci sono già) e premi",
            "      «Create repository».",
            "   4. Premi «Publish repository» LASCIANDO la spunta su «Keep this code",
            "      private»: il repository nasce PRIVATO.",
            "   5. Sul sito di GitHub controlla l'elenco dei file e il nome e l'indirizzo",
            "      del primo commit; solo dopo rendi pubblico il repository, come dice la guida.",
        ]
    else:
        n = esito.cambiamenti
        pulsante = ("«Commit 1 file to main»" if n == 1
                    else f"«Commit {n} files to main»" if n
                    else "«Commit ... files to main» (al posto dei puntini, il numero dei file)")
        righe += [
            "  PASSI SUCCESSIVI in GitHub Desktop:",
            f"   1. Scegli il repository «{esito.destinazione.name}» e apri la scheda «Changes».",
        ]
        righe += (["      Deve elencare i file nuovi, cambiati e tolti scritti qui sopra."]
                  if n else
                  ["      Se è vuota non c'è niente da inviare: hai finito. Se invece elenca "
                   "dei file",
                   "      (una preparazione precedente non ancora inviata), continua:"])
        righe += [
            f"   2. In basso a sinistra, nel campo «Summary», scrivi: {_nome_programma()} "
            + (esito.versione or "<versione>"),
            f"   3. Premi il pulsante blu {pulsante}",
            "      e poi, in alto, «Push origin».",
            "  Poi la versione, nell'ordine: PRIMA la prova generale (Actions > «Rilascio» >",
            "  «Run workflow» dal ramo principale, senza tag e senza firma), poi i file di",
            "  quella corsa provati sul PC, e solo dopo il tag della versione. Come si fa:",
            "  distribuzione/guida/1_github.md.",
        ]
    righe.append("")
    return "\n".join(righe)


def cartella_della_memoria() -> Path:
    """Dove si ricorda la cartella scelta: fuori dal progetto e dai dati del programma."""
    scelta = os.environ.get("ETFPA_MEMORIA_REPOSITORY")
    if scelta:
        return Path(scelta)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "ETFPortfolioAnalyzer-repository"


def _file_della_memoria() -> Path:
    return cartella_della_memoria() / "cartella_del_repository.txt"


def leggi_cartella_ricordata() -> Path | None:
    try:
        testo = _file_della_memoria().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return Path(testo) if testo else None


def ricorda_cartella(destinazione: Path) -> None:
    file = _file_della_memoria()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(str(destinazione) + "\n", encoding="utf-8")


def _file_dell_utente() -> Path:
    return cartella_della_memoria() / "utente_github.txt"


def leggi_utente_ricordato() -> str | None:
    """Il nome utente di GitHub ricordato; None se non c'è o non ha la forma giusta."""
    try:
        testo = _file_dell_utente().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return testo if nome_utente_valido(testo) else None


def ricorda_utente(nome: str) -> None:
    file = _file_dell_utente()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(nome + "\n", encoding="utf-8")


def _documenti_da_windows() -> Path | None:
    """La cartella Documenti che Windows indica per l'utente (FOLDERID_Documents), anche
    se è stata spostata, per esempio in OneDrive. None se Windows non risponde."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Guid(ctypes.Structure):
            _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD),
                        ("d", ctypes.c_ubyte * 8)]

        # FOLDERID_Documents {FDD39AD0-238F-46AF-ADB4-6C85480369C7}
        documenti = _Guid(0xFDD39AD0, 0x238F, 0x46AF,
                          (ctypes.c_ubyte * 8)(0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7))
        shell32, ole32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
        percorso = ctypes.c_wchar_p()
        try:
            if shell32.SHGetKnownFolderPath(ctypes.byref(documenti), 0, None,
                                            ctypes.byref(percorso)) != 0:
                return None
            return Path(percorso.value) if percorso.value else None
        finally:
            ole32.CoTaskMemFree(percorso)                # la memoria è di Windows: va restituita
    except Exception:                                    # noqa: BLE001
        return None


def cartella_documenti() -> Path:
    """La cartella Documenti vera dell'utente; se Windows non la indica, Documents nel
    profilo."""
    return _documenti_da_windows() or Path.home() / "Documents"


def _chiedi_cartella(origine: Path, domanda=input, proposta: Path | None = None) -> Path:
    proposta = proposta or cartella_documenti() / "GitHub" / NOME_CONSIGLIATO
    print("\n  Dove vuoi tenere la cartella del repository (quella che aprirai con GitHub")
    print("  Desktop)? Deve stare FUORI dalla cartella del progetto e restare sempre la")
    print("  stessa, anche con le versioni future del programma.")
    print(f"\n  Proposta: {proposta}")
    while True:
        risposta = domanda("\n  Premi Invio per accettarla, oppure scrivi un'altra cartella: ")
        risposta = risposta.strip().strip('"').strip()
        scelta = Path(os.path.abspath(os.path.expandvars(risposta))) if risposta else proposta
        try:
            controlla_destinazione(origine, scelta)
        except Rifiuto as rifiuto:
            print(f"\n  {rifiuto}")
            continue
        return scelta


def _si(risposta: str) -> bool:
    return risposta.strip().lower() in ("s", "si", "sì", "y", "yes")


def _conferma_nome_uguale(nome: str, quale: str, domanda=input) -> bool:
    di_chi, chi = _NOMI_DEL_PC[quale]
    print(f"\n  ATTENZIONE: «{nome}» è uguale al nome {di_chi} di questo PC.")
    print("  Il nome utente di GitHub compare nei file pubblici del repository: chi li legge")
    print(f"  saprà anche come si chiama {chi}. Non è un errore: decidi tu.")
    return _si(domanda("  Usi lo stesso questo nome utente di GitHub? (S/N): "))


def _chiedi_utente(domanda=input, proposta: str | None = None,
                   con_segnaposto: list[str] | None = None) -> str:
    """Chiede il nome utente di GitHub finché non ne arriva uno valido (e confermato, se è
    uguale al nome dell'account di Windows o del computer)."""
    dove = ", ".join(con_segnaposto or []) or "nei documenti pubblici"
    print("\n  Il tuo nome utente di GitHub: quello che compare nell'indirizzo del tuo profilo,")
    print("  https://github.com/NOME. Nella cartella del repository viene scritto al posto di")
    print(f"  {SEGNAPOSTO_UTENTE} ({dove}); nella cartella del progetto il segnaposto resta.")
    print("  Viene ricordato: le volte successive non viene più chiesto.")
    while True:
        risposta = domanda(f"\n  Premi Invio per tenere «{proposta}», oppure scrivi un altro "
                           "nome: " if proposta else "\n  Nome utente di GitHub: ")
        nome = pulisci_nome_utente(risposta) if risposta.strip() else (proposta or "")
        if not nome:
            print("\n  Serve il nome utente di GitHub: senza, i file con il segnaposto non si "
                  "pubblicano.")
            continue
        if not nome_utente_valido(nome):
            print(f"\n  «{risposta.strip()}» non è un nome utente di GitHub valido.\n  "
                  + REGOLA_NOME_UTENTE)
            continue
        quale = nome_uguale_al_pc(nome, ambiente_del_pc())
        if quale and not _conferma_nome_uguale(nome, quale, domanda):
            continue
        return nome


def _segnaposto_nel_progetto(origine: Path) -> list[str]:
    """I file da pubblicare con il segnaposto ([] se le regole non si leggono: in quel
    caso è la preparazione stessa a fermarsi e a dire perché)."""
    try:
        regole = RegoleGitignore.da_file(origine / ".gitignore")
        return file_con_segnaposto(origine, elenca_file(origine, regole))
    except (OSError, ValueError):
        return []


def _scegli_utente(opzioni, origine: Path, domanda=input) -> tuple[str | None, bool]:
    """(nome utente di GitHub, uguaglianza con un nome del PC già confermata).

    Da riga di comando vale solo ``--utente``; con ``--chiedi`` il nome ricordato, oppure
    la domanda (la prima volta, o con ``--cambia-utente``).
    """
    confermato = bool(opzioni.conferma_nome_uguale)
    if opzioni.utente is not None:
        nome = pulisci_nome_utente(opzioni.utente)
        if not nome_utente_valido(nome):
            raise Rifiuto(f"«{opzioni.utente.strip()}» non è un nome utente di GitHub "
                          "valido.\n  " + REGOLA_NOME_UTENTE, ESITO_UTENTE)
        if opzioni.chiedi and not confermato:
            quale = nome_uguale_al_pc(nome, ambiente_del_pc())
            if quale and not _conferma_nome_uguale(nome, quale, domanda):
                nome = _chiedi_utente(domanda, None, _segnaposto_nel_progetto(origine))
            confermato = True
        return nome, confermato
    if not opzioni.chiedi:
        return None, confermato
    ricordato = leggi_utente_ricordato()
    if ricordato and not opzioni.cambia_utente:
        # è stato ricordato solo dopo una preparazione riuscita, quindi già confermato
        print(f"\n  Nome utente di GitHub: {ricordato}")
        print("  (per cambiarlo: PREPARA_REPOSITORY.bat --cambia-utente)")
        return ricordato, True
    con_segnaposto = _segnaposto_nel_progetto(origine)
    if con_segnaposto or opzioni.cambia_utente:
        return _chiedi_utente(domanda, ricordato, con_segnaposto), True
    return None, confermato


def main(argv: list[str] | None = None, domanda=input) -> int:
    for flusso in (sys.stdout, sys.stderr):              # console con codifiche vecchie
        try:
            flusso.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    analizzatore = argparse.ArgumentParser(
        description="Prepara la cartella da pubblicare su GitHub: solo i file che "
                    ".gitignore non esclude.")
    analizzatore.add_argument("destinazione", nargs="?",
                              help="cartella del repository (fuori dal progetto)")
    analizzatore.add_argument("--simula", action="store_true",
                              help="mostra che cosa cambierebbe, senza scrivere nulla")
    analizzatore.add_argument("--chiedi", action="store_true",
                              help="chiede la cartella e il nome utente di GitHub la prima "
                                   "volta, li ricorda e chiede conferma prima di copiare")
    analizzatore.add_argument("--cambia-cartella", action="store_true",
                              help="con --chiedi: dimentica la cartella ricordata")
    analizzatore.add_argument("--utente", metavar="NOME",
                              help="nome utente di GitHub da scrivere, nella copia, al posto "
                                   f"di {SEGNAPOSTO_UTENTE}")
    analizzatore.add_argument("--cambia-utente", action="store_true",
                              help="con --chiedi: chiede di nuovo il nome utente di GitHub")
    analizzatore.add_argument("--conferma-nome-uguale", action="store_true",
                              help="va bene un nome utente di GitHub uguale al nome "
                                   "dell'account di Windows o del computer")
    analizzatore.add_argument("--elenco", action="store_true",
                              help="stampa solo l'elenco dei file da pubblicare")
    analizzatore.add_argument("--origine", default=str(RADICE),
                              help="cartella del progetto (predefinita: quella di questo "
                                   "strumento)")
    opzioni = analizzatore.parse_args(argv)
    origine = Path(opzioni.origine).resolve()
    try:
        if opzioni.elenco:
            for nome in elenca_file(origine, RegoleGitignore.da_file(origine / ".gitignore")):
                print(nome)
            return 0
        destinazione = Path(opzioni.destinazione) if opzioni.destinazione else None
        if destinazione is None and opzioni.chiedi:
            ricordata = leggi_cartella_ricordata()
            if ricordata is None or opzioni.cambia_cartella:
                destinazione = _chiedi_cartella(origine, domanda, ricordata)
            elif not ricordata.is_dir():
                # spostata o rinominata: meglio chiedere che ricrearla in silenzio
                print(f"\n  La cartella usata l'ultima volta non c'è più: {ricordata}")
                print("  Se l'hai spostata o rinominata, scrivi qui sotto dove si trova ora.")
                destinazione = _chiedi_cartella(origine, domanda, ricordata)
            else:
                destinazione = ricordata
                print(f"\n  Cartella del repository: {destinazione}")
                print("  (per sceglierne un'altra: PREPARA_REPOSITORY.bat --cambia-cartella)")
        if destinazione is None:
            analizzatore.error("indica la cartella di destinazione (oppure usa --chiedi)")
        utente, confermato = _scegli_utente(opzioni, origine, domanda)
        if not opzioni.chiedi:
            esito = prepara(origine, destinazione, simula=opzioni.simula, utente=utente,
                            nome_uguale_confermato=confermato)
            print(testo_riepilogo(esito))
            return 0
        # con domande: prima la simulazione, poi la conferma, poi la copia
        prova = prepara(origine, destinazione, simula=True, utente=utente,
                        nome_uguale_confermato=confermato)
        if opzioni.simula:
            print(testo_riepilogo(prova))
            return 0

        def ricorda_le_scelte() -> None:
            # cartella e nome utente si ricordano solo dopo una preparazione riuscita:
            # una scelta sbagliata o annullata non resta in memoria
            ricorda_cartella(prova.destinazione)
            if utente:
                ricorda_utente(utente)

        if not (prova.cambiamenti or prova.prima_volta):
            ricorda_le_scelte()
            prova.simulazione = False                    # niente da copiare: è già pronta
            print(testo_riepilogo(prova))
            return 0
        print(testo_riepilogo(prova, anteprima=True))
        if not _si(domanda("  Procedo con la copia? (S/N): ")):
            print("\n  Non è stato scritto nulla.")
            return ESITO_ANNULLATO
        esito = prepara(origine, destinazione, utente=utente, nome_uguale_confermato=confermato)
        ricorda_le_scelte()
        print(testo_riepilogo(esito))
        return 0
    except Rifiuto as rifiuto:
        print(f"\n  NON FATTO. {rifiuto}\n", file=sys.stderr)
        return rifiuto.codice
    except EOFError:
        print("\n  NON FATTO. Serviva una risposta dalla tastiera e non è arrivata.\n",
              file=sys.stderr)
        return 1
    except OSError as errore:
        print(f"\n  NON FATTO. {type(errore).__name__}: {errore}\n", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
