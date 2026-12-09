"""Toglie gli spazi di riempimento dai dati di versione dell'installatore.

Inno Setup scrive i dati di versione dell'installatore (Proprietà > Dettagli)
in campi a lunghezza fissa e riempie il resto con spazi: il nome del programma
(«ImieiETF») diventa lungo 60 caratteri, «1.13.0» ne occupa 50. SignPath confronta
ProductName e ProductVersion con la configurazione carattere per carattere e
rifiuta il file («The file has an unexpected product name»).

Questo strumento accorcia ogni testo dove finisce davvero: gli spazi finali
diventano zeri e la lunghezza dichiarata del valore viene aggiornata. Nessun
byte viene spostato e il file resta della stessa dimensione (l'installatore
ritrova i propri dati per posizione). Va usato DOPO Inno Setup e PRIMA della
firma. Rieseguirlo non cambia nulla.

    python tools/taglia_versione_installatore.py dist/ImieiETF_Setup_1.13.0.exe ^
        --nome "ImieiETF" --versione 1.13.0

Codice di uscita 0 se alla fine ProductName e ProductVersion sono esattamente
quelli attesi, 1 altrimenti. Solo libreria standard.
"""
from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

RT_VERSION = 16
SOTTODIRECTORY = 0x80000000


def _risorsa_versione(dati: bytes) -> tuple[int, int]:
    """Posizione nel file e lunghezza della risorsa di versione (RT_VERSION)."""
    if dati[:2] != b"MZ":
        raise ValueError("non è un eseguibile di Windows")
    pe = struct.unpack_from("<I", dati, 0x3C)[0]
    if dati[pe:pe + 4] != b"PE\0\0":
        raise ValueError("intestazione PE non trovata")
    numero_sezioni = struct.unpack_from("<H", dati, pe + 6)[0]
    dimensione_opzionale = struct.unpack_from("<H", dati, pe + 20)[0]
    opzionale = pe + 24
    magico = struct.unpack_from("<H", dati, opzionale)[0]
    if magico not in (0x10B, 0x20B):
        raise ValueError("formato PE non riconosciuto")
    directory = opzionale + (96 if magico == 0x10B else 112)      # PE32 / PE32+
    rva_risorse = struct.unpack_from("<I", dati, directory + 2 * 8)[0]
    if not rva_risorse:
        raise ValueError("l'eseguibile non ha risorse")
    sezioni = []
    tabella = opzionale + dimensione_opzionale
    for i in range(numero_sezioni):
        virtuale, indirizzo, grezza, puntatore = struct.unpack_from(
            "<IIII", dati, tabella + 40 * i + 8)
        sezioni.append((indirizzo, max(virtuale, grezza), puntatore))

    def posizione(rva: int) -> int:
        for indirizzo, dimensione, puntatore in sezioni:
            if indirizzo <= rva < indirizzo + dimensione:
                return rva - indirizzo + puntatore
        raise ValueError("indirizzo fuori dalle sezioni")

    base = posizione(rva_risorse)

    def voci(inizio: int):
        con_nome, con_numero = struct.unpack_from("<HH", dati, inizio + 12)
        for i in range(con_nome + con_numero):
            yield struct.unpack_from("<II", dati, inizio + 16 + 8 * i)

    for tipo, primo in voci(base):
        if tipo != RT_VERSION or not primo & SOTTODIRECTORY:
            continue
        for _, secondo in voci(base + (primo & ~SOTTODIRECTORY)):
            if not secondo & SOTTODIRECTORY:
                continue
            for _, terzo in voci(base + (secondo & ~SOTTODIRECTORY)):
                if terzo & SOTTODIRECTORY:
                    continue
                rva, lunghezza = struct.unpack_from("<II", dati, base + terzo)
                return posizione(rva), lunghezza
    raise ValueError("dati di versione non trovati")


def _stringhe(dati: bytes, inizio: int, lunghezza: int):
    """Le voci di testo: (posizione della voce, nome, posizione del valore,
    byte disponibili per il valore)."""
    fine_risorsa = inizio + lunghezza

    def allinea(posizione: int) -> int:
        return inizio + ((posizione - inizio + 3) & ~3)

    def leggi(posizione: int):
        totale, valore, _tipo = struct.unpack_from("<HHH", dati, posizione)
        fine = posizione + 6
        while dati[fine:fine + 2] != b"\0\0":
            fine += 2
        nome = dati[posizione + 6:fine].decode("utf-16-le")
        return totale, valore, nome, allinea(fine + 2)

    totale, valore, nome, dopo = leggi(inizio)
    if nome != "VS_VERSION_INFO":
        raise ValueError("dati di versione in un formato non riconosciuto")
    blocco = allinea(dopo + valore)
    fine = min(inizio + totale, fine_risorsa)
    while blocco + 6 <= fine:
        totale_blocco, _, nome_blocco, tabella = leggi(blocco)
        if not totale_blocco:
            break
        if nome_blocco == "StringFileInfo":
            while tabella + 6 <= blocco + totale_blocco:
                totale_tabella, _, _, voce = leggi(tabella)
                if not totale_tabella:
                    break
                while voce + 6 <= tabella + totale_tabella:
                    totale_voce, _, nome_voce, valore_voce = leggi(voce)
                    if not totale_voce:
                        break
                    yield voce, nome_voce, valore_voce, voce + totale_voce - valore_voce
                    voce = allinea(voce + totale_voce)
                tabella = allinea(tabella + totale_tabella)
        blocco = allinea(blocco + totale_blocco)


def _testo(dati: bytes, posizione: int, disponibili: int) -> str:
    grezzo = bytes(dati[posizione:posizione + (disponibili & ~1)]).decode("utf-16-le", "replace")
    return grezzo.split("\0", 1)[0]


def leggi_versione(percorso: Path) -> dict[str, str]:
    """I testi dei dati di versione, così come sono scritti nel file."""
    dati = percorso.read_bytes()
    inizio, lunghezza = _risorsa_versione(dati)
    return {nome: _testo(dati, valore, disponibili)
            for _, nome, valore, disponibili in _stringhe(dati, inizio, lunghezza)}


def taglia(percorso: Path) -> list[tuple[str, int, int]]:
    """Accorcia i testi che finiscono con spazi. Restituisce (nome, lunghezza
    prima, lunghezza dopo) dei testi cambiati; non tocca il file se non serve."""
    dati = bytearray(percorso.read_bytes())
    inizio, lunghezza = _risorsa_versione(dati)
    cambiati = []
    for voce, nome, valore, disponibili in list(_stringhe(dati, inizio, lunghezza)):
        prima = _testo(dati, valore, disponibili)
        dopo = prima.rstrip(" ")
        if dopo == prima:
            continue
        codificato = dopo.encode("utf-16-le")
        dati[valore:valore + disponibili] = codificato + b"\0" * (disponibili - len(codificato))
        struct.pack_into("<H", dati, voce + 2, len(dopo) + 1)     # in caratteri, zero finale compreso
        cambiati.append((nome, len(prima), len(dopo)))
    if cambiati:
        percorso.write_bytes(dati)
    return cambiati


def main(argomenti: list[str] | None = None) -> int:
    analizzatore = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analizzatore.add_argument("file", type=Path)
    analizzatore.add_argument("--nome", required=True, help="ProductName atteso")
    analizzatore.add_argument("--versione", required=True, help="ProductVersion attesa")
    opzioni = analizzatore.parse_args(argomenti)
    dimensione = opzioni.file.stat().st_size
    for nome, prima, dopo in taglia(opzioni.file):
        print(f"{nome}: da {prima} a {dopo} caratteri")
    if opzioni.file.stat().st_size != dimensione:
        print("ERRORE: la dimensione del file è cambiata", file=sys.stderr)
        return 1
    letti = leggi_versione(opzioni.file)
    attesi = {"ProductName": opzioni.nome, "ProductVersion": opzioni.versione}
    esito = 0
    for nome, atteso in attesi.items():
        trovato = letti.get(nome)
        if trovato != atteso:
            print(f"ERRORE: {nome} è {trovato!r}, atteso {atteso!r}", file=sys.stderr)
            esito = 1
    if not esito:
        print(f"Dati di versione: {attesi['ProductName']} {attesi['ProductVersion']}")
    return esito


if __name__ == "__main__":
    sys.exit(main())
