"""Traduzioni (1.9.0): cataloghi completi e corretti, guide con la stessa struttura
dell'italiana, nomi di fogli e di file validi in ogni lingua, interfaccia tradotta."""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from app import i18n

RADICE = Path(__file__).resolve().parents[2]
GUIDE = RADICE / "resources" / "guida"
LINGUE = ("en", "fr", "de", "es")
sys.path.insert(0, str(RADICE / "tools"))
import estrai_testi  # noqa: E402

MENU = ("&File", "&Portafoglio", "&Dati", "&Strumenti", "&Aiuto")
NOMI_FILE = {"LEGGIMI_export.txt": {}, "Analisi portafoglio {data}": {"data": "2026-12-06 14.05"},
             "Report portafoglio {data}.pdf": {"data": "2026-12-06"}, "portafoglio.json": {},
             "portafoglio prima della rimozione": {}, "portafoglio prima della simulazione": {}}


@pytest.fixture(autouse=True)
def _italiano_alla_fine():
    yield
    i18n.imposta_lingua("it")


class TestCataloghi:
    def test_cataloghi_completi_e_corretti(self):
        """Ogni testo del programma ha la traduzione in ogni lingua, con gli stessi
        segnaposto, tag HTML, acceleratori e a capo dell'italiano."""
        problemi = estrai_testi.verifica()
        assert not problemi, "\n".join(problemi[:30])

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_menu_con_lettere_diverse(self, lingua):
        i18n.imposta_lingua(lingua)
        menu = [i18n.tr(m) for m in MENU]
        lettere = [re.search(r"&(\w)", m).group(1).lower() for m in menu]
        assert len(set(lettere)) == len(MENU), menu
        assert menu != list(MENU) or lingua == "en"

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_nomi_dei_fogli_excel(self, lingua):
        from app.exporters.excel_export import NOMI_FOGLI, nomi_fogli
        i18n.imposta_lingua(lingua)
        for chiave in NOMI_FOGLI:
            nome = i18n.tr(chiave)
            assert 0 < len(nome) <= 31 and not set(nome) & set("[]:*?/\\"), nome
        nomi = list(nomi_fogli().values())
        assert len({n.lower() for n in nomi}) == len(nomi)
        assert sum(n != k for n, k in zip(nomi, NOMI_FOGLI)) >= len(NOMI_FOGLI) - 3

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_nomi_di_file_validi(self, lingua):
        i18n.imposta_lingua(lingua)
        for chiave, valori in NOMI_FILE.items():
            nome = i18n.tr(chiave, **valori)
            assert nome == nome.strip() and nome, chiave
            assert not set(nome) & set('\\/:*?"<>|'), nome
        assert i18n.tr("LEGGIMI_export.txt") != "LEGGIMI_export.txt"
        assert i18n.tr("Report portafoglio {data}.pdf", data="x").endswith(".pdf")
        assert i18n.tr("portafoglio.json").endswith(".json")

    def test_copie_del_portafoglio_riconosciute_in_tutte_le_lingue(self, tmp_path, monkeypatch):
        from app.config import ensure_dirs
        from app.service import AppService
        monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path))
        cartella = ensure_dirs()["portfolios"]
        prefissi = i18n.in_tutte_le_lingue(AppService.PREFISSO_COPIA)
        assert len(prefissi) == 5
        for k, p in enumerate(prefissi):
            (cartella / f"{p} 2026-12-0{k + 1} 10.00.00.json").write_text("{}")
        (cartella / "il mio portafoglio.json").write_text("{}")
        svc = AppService.__new__(AppService)
        assert svc.pulisci_copie_rimozione() == 2
        rimaste = sorted(f.name for f in cartella.iterdir())
        assert "il mio portafoglio.json" in rimaste
        # restano le 3 più recenti, in qualunque lingua siano state fatte
        assert sorted(n.rsplit(" ", 2)[-2] for n in rimaste if n != "il mio portafoglio.json") \
            == ["2026-12-03", "2026-12-04", "2026-12-05"]
        i18n.imposta_lingua("de")
        assert svc.percorso_copia(AppService.PREFISSO_COPIA_SIMULAZIONE).name.startswith(
            i18n.tr("portafoglio prima della simulazione") + " ")


class TestNomiPropri:
    """Dopo la revisione 1.9.0: la traduzione delle frasi non deve toccare i nomi propri."""

    NOMI = ["Banca Monte dei Paschi di Siena S.p.A.", "Mediobanca Banca di Credito Finanziario SpA",
            "Assicurazioni Generali SpA", "Cassa Depositi e Prestiti SpA", "Intesa Sanpaolo SpA",
            "Banco Bilbao Vizcaya Argentaria SA", "iShares Core MSCI World UCITS ETF USD (Acc)",
            "Vanguard FTSE All-World UCITS ETF (USD) Accumulating", "Xtrackers MSCI World Swap UCITS ETF 1C"]

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_nomi_di_aziende_e_di_fondi_invariati(self, lingua):
        i18n.imposta_lingua(lingua)
        for nome in self.NOMI:
            assert i18n.tr_testo(nome) == nome

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_nomi_delle_fonti_di_notizie(self, lingua):
        from app.notizie.fonti import FONTI
        i18n.imposta_lingua(lingua)
        for f in FONTI:
            tradotto = i18n.tr(f.nome)
            # restano identici, salvo i nomi descrittivi in italiano (ESMA)
            assert tradotto == f.nome or "autorità" in f.nome, (f.nome, tradotto)

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_prima_frase_del_dettaglio_etf(self, lingua):
        i18n.imposta_lingua(lingua)
        frase = i18n.tr_testo("ETF azionario di iShares che replica l'indice MSCI World, "
                              "replica fisica.")
        assert "iShares" in frase and "MSCI World" in frase and "azionario" not in frase
        assert i18n.maiuscola_iniziale(i18n.tr_testo("ETF misto (azioni e obbligazioni)."))[0] \
            .isupper()

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_messaggio_su_piu_frasi_con_iniziali_puntate(self, lingua):
        # «J.P.» non chiude la frase; l'ultimo valore può contenere più frasi
        i18n.imposta_lingua(lingua)
        # (dalla 1.11.0 il messaggio del programma è questo: UBS non è più fra gli automatici)
        testo = ("5.000 EUR non analizzati. Nessun emittente con fonte automatica ha riconosciuto "
                 "questo ISIN (iShares, Amundi, Xtrackers, SPDR, Vanguard, HSBC, J.P. Morgan, "
                 "Franklin Templeton, VanEck, Invesco). Gli ETF di UBS, WisdomTree e Fidelity si "
                 "aggiornano solo con l'import manuale, perché i loro siti non consentono il "
                 "download ai programmi.")
        tradotto = i18n.tr_testo(testo)
        assert "analizzati" not in tradotto and "Nessun emittente" not in tradotto, tradotto
        assert "import manuale" not in tradotto and "perché" not in tradotto, tradotto
        assert "J.P. Morgan" in tradotto and "WisdomTree" in tradotto
        assert tradotto.startswith({"en": "5,000 EUR", "fr": "5 000 EUR"}.get(lingua, "5.000 EUR")) \
            or tradotto.startswith("5 000 EUR"), tradotto
        # un importo già scritto nella lingua in uso (in inglese «5,000 EUR») resta com'è
        from app.utils.formato import importo
        for valore in (5000, 1234.5, 12.34):
            scritto = importo(valore, "EUR", 0 if valore == 5000 else 2)
            assert i18n._rilocalizza(scritto) == scritto, scritto

    def test_barra_dei_pulsanti_non_e_titoli_azionari(self):
        # in francese «Actions» vuol dire sia comandi sia titoli azionari
        attesi = {"en": "Actions", "fr": "Actions", "de": "Aktionen", "es": "Comandos"}
        for lingua in LINGUE:
            i18n.imposta_lingua(lingua)
            assert i18n.trc("barra", "Azioni") == attesi[lingua]


@pytest.mark.parametrize("lingua", ("it",) + LINGUE)
def test_valori_dei_dati_chiave_tradotti(lingua):
    """«Accumulazione», «Ottimizzazione»: nella tabella hanno la maiuscola, nel catalogo no."""
    from app.emittente.profilo import _TRADUZIONI
    from app.gui.scheda_etf_dialog import _valore_chiave
    i18n.imposta_lingua(lingua)
    for v in sorted(set(_TRADUZIONI.values())):
        maiuscolo = v[:1].upper() + v[1:]
        risultato = _valore_chiave(maiuscolo)
        if lingua == "it":
            assert risultato == maiuscolo
        elif i18n.tr_testo(v) != v:
            assert risultato != maiuscolo and risultato[:1].isupper(), (v, risultato)


@pytest.mark.parametrize("lingua", ("it",) + LINGUE)
def test_conteggi_degli_avvisi_per_gravita(lingua):
    from app.analytics.controllo import Priorita, conteggio_priorita
    i18n.imposta_lingua(lingua)
    for p in Priorita:
        uno, due = conteggio_priorita(p, 1), conteggio_priorita(p, 2)
        assert uno.startswith("1 ") and due.startswith("2 ")
    if lingua == "it":
        assert [conteggio_priorita(Priorita.MEDIO, n) for n in (1, 2)] == ["1 medio", "2 medi"]


def _struttura(testo: str) -> dict:
    return {
        "id": re.findall(r'\bid="([^"]+)"', testo),
        "href": re.findall(r'href="([^"]+)"', testo),
        "img": [re.sub(r"^img_[a-z]{2}/", "img/", x)
                for x in re.findall(r'<img[^>]*src="([^"]+)"', testo)],
        "tag": Counter(m.lower() for m in re.findall(r"<([A-Za-z][A-Za-z0-9]*)\b", testo)
                       if m.lower() in ("h1", "h2", "h3", "p", "table", "tr", "td", "th", "ul",
                                        "ol", "li", "a", "img", "span")),
    }


def _rimandi_sbagliati(testo: str) -> list:
    """Rimandi «capitolo N» il cui N non è il numero del capitolo a cui portano."""
    numeri = {m.group(1): m.group(2)
              for m in re.finditer(r'<h2 id="([^"]+)"[^>]*>\s*(\d+)\.', testo)}
    return [(idx, n) for idx, n in re.findall(r'<a href="#([^"]+)">[^<]*?(\d+)</a>', testo)
            if idx in numeri and numeri[idx] != n]


class TestGuide:
    @pytest.mark.parametrize("lingua", LINGUE)
    def test_stessa_struttura_dell_italiana(self, lingua):
        from app.config import APP_VERSION
        it = (GUIDE / "guida.html").read_text(encoding="utf-8")
        tradotta = (GUIDE / f"guida_{lingua}.html").read_text(encoding="utf-8")
        assert _struttura(tradotta) == _struttura(it)
        assert f'lang="{lingua}"' in tradotta
        assert APP_VERSION in tradotta
        assert not _rimandi_sbagliati(tradotta)

    def test_rimandi_della_guida_italiana(self):
        assert not _rimandi_sbagliati((GUIDE / "guida.html").read_text(encoding="utf-8"))

    @pytest.mark.parametrize("lingua", LINGUE)
    def test_immagini_nella_lingua_della_guida(self, lingua):
        tradotta = (GUIDE / f"guida_{lingua}.html").read_text(encoding="utf-8")
        immagini = re.findall(r'<img[^>]*src="([^"]+)"', tradotta)
        assert immagini
        for src in immagini:
            assert src.startswith(f"img_{lingua}/"), src
            assert (GUIDE / src).is_file(), src


@pytest.mark.parametrize("lingua", LINGUE)
def test_interfaccia_tradotta(lingua, tmp_path):
    """Finestra principale, tutte le finestre, Excel e PDF: nessun testo rimasto in
    italiano (tools/controlla_lingua.py, in un processo separato)."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", ETFPA_NO_AUTOLOAD="1",
               PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
               ETFPA_DATA_DIR=str(tmp_path))
    r = subprocess.run([sys.executable, str(RADICE / "tools" / "controlla_lingua.py"), lingua],
                       cwd=RADICE, env=env, capture_output=True, text=True, encoding="utf-8",
                       timeout=600)
    assert r.returncode == 0, (r.stdout + r.stderr)[-4000:]
