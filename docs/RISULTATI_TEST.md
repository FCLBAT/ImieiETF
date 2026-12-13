# Risultati dei test automatici

Eseguiti il 13/12/2026 su ImieiETF 1.14.0 con `python -m pytest tests/unit` (Windows, Python 3.12, versioni fissate in requirements-versioni.txt), in 306 secondi, con una cartella dati temporanea (ETFPA_DATA_DIR) e senza rete: i test usano file reali degli emittenti salvati in tests/fixtures, non le fonti online.

**Totale: 2340 test - superati 2340, falliti 0, saltati 0.**

Seconda esecuzione, come nel repository pubblico: sulla copia del progetto creata da `tools/prepara_repository.py` (la stessa che si pubblica su GitHub), quindi senza `tests/fixtures`, senza i documenti degli emittenti in `docs` (`_factsheet_*.pdf`, `_raw_*.json`) e senza le istruzioni per chi pubblica: 2340 test (alcune prove si ripetono per ogni file presente), **1905 superati, 0 falliti, 435 saltati** in 94 secondi. I test che hanno bisogno dei file esclusi sono saltati con il motivo scritto (regola in `tests/conftest.py`), nessuno risulta fallito.

| File di test | Superati | Falliti | Saltati | Che cosa verifica (file nuovi o cambiati dalla 1.7.0 alla 1.14.0) |
|---|---:|---:|---:|---|
| test_anagrafica | 17 | 0 | 0 |  |
| test_analytics | 38 | 0 | 0 |  |
| test_antibot_e_useragent | 9 | 0 | 0 | dalla 1.11.0: un solo User-Agent (quello del programma), UBS e WisdomTree non registrati |
| test_audit_2026_10_25 | 25 | 0 | 0 | dalla 1.11.0: indice Xtrackers dalle sole tre sitemap, nessun nuovo tentativo subito dopo un errore |
| test_avvisi_guida_gui | 23 | 0 | 0 |  |
| test_cache_and_quality | 28 | 0 | 0 |  |
| test_confronto_emittente | 8 | 0 | 0 |  |
| test_cross_provider | 15 | 0 | 0 |  |
| test_dashboard_controllo_gui | 5 | 0 | 0 |  |
| test_dati_di_prova | 6 | 0 | 0 | 1.12.0: i test usano sempre una cartella dati di prova nuova, mai i dati e il registro di chi li esegue, anche con una cartella dati già impostata e con «python -m unittest» (ogni file di test importa per primo il pacchetto tests) |
| test_emittente_amundi | 8 | 0 | 0 |  |
| test_emittente_pagine | 16 | 0 | 0 |  |
| test_export_gui | 6 | 0 | 0 |  |
| test_export_report | 25 | 0 | 0 |  |
| test_franklin | 19 | 0 | 0 |  |
| test_freschezza_indice | 5 | 0 | 0 |  |
| test_gui_1_6_0 | 19 | 0 | 0 | 1.6.0 con la finestra vera: dettaglio dell'ETF, filtri, contributi, grafici, Confronta ETF (dalla 1.10.0 il test attende la fine del controllo automatico delle pubblicazioni DWS/MSCI, come l'utente), catalogo |
| test_gui_offscreen | 21 | 0 | 0 |  |
| test_guida_completa | 65 | 0 | 0 | la guida corrisponde al programma (pulsanti, tasti, schede, colonne, avvisi, fogli Excel, file CSV, immagini, rimandi fra capitoli); 1.9.0: impostazione della lingua |
| test_i18n | 20 | 0 | 0 | 1.9.0: lingua dell'interfaccia - italiano invariato, traduzioni con valori, plurali, testi che arrivano dagli altri moduli (modelli, frasi, etichette, punteggiatura, numeri e date rilocalizzati), parole con più significati, lingua iniziale da Windows, numeri, date e importi nelle cinque lingue |
| test_import_manuale | 15 | 0 | 0 |  |
| test_invesco | 23 | 0 | 0 |  |
| test_ishares_locale | 31 | 0 | 0 |  |
| test_kit_distribuzione | 45 | 0 | 0 | dalla 1.11.0: kit di firma e Store - licenza (MIT dalla 1.12.0), frase richiesta da SignPath Foundation, configurazioni SignPath coerenti con nome e versione degli eseguibili e con il flusso di GitHub, manifest MSIX, loghi, nessun dato personale nei file del kit; 1.12.0: flusso di GitHub rivisto, note di rilascio, nessun file .pyc lasciato |
| test_modifica_e_pulsante_dettagli | 28 | 0 | 0 |  |
| test_msci_gui | 4 | 0 | 0 |  |
| test_msci_updates | 17 | 0 | 0 | dalla 1.11.0: Xtrackers non scarica più le ripartizioni pubblicate |
| test_notizie | 26 | 0 | 0 | 1.7.0: notizie ETF - lettura di feed RSS/Atom/ESMA, pulizia del testo, date, domini ammessi, entità XML rifiutate, archivio (intervalli, robots.txt, conservazione), finestra vera, guida |
| test_parsing | 16 | 0 | 0 |  |
| test_politica_robots | 7 | 0 | 0 | dalla 1.11.0: il provider Xtrackers legge solo le sitemap consentite dal robots.txt di DWS e nessun indirizzo vietato |
| test_providers | 24 | 0 | 0 |  |
| test_pulizia_dati | 30 | 0 | 0 |  |
| test_regola_file_emittenti | 16 | 0 | 0 | 1.11.0: regola comune dei test (tests/conftest.py) - senza i file degli emittenti i test che ne hanno bisogno sono saltati con il motivo scritto, ogni altro errore resta un errore; il flusso di GitHub non esclude file di test a mano; 1.12.0: saltato solo se il file escluso manca davvero |
| test_regressions | 15 | 0 | 0 |  |
| test_replica_ibrida | 17 | 0 | 0 |  |
| test_report_amundi_nuovo_formato | 17 | 0 | 0 |  |
| test_rimozione_e_etp | 7 | 0 | 0 |  |
| test_rimuovi_tutti | 9 | 0 | 0 |  |
| test_riquadro_portafoglio | 8 | 0 | 0 |  |
| test_schede_scorrevoli | 4 | 0 | 0 |  |
| test_tema_contrasto | 55 | 0 | 0 |  |
| test_traduzioni | 54 | 0 | 0 | 1.9.0: cataloghi completi (segnaposto, tag, lettere dei menu), nomi dei fogli Excel e dei file validi, copie del portafoglio riconosciute in tutte le lingue, guide con la stessa struttura e le immagini nella propria lingua, nomi di aziende, fondi e fonti di notizie non toccati dalla traduzione, conteggi degli avvisi per gravità, valori dei Dati chiave dell'emittente, messaggi su più frasi con iniziali puntate (J.P. Morgan), finestra vera, Excel e PDF senza testi rimasti in italiano in ciascuna lingua; dalla 1.10.0 anche gli avvisi «Chiusura o fusione» e l'appendice delle notizie del PDF |
| test_ubs | 13 | 0 | 0 |  |
| test_ubs_collaterale | 8 | 0 | 0 |  |
| test_vaneck_catalogo | 3 | 0 | 0 |  |
| test_vanguard | 20 | 0 | 0 |  |
| test_versione_1_10_0 | 76 | 0 | 0 | 1.10.0: fonti di notizie in francese, tedesco e spagnolo (filtro ETF, frasi di servizio dei feed, firme di diritto d'autore, «Advertorial» esclusi, righe vuote prima dell'XML), parole di chiusura e fusione nelle cinque lingue con i modi di dire di borsa da non segnalare, stessa frase o titolo, letture complete del catalogo e soglia dell'80%, avvisi «Chiusura o fusione» tradotti, appendice delle notizie nel report PDF (italiano e inglese, assente senza notizie), guide aggiornate |
| test_versione_1_11_0 | 34 | 0 | 0 | 1.11.0: robots.txt prima di ogni richiesta (RFC 9309: gruppi, Allow/Disallow con * e $, regola più lunga, 4xx = nessun divieto, 5xx/429/rete = nessuna richiesta, validità), client HTTP che non chiede gli indirizzi vietati, archivio delle notizie che condivide il robots.txt letto, Lipper Alpha tolta, UBS e WisdomTree non interrogati con il motivo nell'avviso, file DWS importato e file di un altro ETF rifiutato, riconoscimento del file nella cartella Download, finestra dell'Import manuale con e senza pulsante del sito |
| test_versione_1_12_0 | 90 | 0 | 0 | 1.12.0: scelta della lingua all'apertura - quando compare (prima apertura, una volta dopo l'aggiornamento, a ogni avvio se richiesto, non dopo il riavvio chiesto da Impostazioni), lingua già selezionata, testi che cambiano con la lingua selezionata, chiusura senza conferma, casella in Impostazioni, installatore che la segna come già scelta, immagini della guida |
| test_versione_1_12_0_licenze | 49 | 0 | 0 | 1.12.0: licenze nel programma - avvisi di terzi per ogni libreria inclusa, finestra Licenze, testi accanto al programma installato, font con diritti riservati esclusi |
| test_versione_1_12_0_repository | 240 | 0 | 0 | 1.12.0: copia pubblica del progetto (PREPARA_REPOSITORY) - file esclusi, nome utente di GitHub solo nella copia, modifiche a mano messe da parte, nessun dato del PC |
| test_versione_1_12_0_schermate | 17 | 0 | 0 | 1.12.0: schermate per lo Store - quattro per lingua, dimensioni e peso ammessi, solo il portafoglio dimostrativo |
| test_versione_1_12_0_store | 46 | 0 | 0 | 1.12.0: edizione per il Microsoft Store - cartella dei dati e impostazioni proprie, salvataggi proposti in Documenti, schede e note per la certificazione nei limiti di lunghezza |
| test_versione_1_13_0 | 29 | 0 | 0 | 1.13.0: nome ImieiETF (nome visibile, eseguibile ImieiETF.exe e sue proprietà, riga di comando), nome tecnico invariato per dati, impostazioni e siti, frase sull'aiuto dell'intelligenza artificiale nella finestra Informazioni nelle cinque lingue, licenza, avvisi di terzi, autodiagnosi |
| test_versione_1_13_0_documenti | 17 | 0 | 0 | 1.13.0: README, CHANGELOG, informativa e documenti pubblici con il nome nuovo e il nome tecnico spiegato; cartella proposta da PREPARA_REPOSITORY |
| test_versione_1_13_0_guide | 35 | 0 | 0 | 1.13.0: guide nelle cinque lingue con il nome nuovo, novità della 1.13.0, icone uguali a quelle dell'installatore, cartella dei dati |
| test_versione_1_13_0_installatore | 13 | 0 | 0 | 1.13.0: installatore e flusso di GitHub con il nome nuovo, identificativo, registro e cartella dei dati invariati, eseguibile e icone col nome di prima tolti dall'aggiornamento |
| test_versione_1_13_0_store | 14 | 0 | 0 | 1.13.0: schede dello Store e istruzioni per pubblicare con il nome nuovo, nome deciso nell'indice, controllo gratuito del nome |
| test_versione_1_14_0 | 226 | 0 | 0 | 1.14.0: avviso di versione nuova (una volta al giorno, solo il numero dell'ultima versione chiesto a GitHub, non in modalità offline né nell'edizione dello Store, versione saltata, pagina aperta solo sul sito del progetto), «Segnala un problema» (menu e avvisi di guasto, testo senza importi), traduzioni, autodiagnosi |
| test_versione_1_14_0_documenti | 20 | 0 | 0 | 1.14.0: CHANGELOG, informativa sulla privacy (richiesta a GitHub), README e documenti tecnici con le novità |
| test_versione_1_14_0_guide | 39 | 0 | 0 | 1.14.0: guide nelle cinque lingue con le novità, i menu, la casella delle Impostazioni e la segnalazione pubblica |
| test_versione_1_14_0_sentinella | 59 | 0 | 0 | 1.14.0: sentinella settimanale - 2 ETF per emittente automatico, nuovo tentativo prima del guasto, segnalazioni aperte, commentate e chiuse senza doppioni, flusso con permessi minimi |
| test_versione_1_14_0_sicurezza | 127 | 0 | 0 | 1.14.0: revisione di sicurezza - testi arrivati da fuori mai mostrati come pagine web, indirizzi aperti solo se http o https, XML con entità o codifiche insolite e parti insolite dei file Excel rifiutati, portafoglio ricevuto da altri che non apre file né percorsi di rete, nessuna cartella del PC nei file esportati e salvati, azioni di GitHub fissate a una versione precisa |
| test_versione_1_14_0_store | 27 | 0 | 0 | 1.14.0: schede dello Store (novità senza l'avviso di versione nuova, che nello Store non c'è) e istruzioni sulla sentinella |
| test_versione_1_2_1 | 25 | 0 | 0 |  |
| test_versione_1_3_3_ripiego | 19 | 0 | 0 |  |
| test_versione_1_4_0 | 53 | 0 | 0 |  |
| test_versione_1_5_0 | 72 | 0 | 0 |  |
| test_versione_1_6_0 | 45 | 0 | 0 |  |
| test_versione_1_7_0_export | 14 | 0 | 0 | 1.7.0: CSV con virgola decimale e formule neutralizzate, XLSX senza formule, PDF con 60 ETF, file temporaneo del PDF, import dal broker (numeri ambigui, controvalore di mercato, costo escluso), import manuale (righe di totale), XLSX con dimensione errata |
| test_versione_1_7_0_gui | 7 | 0 | 0 | 1.7.0 con la finestra vera: pulsante Interrompi ed Esc, analisi dopo l'interruzione, simulatore che si chiude a calcolo finito, OK dell'import dal broker, grafico con barra «Altri» interrotta |
| test_versione_1_8_0 | 24 | 0 | 0 | 1.8.0: accenti veri in tutte le stringhe e nella guida, stati del catalogo delle versioni precedenti, CSV internazionale (export, catalogo, riga di comando, impostazioni), Interrompi nel simulatore (servizio e finestra vera), notizie in evidenza (ETF, emittente, ticker comuni, conteggio, lettura in sottofondo), installatore, versione a cartella; dalla 1.9.0 compilazione senza firma |
| test_weight_units | 20 | 0 | 0 |  |
| test_xtrackers_verified | 13 | 0 | 0 | dalla 1.11.0: file Xtrackers importati (replica ibrida, indice globale senza replica, «Swap» nel nome, data di esportazione con avviso), nessun download e ultimi dati conservati |

## Test falliti

- nessuno
