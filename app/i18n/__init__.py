"""Lingua dell'interfaccia (dalla 1.9.0): italiano, inglese, francese, tedesco, spagnolo.

Il programma è scritto in italiano: i testi nel codice sono la "chiave" e le
traduzioni stanno in ``resources/i18n/<lingua>.json`` ({testo italiano:
traduzione}). In italiano non si consulta nessun catalogo, quindi il
programma in italiano scrive esattamente gli stessi testi di prima.

Le funzioni:

* ``tr("Aggiorna dati")`` traduce un testo fisso; con argomenti
  (``tr("{n} ETF letti", n=4)``) il testo tradotto è un modello
  ``str.format`` e i segnaposto restano quelli dell'italiano.
* ``N_("...")`` segna un testo da tradurre più tardi, senza tradurlo: serve
  per le costanti dei moduli (calcolate all'importazione, prima di sapere la
  lingua) e per i messaggi che si salvano nel database, che restano in
  italiano e si traducono quando si mostrano.
* ``trn(n, singolare, plurale)`` sceglie la forma giusta per il numero
  (in francese 0 e 1 vogliono il singolare).
* ``tr_testo(testo)`` traduce un testo arrivato da fuori (database, risultati
  delle analisi): prima cerca il testo intero, poi un modello con segnaposto
  che gli corrisponda (``"Pesi che sommano a {totale}"``), poi le singole
  frasi. Ciò che non conosce (nomi di titoli, ISIN, testi degli emittenti)
  resta com'è.

La lingua si sceglie in Impostazioni e vale dal riavvio successivo. Senza
una scelta salvata vale quella di Windows, se è una delle cinque; se no
l'inglese. La variabile d'ambiente ETFPA_LINGUA (prove automatiche) ha la
precedenza su tutto.

Dalla 1.12.0 la lingua si sceglie anche all'apertura del programma: la prima
volta (e una volta sola per chi aggiorna da una versione precedente) compare
una piccola finestra con le cinque lingue, prima della finestra principale,
così la scelta vale subito e senza riavvio (``app/gui/lingua_dialog.py``).
Qui stanno le decisioni, senza finestre:

* ``va_chiesta_la_lingua()`` dice se la finestra va mostrata: sì finché la
  lingua non è stata chiesta (``interfaccia/lingua_chiesta``) o se l'utente
  vuole la scelta a ogni avvio (``interfaccia/chiedi_lingua_all_avvio``); mai
  con ETFPA_LINGUA, quindi mai nelle prove automatiche e negli strumenti, e
  mai nel riavvio che segue un cambio di lingua in Impostazioni
  (``VARIABILE_RIAVVIO``, la lingua è appena stata scelta);
  ``va_chiesta_all_apertura_normale()`` applica la stessa regola per
  l'autodiagnosi, senza scrivere nulla e senza contare ETFPA_LINGUA;
* ``registra_scelta_lingua(codice, a_ogni_avvio)`` è la conferma: attiva
  subito la lingua, la salva e annota che è stata chiesta. Chi chiude la
  finestra senza confermare non salva nulla e la ritrova all'avvio dopo;
* ``tr_in(codice, testo)`` traduce in una lingua diversa da quella in uso,
  senza cambiarla: la finestra mostra i suoi testi nella lingua selezionata
  nell'elenco prima della conferma.

Anche l'installatore chiede la lingua e, a un utente nuovo, scrive nel
registro ``lingua`` e ``lingua_chiesta`` (la stringa "true"): chi installa
non viene interrogato due volte.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

#: Lingue disponibili, ciascuna col proprio nome (come appare nell'elenco delle Impostazioni).
LINGUE: dict[str, str] = {
    "it": "Italiano",
    "en": "English",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
}
#: Lingua del codice sorgente: non ha catalogo.
ORIGINALE = "it"
#: Lingua usata quando quella di Windows non è fra le disponibili.
RISERVA = "en"
#: Chiave delle impostazioni (registro di Windows o impostazioni.ini).
CHIAVE_IMPOSTAZIONI = "interfaccia/lingua"
#: Dalla 1.12.0: vero quando l'utente ha già scelto la lingua (nella finestra
#: all'apertura del programma, nelle Impostazioni o nell'installatore).
CHIAVE_LINGUA_CHIESTA = "interfaccia/lingua_chiesta"
#: Dalla 1.12.0: vero se la scelta della lingua va mostrata a ogni apertura.
CHIAVE_CHIEDI_ALL_AVVIO = "interfaccia/chiedi_lingua_all_avvio"
#: Dalla 1.12.0: variabile d'ambiente che il riavvio proposto dopo un cambio di lingua
#: in Impostazioni passa al nuovo avvio (main_window._riavvia_programma). La lingua è
#: appena stata scelta: in quel solo avvio la scelta all'apertura non compare, nemmeno
#: con «a ogni avvio». Le impostazioni salvate non cambiano.
VARIABILE_RIAVVIO = "ETFPA_RIAVVIO_LINGUA"
#: Le impostazioni della lingua: da sole non dicono che c'era una versione precedente.
_CHIAVI_LINGUA = frozenset({CHIAVE_IMPOSTAZIONI, CHIAVE_LINGUA_CHIESTA,
                            CHIAVE_CHIEDI_ALL_AVVIO})

_lingua: str = ORIGINALE
_catalogo: dict[str, str] = {}
_modelli: list | None = None
_memo: dict[str, str] = {}

_SEGNAPOSTO = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)((?:![rsa])?(?::[^{}]*)?)\}")


def cartella_cataloghi() -> Path:
    from app.config import resource_path
    return resource_path("resources/i18n")


def _carica(codice: str) -> dict[str, str]:
    if codice == ORIGINALE:
        return {}
    f = cartella_cataloghi() / f"{codice}.json"
    try:
        dati = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in dati.items() if isinstance(k, str) and isinstance(v, str) and v}


def in_tutte_le_lingue(testo: str) -> list[str]:
    """Il testo italiano e le sue traduzioni in ogni catalogo, senza doppioni.

    Serve a riconoscere i file che il programma ha creato con un nome tradotto
    (le copie del portafoglio), anche se nel frattempo l'utente ha cambiato lingua.
    """
    out = [testo]
    for codice in LINGUE:
        if codice != ORIGINALE:
            t = _carica_memo(codice).get(testo)
            if t and t not in out:
                out.append(t)
    return out


_cataloghi_letti: dict[str, dict[str, str]] = {}


def _carica_memo(codice: str) -> dict[str, str]:
    if codice not in _cataloghi_letti:
        _cataloghi_letti[codice] = _carica(codice)
    return _cataloghi_letti[codice]


def normalizza(codice) -> str | None:
    """'fr_FR', 'FR', 'fr-CH' -> 'fr'; None se non è una lingua disponibile."""
    if not codice:
        return None
    c = str(codice).strip().lower().replace("_", "-").split("-")[0]
    return c if c in LINGUE else None


def lingua() -> str:
    """Codice della lingua in uso: 'it', 'en', 'fr', 'de' o 'es'."""
    return _lingua


def imposta_lingua(codice) -> str:
    """Attiva una lingua (codice non valido -> italiano). Restituisce il codice attivo."""
    global _lingua, _catalogo, _modelli
    c = normalizza(codice) or ORIGINALE
    _lingua = c
    _catalogo = _carica(c)
    _modelli = None
    _memo.clear()
    return c


def lingua_di_sistema() -> str | None:
    """Prima lingua di Windows (o del sistema) fra quelle disponibili, o None."""
    candidate: list[str] = []
    try:
        from PySide6.QtCore import QLocale
        candidate += list(QLocale.system().uiLanguages())
    except Exception:                                  # noqa: BLE001
        pass
    if sys.platform == "win32":
        try:
            import ctypes
            primaria = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            candidate.append({0x10: "it", 0x09: "en", 0x0C: "fr", 0x07: "de",
                              0x0A: "es"}.get(primaria, ""))
        except Exception:                              # noqa: BLE001
            pass
    try:
        import locale
        candidate.append(locale.getlocale()[0] or "")
    except Exception:                                  # noqa: BLE001
        pass
    for c in candidate:
        n = normalizza(c)
        if n:
            return n
    return None


def lingua_salvata() -> str | None:
    """Lingua scelta in Impostazioni, se c'è (senza Qt: None)."""
    try:
        from app.gui.impostazioni import qsettings
        return normalizza(qsettings().value(CHIAVE_IMPOSTAZIONI, "", type=str))
    except Exception:                                  # noqa: BLE001
        return None


def salva_lingua(codice: str, *, chiesta: bool = False) -> None:
    """Salva la lingua. ``chiesta=True`` quando l'ha scelta l'utente (Impostazioni): la
    finestra di scelta all'apertura non serve più (dalla 1.12.0)."""
    from app.gui.impostazioni import qsettings
    qs = qsettings()
    qs.setValue(CHIAVE_IMPOSTAZIONI, normalizza(codice) or ORIGINALE)
    if chiesta:
        qs.setValue(CHIAVE_LINGUA_CHIESTA, True)
    qs.sync()


def usava_versione_precedente() -> bool:
    """True se ci sono impostazioni salvate da una versione precedente alla 1.9.0 (che
    era solo in italiano) e nessuna lingua scelta: chi aggiorna resta in italiano."""
    try:
        from app.gui.impostazioni import qsettings
        return any(k not in _CHIAVI_LINGUA for k in qsettings().allKeys())
    except Exception:                                  # noqa: BLE001
        return False


def lingua_iniziale() -> str:
    """ETFPA_LINGUA > scelta in Impostazioni > italiano per chi usava già una versione
    precedente > lingua di Windows > inglese."""
    return (normalizza(os.environ.get("ETFPA_LINGUA")) or lingua_salvata()
            or (ORIGINALE if usava_versione_precedente() else None)
            or lingua_di_sistema() or RISERVA)


def inizializza() -> str:
    """Sceglie e attiva la lingua all'avvio del programma. Al primo avvio la salva
    (salvo ETFPA_LINGUA, che vale solo per quell'avvio): dagli avvii successivi le
    impostazioni ci sono, e senza la lingua salvata sembrerebbero di una versione
    precedente."""
    codice = imposta_lingua(lingua_iniziale())
    if not normalizza(os.environ.get("ETFPA_LINGUA")) and not lingua_salvata():
        try:
            salva_lingua(codice)
        except Exception:                              # noqa: BLE001
            pass
    return codice


# ---------------------------------------------------------------------------
# Scelta della lingua all'apertura del programma (dalla 1.12.0)
# ---------------------------------------------------------------------------

def _vero(valore) -> bool:
    """Un'impostazione sì/no, comunque sia stata scritta: Qt la rilegge come testo
    ("true"), l'installatore scrive nel registro la stringa "true" (o il numero 1)."""
    if isinstance(valore, bool):
        return valore
    if isinstance(valore, (int, float)):
        return valore != 0
    return str(valore or "").strip().lower() in ("true", "1")


def _impostazione_vera(chiave: str) -> bool:
    try:
        from app.gui.impostazioni import qsettings
        return _vero(qsettings().value(chiave))
    except Exception:                                  # noqa: BLE001
        return False


def lingua_chiesta() -> bool:
    """True se l'utente ha già scelto la lingua: nella finestra all'apertura del
    programma, nelle Impostazioni o nell'installatore."""
    return _impostazione_vera(CHIAVE_LINGUA_CHIESTA)


def chiedi_a_ogni_avvio() -> bool:
    """True se l'utente vuole la scelta della lingua a ogni apertura del programma."""
    return _impostazione_vera(CHIAVE_CHIEDI_ALL_AVVIO)


def va_chiesta_la_lingua() -> bool:
    """True se all'apertura del programma va mostrata la scelta della lingua.

    Sì finché la lingua non è stata chiesta (primo avvio, oppure primo avvio dopo
    l'aggiornamento da una versione precedente alla 1.12.0) e sempre, se l'utente ha
    chiesto di vederla a ogni avvio. Mai con ETFPA_LINGUA: prove automatiche e
    strumenti hanno già deciso la lingua e non devono fermarsi su una finestra. Mai
    nemmeno nel riavvio che segue un cambio di lingua in Impostazioni
    (``VARIABILE_RIAVVIO``): l'utente l'ha appena scelta. Se le impostazioni non si
    leggono non si chiede nulla.
    """
    if normalizza(os.environ.get("ETFPA_LINGUA")) or _vero(os.environ.get(VARIABILE_RIAVVIO)):
        return False
    try:
        from app.gui.impostazioni import qsettings
        return _regola_della_scelta(qsettings().value)
    except Exception:                                  # noqa: BLE001
        return False


def _regola_della_scelta(valore) -> bool:
    """La regola, data la funzione che legge un'impostazione: si chiede se l'utente vuole
    la scelta a ogni avvio o se la lingua non è ancora stata chiesta."""
    return _vero(valore(CHIAVE_CHIEDI_ALL_AVVIO)) or not _vero(valore(CHIAVE_LINGUA_CHIESTA))


def va_chiesta_all_apertura_normale() -> bool:
    """Dalla 1.12.0, per l'autodiagnosi (main.py --selftest-gui): True se un'apertura
    normale del programma mostrerebbe la scelta della lingua.

    Stessa regola di ``va_chiesta_la_lingua`` e stesse impostazioni del programma, ma:
    ETFPA_LINGUA e ``VARIABILE_RIAVVIO`` non contano (valgono solo per l'avvio in corso:
    l'autodiagnosi usa ETFPA_LINGUA per scegliere la lingua della prova), e nulla viene
    scritto, nemmeno la chiave del programma nel registro, che l'installatore usa per
    riconoscere chi aggiorna (app.gui.impostazioni.leggi_senza_scrivere). Se le
    impostazioni non si leggono, valgono come assenti.
    """
    try:
        from app.gui.impostazioni import leggi_senza_scrivere
        valori = leggi_senza_scrivere(sorted(_CHIAVI_LINGUA))
    except Exception:                                  # noqa: BLE001
        valori = {}
    return _regola_della_scelta(valori.get)


def registra_scelta_lingua(codice, a_ogni_avvio: bool = False) -> str:
    """Conferma della scelta all'apertura: attiva subito la lingua, la salva, annota che
    è stata chiesta e se va richiesta a ogni avvio. Restituisce il codice attivo."""
    attiva = imposta_lingua(codice)
    from app.gui.impostazioni import qsettings
    qs = qsettings()
    qs.setValue(CHIAVE_IMPOSTAZIONI, attiva)
    qs.setValue(CHIAVE_LINGUA_CHIESTA, True)
    qs.setValue(CHIAVE_CHIEDI_ALL_AVVIO, bool(a_ogni_avvio))
    qs.sync()
    return attiva


def salva_chiedi_a_ogni_avvio(valore: bool) -> None:
    """Casella «Mostra la scelta della lingua a ogni avvio» delle Impostazioni."""
    from app.gui.impostazioni import qsettings
    qs = qsettings()
    qs.setValue(CHIAVE_CHIEDI_ALL_AVVIO, bool(valore))
    qs.sync()


# ---------------------------------------------------------------------------
# Traduzione
# ---------------------------------------------------------------------------

def N_(testo: str) -> str:
    """Segna un testo da tradurre senza tradurlo (vedi il commento del modulo)."""
    return testo


def tr(testo: str, /, **valori) -> str:
    """Testo nella lingua in uso; con ``valori`` è un modello ``str.format``."""
    t = _catalogo.get(testo, testo) if _catalogo else testo
    if not valori:
        return t
    try:
        return t.format(**valori)
    except (KeyError, IndexError, ValueError):
        return testo.format(**valori)          # traduzione difettosa: meglio l'italiano


def tr_in(codice, testo: str, /, **valori) -> str:
    """Come tr(), ma in una lingua qualsiasi e senza cambiare quella in uso (dalla
    1.12.0): la finestra di scelta della lingua mostra i suoi testi nella lingua
    selezionata nell'elenco, prima che l'utente confermi. Il testo va segnato con N_()."""
    c = normalizza(codice) or ORIGINALE
    if c == _lingua:
        return tr(testo, **valori)
    t = _carica_memo(c).get(testo, testo)
    if not valori:
        return t
    try:
        return t.format(**valori)
    except (KeyError, IndexError, ValueError):
        return testo.format(**valori)


#: separa contesto e testo nelle chiavi di trc(): "notizia|Titolo"
SEPARATORE_CONTESTO = "|"


def trc(contesto: str, testo: str, /, **valori) -> str:
    """Come tr(), per una parola italiana che ha più significati (es. «Titolo» di una
    notizia e «Titolo» = strumento finanziario): nel catalogo la chiave è
    "contesto|testo"; in italiano si mostra ``testo``, identico a prima."""
    chiave = f"{contesto}{SEPARATORE_CONTESTO}{testo}"
    t = _catalogo.get(chiave) if _catalogo else None
    if t is None:
        return tr(testo, **valori)
    if not valori:
        return t
    try:
        return t.format(**valori)
    except (KeyError, IndexError, ValueError):
        return testo.format(**valori)


def plurale(n) -> bool:
    """True se ``n`` vuole il plurale nella lingua in uso."""
    try:
        x = abs(float(n))
    except (TypeError, ValueError):
        return True
    if _lingua == "fr":
        return x >= 2
    return x != 1


def trn(n, singolare: str, plurale_: str, /, **valori) -> str:
    """Forma singolare o plurale secondo ``n`` (disponibile nei modelli come {n}).

    Se in italiano le due forme coincidono (es. "{n} ETF"), il plurale delle altre
    lingue sta nel catalogo con la chiave "plurale|{n} ETF" (vedi trc)."""
    valori.setdefault("n", n)
    if not plurale(n):
        return tr(singolare, **valori)
    if plurale_ == singolare:
        return trc("plurale", plurale_, **valori)
    return tr(plurale_, **valori)


def tr_testo(testo) -> str:
    """Traduce un testo che non è scritto nel codice (database, analisi, messaggi composti)."""
    if not testo or not _catalogo or not isinstance(testo, str):
        return testo if isinstance(testo, str) else ("" if testo is None else str(testo))
    nucleo = testo.strip()
    if nucleo != testo:                        # spazi o a capo prima e dopo: restano dove sono
        if not nucleo:
            return testo
        inizio = testo[:len(testo) - len(testo.lstrip())]
        return inizio + tr_testo(nucleo) + testo[len(testo.rstrip()):]
    fatto = _memo.get(testo)
    if fatto is None:
        fatto = _traduci_libero(testo, 0)
        if len(_memo) > 20000:
            _memo.clear()
        _memo[testo] = fatto
    return fatto


def tr_lista(testi) -> list[str]:
    return [tr_testo(t) for t in testi]


def _compila_modelli() -> list:
    """Modelli con segnaposto del catalogo -> (pezzi fissi, regex, traduzione).

    I pezzi fissi (testo fra i segnaposto) servono a scartare in fretta i
    modelli che non possono corrispondere, prima di provare l'espressione regolare.
    """
    out = []
    for chiave, trad in _catalogo.items():
        if "{" not in chiave or not _SEGNAPOSTO.search(chiave):
            continue
        parti = []
        pezzi = []
        nomi = []
        pos = 0
        for m in _SEGNAPOSTO.finditer(chiave):
            fisso = chiave[pos:m.start()].replace("{{", "{").replace("}}", "}")
            pezzi.append(fisso)
            parti.append(re.escape(fisso))
            if m.group(1) in nomi:                     # stesso segnaposto due volte
                parti.append(f"(?P={m.group(1)})")
            else:
                parti.append(f"(?P<{m.group(1)}>.+?)")
                nomi.append(m.group(1))
            pos = m.end()
        fisso = chiave[pos:].replace("{{", "{").replace("}}", "}")
        pezzi.append(fisso)
        parti.append(re.escape(fisso))
        lunghezza = sum(len(x) for x in pezzi)
        if lunghezza < 3:
            continue                                   # "{a} {b}": troppo generico
        try:
            rx = re.compile("".join(parti) + r"\Z", re.DOTALL)
        except re.error:
            continue
        # i segnaposto della traduzione si riempiono con testi già pronti:
        # via le specifiche di formato ({p:.1f} -> {p})
        modello = _SEGNAPOSTO.sub(lambda m: "{" + m.group(1) + "}", trad)
        # Modello fatto per contenere più frasi, con il dettaglio in fondo
        # ("{importo} non analizzati. {dettaglio}"): l'ultimo valore può essere di più
        # frasi (si traduce a sua volta), se anche nella traduzione resta in fondo.
        coda = (nomi[-1] if nomi and pezzi[-1] == "" and len(pezzi) >= 2
                and re.search(r"[.!?][ \t]+\Z", pezzi[-2])
                and modello.endswith("{" + nomi[-1] + "}") else None)
        out.append((lunghezza, pezzi[0], pezzi[-1], [x for x in pezzi[1:-1] if x], rx, modello,
                    coda))
    out.sort(key=lambda x: -x[0])                     # prima i modelli più specifici
    return [x[1:] for x in out]


_NUMERO_IT = re.compile(r"([+-]?)(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d+))?(\u00a0?%)?\Z")
_NUMERO_PUNTO = re.compile(r"([+-]?\d+)\.(\d{1,2})(\u00a0?%)?\Z")


_DATA_IT = re.compile(r"(\d{2})/(\d{2})/(\d{4})\Z")
#: importo con valuta scritto all'italiana ("5.000 EUR", "1.234,50 USD": nessuna o due cifre
#: decimali). "5,000 EUR" è già all'inglese e non va toccato.
_IMPORTO_VALUTA = re.compile(r"([+-]?\d{1,3}(?:\.\d{3})*(?:,\d{2})?)([ \u00a0])([A-Z]{3})\Z")


def _rilocalizza(valore: str) -> str:
    """'1.234,50', '28,44%' (o '90.00%') e le date '06/12/2026' scritti dai moduli (o
    salvati nell'archivio) -> formato della lingua in uso."""
    from app.utils.formato import numero, percentuale
    m = _DATA_IT.match(valore)
    if m:
        from datetime import date
        from app.utils.formato import data
        try:
            return data(date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        except ValueError:
            return valore
    m = _IMPORTO_VALUTA.match(valore)
    if m:                                      # "5.000 EUR", "1.234,50 USD"
        return _rilocalizza(m.group(1)) + m.group(2) + m.group(3)
    m = _NUMERO_PUNTO.match(valore)
    if m:                                      # 90.00% / 12.5: punto decimale, 1-2 cifre
        x = float(f"{m.group(1)}.{m.group(2)}")
        return percentuale(x, len(m.group(2))) if m.group(3) else numero(x, len(m.group(2)))
    m = _NUMERO_IT.match(valore)
    if not m or ("." not in valore and "," not in valore):
        return valore
    x = float((m.group(1) + m.group(2).replace(".", "")) + "." + (m.group(3) or "0"))
    dec = len(m.group(3) or "")
    return percentuale(x, dec) if m.group(4) else numero(x, dec)


#: un valore che contiene un confine di frase o di parte ("...; fonte mai...") vuol dire
#: che il modello ha inghiottito altre frasi: meglio dividere il testo prima
#: (le iniziali puntate come «J.P. Morgan» o «S.p.A.» non sono un confine)
_CONFINE = re.compile(r"(?<![ .][A-Z])[.!?;][ \t]+\S|\n|<br\s*/?>")


def _traduci_modello(testo: str, profondita: int, rigoroso: bool = False) -> str | None:
    global _modelli
    if _modelli is None:
        _modelli = _compila_modelli()
    for prefisso, suffisso, pezzi, rx, modello, coda in _modelli:
        if not (testo.startswith(prefisso) and testo.endswith(suffisso)
                and all(x in testo for x in pezzi)):
            continue
        m = rx.match(testo)
        if not m:
            continue
        if rigoroso and any(_CONFINE.search(v or "") or (v or "").rstrip()[-1:] in ".;:,!?"
                            for nome, v in m.groupdict().items() if nome != coda):
            continue
        valori = {}
        for nome, v in m.groupdict().items():
            v = v or ""
            tradotto = _traduci_libero(v, profondita + 1) if profondita < 3 else v
            valori[nome] = _rilocalizza(tradotto) if tradotto == v else tradotto
        try:
            return modello.format(**valori)
        except (KeyError, IndexError, ValueError):
            continue
    return None


#: Dove si può dividere un testo composto: prima fra le frasi (dopo un punto, a
#: capo, <br>, " | "), poi, se una frase non si trova, dopo ":" e ";" e intorno
#: a " - " e " · ".
_FRASI = re.compile(r"(?<=[.!?])(?<![ .][A-Z]\.)[ \t]+(?=\S)|\n+|<br\s*/?>|[ \t]+\|[ \t]+")
_PARTI = re.compile(r"(?<=[:;])[ \t]+(?=\S)|[ \t]+[-\u2013\u00b7][ \t]+")


def _dividi(testo: str, separatori, profondita: int) -> str | None:
    """Traduce i pezzi fra i separatori; None se nessun pezzo è cambiato."""
    pezzi = []
    pos = 0
    cambiato = False
    for m in separatori.finditer(testo):
        frase = testo[pos:m.start()]
        nuova = _traduci_libero(frase, profondita + 1) if frase.strip() else frase
        cambiato |= nuova != frase
        pezzi += [nuova, m.group(0)]
        pos = m.end()
    frase = testo[pos:]
    nuova = _traduci_libero(frase, profondita + 1) if frase.strip() else frase
    cambiato |= nuova != frase
    pezzi.append(nuova)
    return "".join(pezzi) if cambiato else None


_SPAZIO_FR = {":": "\u00a0:", ";": "\u00a0;", "?": "\u00a0?", "!": "\u00a0!"}


def _cerca(frase: str) -> str | None:
    """Traduzione di una frase intera, tollerando la punteggiatura finale:
    "Dati vecchi;" trova "Dati vecchi", "Dati vecchi" trova "Dati vecchi."."""
    t = _catalogo.get(frase)
    if t is not None:
        return t
    if frase[-1:] in ".;:,!?" and frase[:-1] in _catalogo:
        segno = frase[-1]
        t = _catalogo[frase[:-1]].rstrip()
        if t[-1:] in ".;:,!?":
            return t
        return t + (_SPAZIO_FR.get(segno, segno) if _lingua == "fr" else segno)
    if frase[-1:] not in ".;:,!?" and frase + "." in _catalogo:
        t = _catalogo[frase + "."]
        return t[:-1] if t.endswith(".") else t
    if frase[:1].islower():
        # "fisica" dentro una frase: la voce del catalogo è "Fisica"
        t = _cerca(frase[:1].upper() + frase[1:])
        if t is not None:
            return minuscola_iniziale(t)
    return None


def maiuscola_iniziale(testo: str) -> str:
    """Frase che nella traduzione comincia con un'etichetta minuscola ("mixed ... ETF
    tracking ...") -> iniziale maiuscola. Un marchio con maiuscole interne (iShares)
    resta com'è; in italiano le frasi cominciano già con la maiuscola."""
    m = re.match(r"\s*(\S+)", testo or "")
    if not m or not m.group(1)[:1].islower() or any(c.isupper() for c in m.group(1)):
        return testo
    i = m.start(1)
    return testo[:i] + testo[i].upper() + testo[i + 1:]


def minuscola_iniziale(testo: str) -> str:
    """Iniziale minuscola per un'etichetta messa dentro una frase, con le regole della
    lingua: in tedesco i sostantivi restano maiuscoli, e le sigle (ETF, NAV) restano."""
    if _lingua == "de" or not testo[:1].isupper() or testo[1:2].isupper():
        return testo
    return testo[:1].lower() + testo[1:]


#: Numero (o percentuale) in fondo a un testo: "Stati Uniti 62,1%"
_CODA_NUMERICA = re.compile(r"(.*?\S)([ \u00a0]+)([+-]?[\d.,\u00a0]*\d(?:\u00a0?%)?)\Z", re.DOTALL)


def _traduci_libero(testo: str, profondita: int) -> str:
    t = _cerca(testo)
    if t is not None:
        return t
    from app.utils.formato import accenti_italiani
    accentato = accenti_italiani(testo)
    if accentato != testo:
        t = _cerca(accentato)
        if t is not None:
            return t
    # prima i modelli i cui valori non attraversano frasi o parti
    t = _traduci_modello(accentato, profondita, rigoroso=True)
    if t is not None:
        return t
    if accentato[-1:] in ".;:,!?":
        # "Dati al 06/12/2026 (3 giorni);": il modello è senza la punteggiatura finale
        t = _traduci_modello(accentato[:-1], profondita, rigoroso=True)
        if t is not None:
            segno = accentato[-1]
            if t[-1:] in ".;:,!?":
                return t
            return t + (_SPAZIO_FR.get(segno, segno) if _lingua == "fr" else segno)
    # testo composto: prima frase per frase, poi parte per parte
    if profondita < 4:
        for separatori in (_FRASI, _PARTI):
            if separatori.search(accentato):
                t = _dividi(accentato, separatori, profondita)
                if t is not None:
                    return t
                if separatori is _FRASI:
                    break                       # frasi già provate una per una
    t = _traduci_modello(accentato, profondita)
    if t is not None:
        return t
    if profondita < 4:
        # "Etichetta: valore" (es. righe di dettaglio): si traduce l'etichetta
        if ": " in accentato:
            testa, coda = accentato.split(": ", 1)
            t = _cerca(testa + ":")
            if t is None and testa in _catalogo:
                t = _catalogo[testa] + ("\u00a0:" if _lingua == "fr" else ":")
            if t is not None:
                return f"{t} {_traduci_libero(coda, profondita + 1)}"
        # "Etichetta 62,1%": si traduce l'etichetta e si riscrive il numero
        m = _CODA_NUMERICA.match(accentato)
        if m:
            t = _cerca(m.group(1))
            if t is not None:
                return f"{t}{m.group(2)}{_rilocalizza(m.group(3))}"
    return testo
