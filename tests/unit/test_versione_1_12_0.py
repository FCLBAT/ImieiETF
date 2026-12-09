"""Versione 1.12.0: scelta della lingua all'apertura del programma.

* app/i18n: quando la scelta va mostrata (primo avvio, primo avvio dopo l'aggiornamento
  da una versione precedente, casella «a ogni avvio»), mai con ETFPA_LINGUA; che cosa
  salva la conferma; la chiusura senza conferma non salva nulla; il valore "true" che
  l'installatore scrive nelle impostazioni (e che lo scriva con quel nome);
* app/gui/lingua_dialog.py: la finestra costruita senza aprirla in modo bloccante
  (nessun exec()): elenco, lingua già selezionata, testi che seguono la lingua
  selezionata, conferma con il pulsante, con Invio e con il doppio clic, misure;
* Impostazioni: la casella «Mostra la scelta della lingua a ogni avvio»;
* run_gui: la scelta arriva prima della finestra principale e vale subito; l'icona del
  programma vale per tutte le finestre; il riavvio proposto dopo un cambio di lingua in
  Impostazioni non ripropone la scelta (VARIABILE_RIAVVIO);
* main.py --selftest-gui (che dice anche se un'apertura normale chiederebbe la lingua,
  per la prova dell'installatore in .github/workflows/rilascio.yml) e
  tools/genera_immagini_guida.py;
* il nome visibile del programma, scritto in un solo punto (NOME_PROGRAMMA in
  app/config.py), e il nome tecnico APP_NAME che non cambia;
* tools/report_finale.py, che lancia la batteria con pytest come ESEGUI_TUTTO.bat.

Le impostazioni di queste prove stanno sempre in un file impostazioni.ini dentro una
cartella temporanea (ETFPA_DATA_DIR): mai nel registro di Windows. I cataloghi delle
traduzioni sono simulati, così le prove non dipendono dai testi tradotti.
"""
from __future__ import annotations

import tests  # noqa: F401  (prima del programma: cartella dati di prova, anche senza «-t .»)

import inspect
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRect, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog  # noqa: E402

from app import i18n  # noqa: E402
from app.config import APP_NAME, APP_VERSION, NOME_PROGRAMMA  # noqa: E402
from app.gui import lingua_dialog  # noqa: E402
from app.gui.impostazioni import qsettings  # noqa: E402
from app.gui.lingua_dialog import (  # noqa: E402
    INVITI, RIGA_INVITO, TESTO_CASELLA, TESTO_CONFERMA, TESTO_ELENCO, TESTO_NOTA,
    SceltaLinguaDialog, chiedi_lingua_all_avvio, icona_programma,
)

RADICE = Path(__file__).resolve().parents[2]
CASELLA_IMPOSTAZIONI = "Mostra la scelta della lingua a ogni avvio"
SUGGERIMENTO_IMPOSTAZIONI = ("A ogni apertura il programma chiede la lingua prima di mostrare la "
                             "finestra principale. Senza la spunta la chiede solo la prima volta.")

#: Cataloghi di prova con i testi della finestra (stesse chiavi dei cataloghi veri).
FINTI = {
    "en": {TESTO_CASELLA: "Show this choice at every startup",
           TESTO_NOTA: "You can change the language at any time in Settings.",
           TESTO_CONFERMA: "Continue", TESTO_ELENCO: "Interface language",
           "{n} ETF letti": "{n} ETFs read", "Peso {p}": "Weight {q}"},
    "fr": {TESTO_CASELLA: "Afficher ce choix à chaque démarrage",
           TESTO_NOTA: "Vous pouvez changer de langue à tout moment dans les Paramètres.",
           TESTO_CONFERMA: "Continuer", TESTO_ELENCO: "Langue de l'interface"},
    "de": {TESTO_CASELLA: "Diese Auswahl bei jedem Start anzeigen",
           TESTO_NOTA: "Sie können die Sprache jederzeit unter Einstellungen ändern.",
           TESTO_CONFERMA: "Weiter", TESTO_ELENCO: "Sprache der Benutzeroberfläche"},
    "es": {TESTO_CASELLA: "Mostrar esta elección en cada inicio",
           TESTO_NOTA: "Puedes cambiar de idioma cuando quieras en Configuración.",
           TESTO_CONFERMA: "Continuar", TESTO_ELENCO: "Idioma de la interfaz"},
}


@pytest.fixture(autouse=True)
def _ambiente(tmp_path, monkeypatch):
    """Impostazioni in una cartella nuova, nessuna lingua imposta dall'esterno, Windows
    «in tedesco»; alla fine si torna all'italiano."""
    monkeypatch.setenv("ETFPA_DATA_DIR", str(tmp_path / "dati"))
    monkeypatch.delenv("ETFPA_LINGUA", raising=False)
    monkeypatch.delenv(i18n.VARIABILE_RIAVVIO, raising=False)
    monkeypatch.setattr(i18n, "lingua_di_sistema", lambda: "de")
    i18n.imposta_lingua("it")
    yield
    i18n.imposta_lingua("it")


@pytest.fixture
def cataloghi(monkeypatch):
    """Le quattro traduzioni simulate, senza leggere i file veri."""
    monkeypatch.setattr(i18n, "_cataloghi_letti", {c: dict(v) for c, v in FINTI.items()})
    return FINTI


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _in_uso(lingua: str) -> None:
    """Lingua in uso con il catalogo di prova (senza leggere i file veri)."""
    i18n.imposta_lingua("it")
    i18n._lingua = lingua
    i18n._catalogo = dict(FINTI.get(lingua, {}))
    i18n._modelli = None
    i18n._memo.clear()


def _impostazioni() -> dict:
    """Tutte le impostazioni salvate, rilette dal file."""
    qs = qsettings()
    return {k: qs.value(k) for k in qs.allKeys()}


def _scrivi_ini(testo: str) -> None:
    """Impostazioni scritte da fuori (installatore, versione precedente)."""
    cartella = Path(os.environ["ETFPA_DATA_DIR"])
    cartella.mkdir(parents=True, exist_ok=True)
    (cartella / "impostazioni.ini").write_text(testo, encoding="utf-8")


def _testi(finestra: SceltaLinguaDialog) -> tuple[str, str, str]:
    return finestra.casella.text(), finestra.nota.text(), finestra.btn_conferma.text()


# ------------------------------------------------------------------- decisione
class TestQuandoSiChiede:
    def test_primo_avvio(self):
        assert i18n.inizializza() == "de"               # la lingua di Windows, come prima
        assert i18n.lingua_salvata() == "de"
        # l'avvio ha salvato la lingua scelta da solo: non vuol dire che è stata chiesta
        assert not i18n.lingua_chiesta()
        assert i18n.va_chiesta_la_lingua()

    def test_aggiornamento_dalla_1_11_0_con_la_lingua_gia_salvata(self):
        _scrivi_ini("[General]\nguida_vista_9=true\n\n[interfaccia]\nlingua=fr\n\n"
                    "[export]\ncsv_format=it\n")
        assert i18n.va_chiesta_la_lingua()               # una volta, dopo l'aggiornamento
        assert i18n.inizializza() == "fr"                # la lingua di prima, da selezionare
        assert i18n.va_chiesta_la_lingua()

    def test_aggiornamento_da_una_versione_solo_in_italiano(self):
        _scrivi_ini("[finestra]\naltezza_portafoglio=420\n")
        assert i18n.inizializza() == "it"                # chi aggiorna resta in italiano
        assert i18n.va_chiesta_la_lingua()

    def test_dopo_la_conferma_non_si_chiede_piu(self):
        i18n.inizializza()
        assert i18n.registra_scelta_lingua("es", False) == "es"
        assert i18n.lingua() == "es"                     # subito, senza riavvio
        assert i18n.tr("Aggiorna dati") != "Aggiorna dati"
        assert i18n.lingua_salvata() == "es"
        assert i18n.lingua_chiesta() and not i18n.chiedi_a_ogni_avvio()
        assert not i18n.va_chiesta_la_lingua()
        assert i18n.inizializza() == "es"                # e all'avvio dopo è quella

    def test_casella_a_ogni_avvio(self):
        i18n.registra_scelta_lingua("en", True)
        assert i18n.lingua_chiesta() and i18n.chiedi_a_ogni_avvio()
        assert i18n.va_chiesta_la_lingua()
        i18n.registra_scelta_lingua("en", False)
        assert not i18n.va_chiesta_la_lingua()
        i18n.salva_chiedi_a_ogni_avvio(True)             # dalle Impostazioni
        assert i18n.va_chiesta_la_lingua()

    def test_con_ETFPA_LINGUA_non_si_chiede_mai(self, monkeypatch):
        monkeypatch.setenv("ETFPA_LINGUA", "fr")
        assert not i18n.va_chiesta_la_lingua()           # primo avvio
        i18n.salva_chiedi_a_ogni_avvio(True)
        assert not i18n.va_chiesta_la_lingua()           # nemmeno con «a ogni avvio»
        monkeypatch.setenv("ETFPA_LINGUA", "fr_CH")
        assert not i18n.va_chiesta_la_lingua()
        # un valore che non è una lingua del programma non conta
        monkeypatch.setenv("ETFPA_LINGUA", "xx")
        assert i18n.va_chiesta_la_lingua()

    def test_nel_riavvio_dopo_le_impostazioni_non_si_chiede(self, monkeypatch):
        """Riavvio proposto dopo un cambio di lingua in Impostazioni: la lingua è appena
        stata scelta, la finestra non compare nemmeno con «a ogni avvio»; le impostazioni
        salvate non cambiano e all'avvio dopo la scelta torna."""
        i18n.registra_scelta_lingua("en", True)
        prima = _impostazioni()
        monkeypatch.setenv(i18n.VARIABILE_RIAVVIO, "1")
        assert not i18n.va_chiesta_la_lingua()
        assert _impostazioni() == prima
        assert i18n.chiedi_a_ogni_avvio() and i18n.lingua_chiesta()
        monkeypatch.setenv(i18n.VARIABILE_RIAVVIO, "0")
        assert i18n.va_chiesta_la_lingua()
        monkeypatch.delenv(i18n.VARIABILE_RIAVVIO)
        assert i18n.va_chiesta_la_lingua()
        assert _impostazioni() == prima

    def test_valore_scritto_dall_installatore(self):
        """L'installatore scrive a un utente nuovo la lingua e la stringa «true»."""
        _scrivi_ini("[interfaccia]\nlingua=es\nlingua_chiesta=true\n")
        assert i18n.lingua_chiesta()
        assert not i18n.va_chiesta_la_lingua()           # chi installa non è interrogato due volte
        assert not i18n.usava_versione_precedente()
        assert i18n.inizializza() == "es"
        assert _impostazioni() == {"interfaccia/lingua": "es",
                                   "interfaccia/lingua_chiesta": "true"}

    def test_l_installatore_scrive_proprio_quella_impostazione(self):
        """Nome, posto e valore scritti dall'installatore sono quelli che il programma legge."""
        iss = RADICE / "installer" / "ImieiETF.iss"
        if not iss.is_file():
            pytest.skip("in questa copia non c'è l'installatore")
        gruppo, nome = i18n.CHIAVE_LINGUA_CHIESTA.split("/")
        righe = [r for r in iss.read_text(encoding="utf-8-sig", errors="replace").splitlines()
                 if r.startswith("Root:") and f'ValueName: "{nome}"' in r]
        assert len(righe) == 1, righe
        assert f'Subkey: "Software\\{APP_NAME}\\{APP_NAME}\\{gruppo}"' in righe[0]
        assert "ValueType: string" in righe[0]
        valore = re.search(r'ValueData: "([^"]*)"', righe[0]).group(1)
        assert i18n._vero(valore), valore

    @pytest.mark.parametrize("valore, atteso", [
        (True, True), ("true", True), ("True", True), (" TRUE ", True), ("1", True), (1, True),
        (False, False), ("false", False), ("0", False), (0, False), ("", False), (None, False),
        ("no", False)])
    def test_valori_si_no_comunque_scritti(self, valore, atteso):
        assert i18n._vero(valore) is atteso

    def test_le_impostazioni_della_lingua_non_sono_una_versione_precedente(self):
        # solo «lingua_chiesta» (senza la lingua): l'utente è nuovo, vale la lingua di Windows
        _scrivi_ini("[interfaccia]\nlingua_chiesta=true\nchiedi_lingua_all_avvio=false\n")
        assert not i18n.usava_versione_precedente()
        assert i18n.lingua_iniziale() == "de"

    def test_la_lingua_scelta_nelle_impostazioni_vale_come_chiesta(self):
        i18n.salva_lingua("fr")                          # salvataggio automatico dell'avvio
        assert not i18n.lingua_chiesta()
        i18n.salva_lingua("fr", chiesta=True)            # scelta dell'utente
        assert i18n.lingua_chiesta() and i18n.lingua_salvata() == "fr"


class TestTraduzioneInUnAltraLingua:
    def test_tr_in_non_cambia_la_lingua_in_uso(self, cataloghi):
        assert i18n.tr_in("en", TESTO_CONFERMA) == "Continue"
        assert i18n.tr_in("de_DE", TESTO_CONFERMA) == "Weiter"
        assert i18n.tr_in("it", TESTO_CONFERMA) == TESTO_CONFERMA
        assert i18n.tr_in("xx", TESTO_CONFERMA) == TESTO_CONFERMA    # lingua ignota: italiano
        assert i18n.tr_in("fr", "Testo senza traduzione") == "Testo senza traduzione"
        assert i18n.lingua() == "it"
        assert i18n.tr(TESTO_CONFERMA) == TESTO_CONFERMA

    def test_tr_in_con_valori_e_nella_lingua_in_uso(self, cataloghi):
        assert i18n.tr_in("en", "{n} ETF letti", n=3) == "3 ETFs read"
        # segnaposto sbagliato nella traduzione: meglio l'italiano che un errore
        assert i18n.tr_in("en", "Peso {p}", p="5%") == "Peso 5%"
        _in_uso("es")
        assert i18n.tr_in("es", TESTO_CONFERMA) == "Continuar"
        assert i18n.tr_in("it", TESTO_CONFERMA) == TESTO_CONFERMA
        assert i18n.lingua() == "es"


# --------------------------------------------------------------------- finestra
class TestFinestra:
    def test_elenco_invito_titolo_e_icona(self, app):
        d = SceltaLinguaDialog()
        assert d.codici() == list(i18n.LINGUE) == ["it", "en", "fr", "de", "es"]
        assert [d.elenco.item(r).text() for r in range(d.elenco.count())] == \
            list(i18n.LINGUE.values())
        assert RIGA_INVITO == ("Scegli la lingua · Choose your language · Choisissez la langue "
                               "· Sprache wählen · Elige el idioma")
        assert set(INVITI) == set(i18n.LINGUE)
        # l'invito non si traduce: è scritto intero, in tutte e cinque le lingue
        assert d.invito.text().replace("\N{NO-BREAK SPACE}", " ") == RIGA_INVITO
        assert d.invito.text().count(" ") == 4           # va a capo solo fra una lingua e l'altra
        # il nome visibile, come nel menu Start e nello Store (non APP_NAME)
        assert d.windowTitle() == NOME_PROGRAMMA
        assert d.windowTitle() != APP_NAME
        assert not d.windowIcon().isNull() and icona_programma().availableSizes()
        d.close()

    def test_il_titolo_e_il_nome_dell_installatore_e_del_file(self):
        """Lo stesso nome dell'installatore (menu Start) e delle proprietà dell'eseguibile:
        la build.spec lo legge da app/config.py, l'installatore lo ripete (controllato)."""
        nome = NOME_PROGRAMMA
        iss = RADICE / "installer" / "ImieiETF.iss"
        if iss.is_file():
            assert f'#define AppNome "{nome}"' in iss.read_text(encoding="utf-8-sig")
        spec = RADICE / "build.spec"
        if spec.is_file():
            testo = spec.read_text(encoding="utf-8")
            assert 'StringStruct("ProductName", nome)' in testo
            assert "re.search(r'^NOME_PROGRAMMA" in testo

    def test_la_finestra_delle_informazioni_mostra_l_icona_del_programma(self, app):
        """Con l'icona impostata per tutto il programma (run_gui) anche Aiuto >
        Informazioni sul programma la mostra."""
        from app.gui.licenze_dialog import finestra_informazioni
        prima = app.windowIcon()
        try:
            app.setWindowIcon(icona_programma())
            box, _pulsante = finestra_informazioni(None, "Prova", "<p>Prova</p>")
            assert not box.iconPixmap().isNull()
            box.close()
        finally:
            app.setWindowIcon(prima)

    def test_lingua_gia_selezionata(self, app):
        d = SceltaLinguaDialog()
        assert d.codice_scelto() == "it"                 # quella in uso
        d.close()
        _in_uso("de")
        d = SceltaLinguaDialog()
        assert d.codice_scelto() == "de"
        d.close()
        for dato, atteso in (("fr", "fr"), ("es_ES", "es"), ("xx", "de"), (None, "de")):
            d = SceltaLinguaDialog(preselezionata=dato)
            assert d.codice_scelto() == atteso, dato
            assert d.elenco.currentItem().isSelected()
            d.close()

    def test_casella_a_ogni_avvio(self, app):
        d = SceltaLinguaDialog()
        assert not d.casella.isChecked() and not d.a_ogni_avvio()
        d.casella.setChecked(True)
        assert d.a_ogni_avvio()
        d.close()
        d = SceltaLinguaDialog(a_ogni_avvio=True)
        assert d.casella.isChecked() and d.a_ogni_avvio()
        d.close()

    def test_i_testi_seguono_la_lingua_selezionata(self, app, cataloghi):
        d = SceltaLinguaDialog()
        assert _testi(d) == (TESTO_CASELLA, TESTO_NOTA, TESTO_CONFERMA)
        assert _testi(d) == ("Mostra questa scelta a ogni avvio",
                             "Puoi cambiare lingua quando vuoi da Impostazioni.", "Continua")
        for codice in ("en", "fr", "de", "es", "it"):
            assert d.seleziona(codice)
            assert d.codice_scelto() == codice
            voci = cataloghi.get(codice, {})
            assert _testi(d) == tuple(voci.get(t, t) for t in (TESTO_CASELLA, TESTO_NOTA,
                                                                TESTO_CONFERMA)), codice
            assert d.elenco.accessibleName() == voci.get(TESTO_ELENCO, TESTO_ELENCO)
            assert i18n.lingua() == "it"                 # l'anteprima non cambia la lingua in uso
        assert not d.seleziona("xx") and d.codice_scelto() == "it"
        assert d.elenco.accessibleDescription() == RIGA_INVITO
        d.close()

    def test_programma_in_un_altra_lingua(self, app, cataloghi):
        """Con «a ogni avvio» la finestra si apre nella lingua in uso (qui il tedesco)."""
        _in_uso("de")
        d = SceltaLinguaDialog(a_ogni_avvio=True)
        assert _testi(d)[2] == "Weiter"
        d.seleziona("it")
        assert _testi(d)[2] == "Continua"
        d.seleziona("fr")
        assert _testi(d)[2] == "Continuer"
        assert i18n.lingua() == "de"
        d.close()

    def test_conferma_con_il_pulsante_e_chiusura_con_esc(self, app):
        from PySide6.QtTest import QTest
        d = SceltaLinguaDialog()
        d.show()
        assert d.btn_conferma.isDefault()
        QTest.mouseClick(d.btn_conferma, Qt.MouseButton.LeftButton)
        assert d.result() == QDialog.DialogCode.Accepted and not d.isVisible()
        d = SceltaLinguaDialog()
        d.show()
        d.seleziona("fr")
        QTest.keyClick(d.elenco, Qt.Key.Key_Escape)
        assert d.result() == QDialog.DialogCode.Rejected and not d.isVisible()

    def test_solo_con_la_tastiera(self, app, cataloghi):
        from PySide6.QtTest import QTest
        d = SceltaLinguaDialog()
        d.show()
        assert d.focusWidget() is d.elenco               # frecce e Invio funzionano subito
        QTest.keyClick(d.elenco, Qt.Key.Key_Down)
        assert d.codice_scelto() == "en" and _testi(d)[2] == "Continue"
        QTest.keyClick(d.elenco, Qt.Key.Key_D)           # iniziale della lingua
        assert d.codice_scelto() == "de"
        QTest.keyClick(d.elenco, Qt.Key.Key_Tab)
        assert d.focusWidget() is d.casella
        QTest.keyClick(d.casella, Qt.Key.Key_Space)
        assert d.a_ogni_avvio()
        QTest.keyClick(d.casella, Qt.Key.Key_Tab)
        assert d.focusWidget() is d.btn_conferma
        QTest.keyClick(d.btn_conferma, Qt.Key.Key_Backtab)
        QTest.keyClick(d.casella, Qt.Key.Key_Backtab)
        assert d.focusWidget() is d.elenco
        QTest.keyClick(d.elenco, Qt.Key.Key_Return)      # Invio su una lingua = conferma
        assert d.result() == QDialog.DialogCode.Accepted and not d.isVisible()
        assert d.codice_scelto() == "de" and d.a_ogni_avvio()

    def test_doppio_clic_su_una_lingua(self, app):
        from PySide6.QtTest import QTest
        d = SceltaLinguaDialog()
        d.show()
        app.processEvents()
        centro = d.elenco.visualItemRect(d.elenco.item(4)).center()
        QTest.mouseClick(d.elenco.viewport(), Qt.MouseButton.LeftButton, pos=centro)
        assert d.codice_scelto() == "es" and d.isVisible()        # un clic seleziona soltanto
        QTest.mouseDClick(d.elenco.viewport(), Qt.MouseButton.LeftButton, pos=centro)
        assert d.result() == QDialog.DialogCode.Accepted and not d.isVisible()
        assert d.codice_scelto() == "es"


class TestMisure:
    def _tutto_visibile(self, app, d) -> None:
        d.show()
        app.processEvents()
        app.processEvents()
        schermo = d.screen().availableGeometry()
        assert d.width() <= schermo.width() * 0.92 + 1
        assert d.height() <= schermo.height() * 0.92 + 1
        assert d.rect().contains(d.btn_conferma.geometry())       # il pulsante si vede sempre

    def test_tutto_visibile_senza_scorrere_in_ogni_lingua(self, app, cataloghi):
        d = SceltaLinguaDialog()
        self._tutto_visibile(app, d)
        misura = d.size()
        for codice in i18n.LINGUE:
            d.seleziona(codice)
            app.processEvents()
            assert d.size() == misura                    # la finestra non salta cambiando lingua
            assert d.area.verticalScrollBar().maximum() == 0, codice
            assert d.elenco.verticalScrollBar().maximum() == 0, codice
            for w in (d.invito, d.elenco, d.casella, d.nota):
                assert d.area.viewport().rect().contains(
                    QRect(w.mapTo(d.area.viewport(), w.rect().topLeft()), w.size())), codice
        d.close()

    def test_caratteri_ingranditi(self, app, cataloghi):
        normale = app.font()
        grande = app.font()
        grande.setPointSizeF(normale.pointSizeF() * 2.5)
        try:
            app.setFont(grande)
            d = SceltaLinguaDialog()
            self._tutto_visibile(app, d)
            assert d.elenco.height() >= d.elenco.sizeHintForRow(0) * 2
            d.close()
        finally:
            app.setFont(normale)

    def test_schermo_piccolo(self, app, monkeypatch):
        from PySide6.QtGui import QScreen
        monkeypatch.setattr(QScreen, "availableGeometry", lambda self: QRect(0, 0, 400, 260))
        d = SceltaLinguaDialog(preselezionata="es")      # l'ultima dell'elenco
        assert d.width() <= 368 and d.height() <= 240    # il 92% dello schermo
        d.show()
        app.processEvents()
        app.processEvents()
        assert d.rect().contains(d.btn_conferma.geometry())
        assert d.area.verticalScrollBar().maximum() > 0  # il resto scorre

        def selezionata_in_vista() -> bool:
            riga = d.elenco.visualItemRect(d.elenco.currentItem())
            centro = d.elenco.viewport().mapTo(d.area.viewport(), riga.center())
            return d.area.viewport().rect().contains(centro)

        assert selezionata_in_vista()                    # l'area è scesa fino allo spagnolo
        for codice in ("it", "de", "es", "en"):
            d.seleziona(codice)
            assert selezionata_in_vista(), codice        # e segue la selezione
        d.close()

    def test_finestra_rimpicciolita_a_mano(self, app):
        d = SceltaLinguaDialog()
        d.show()
        d.resize(240, 150)
        app.processEvents()
        app.processEvents()
        assert d.rect().contains(d.btn_conferma.geometry())
        d.close()


# ------------------------------------------------------------- avvio del programma
class TestAllAvvio:
    def test_conferma_attiva_e_salva_subito(self, app):
        assert i18n.inizializza() == "de"
        viste = []

        def mostra(finestra):
            viste.append((finestra.codice_scelto(), finestra.a_ogni_avvio()))
            finestra.seleziona("fr")
            finestra.casella.setChecked(True)
            return True                                  # conferma

        assert chiedi_lingua_all_avvio(mostra) == "fr"
        assert viste == [("de", False)]                  # selezionata quella che userebbe da solo
        assert i18n.lingua() == "fr"                     # subito, senza riavvio
        assert i18n.tr("Aggiorna dati") not in ("Aggiorna dati", "")
        salvate = _impostazioni()
        assert salvate["interfaccia/lingua"] == "fr"
        assert i18n._vero(salvate["interfaccia/lingua_chiesta"])
        assert i18n._vero(salvate["interfaccia/chiedi_lingua_all_avvio"])
        # avvio successivo: richiesta a ogni avvio, con la lingua e la casella di prima
        assert i18n.inizializza() == "fr"
        assert chiedi_lingua_all_avvio(lambda f: viste.append(
            (f.codice_scelto(), f.a_ogni_avvio())) or False) == "fr"
        assert viste[-1] == ("fr", True)

    def test_chiusura_senza_conferma_non_salva_nulla(self, app, cataloghi):
        _scrivi_ini("[interfaccia]\nlingua=es\n\n[export]\ncsv_format=int\n")
        assert i18n.inizializza() == "es"
        prima = _impostazioni()
        catalogo = dict(i18n._catalogo)

        def mostra(finestra):
            finestra.seleziona("en")                     # prova un'altra lingua...
            assert finestra.btn_conferma.text() == "Continue"
            finestra.casella.setChecked(True)
            return False                                 # ...e chiude con la X o con Esc

        assert chiedi_lingua_all_avvio(mostra) == "es"
        assert i18n.lingua() == "es" and i18n._catalogo == catalogo
        assert _impostazioni() == prima                  # nessuna impostazione cambiata
        assert not i18n.lingua_chiesta()
        assert i18n.va_chiesta_la_lingua()               # la richiederà al prossimo avvio

    def test_non_compare_se_non_va_chiesta(self, app, monkeypatch):
        def mai(_finestra):
            raise AssertionError("la scelta della lingua non doveva comparire")

        i18n.registra_scelta_lingua("en", False)         # già scelta
        assert chiedi_lingua_all_avvio(mai) == "en"
        _scrivi_ini("[interfaccia]\nlingua=de\nlingua_chiesta=true\n")     # installatore
        i18n.inizializza()
        assert chiedi_lingua_all_avvio(mai) == "de"
        _scrivi_ini("")                                  # primo avvio, ma lingua imposta da fuori
        monkeypatch.setenv("ETFPA_LINGUA", "fr")
        i18n.inizializza()
        assert chiedi_lingua_all_avvio(mai) == "fr"
        assert _impostazioni() == {}                     # ETFPA_LINGUA non salva nulla

    def test_senza_sostituto_la_finestra_si_apre_e_aspetta(self, app, monkeypatch):
        esiti = iter([QDialog.DialogCode.Accepted, QDialog.DialogCode.Rejected])
        monkeypatch.setattr(SceltaLinguaDialog, "exec", lambda self: next(esiti))
        d = SceltaLinguaDialog()
        assert lingua_dialog._mostra_modale(d) is True
        assert lingua_dialog._mostra_modale(d) is False
        d.close()

    def test_run_gui_la_chiede_dopo_il_tema_e_prima_del_resto(self):
        from app.gui import main_window
        codice = inspect.getsource(main_window.run_gui)
        ordine = [codice.index(pezzo) for pezzo in (
            "inizializza()", "tema.applica(app)", "chiedi_lingua_all_avvio()",
            "_installa_traduzioni_qt(app)", "load_persisted_settings()", "AppService()",
            "MainWindow(service)")]
        assert ordine == sorted(ordine)

    def test_cli_e_selftest_non_la_chiedono(self):
        codice = (RADICE / "main.py").read_text(encoding="utf-8")
        assert "chiedi_lingua_all_avvio" not in codice
        assert "chiedi_lingua_all_avvio" not in (RADICE / "app" / "cli.py").read_text(
            encoding="utf-8")


#: Il programma avviato davvero (run_gui), senza schermo: al posto dell'utente una funzione
#: apre la finestra di scelta in modo bloccante e la conferma; la finestra principale si
#: chiude da sola poco dopo essere comparsa.
_AVVIO = r'''
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
from PySide6.QtCore import QLocale, QTimer
from PySide6.QtWidgets import QApplication, QDialog

from app import i18n
from app.gui import lingua_dialog, main_window

viste, titoli, icone = [], [], []


def mostra(finestra):
    c_e_la_principale = any(isinstance(w, main_window.MainWindow)
                            for w in QApplication.topLevelWidgets())
    viste.append([finestra.codice_scelto(), finestra.a_ogni_avvio(), c_e_la_principale])
    finestra.seleziona(sys.argv[2])
    QTimer.singleShot(0, finestra.accept)
    return finestra.exec() == finestra.DialogCode.Accepted


_show = main_window.MainWindow.show


def show(self):
    _show(self)
    titoli.append(self.windowTitle())
    # icona del programma: impostata una volta per tutto il programma, la mostrano la
    # finestra principale e le finestre secondarie (che non ne impostano una propria)
    del_programma = QApplication.windowIcon()
    secondaria = QDialog(self)
    icone.append({"programma": bool(del_programma.availableSizes()),
                  "principale": self.windowIcon().cacheKey() == del_programma.cacheKey(),
                  "secondaria": secondaria.windowIcon().cacheKey() == del_programma.cacheKey()})
    secondaria.deleteLater()
    QTimer.singleShot(300, self.close)


lingua_dialog._mostra_modale = mostra
main_window.MainWindow.show = show
da_solo = i18n.inizializza()                             # come fa main.py prima di run_gui
esito = main_window.run_gui([])
print("ESITO " + json.dumps({"esito": esito, "da_solo": da_solo, "viste": viste,
                             "titoli": titoli, "icone": icone, "lingua": i18n.lingua(),
                             "locale": QLocale().name(),
                             "variabile": os.environ.get(i18n.VARIABILE_RIAVVIO)}))
'''


def _impostazioni_della_lingua(cartella: Path) -> dict:
    """La sezione [interfaccia] del file impostazioni.ini scritto dal programma."""
    sezione, valori = "", {}
    for riga in (cartella / "impostazioni.ini").read_text(encoding="utf-8").splitlines():
        riga = riga.strip()
        if riga.startswith("[") and riga.endswith("]"):
            sezione = riga[1:-1]
        elif sezione == "interfaccia" and "=" in riga:
            chiave, valore = riga.split("=", 1)
            valori[chiave.strip()] = valore.strip()
    return valori


class TestProgrammaAvviato:
    def _avvia(self, tmp_path, scelta: str, **ambiente: str) -> dict:
        copione = tmp_path / "avvio.py"
        copione.write_text(_AVVIO, encoding="utf-8")
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", ETFPA_NO_AUTOLOAD="1",
                   PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                   ETFPA_DATA_DIR=str(tmp_path / "programma"))
        env.pop("ETFPA_LINGUA", None)
        env.pop(i18n.VARIABILE_RIAVVIO, None)
        env.update(ambiente)
        r = subprocess.run([sys.executable, str(copione), str(RADICE), scelta], cwd=tmp_path,
                           env=env, capture_output=True, text=True, encoding="utf-8",
                           timeout=180)
        righe = [x for x in r.stdout.splitlines() if x.startswith("ESITO ")]
        assert r.returncode == 0 and righe, (r.stdout + r.stderr)[-3000:]
        return json.loads(righe[-1][len("ESITO "):])

    def test_scelta_prima_della_finestra_principale_e_senza_riavvio(self, tmp_path):
        primo = self._avvia(tmp_path, "de")
        assert primo["esito"] == 0
        # la finestra di scelta compare una volta, prima della finestra principale, con la
        # lingua che il programma userebbe da solo già selezionata
        assert primo["viste"] == [[primo["da_solo"], False, False]]
        assert primo["lingua"] == "de" and primo["locale"] == "de_DE"
        i18n.imposta_lingua("de")
        titolo = i18n.tr("{app} {versione} - analisi look-through ETF UCITS",
                         app=NOME_PROGRAMMA, versione=APP_VERSION)
        assert titolo.startswith(f"{NOME_PROGRAMMA} {APP_VERSION}")
        assert primo["titoli"] == [titolo]                # finestra principale già in tedesco
        assert "analisi" not in titolo
        ini = (tmp_path / "programma" / "impostazioni.ini").read_text(encoding="utf-8")
        assert "lingua=de" in ini and "lingua_chiesta=true" in ini
        assert "chiedi_lingua_all_avvio=false" in ini
        # secondo avvio: la lingua è stata scelta, la finestra non compare più
        secondo = self._avvia(tmp_path, "es")
        assert secondo["viste"] == [] and secondo["lingua"] == "de"
        assert secondo["titoli"] == [titolo] and secondo["esito"] == 0

    def test_l_icona_del_programma_vale_per_tutte_le_finestre(self, tmp_path):
        """run_gui imposta l'icona una volta per tutto il programma: la mostrano la finestra
        principale e una finestra secondaria che non ne imposta una propria."""
        avvio = self._avvia(tmp_path, "it")
        assert avvio["icone"] == [{"programma": True, "principale": True, "secondaria": True}]

    def test_nessuna_scelta_nel_riavvio_dopo_le_impostazioni(self, tmp_path):
        """Con «a ogni avvio» la scelta compare a ogni apertura, ma non nel riavvio proposto
        dopo un cambio di lingua in Impostazioni (VARIABILE_RIAVVIO, passata dal programma
        al nuovo avvio). Le impostazioni salvate non cambiano e la variabile vale solo per
        quell'avvio: il programma la toglie dal proprio ambiente."""
        cartella = tmp_path / "programma"
        cartella.mkdir()
        (cartella / "impostazioni.ini").write_text(
            "[interfaccia]\nlingua=fr\nlingua_chiesta=true\nchiedi_lingua_all_avvio=true\n",
            encoding="utf-8")
        prima = _impostazioni_della_lingua(cartella)
        riavvio = self._avvia(tmp_path, "es", **{i18n.VARIABILE_RIAVVIO: "1"})
        assert riavvio["esito"] == 0 and riavvio["viste"] == []
        assert riavvio["lingua"] == "fr" and riavvio["variabile"] is None
        assert _impostazioni_della_lingua(cartella) == prima
        # l'apertura successiva, senza la variabile: la scelta ricompare, come chiesto
        dopo = self._avvia(tmp_path, "es")
        assert dopo["viste"] == [["fr", True, False]] and dopo["lingua"] == "es"
        assert _impostazioni_della_lingua(cartella)["lingua"] == "es"


class TestRiavvio:
    #: al posto del programma vero, un programmino che scrive che cosa ha ricevuto
    COPIONE = ("import json, os, sys\n"
               "dati = {'variabile': os.environ.get(sys.argv[2]),\n"
               "        'altra': os.environ.get('ETFPA_PROVA_RIAVVIO'),\n"
               "        'pyinstaller': os.environ.get('PYINSTALLER_RESET_ENVIRONMENT')}\n"
               "with open(sys.argv[1] + '.tmp', 'w', encoding='utf-8') as f:\n"
               "    json.dump(dati, f)\n"
               "os.replace(sys.argv[1] + '.tmp', sys.argv[1])\n")

    def test_il_riavvio_passa_la_variabile_al_nuovo_avvio(self, app, tmp_path, monkeypatch):
        """_riavvia_programma avvia davvero un processo staccato con l'ambiente di questo
        programma più VARIABILE_RIAVVIO; questo programma non la riceve. Il programma
        compilato passa anche PYINSTALLER_RESET_ENVIRONMENT=1: il nuovo avvio è un
        programma a sé e non usa la cartella temporanea di quello che si chiude."""
        import time

        from app.gui import main_window
        copione, risposta = tmp_path / "nuovo_avvio.py", tmp_path / "risposta.json"
        copione.write_text(self.COPIONE, encoding="utf-8")
        # programma compilato: si riavvia sys.executable con gli stessi argomenti
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "argv", [sys.argv[0], str(copione), str(risposta),
                                          i18n.VARIABILE_RIAVVIO])
        monkeypatch.setenv("ETFPA_PROVA_RIAVVIO", "passata")
        monkeypatch.delenv("PYINSTALLER_RESET_ENVIRONMENT", raising=False)
        main_window._riavvia_programma()
        assert i18n.VARIABILE_RIAVVIO not in os.environ
        assert "PYINSTALLER_RESET_ENVIRONMENT" not in os.environ
        scadenza = time.monotonic() + 60
        while not risposta.exists() and time.monotonic() < scadenza:
            time.sleep(0.1)
        assert json.loads(risposta.read_text(encoding="utf-8")) == {
            "variabile": "1", "altra": "passata", "pyinstaller": "1"}

    def test_solo_il_riavvio_dopo_il_cambio_di_lingua_la_passa(self):
        from app.gui import main_window
        codice = inspect.getsource(main_window)
        assert codice.count("VARIABILE_RIAVVIO, \"1\"") == 1
        assert "_riavvia_programma()" in inspect.getsource(main_window.run_gui)
        # il riavvio si chiede solo dopo un cambio di lingua (MainWindow._proponi_riavvio)
        assert codice.count("._riavvia = True") == 1
        assert "._riavvia = True" in inspect.getsource(main_window.MainWindow._proponi_riavvio)


# ------------------------------------------------------------------ impostazioni
class TestImpostazioni:
    def _finestra(self):
        from app.gui.dialogs import SettingsDialog
        return SettingsDialog()

    def test_casella_salvata_con_l_ok(self, app):
        d = self._finestra()                             # in italiano: i testi del codice
        assert d.chiedi_lingua.text() == CASELLA_IMPOSTAZIONI
        assert d.chiedi_lingua.toolTip() == SUGGERIMENTO_IMPOSTAZIONI
        assert not d.chiedi_lingua.isChecked()
        d.chiedi_lingua.setChecked(True)
        d.reject()                                       # Annulla: non si salva
        assert not i18n.chiedi_a_ogni_avvio()
        d = self._finestra()
        d.chiedi_lingua.setChecked(True)
        d._accept()
        assert d.result() == QDialog.DialogCode.Accepted
        assert i18n.chiedi_a_ogni_avvio() and i18n.va_chiesta_la_lingua()
        assert not d.lingua_cambiata
        d = self._finestra()                             # riaperta: la casella è spuntata
        assert d.chiedi_lingua.isChecked()
        d.chiedi_lingua.setChecked(False)
        d._accept()
        assert not i18n.chiedi_a_ogni_avvio()
        # la lingua non è stata toccata: la scelta all'apertura resta da fare
        assert not i18n.lingua_chiesta() and i18n.va_chiesta_la_lingua()

    def test_la_casella_sta_accanto_alla_lingua(self, app):
        from PySide6.QtWidgets import QFormLayout
        d = self._finestra()
        modulo = d.findChild(QFormLayout)
        riga_lingua = modulo.getWidgetPosition(d.lingua)[0]
        assert modulo.getWidgetPosition(d.chiedi_lingua)[0] == riga_lingua + 1
        d.close()

    def test_lingua_scelta_nelle_impostazioni(self, app):
        """Chi sceglie la lingua nelle Impostazioni l'ha scelta: all'avvio dopo non la si
        richiede (per esempio dopo aver chiuso con la X la finestra di scelta)."""
        assert i18n.inizializza() == "de"
        assert i18n.va_chiesta_la_lingua()
        d = self._finestra()
        d.lingua.setCurrentIndex(d.lingua.findData("es"))
        d._accept()
        assert d.lingua_cambiata
        assert i18n.lingua_salvata() == "es" and i18n.lingua_chiesta()
        assert not i18n.va_chiesta_la_lingua()
        assert i18n.lingua() == "de"                     # vale dal riavvio, come prima


# ------------------------------------------------- testi, autodiagnosi, immagini
class TestTestiDaTradurre:
    def test_testi_nuovi_segnati_per_la_traduzione(self):
        """I testi della finestra sono tradotti con tr_in(): devono comunque arrivare a
        tools/estrai_testi.py (e quindi ai cataloghi) attraverso N_()."""
        sys.path.insert(0, str(RADICE / "tools"))
        import estrai_testi
        testi, errori = estrai_testi.estrai()
        miei = ("app/gui/lingua_dialog.py", "app/i18n/__init__.py")
        assert not [e for e in errori if e.startswith(miei)]
        for testo in (TESTO_CASELLA, TESTO_NOTA, TESTO_CONFERMA):
            assert any(d.startswith("app/gui/lingua_dialog.py:") for d in testi[testo]), testo
        for testo in (CASELLA_IMPOSTAZIONI, SUGGERIMENTO_IMPOSTAZIONI):
            assert any(d.startswith("app/gui/dialogs.py:") for d in testi[testo]), testo
        assert TESTO_ELENCO in testi                     # c'era già: Impostazioni


class TestControlloDelleTraduzioni:
    """tools/controlla_lingua.py (usato da tests/unit/test_traduzioni.py) controlla anche
    le finestre nuove della 1.12.0, senza i testi delle licenze."""

    def test_le_finestre_nuove_sono_nel_giro(self):
        codice = (RADICE / "tools" / "controlla_lingua.py").read_text(encoding="utf-8")
        for finestra in ('prova("SceltaLinguaDialog"', 'prova("Informazioni sul programma"',
                         'prova("LicenzeDialog"'):
            assert finestra in codice, finestra
        assert "escludi=lambda d: [d.testo]" in codice   # l'area con i testi delle licenze

    def test_l_area_esclusa_non_si_controlla(self, app):
        from PySide6.QtWidgets import QLabel, QTextEdit, QVBoxLayout, QWidget
        sys.path.insert(0, str(RADICE / "tools"))
        import controlla_lingua
        finestra = QWidget()
        v = QVBoxLayout(finestra)
        v.addWidget(QLabel("Testo da controllare"))
        area = QTextEdit()
        area.setPlainText("Testo di una licenza")
        v.addWidget(area)
        tutti = [t for _dove, t in controlla_lingua._testi_widget(finestra)]
        assert "Testo da controllare" in tutti and "Testo di una licenza" in tutti
        senza = [t for _dove, t in controlla_lingua._testi_widget(finestra, [area])]
        assert "Testo da controllare" in senza and "Testo di una licenza" not in senza
        finestra.deleteLater()


class TestInformativa:
    def test_privacy_elenca_gli_emittenti_solo_manuali_come_il_programma(self):
        """Gli emittenti con il solo import manuale sono quelli della matrice di verifica con
        «Import manuale (obbligatorio)» (Xtrackers, WisdomTree, UBS, Fidelity): l'informativa,
        in inglese e in italiano, nomina tutti e solo quelli."""
        from app.providers.registry import VERIFICATION_MATRIX
        testo = " ".join((RADICE / "PRIVACY.md").read_text(encoding="utf-8").split())
        nomi = {v.provider.split()[0]: "(obbligatorio)" in v.fallback
                for v in VERIFICATION_MATRIX}
        assert sum(nomi.values()) == 4 and nomi["Fidelity"], nomi
        for frase in (r"([^.]*) are updated only from files that \*\*you\*\* download",
                      r"([^.]*) si aggiornano solo dai file che scarichi \*\*tu\*\*"):
            trovata = re.search(frase, testo)
            assert trovata, frase
            for nome, solo_manuale in nomi.items():
                assert (nome in trovata.group(1)) == solo_manuale, (nome, trovata.group(1))

    def test_privacy_cita_le_impostazioni_della_lingua(self):
        testo = " ".join((RADICE / "PRIVACY.md").read_text(encoding="utf-8").split())
        assert "the language you chose and whether the program should ask for it" in testo
        assert "la lingua che hai scelto e la scelta di fartela chiedere a ogni avvio" in testo


class TestAutodiagnosi:
    def test_selftest_1120(self, app, cataloghi):
        import main
        _in_uso("fr")
        esito = main._selftest_1120()
        assert esito.startswith("1.12.0: scelta della lingua all'apertura con 5 lingue")
        assert i18n.lingua() == "fr"                     # la prova non cambia la lingua in uso
        assert not [w for w in app.topLevelWidgets()
                    if isinstance(w, SceltaLinguaDialog) and w.isVisible()]

    def test_selftest_1120_si_accorge_dei_testi_non_tradotti(self, app, monkeypatch):
        import main
        monkeypatch.setattr(i18n, "_cataloghi_letti", {c: {} for c in ("en", "fr", "de", "es")})
        with pytest.raises(RuntimeError, match="testi non tradotti"):
            main._selftest_1120()

    def test_selftest_1120_nell_elenco_dell_autodiagnosi(self):
        import main
        codice = inspect.getsource(main._selftest_gui)
        assert "esito_1120 = _selftest_1120(lingua_da_chiedere)" in codice
        assert "{esito_1120}" in codice

    @pytest.mark.parametrize("risposta, attesa", [(True, "sì"), (False, "no")])
    def test_selftest_1120_dice_se_la_lingua_va_chiesta(self, app, cataloghi, risposta, attesa):
        """La prova dell'installatore in .github/workflows/rilascio.yml legge «lingua da
        chiedere all'apertura: sì/no» (a un utente nuovo deve dire «no»)."""
        import main
        _in_uso("de")
        esito = main._selftest_1120(risposta)
        assert esito.endswith(f"; lingua da chiedere all'apertura: {attesa}")
        assert i18n.lingua() == "de"

    def test_selftest_1120_senza_risposta_usa_questo_avvio(self, app, cataloghi, monkeypatch):
        import main
        _in_uso("fr")
        assert main._selftest_1120().endswith("lingua da chiedere all'apertura: sì")
        _scrivi_ini("[interfaccia]\nlingua=fr\nlingua_chiesta=true\n")
        assert main._selftest_1120().endswith("lingua da chiedere all'apertura: no")
        # con ETFPA_LINGUA questo avvio non chiede mai: per questo selftest_gui passa la
        # risposta di un'apertura normale
        monkeypatch.setenv("ETFPA_LINGUA", "fr")
        (Path(os.environ["ETFPA_DATA_DIR"]) / "impostazioni.ini").unlink()
        assert main._selftest_1120().endswith("lingua da chiedere all'apertura: no")
        assert main._selftest_1120(True).endswith("lingua da chiedere all'apertura: sì")

    def test_selftest_gui_legge_la_risposta_prima_della_cartella_di_prova(self):
        """Senza ETFPA_DATA_DIR l'autodiagnosi passa a una cartella temporanea: la risposta
        va letta prima, sulle impostazioni vere (in sola lettura)."""
        import main
        codice = inspect.getsource(main.selftest_gui)
        assert codice.index("va_chiesta_all_apertura_normale()") < codice.index(
            "tempfile.mkdtemp(")
        assert "return _selftest_gui(lingua_da_chiedere)" in codice


class TestDomandaDellAperturaNormale:
    """i18n.va_chiesta_all_apertura_normale: la stessa regola di va_chiesta_la_lingua per
    un'apertura normale (ETFPA_LINGUA e riavvio non contano) e senza scrivere nulla."""

    def test_nella_cartella_dati(self, monkeypatch):
        assert i18n.va_chiesta_all_apertura_normale()               # nessuna impostazione
        assert not Path(os.environ["ETFPA_DATA_DIR"]).exists()      # e nulla creato
        _scrivi_ini("[interfaccia]\nlingua=de\nlingua_chiesta=true\n")
        assert not i18n.va_chiesta_all_apertura_normale()
        _scrivi_ini("[interfaccia]\nlingua=de\nlingua_chiesta=true\nchiedi_lingua_all_avvio=true\n")
        assert i18n.va_chiesta_all_apertura_normale()
        _scrivi_ini("[interfaccia]\nlingua=de\n")                   # versione precedente
        assert i18n.va_chiesta_all_apertura_normale()

    def test_etfpa_lingua_e_riavvio_non_contano(self, monkeypatch):
        monkeypatch.setenv("ETFPA_LINGUA", "de")
        monkeypatch.setenv(i18n.VARIABILE_RIAVVIO, "1")
        assert not i18n.va_chiesta_la_lingua()
        assert i18n.va_chiesta_all_apertura_normale()
        _scrivi_ini("[interfaccia]\nlingua_chiesta=true\n")
        assert not i18n.va_chiesta_all_apertura_normale()

    def test_non_scrive_nelle_impostazioni(self):
        _scrivi_ini("[interfaccia]\nlingua=es\n")
        ini = Path(os.environ["ETFPA_DATA_DIR"]) / "impostazioni.ini"
        prima = ini.read_bytes()
        i18n.va_chiesta_all_apertura_normale()
        assert ini.read_bytes() == prima
        assert sorted(p.name for p in ini.parent.iterdir()) == ["impostazioni.ini"]

    def test_la_lettura_passa_dal_punto_unico_delle_impostazioni(self):
        """Come ogni impostazione, anche questa lettura sta in app/gui/impostazioni.py:
        lì l'app dello Store sceglie il file al posto del registro. Le impostazioni che
        non ci sono mancano dal risultato."""
        from app.gui.impostazioni import leggi_senza_scrivere
        assert leggi_senza_scrivere(["interfaccia/lingua"]) == {}
        assert not Path(os.environ["ETFPA_DATA_DIR"]).exists()
        _scrivi_ini("[interfaccia]\nlingua=es\n")
        assert leggi_senza_scrivere(["interfaccia/lingua", "interfaccia/lingua_chiesta"]) == {
            "interfaccia/lingua": "es"}
        assert "leggi_senza_scrivere(" in inspect.getsource(i18n.va_chiesta_all_apertura_normale)

    @staticmethod
    def _registro_finto(valori: dict):
        """Un modulo winreg finto: nessuna prova tocca il registro vero. Annota le chiavi
        aperte e con quali diritti; non ha CreateKey né SetValueEx."""
        aperte = []

        class Chiave:
            def __init__(self, percorso):
                self.percorso = percorso

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        class Finto:
            HKEY_CURRENT_USER = "HKCU"
            KEY_READ = 0x20019

            @staticmethod
            def OpenKey(radice, percorso, riservato=0, accesso=None):
                aperte.append((radice, percorso, accesso))
                if not any(k.startswith(percorso + "\\") for k in valori):
                    raise FileNotFoundError(percorso)
                return Chiave(percorso)

            @staticmethod
            def QueryValueEx(chiave, nome):
                try:
                    return valori[chiave.percorso + "\\" + nome], 1
                except KeyError:
                    raise FileNotFoundError(nome) from None

        return Finto(), aperte

    @pytest.mark.parametrize("valori, attesa", [
        ({}, True),                                                     # utente nuovo
        ({"interfaccia\\lingua": "de"}, True),                          # aggiornamento
        ({"interfaccia\\lingua": "de", "interfaccia\\lingua_chiesta": "true"}, False),
        ({"interfaccia\\lingua_chiesta": "true",
          "interfaccia\\chiedi_lingua_all_avvio": "true"}, True),
        ({"interfaccia\\lingua_chiesta": 1}, False),
    ])
    def test_nel_registro_in_sola_lettura(self, monkeypatch, valori, attesa):
        """Come l'installatore: «lingua» e «lingua_chiesta» in
        HKCU\\Software\\ETFPortfolioAnalyzer\\ETFPortfolioAnalyzer\\interfaccia."""
        base = f"Software\\{APP_NAME}\\{APP_NAME}\\"
        finto, aperte = self._registro_finto({base + k: v for k, v in valori.items()})
        monkeypatch.setitem(sys.modules, "winreg", finto)
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.delenv("ETFPA_DATA_DIR")
        monkeypatch.setenv("ETFPA_LINGUA", "it")
        assert i18n.va_chiesta_all_apertura_normale() is attesa
        assert aperte and all(a == ("HKCU", base + "interfaccia", finto.KEY_READ)
                              for a in aperte)


def _misure_png(percorso: Path) -> tuple[int, int]:
    testa = percorso.read_bytes()[:24]
    assert testa[:8] == b"\x89PNG\r\n\x1a\n", percorso.name
    return struct.unpack(">II", testa[16:24])


class TestImmaginiDellaGuida:
    def test_immagine_della_scelta_senza_dati_e_senza_rete(self, tmp_path):
        """tools/genera_immagini_guida.py --senza-dati: solo le finestre che non mostrano
        dati (scelta della lingua, Impostazioni), in una cartella a scelta."""
        uscita = tmp_path / "immagini"
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONIOENCODING="utf-8", ETFPA_DATA_DIR=str(tmp_path / "dati_immagini"),
                   ETFPA_LINGUA="es")
        r = subprocess.run([sys.executable, str(RADICE / "tools" / "genera_immagini_guida.py"),
                            "--senza-dati", str(uscita)], cwd=tmp_path, env=env,
                           capture_output=True, text=True, encoding="utf-8", timeout=180)
        assert r.returncode == 0, (r.stdout + r.stderr)[-3000:]
        assert sorted(f.name for f in uscita.iterdir()) == ["impostazioni.png",
                                                            "scelta_lingua.png"]
        larghezza, altezza = _misure_png(uscita / "scelta_lingua.png")
        assert 300 <= larghezza <= 1000 and altezza >= 150
        # lo strumento non ha salvato nessuna scelta della lingua
        ini = tmp_path / "dati_immagini" / "impostazioni.ini"
        assert not ini.exists() or "lingua_chiesta" not in ini.read_text(encoding="utf-8")

    def test_immagine_anche_nel_giro_completo(self):
        codice = (RADICE / "tools" / "genera_immagini_guida.py").read_text(encoding="utf-8")
        completo = codice[codice.index("    pf = Path(sys.argv[1])"):]
        assert "immagine_scelta_lingua(app, out)" in completo
        assert '"scelta_lingua.png"' in codice

    def test_le_impostazioni_si_leggono_come_all_avvio(self):
        """Come il programma: dopo le traduzioni di Qt si rileggono le impostazioni (senza
        una scelta salvata, il formato CSV della lingua dell'immagine)."""
        codice = (RADICE / "tools" / "genera_immagini_guida.py").read_text(encoding="utf-8")
        principale = codice[codice.index("def main"):]
        assert "load_persisted_settings()" in principale
        assert (principale.index("_installa_traduzioni_qt(app)")
                < principale.index("load_persisted_settings()"))


# ------------------------------------------------------------- nome del programma
def _costanti_di_testo(percorso: Path) -> list[str]:
    """Le stringhe scritte nel codice di un file Python, senza le docstring."""
    import ast
    albero = ast.parse(percorso.read_text(encoding="utf-8-sig"))
    docstring = set()
    for nodo in ast.walk(albero):
        if isinstance(nodo, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            corpo = getattr(nodo, "body", [])
            if (corpo and isinstance(corpo[0], ast.Expr)
                    and isinstance(corpo[0].value, ast.Constant)):
                docstring.add(id(corpo[0].value))
    return [n.value for n in ast.walk(albero)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in docstring]


def _file_del_programma() -> list[Path]:
    return sorted((RADICE / "app").rglob("*.py")) + [RADICE / "main.py"]


class TestNomeDelProgramma:
    """Il nome visibile si scrive in un solo punto (NOME_PROGRAMMA in app/config.py): nel
    programma basta quel punto; fuori dal programma il nome va cercato in tutto il
    progetto, perché i test ne controllano solo una parte. Dalla 1.13.0 il nome è
    «ImieiETF», e si chiama così anche il file eseguibile (ImieiETF.exe).
    APP_NAME, il nome tecnico, non cambia mai."""

    def test_una_sola_definizione(self):
        definizioni = [p.relative_to(RADICE).as_posix() for p in _file_del_programma()
                       + sorted((RADICE / "tools").glob("*.py"))
                       if re.search(r"(?m)^\s*NOME_PROGRAMMA\s*(?::[^=]*)?=",
                                    p.read_text(encoding="utf-8-sig"))]
        assert definizioni == ["app/config.py"]
        from app import config
        assert config.NOME_PROGRAMMA == NOME_PROGRAMMA == "ImieiETF"
        # il nome tecnico resta quello di sempre: cartella dei dati, registro, user agent
        assert APP_NAME == "ETFPortfolioAnalyzer"

    def test_nessun_altro_punto_del_programma_scrive_il_nome(self):
        """Come nome visibile solo app/config.py. Dalla 1.13.0 il file eseguibile ha lo
        stesso nome: l'aiuto della riga di comando lo scrive come nome del file da lanciare
        («ImieiETF --cli»), e solo lì."""
        scritto = {p.relative_to(RADICE).as_posix(): [s for s in _costanti_di_testo(p)
                                                      if NOME_PROGRAMMA in s]
                   for p in _file_del_programma()}
        scritto = {k: v for k, v in scritto.items() if v}
        assert sorted(scritto) == ["app/cli.py", "app/config.py"]
        assert scritto["app/cli.py"] == [NOME_PROGRAMMA + " --cli"]

    def test_il_nome_tecnico_non_compare_come_nome_visibile(self):
        """Dove il nome tecnico è scritto per intero nel codice: la definizione e il
        controllo dello user agent nell'autodiagnosi. Fino alla 1.12.0 anche il nome
        dell'eseguibile nell'aiuto della riga di comando: dalla 1.13.0 è ImieiETF."""
        scritto = sorted(p.relative_to(RADICE).as_posix() for p in _file_del_programma()
                         if any(s.startswith(APP_NAME) for s in _costanti_di_testo(p)))
        assert scritto == ["app/config.py", "main.py"]
        assert "ImieiETF --cli" in _costanti_di_testo(RADICE / "app" / "cli.py")
        # main.py: solo il controllo dello user agent (nome tecnico, per i siti)
        assert [s for s in _costanti_di_testo(RADICE / "main.py") if s.startswith(APP_NAME)] \
            == [APP_NAME + "/"]

    def test_installatore_e_build_usano_lo_stesso_nome(self):
        iss = (RADICE / "installer" / "ImieiETF.iss").read_text(encoding="utf-8-sig")
        assert re.search(r'(?m)^#define AppNome "([^"]+)"', iss).group(1) == NOME_PROGRAMMA
        spec = (RADICE / "build.spec").read_text(encoding="utf-8")
        modello = re.search(r"re\.search\(r'(\^NOME_PROGRAMMA[^']+)'", spec).group(1)
        config = (RADICE / "app" / "config.py").read_text(encoding="utf-8")
        assert re.search(modello, config, re.M).group(1) == NOME_PROGRAMMA
        for voce in ("ProductName", "CompanyName"):
            assert f'StringStruct("{voce}", nome)' in spec, voce
        assert (RADICE / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8").startswith(
            f"{NOME_PROGRAMMA} - ")

    def test_le_finestre_mostrano_il_nome_visibile(self, app):
        from app.gui.dialogs import GuidaDialog
        guida = GuidaDialog()
        try:
            assert guida.windowTitle().endswith(" - " + NOME_PROGRAMMA)
        finally:
            guida.deleteLater()
        from app.gui import main_window
        codice = inspect.getsource(main_window)
        assert 'tr("{app} - avvio non riuscito", app=NOME_PROGRAMMA)' in codice
        assert "setApplicationName(APP_NAME)" in codice      # nome tecnico per Qt
        assert "app=APP_NAME" not in codice

    def test_esportazioni_e_riga_di_comando(self):
        for relativo, frammento in (
                ("app/exporters/csv_export.py", 'programma=NOME_PROGRAMMA'),
                ("app/exporters/excel_export.py", 'f"{NOME_PROGRAMMA} {APP_VERSION}"'),
                ("app/exporters/pdf_report.py", 'f"{NOME_PROGRAMMA} {APP_VERSION}"'),
                ("app/cli.py", "nome=NOME_PROGRAMMA")):
            codice = (RADICE / relativo).read_text(encoding="utf-8")
            assert frammento in codice, relativo
            assert "APP_NAME" not in codice, relativo


# --------------------------------------------------------------- report finale
def _report_finale():
    import importlib.util
    spec = importlib.util.spec_from_file_location("report_finale_prova",
                                                  RADICE / "tools" / "report_finale.py")
    modulo = importlib.util.module_from_spec(spec)
    scrive_pyc = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(modulo)
    finally:
        sys.dont_write_bytecode = scrive_pyc
    return modulo


_JUNIT = """<?xml version="1.0" encoding="utf-8"?>
<testsuites><testsuite name="pytest" tests="5">
<testcase classname="tests.unit.test_a.TestA" name="test_ok" time="0.1"/>
<testcase classname="tests.unit.test_a.TestA" name="test_fallito"><failure message="x"/></testcase>
<testcase classname="tests.unit.test_b" name="test_errore"><error message="y"/></testcase>
<testcase classname="tests.unit.test_b" name="test_doppio"><failure message="x"/><error message="z"/></testcase>
<testcase classname="tests.unit.test_b" name="test_saltato"><skipped message="s"/></testcase>
</testsuite></testsuites>
"""


class TestReportFinale:
    """tools/report_finale.py lancia tutta la batteria con pytest (prima unittest, che
    ne vedeva solo una parte) e ne legge il file JUnit."""

    def test_legge_il_file_junit(self, tmp_path):
        report = _report_finale()
        junit = tmp_path / "r.xml"
        junit.write_text(_JUNIT, encoding="utf-8")
        assert report.leggi_junit(junit) == {
            "eseguiti": 5, "passati": 1, "falliti": 2, "errori": 1, "saltati": 1,
            "dettaglio_falliti": ["tests.unit.test_a.TestA::test_fallito",
                                  "tests.unit.test_b::test_errore",
                                  "tests.unit.test_b::test_doppio"]}

    def test_lancia_pytest_in_un_processo_a_parte(self, monkeypatch):
        report = _report_finale()
        monkeypatch.delenv("ETFPA_DATA_DIR")
        chiamate = []

        def finto(comando, **opzioni):
            chiamate.append((comando, opzioni))
            Path(comando[comando.index("--junitxml") + 1]).write_text(_JUNIT, encoding="utf-8")
            return subprocess.CompletedProcess(comando, 1, stdout="5 test", stderr="")

        esito = report.run_offline_suite(esegui=finto)
        assert (esito["eseguiti"], esito["falliti"], esito["errori"]) == (5, 2, 1)
        assert esito["output"] == "5 test"
        (comando, opzioni), = chiamate
        assert comando[:5] == [sys.executable, "-m", "pytest", "tests/unit", "-q"]
        assert "-p" in comando and "no:cacheprovider" in comando
        assert opzioni["cwd"] == str(RADICE)
        ambiente = opzioni["env"]
        assert ambiente["PYTHONDONTWRITEBYTECODE"] == "1"
        assert ambiente["QT_QPA_PLATFORM"] == "offscreen"
        # mai i dati veri: una cartella dati temporanea, cancellata alla fine
        dati = Path(ambiente["ETFPA_DATA_DIR"])
        assert dati.name == "dati" and dati.parent.name.startswith("etfpa_report_")
        assert not dati.parent.exists()

    def test_tiene_la_cartella_dati_gia_scelta(self):
        report = _report_finale()
        visti = []

        def finto(comando, **opzioni):
            visti.append(opzioni["env"]["ETFPA_DATA_DIR"])
            Path(comando[comando.index("--junitxml") + 1]).write_text(_JUNIT, encoding="utf-8")
            return subprocess.CompletedProcess(comando, 0, stdout="", stderr="")

        report.run_offline_suite(esegui=finto)
        assert visti == [os.environ["ETFPA_DATA_DIR"]]

    def test_se_pytest_non_parte_lo_dice(self):
        report = _report_finale()
        esito = report.run_offline_suite(
            esegui=lambda comando, **_: subprocess.CompletedProcess(
                comando, 4, stdout="", stderr="No module named pytest"))
        assert esito["errori"] == 1 and esito["eseguiti"] == 0
        assert esito["dettaglio_falliti"] == ["pytest non eseguito (codice 4)"]
        assert "No module named pytest" in esito["output"]

    def test_non_usa_piu_unittest(self):
        codice = (RADICE / "tools" / "report_finale.py").read_text(encoding="utf-8")
        assert "unittest.TestLoader" not in codice and "import unittest" not in codice

    def test_requirements_dice_di_usare_pytest(self):
        requisiti = (RADICE / "requirements.txt").read_text(encoding="utf-8")
        riga = next(r for r in requisiti.splitlines() if r.startswith("pytest"))
        assert "python -m unittest" in riga and "pytest" in riga.split("#", 1)[1]
