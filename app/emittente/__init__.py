"""Lettura dei documenti che gli emittenti pubblicano.

Serve a mettere accanto ai numeri calcolati dal programma quelli che
l'emittente stampa nei propri documenti, con tre informazioni che senza
questo modulo restavano implicite e generavano falsi allarmi:

  * la DATA del documento (spesso fine mese, mentre il file delle posizioni
    è giornaliero);
  * a COSA si riferisce (il portafoglio del fondo oppure l'indice di
    riferimento: molti report mensili pubblicano la ripartizione dell'INDICE,
    non quella del fondo);
  * l'URL esatto da cui viene.

Regola (requisito #1): se un documento non esiste o non si lascia leggere,
si dichiara "non pubblicato". Non si stima e non si inventa nulla.
"""
