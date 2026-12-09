"""Notizie in evidenza: quelle che riguardano il portafoglio (dalla 1.8.0).

Una notizia "riguarda il portafoglio" a due livelli:

* **ETF del portafoglio** (livello 2): il titolo o il sommario citano uno degli
  ETF posseduti per ISIN, per ticker di borsa o per il nome distintivo del
  fondo ("iShares Core MSCI World", "Vanguard FTSE All-World");
* **emittente del portafoglio** (livello 1): citano la società che gestisce
  uno degli ETF (iShares / BlackRock, Amundi, Vanguard...).

Regole per non segnalare a vuoto:

* il nome distintivo è quello ufficiale fino a "UCITS" (o "ETF"), di almeno
  tre parole e dodici caratteri: "Amundi MSCI World" sì, "MSCI World" no
  (indice citato in mille notizie che non parlano di quel fondo);
* il ticker conta solo se ha almeno 4 caratteri, è scritto in maiuscolo come
  in borsa e non è una parola comune (GOLD, EURO, TECH...);
* l'ISIN conta sempre (è univoco).

Tutto avviene sul PC: le fonti delle notizie non ricevono nessun dato del
portafoglio.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from app.i18n import N_
from app.notizie.fonti import emittenti_citati

LIVELLO_ETF = 2
LIVELLO_EMITTENTE = 1

#: parole in maiuscolo che sembrano ticker ma sono parole comuni nelle notizie
_TICKER_COMUNI = frozenset({
    "ETF", "ETFS", "ETP", "ETC", "ETN", "UCITS", "GOLD", "EURO", "BOND", "BONDS", "WORLD", "TECH",
    "DATA", "FUND", "FUNDS", "CASH", "DIST", "ACC", "USD", "EUR", "GBP", "CHF", "JPY", "ESG",
    "MSCI", "FTSE", "STOXX", "NYSE", "LSE", "SEC", "ESMA", "CONSOB", "BLACKROCK", "AMUNDI",
    "SPDR", "HSBC", "UBS", "DWS", "IBIT", "NEWS", "SMART", "CORE", "PLUS", "GLOBAL", "EUROPE",
    "ASIA", "CHINA", "INDIA", "JAPAN", "OIL", "SILVER", "CRYPTO", "BITCOIN", "AI",
})
#: fine del "nome distintivo" di un fondo
_FINE_NOME = re.compile(r"\s+(?:UCITS\b|ETF\b|\(|-\s)", re.I)
_PAROLA = re.compile(r"[\w&.+'-]+", re.UNICODE)


@dataclass(frozen=True)
class Richiamo:
    """Perché una notizia riguarda il portafoglio."""
    livello: int                         # LIVELLO_ETF o LIVELLO_EMITTENTE
    etf: tuple[str, ...] = ()            # ETF del portafoglio citati (etichette)
    emittenti: tuple[str, ...] = ()      # emittenti del portafoglio citati
    #: dalla 1.10.0: parla della chiusura o della fusione di un ETF citato (chiusure.py)
    chiusura: bool = False

    def _breve(self) -> tuple[str, dict]:
        if self.livello == LIVELLO_ETF:
            modello = (N_("★ ETF: {etf} (chiusura o fusione?)") if self.chiusura
                       else N_("★ ETF: {etf}"))
            return modello, {"etf": ", ".join(self.etf)}
        return N_("Emittente: {emittenti}"), {"emittenti": ", ".join(self.emittenti)}

    @property
    def breve(self) -> str:
        """Testo della colonna «Portafoglio» (in italiano)."""
        modello, valori = self._breve()
        return modello.format(**valori)

    def breve_tradotto(self) -> str:
        """Come breve, nella lingua dell'interfaccia; i nomi degli ETF restano com'erano."""
        from app.i18n import tr
        modello, valori = self._breve()
        return tr(modello, **valori)

    def _parti(self) -> list[tuple[str, dict]]:
        """(modello, valori) di ogni parte della spiegazione."""
        parti = []
        if self.etf:
            modello = (N_("cita un ETF del tuo portafoglio: {etf}") if len(self.etf) == 1
                       else N_("cita ETF del tuo portafoglio: {etf}"))
            parti.append((modello, {"etf": ", ".join(self.etf)}))
        if self.emittenti:
            modello = (N_("cita l'emittente di tuoi ETF: {emittenti}")
                       if len(self.emittenti) == 1
                       else N_("cita gli emittenti di tuoi ETF: {emittenti}"))
            parti.append((modello, {"emittenti": ", ".join(self.emittenti)}))
        if self.chiusura:
            parti.append((N_("parla di chiusura, liquidazione o fusione (da verificare)"), {}))
        return parti

    @property
    def spiegazione(self) -> str:
        """In italiano."""
        return "; ".join(m.format(**v) for m, v in self._parti())

    def spiegazione_tradotta(self) -> str:
        """Nella lingua dell'interfaccia (dalla 1.10.0): ogni parte si traduce da sola, perché
        un testo composto «…: X; …: Y» non si lascia scomporre in modo sicuro."""
        from app.i18n import lingua, tr
        separatore = " ; " if lingua() == "fr" else "; "        # tipografia francese
        return separatore.join(tr(m, **v) for m, v in self._parti())


@dataclass
class _ChiaveETF:
    isin: str
    etichetta: str                       # come compare nella colonna (ticker o nome breve)
    nome: str
    regex: re.Pattern


@dataclass
class ChiaviPortafoglio:
    """Ciò che si cerca nelle notizie, ricavato dal portafoglio."""
    emittenti: set[str] = field(default_factory=set)
    etf: list[_ChiaveETF] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.emittenti or self.etf)


def nome_distintivo(nome: str | None) -> str | None:
    """"iShares Core MSCI World UCITS ETF USD (Acc)" -> "iShares Core MSCI World".

    None se il nome è troppo generico per riconoscere il fondo in una notizia.
    """
    if not nome:
        return None
    testo = " ".join(str(nome).split())
    m = _FINE_NOME.search(testo)
    if m:
        testo = testo[:m.start()]
    testo = testo.strip(" -,.")
    parole = _PAROLA.findall(testo)
    if len(parole) < 3 or len(testo) < 12:
        return None
    return testo


def _regex_nome(nome: str) -> str:
    parole = nome.split()
    corpo = r"\s+".join(re.escape(p) for p in parole)
    return rf"(?<![\w&]){corpo}(?![\w&])"


def _ticker_valido(ticker: str | None) -> str | None:
    if not ticker:
        return None
    t = str(ticker).strip().upper()
    # "SWDA LN", "VWCE.DE": conta il codice prima della borsa
    t = re.split(r"[\s.:/]", t)[0]
    if len(t) < 4 or len(t) > 6 or not re.fullmatch(r"[A-Z0-9]+", t) or t.isdigit():
        return None
    if t in _TICKER_COMUNI:
        return None
    return t


def chiavi_portafoglio(posizioni, metadati: dict | None = None) -> ChiaviPortafoglio:
    """Emittenti ed ETF da cercare. posizioni: PortfolioPosition (isin, label);
    metadati: isin -> ETFMetadata (name, provider, ticker) o None."""
    metadati = metadati or {}
    out = ChiaviPortafoglio()
    visti: set[str] = set()
    for pos in posizioni:
        isin = str(getattr(pos, "isin", "") or "").strip().upper()
        if not isin or isin in visti:
            continue
        visti.add(isin)
        m = metadati.get(isin)
        nome = getattr(m, "name", None) or getattr(pos, "label", None) or ""
        testo = " ".join(filter(None, [getattr(m, "provider", None), nome,
                                       getattr(pos, "label", None)]))
        out.emittenti.update(emittenti_citati(testo))
        alternative = [rf"(?<![A-Za-z0-9]){re.escape(isin)}(?![A-Za-z0-9])"]
        distintivo = nome_distintivo(nome)
        if distintivo:
            alternative.append(_regex_nome(distintivo))
        ticker = _ticker_valido(getattr(m, "ticker", None))
        etichetta = ticker or (distintivo or isin)
        regex_ci = re.compile("|".join(alternative), re.I)
        regex_ticker = re.compile(rf"(?<![\w$]){re.escape(ticker)}(?![\w])") if ticker else None
        out.etf.append(_ChiaveETF(isin=isin, etichetta=etichetta, nome=nome or isin,
                                  regex=_Unione(regex_ci, regex_ticker)))
    return out


class _Unione:
    """Due espressioni: nome e ISIN senza distinzione di maiuscole, ticker in maiuscolo."""

    def __init__(self, ci: re.Pattern, ticker: re.Pattern | None):
        self.ci = ci
        self.ticker = ticker

    def search(self, testo: str):
        return self.ci.search(testo) or (self.ticker.search(testo) if self.ticker else None)


def richiamo(notizia, chiavi: ChiaviPortafoglio) -> Richiamo | None:
    """Perché la notizia riguarda il portafoglio (None se non lo riguarda)."""
    if not chiavi:
        return None
    testo = f"{getattr(notizia, 'titolo', '')}\n{getattr(notizia, 'sommario', '')}"
    citati = [k for k in chiavi.etf if k.regex.search(testo)]
    etf = tuple(dict.fromkeys(k.etichetta for k in citati))
    emittenti = tuple(e for e in (getattr(notizia, "emittenti", None) or [])
                      if e in chiavi.emittenti)
    if etf:
        from app.notizie.chiusure import cita_chiusura
        return Richiamo(LIVELLO_ETF, etf=etf, emittenti=emittenti,
                        chiusura=any(cita_chiusura(notizia, k.regex) for k in citati))
    if emittenti:
        return Richiamo(LIVELLO_EMITTENTE, emittenti=emittenti)
    return None


def richiami(notizie, chiavi: ChiaviPortafoglio) -> dict[str, Richiamo]:
    """uid -> Richiamo, per le sole notizie che riguardano il portafoglio."""
    out = {}
    if not chiavi:
        return out
    for n in notizie:
        r = richiamo(n, chiavi)
        if r is not None:
            out[n.uid] = r
    return out


#: notizie considerate per l'avviso nella finestra principale
FINESTRA_AVVISO = timedelta(days=14)


def da_segnalare(notizie, chiavi: ChiaviPortafoglio, dopo: datetime | None,
                 ora: datetime | None = None) -> tuple[int, int]:
    """(su ETF del portafoglio, solo sull'emittente) fra le notizie uscite dopo
    l'ultima apertura della finestra Notizie (al massimo 14 giorni fa)."""
    ora = ora or datetime.now(timezone.utc)
    soglia = ora - FINESTRA_AVVISO
    if dopo is not None and dopo > soglia:
        soglia = dopo
    n_etf = n_em = 0
    for n in notizie:
        if n.data is None or n.data <= soglia:
            continue
        r = richiamo(n, chiavi)
        if r is None:
            continue
        if r.livello == LIVELLO_ETF:
            n_etf += 1
        else:
            n_em += 1
    return n_etf, n_em
