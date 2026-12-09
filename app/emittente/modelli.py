"""Modelli della ripartizione pubblicata da un emittente."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from app.i18n import N_


#: A cosa si riferisce la tabella pubblicata. Non si deduce mai: si legge dal
#: documento (titolo di sezione, legenda del grafico). Se il documento non lo
#: dice, resta SCONOSCIUTO e il programma lo scrive.
#: Sono anche valori salvati e confrontati: restano in italiano (si traducono
#: solo quando si mostrano).
RIF_FONDO = N_("portafoglio del fondo")
RIF_INDICE = N_("indice di riferimento")
RIF_SCONOSCIUTO = N_("non dichiarato dal documento")


@dataclass
class VocePubblicata:
    etichetta_fonte: str            # come la scrive l'emittente ("Regno Unito")
    percentuale: float
    etichetta: str | None = None    # nome canonico, se riconosciuto


@dataclass
class RipartizionePubblicata:
    etf_isin: str
    documento: str                  # "Report mensile"
    fonte_url: str
    data: date | None
    riferimento: str                # uno dei RIF_* qui sopra
    paesi: list[VocePubblicata] = field(default_factory=list)
    settori: list[VocePubblicata] = field(default_factory=list)
    note: list[str] = field(default_factory=list)
    #: Falso quando l'emittente pubblica solo le prime voci (Vanguard rende nel
    #: suo HTML i primi 15 paesi e lascia il resto al JavaScript). Le voci
    #: presenti restano esatte, ma l'elenco non copre il 100 %: va detto,
    #: perche' una somma che non fa 100 non e' un errore di lettura.
    completa: bool = True
    #: Quanti decimali usa l'emittente nei valori pubblicati. iShares stampa
    #: "11,93", SPDR espone "16.315601": confrontare i due con la stessa
    #: tolleranza farebbe passare per errore un arrotondamento. Calcolato dai
    #: valori letti, non dichiarato a priori.
    decimali: int = 6
    componenti: list[VocePubblicata] = field(default_factory=list)
    benchmark: str | None = None
    verificato_il: datetime | None = None
    prossimo_controllo: datetime | None = None
    errore_aggiornamento: str | None = None

    def calcola_decimali(self) -> int:
        """Massimo numero di decimali osservato nei valori pubblicati."""
        n = 0
        for v in list(self.paesi) + list(self.settori):
            testo = f"{v.percentuale!r}"
            if "." in testo:
                n = max(n, len(testo.split(".", 1)[1].rstrip("0")))
        self.decimali = n or 0
        return self.decimali

    #: rumore dell'aritmetica in virgola mobile su una somma di migliaia di
    #: pesi: MISURATO fino a 4 milionesimi di punto su IE00BFY0GT14 (1.241
    #: righe). Non e' un disaccordo fra le fonti, e' come contano i computer.
    RUMORE_NUMERICO = 1e-5

    @property
    def tolleranza(self) -> float:
        """Scarto oltre il quale la differenza non è più spiegabile da sola.

        Somma due cose: l'arrotondamento con cui l'emittente pubblica (iShares
        stampa due decimali, quindi fino a 0,005) e il rumore dell'aritmetica
        in virgola mobile.
        """
        return 0.5 * (10.0 ** -self.decimali) + self.RUMORE_NUMERICO

    @property
    def confrontabile_col_fondo(self) -> bool:
        """Vero solo se il documento dichiara di descrivere il FONDO.

        Una ripartizione dell'indice non è un errore dell'emittente né del
        programma: è un'altra cosa, e come tale va etichettata invece che
        messa a confronto come se fosse la stessa.
        """
        return self.riferimento == RIF_FONDO

    def somma_paesi(self) -> float:
        return round(sum(v.percentuale for v in self.paesi), 4)

    def somma_settori(self) -> float:
        return round(sum(v.percentuale for v in self.settori), 4)
