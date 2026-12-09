"""Genera il REPORT FINALE DEI TEST (requisito #61) da risultati REALI.

Non inventa nulla: legge
  - l'esito della batteria offline eseguita qui e ora (pytest, in un processo a parte);
  - docs/LIVE_TEST_REPORT.json, prodotto da tools/live_check.py;
  - la presenza e la dimensione di dist/ImieiETF.exe;
e scrive docs/REPORT_TEST_FINALE.md.

Se un dato non c'e', lo scrive come non disponibile invece di stimarlo.

Dalla 1.12.0 la batteria si lancia con pytest, come in ESEGUI_TUTTO.bat, build.bat e
nel flusso di GitHub, e i numeri si leggono dal suo file JUnit (come fa
tools/riepilogo_test.py). Prima girava «unittest discover» dentro questo processo, che
vede solo i test scritti per unittest (circa due terzi): il report dava numeri diversi
da quelli veri.

Uso:  .venv\\Scripts\\python.exe tools\\report_finale.py
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import APP_VERSION, NOME_PROGRAMMA, build_label   # noqa: E402
from app.providers.registry import (                              # noqa: E402
    MANDATORY_PROVIDER_KEYS, PROVIDER_CLASSES, VERIFICATION_MATRIX,
)

LIVE_JSON = ROOT / "docs" / "LIVE_TEST_REPORT.json"
OUT = ROOT / "docs" / "REPORT_TEST_FINALE.md"
EXE = ROOT / "dist" / "ImieiETF.exe"


def comando_pytest(junit: Path) -> list[str]:
    """La batteria offline, come la lanciano ESEGUI_TUTTO.bat e il flusso di GitHub."""
    return [sys.executable, "-m", "pytest", "tests/unit", "-q", "-p", "no:cacheprovider",
            "--junitxml", str(junit)]


def leggi_junit(junit: Path) -> dict:
    """Eseguiti, passati, falliti, errori, saltati e nomi dei test non superati, dal file
    JUnit di pytest. Un test con un fallimento conta fra i falliti anche se ha pure un
    errore (per esempio nella chiusura)."""
    radice = ET.parse(junit).getroot()
    conti = Counter()
    non_superati = []
    for caso in radice.iter("testcase"):
        nome = f"{caso.get('classname', '')}::{caso.get('name', '')}"
        if caso.find("failure") is not None:
            conti["falliti"] += 1
            non_superati.append(nome)
        elif caso.find("error") is not None:
            conti["errori"] += 1
            non_superati.append(nome)
        elif caso.find("skipped") is not None:
            conti["saltati"] += 1
        else:
            conti["passati"] += 1
    return {"eseguiti": sum(conti.values()), "passati": conti["passati"],
            "falliti": conti["falliti"], "errori": conti["errori"],
            "saltati": conti["saltati"], "dettaglio_falliti": non_superati}


def run_offline_suite(esegui=subprocess.run):
    """Lancia la batteria in un processo a parte e ne legge il file JUnit.

    I test lavorano in una cartella dati temporanea (tests/__init__.py e, qui, una
    cartella nuova se ETFPA_DATA_DIR manca): mai i dati veri. ``esegui`` sostituisce
    subprocess.run nelle prove automatiche.
    """
    with tempfile.TemporaryDirectory(prefix="etfpa_report_") as cartella:
        junit = Path(cartella) / "risultati.xml"
        ambiente = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        ambiente.setdefault("QT_QPA_PLATFORM", "offscreen")
        if not ambiente.get("ETFPA_DATA_DIR"):
            ambiente["ETFPA_DATA_DIR"] = str(Path(cartella) / "dati")
        esito = esegui(comando_pytest(junit), cwd=str(ROOT), env=ambiente,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
        uscita = ((esito.stdout or "") + (esito.stderr or ""))[-3000:]
        try:
            risultati = leggi_junit(junit)
        except (OSError, ET.ParseError):
            # pytest non è partito (non installato, errore di raccolta grave): lo si dice
            risultati = {"eseguiti": 0, "passati": 0, "falliti": 0, "errori": 1, "saltati": 0,
                         "dettaglio_falliti": [f"pytest non eseguito (codice {esito.returncode})"]}
    risultati["output"] = uscita
    return risultati


def load_live():
    if not LIVE_JSON.exists():
        return None
    try:
        return json.loads(LIVE_JSON.read_text(encoding="utf-8"))
    except Exception:
        return None


def stato_del_provider(rows: list[dict]) -> str:
    """Lo stato di un provider dagli esiti dei suoi ETF nel test live."""
    if any(r.get("esito") == "OK" for r in rows):
        return "SUPPORTATO"
    # fonte che esclude i programmi: l'ETF è riconosciuto, le posizioni si importano a mano
    if any(r.get("esito") == "SOLO_IMPORT_MANUALE" for r in rows):
        return "SOLO IMPORT MANUALE (ETF riconosciuti)"
    if any(r.get("esito") == "BLOCCATO_ANTIBOT" for r in rows):
        return "BLOCCATO DALLA FONTE (anti-bot)"
    return "NON FUNZIONANTE"


def main() -> int:
    now = datetime.now()
    off = run_offline_suite()
    live = load_live()

    lines = [
        f"# Report finale dei test — {NOME_PROGRAMMA} {APP_VERSION}",
        "",
        f"- **Versione e build:** {build_label()}",
        "",
        f"- **Data del test:** {now.strftime('%d/%m/%Y %H:%M')}",
        f"- **Sistema:** {platform.system()} {platform.release()} "
        f"({platform.machine()}), Python {platform.python_version()}",
        "",
        "Tutti i numeri di questo report sono stati prodotti eseguendo i test in "
        "questo momento, su questa macchina. Nessun valore è stato riportato a "
        "memoria o stimato.",
        "",
        "## 1. Test offline (unitari, parser su fixture, regressioni)",
        "",
        "Lanciati con `python -m pytest tests/unit` (tutta la batteria), senza rete.",
        "",
        f"| Eseguiti | Passati | Falliti | Errori | Saltati |",
        "|---|---|---|---|---|",
        f"| {off['eseguiti']} | {off['passati']} | {off['falliti']} | "
        f"{off['errori']} | {off['saltati']} |",
        "",
    ]
    if off["dettaglio_falliti"]:
        lines.append("**Test non superati:**")
        lines += [f"- `{n}`" for n in off["dettaglio_falliti"]]
        lines.append("")
    else:
        lines.append("Nessun test offline fallito.")
        lines.append("")

    lines += ["## 2. Test live sui provider", ""]
    if live is None:
        lines += [
            "**Non disponibile.** `docs/LIVE_TEST_REPORT.json` non è presente: "
            "esegui prima `tools/live_check.py`. Questo report NON stima i "
            "risultati live.", ""]
    else:
        esiti = Counter(r.get("esito") for r in live)
        lines += [
            f"ETF reali interrogati: **{len(live)}**", "",
            "| Esito | Numero |", "|---|---|",
        ]
        for k, v in esiti.most_common():
            lines.append(f"| {k} | {v} |")
        lines += ["", "### Per provider obbligatorio", "",
                  "| Provider | ETF provati | OK | Holdings max | Data più recente | Stato |",
                  "|---|---|---|---|---|---|"]
        for key in MANDATORY_PROVIDER_KEYS:
            rows = [r for r in live if r.get("provider") == key]
            ok = [r for r in rows if r.get("esito") == "OK"]
            hmax = max([r.get("n_holdings") or 0 for r in rows], default=0)
            date = max([r.get("data_holdings") or "" for r in rows], default="")
            stato = stato_del_provider(rows)
            lines.append(f"| {key} | {len(rows)} | {len(ok)} | {hmax or '-'} | "
                         f"{date or '-'} | {stato} |")
        lines.append("")

        lines += ["### Elenco completo degli ETF reali testati", "",
                  "| Provider | ISIN | Esito | Holdings | Somma pesi % | Data dati |",
                  "|---|---|---|---|---|---|"]
        for r in live:
            lines.append(
                f"| {r.get('provider','')} | {r.get('isin') or '-'} | "
                f"{r.get('esito','')} | {r.get('n_holdings','-')} | "
                f"{r.get('somma_pesi','-')} | {r.get('data_holdings') or '-'} |")
        lines.append("")

    lines += ["## 3. Build Windows", ""]
    if EXE.exists():
        size = EXE.stat().st_size
        mt = datetime.fromtimestamp(EXE.stat().st_mtime)
        lines += [f"- Eseguibile: `{EXE.name}`",
                  f"- Dimensione: {size:,} byte".replace(",", "."),
                  f"- Creato il: {mt.strftime('%d/%m/%Y %H:%M')}", ""]
    else:
        lines += ["**Eseguibile non presente.** La build non è stata eseguita "
                  "o è fallita.", ""]

    lines += ["## 4. Provider registrati nel programma", "",
              "| Chiave | Nome | Obbligatorio | Verificato |", "|---|---|---|---|"]
    for cls in PROVIDER_CLASSES:
        lines.append(f"| {cls.key} | {cls.display_name} | "
                     f"{'sì' if cls.key in MANDATORY_PROVIDER_KEYS else 'no'} | "
                     f"{'sì' if cls.verified else 'no'} |")
    lines.append("")

    lines += ["## 5. Matrice di verifica dichiarata nel programma", "",
              "(è la stessa che l'utente vede in *Dati / Diagnostica*)", ""]
    for v in VERIFICATION_MATRIX:
        lines += [f"### {v.provider}",
                  f"- Metodo: {v.method}",
                  f"- Fonte: {v.official_source}",
                  f"- Holdings complete: {v.complete_holdings}",
                  f"- Data presente: {v.date_present}",
                  f"- Test reale: {v.real_test}",
                  f"- Fallback: {v.fallback}", ""]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Report scritto in {OUT}")
    print(f"Offline: {off['passati']}/{off['eseguiti']} passati, "
          f"{off['falliti']} falliti, {off['errori']} errori")
    if live is not None:
        print(f"Live: {len(live)} ETF reali interrogati")
    print(f"EXE presente: {'sì' if EXE.exists() else 'no'}")
    return 0 if (off["falliti"] == 0 and off["errori"] == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
