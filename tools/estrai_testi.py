"""Testi da tradurre e controllo delle traduzioni (dalla 1.9.0).

    python tools/estrai_testi.py                 rigenera traduzioni/testi.json
    python tools/estrai_testi.py --verifica      controlla i cataloghi (resources/i18n)
    python tools/estrai_testi.py --residui FILE  testi italiani rimasti senza tr()/N_()
    python tools/estrai_testi.py --mancanti en   testi senza traduzione in quella lingua

I testi sono quelli scritti nel codice dentro tr("..."), N_("..."), trn(n, "...",
"..."), tr_testo("...") e trc("contesto", "...") (chiave "contesto|..."), più le etichette delle tabelle di dati elencate in
FONTI_DATI (nomi dei paesi, settori, categorie...), che il programma usa come
chiavi in italiano e traduce solo quando le mostra.
"""
from __future__ import annotations

import ast
import importlib
import json
import re
import sys
from pathlib import Path

RADICE = Path(__file__).resolve().parents[1]
CATALOGHI = RADICE / "resources" / "i18n"
MODELLO = RADICE / "traduzioni" / "testi.json"
LINGUE = ("en", "fr", "de", "es")
FUNZIONI = {"tr", "N_", "tr_testo"}

#: Tabelle di etichette (in italiano) che il programma mostra tradotte:
#: (modulo, espressione sugli oggetti del modulo).
FONTI_DATI: list[tuple[str, str]] = [
    ("app.analytics.normalization", "PAESI_IT.values()"),
    ("app.analytics.normalization", "SETTORI_IT.values()"),
    ("app.emittente.profilo", "_TRADUZIONI.values()"),
]

_SEGNAPOSTO = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)(?:![rsa])?(?::[^{}]*)?\}")
_TAG = re.compile(r"</?([A-Za-z][A-Za-z0-9]*)\b[^>]*>")
_ITALIANO = re.compile(
    r"(?i)\b(il|lo|la|le|gli|di|del|della|dei|delle|che|non|per|con|una|un|sono|questo|"
    r"questa|nel|nella|dal|dalla|più|è|da|alla|al|anche|solo|tutti|oppure|quando|dati|"
    r"portafoglio|nessun|nessuna|scegli|apri|chiudi|aggiorna|annulla|salva|esporta|"
    r"importa|cerca|aggiungi|togli|scheda|finestra|peso|paese|paesi|settore|settori|"
    r"titoli|emittente|fondo|fondi|valuta|data|giorni|mai|errore|attenzione)\b|[àèéìòù]")


def _file_sorgenti() -> list[Path]:
    return sorted((RADICE / "app").rglob("*.py")) + [RADICE / "main.py"]


def _letterale(nodo) -> str | None:
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return nodo.value
    return None


def _nome_funzione(call: ast.Call) -> str | None:
    f = call.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "i18n":
        return f.attr
    return None


def estrai() -> tuple[dict[str, list[str]], list[str]]:
    """{testo: [file:riga, ...]} e l'elenco degli errori (argomenti non letterali)."""
    testi: dict[str, list[str]] = {}
    errori: list[str] = []
    for f in _file_sorgenti():
        rel = f.relative_to(RADICE).as_posix()
        albero = ast.parse(f.read_text(encoding="utf-8"), filename=rel)
        for nodo in ast.walk(albero):
            if not isinstance(nodo, ast.Call):
                continue
            nome = _nome_funzione(nodo)
            prefisso = ""
            if nome in FUNZIONI:
                argomenti = nodo.args[:1]
            elif nome == "trn":
                argomenti = nodo.args[1:3]
                if len(argomenti) == 2 and _letterale(argomenti[0]) is not None \
                        and _letterale(argomenti[0]) == _letterale(argomenti[1]):
                    # forme uguali in italiano: il plurale ha la chiave "plurale|..."
                    s = _letterale(argomenti[0])
                    testi.setdefault(s, []).append(f"{rel}:{nodo.lineno}")
                    testi.setdefault("plurale|" + s, []).append(f"{rel}:{nodo.lineno}")
                    continue
            elif nome == "trc":
                contesto = _letterale(nodo.args[0]) if nodo.args else None
                if contesto is None:
                    errori.append(f"{rel}:{nodo.lineno}: trc() senza contesto letterale")
                    continue
                prefisso = contesto + "|"
                argomenti = nodo.args[1:2]
            else:
                continue
            for a in argomenti:
                s = _letterale(a)
                if s is None:
                    if nome in ("tr", "trn", "N_"):
                        if isinstance(a, ast.JoinedStr):
                            errori.append(f"{rel}:{nodo.lineno}: {nome}() con una f-string: "
                                          "usa i segnaposto {nome} e gli argomenti")
                        elif isinstance(a, ast.BinOp):
                            errori.append(f"{rel}:{nodo.lineno}: {nome}() con testi sommati: "
                                          "scrivi un solo testo")
                    continue
                if s.strip():
                    testi.setdefault(prefisso + s, []).append(f"{rel}:{nodo.lineno}")
            if nome in ("tr", "trc") and nodo.keywords and argomenti:
                s = _letterale(argomenti[0])
                if s is not None:
                    usati = {m.group(1) for m in _SEGNAPOSTO.finditer(s)}
                    dati = {k.arg for k in nodo.keywords if k.arg}
                    if usati - dati:
                        errori.append(f"{rel}:{nodo.lineno}: segnaposto senza valore: "
                                      f"{sorted(usati - dati)}")
    sys.path.insert(0, str(RADICE))
    for modulo, espressione in FONTI_DATI:
        m = importlib.import_module(modulo)
        for s in eval(espressione, vars(m)):           # noqa: S307 (elenco fisso, sopra)
            if isinstance(s, str) and s.strip():
                testi.setdefault(s, []).append(f"{modulo}:{espressione}")
    return testi, errori


def scrivi_modello() -> int:
    testi, errori = estrai()
    for e in errori:
        print("ERRORE", e)
    MODELLO.parent.mkdir(parents=True, exist_ok=True)
    voci = [{"it": k, "dove": sorted(set(v))[:6]} for k, v in sorted(testi.items())]
    MODELLO.write_text(json.dumps(voci, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(voci)} testi in {MODELLO.relative_to(RADICE)}")
    return 1 if errori else 0


def segnaposto(s: str) -> list[str]:
    return sorted(m.group(1) for m in _SEGNAPOSTO.finditer(s))


def tag(s: str) -> list[str]:
    return sorted(m.group(0).split()[0].rstrip(">").lower() for m in _TAG.finditer(s))


def problemi_traduzione(it: str, tr: str) -> list[str]:
    out = []
    if not tr.strip():
        return ["vuota"]
    if segnaposto(it) != segnaposto(tr):
        out.append(f"segnaposto diversi {segnaposto(it)} / {segnaposto(tr)}")
    if tag(it) != tag(tr):
        out.append(f"tag HTML diversi {tag(it)} / {tag(tr)}")
    if it.count("&") - it.count("&&") - it.count("&amp;") != \
            tr.count("&") - tr.count("&&") - tr.count("&amp;"):
        out.append("acceleratore & diverso")
    for car in ("\n", "\t", "%"):
        if it.count(car) != tr.count(car) and not (car == "%" and tr.count(car) > it.count(car)):
            out.append(f"numero di {car!r} diverso")
    if it != it.strip() and (it[:1].isspace() != tr[:1].isspace()
                             or it[-1:].isspace() != tr[-1:].isspace()):
        out.append("spazi all'inizio o alla fine diversi")
    return out


def carica(lingua: str) -> dict[str, str]:
    f = CATALOGHI / f"{lingua}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def verifica(lingue=LINGUE) -> list[str]:
    testi, errori = estrai()
    out = list(errori)
    for lingua in lingue:
        cat = carica(lingua)
        mancanti = [k for k in testi if k not in cat]
        if mancanti:
            out.append(f"{lingua}: {len(mancanti)} testi senza traduzione, es. {mancanti[:3]}")
        superflui = [k for k in cat if k not in testi]
        if superflui:
            out.append(f"{lingua}: {len(superflui)} traduzioni di testi che non ci sono più, "
                       f"es. {superflui[:3]}")
        for k, v in cat.items():
            if k in testi:
                for p in problemi_traduzione(k, v):
                    out.append(f"{lingua}: {k[:60]!r}: {p}")
    return out


def residui(percorsi: list[str]) -> list[str]:
    """Testi che sembrano italiani e non sono dentro tr()/N_()/trn()/tr_testo().

    Ignora docstring, messaggi del registro (log.*), espressioni regolari e
    chiavi evidenti; serve a scovare i testi dimenticati, non è una prova.
    """
    out = []
    for percorso in percorsi:
        f = Path(percorso)
        if not f.is_absolute():
            f = RADICE / f
        albero = ast.parse(f.read_text(encoding="utf-8"))
        esclusi: set[int] = set()
        for nodo in ast.walk(albero):
            if isinstance(nodo, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                                 ast.ClassDef)) and nodo.body:
                b = nodo.body[0]
                if isinstance(b, ast.Expr) and _letterale(b.value) is not None:
                    esclusi.add(id(b.value))
            if isinstance(nodo, ast.Call):
                nome = _nome_funzione(nodo)
                f_attr = nodo.func.attr if isinstance(nodo.func, ast.Attribute) else ""
                registro = (isinstance(nodo.func, ast.Attribute)
                            and isinstance(nodo.func.value, ast.Name)
                            and nodo.func.value.id in ("log", "logger", "logging", "_log"))
                if nome in FUNZIONI or nome in ("trn", "trc") or registro or f_attr in (
                        "compile", "search", "match", "fullmatch", "sub", "split", "findall",
                        "setStyleSheet", "execute", "executemany"):
                    for sotto in ast.walk(nodo):
                        esclusi.add(id(sotto))
        for nodo in ast.walk(albero):
            s = _letterale(nodo)
            if s is None or id(nodo) in esclusi:
                continue
            if len(s.strip()) < 2 or not _ITALIANO.search(s) or re.match(r"^(https?://|[\^\\(\[])",
                                                                          s):
                continue
            out.append(f"{f.relative_to(RADICE).as_posix()}:{nodo.lineno}: {s[:90]!r}")
    return out


def main(argv: list[str]) -> int:
    if not argv:
        return scrivi_modello()
    if argv[0] == "--verifica":
        problemi = verifica(argv[1:] or LINGUE)
        for p in problemi:
            print(p)
        print("OK" if not problemi else f"{len(problemi)} problemi")
        return 1 if problemi else 0
    if argv[0] == "--residui":
        trovati = residui(argv[1:] or [str(f) for f in _file_sorgenti()])
        for r in trovati:
            print(r)
        print(f"{len(trovati)} testi da controllare")
        return 0
    if argv[0] == "--mancanti":
        testi, _ = estrai()
        cat = carica(argv[1])
        for k in testi:
            if k not in cat:
                print(json.dumps(k, ensure_ascii=False))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
