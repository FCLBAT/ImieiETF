; ======================================================================
;  Installatore di ImieiETF (dalla 1.8.0) - Inno Setup 6
;
;  Installa la versione "a cartella" del programma (si avvia più in fretta
;  dell'eseguibile a file unico, perché non si scompatta a ogni avvio), con:
;    * icona nel menu Start (programma e guida), icona sul desktop a scelta;
;    * disinstallazione da Impostazioni > App > App installate;
;    * nessun diritto di amministratore: per default si installa solo per
;      l'utente corrente in %LOCALAPPDATA%\Programs (si può scegliere "per
;      tutti gli utenti" nella prima finestra, con i diritti di amministratore).
;  Dalla 1.9.0 l'installatore è in cinque lingue (italiano, inglese, francese,
;  tedesco, spagnolo): chiede la lingua all'inizio (proposta quella di Windows),
;  la usa per il collegamento alla guida e la passa al programma, solo a un
;  utente nuovo: chi aggiorna da una versione precedente resta in italiano (come
;  il programma, vedi app/i18n) e chi l'ha già scelta nelle Impostazioni la tiene.
;  Dalla 1.12.0 il programma chiede la lingua alla prima apertura: a un utente
;  nuovo l'installatore scrive anche che l'ha già scelta qui (lingua_chiesta),
;  così non gli viene chiesta due volte. A chi aggiorna non scrive nulla: la
;  chiede il programma, una volta sola.
;  Dalla 1.12.0 installa anche le licenze accanto al programma (LICENSE.txt,
;  THIRD_PARTY_NOTICES.txt e cartella "licenze"): sono le stesse che si leggono
;  da Aiuto > Informazioni sul programma > Licenze.
;  Dalla 1.13.0 il programma si chiama ImieiETF (prima si chiamava ETF Portfolio
;  Analyzer): cambiano il nome visibile, l'eseguibile (ImieiETF.exe), il file di
;  installazione (ImieiETF_Setup_<versione>.exe) e la cartella delle installazioni
;  nuove (...\Programs\ImieiETF). NON cambia il nome tecnico ETFPortfolioAnalyzer
;  (APP_NAME in app/config.py): cartella dei dati, chiave del registro e AppId
;  restano quelli di prima, così chi aggiorna non perde nulla. Per chi aggiorna da
;  una versione con il nome di prima vedi [Setup] e [InstallDelete].
;  I dati (portafogli, dati scaricati, impostazioni) NON stanno nel programma:
;  restano in %LOCALAPPDATA%\ETFPortfolioAnalyzer (il nome tecnico, vedi sopra),
;  condivisi con la versione portatile. Alla disinstallazione il programma chiede
;  se cancellarli (risposta predefinita: no).
;
;  Si compila con COMPILA_SU_QUESTO_PC.bat o build.bat (tramite
;  tools\crea_installatore.bat), che passano:
;    /DAppVer=1.13.0                      versione (da app/config.py)
;    /DSorgente=<cartella>                la build "a cartella" di PyInstaller
;    /DUscita=<cartella>                  dove scrivere il file di installazione
; ======================================================================

#ifndef AppVer
  #define AppVer "1.13.0"
#endif
#ifndef Sorgente
  #define Sorgente "..\dist_cartella\ImieiETF"
#endif
#ifndef Uscita
  #define Uscita "..\dist"
#endif
; Nome visibile: deve restare uguale a NOME_PROGRAMMA di app/config.py (lo controllano
; i test); dalla 1.13.0 è anche il nome dell'eseguibile (build.spec). Il nome tecnico
; ETFPortfolioAnalyzer (cartella dei dati, registro) invece non cambia: vedi [Registry]
; e [Code].
#define AppNome "ImieiETF"
#define AppExe "ImieiETF.exe"
#define Guide "{app}\_internal\resources\guida"

[Setup]
; Identificativo fisso: una versione nuova si installa sopra la precedente, anche
; sopra una versione con il nome di prima (ETF Portfolio Analyzer, fino alla 1.12.0).
; Non va mai cambiato.
; Chi aggiorna: UsePreviousAppDir (predefinito: yes, non impostarlo a no) tiene la
; cartella dell'installazione precedente, anche se porta il nome di prima;
; UsePreviousTasks (predefinito: yes) ripropone le scelte di allora, così le icone si
; ricreano con il nome nuovo, quella sul desktop compresa se era stata scelta. Le
; vecchie icone e il vecchio eseguibile li toglie [InstallDelete]. Le installazioni
; nuove vanno in {autopf}\ImieiETF (per un solo utente: %LOCALAPPDATA%\Programs\ImieiETF).
AppId={{8C1F2B7E-5A4D-4F3B-9E2A-6D1C0B7A9E41}
AppName={#AppNome}
AppVersion={#AppVer}
AppVerName={#AppNome} {#AppVer}
AppPublisher={#AppNome}
DefaultDirName={autopf}\{#AppNome}
DefaultGroupName={#AppNome}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir={#Uscita}
OutputBaseFilename=ImieiETF_Setup_{#AppVer}
SetupIconFile=..\resources\app.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppNome} {#AppVer}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Chiude il programma aperto prima di sostituirne i file
CloseApplications=yes
RestartApplications=no
; Dalla 1.9.0: si sceglie la lingua (proposta quella dell'interfaccia di Windows)
ShowLanguageDialog=yes
LanguageDetectionMethod=uilanguage
UsePreviousLanguage=no
VersionInfoVersion={#AppVer}.0
VersionInfoProductName={#AppNome}
VersionInfoProductVersion={#AppVer}
VersionInfoDescription={#AppNome} Setup
VersionInfoCompany={#AppNome}

[Languages]
; Il nome di ogni lingua è il codice che usa il programma (vedi [Registry]).
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Messages]
it.WelcomeLabel2=Verrà installato [name/ver] nel computer.%n%nIl programma analizza un portafoglio di ETF UCITS guardando dentro i fondi (look-through), con i dati pubblicati dagli emittenti.%n%nPortafogli e dati già salvati da una versione precedente o dalla versione portatile restano dove sono e vengono usati anche da questa.
en.WelcomeLabel2=This will install [name/ver] on your computer.%n%nThe program analyses a portfolio of UCITS ETFs by looking inside the funds (look-through), using the data published by the issuers.%n%nPortfolios and data already saved by a previous version or by the portable version stay where they are and are used by this one too.
fr.WelcomeLabel2=Cet assistant va installer [name/ver] sur votre ordinateur.%n%nLe programme analyse un portefeuille d'ETF UCITS en regardant à l'intérieur des fonds (look-through), avec les données publiées par les émetteurs.%n%nLes portefeuilles et les données déjà enregistrés par une version précédente ou par la version portable restent à leur place et sont aussi utilisés par celle-ci.
de.WelcomeLabel2=Dieser Assistent installiert [name/ver] auf Ihrem Computer.%n%nDas Programm analysiert ein Portfolio aus UCITS-ETFs, indem es in die Fonds hineinschaut (Look-through), mit den von den Emittenten veröffentlichten Daten.%n%nPortfolios und Daten, die eine frühere Version oder die portable Version bereits gespeichert hat, bleiben, wo sie sind, und werden auch von dieser Version verwendet.
es.WelcomeLabel2=Se instalará [name/ver] en tu equipo.%n%nEl programa analiza una cartera de ETF UCITS mirando dentro de los fondos (look-through), con los datos publicados por los emisores.%n%nLas carteras y los datos ya guardados por una versión anterior o por la versión portátil se quedan donde están y también los usa esta versión.

[CustomMessages]
it.IconaDesktop=Crea un'icona sul desktop
en.IconaDesktop=Create a desktop shortcut
fr.IconaDesktop=Créer une icône sur le Bureau
de.IconaDesktop=Desktop-Verknüpfung erstellen
es.IconaDesktop=Crear un acceso directo en el escritorio
it.IconeAggiuntive=Icone aggiuntive:
en.IconeAggiuntive=Additional shortcuts:
fr.IconeAggiuntive=Icônes supplémentaires :
de.IconeAggiuntive=Zusätzliche Verknüpfungen:
es.IconeAggiuntive=Accesos directos adicionales:
it.Commento=Analisi look-through di portafogli di ETF UCITS
en.Commento=Look-through analysis of UCITS ETF portfolios
fr.Commento=Analyse look-through de portefeuilles d'ETF UCITS
de.Commento=Look-through-Analyse von UCITS-ETF-Portfolios
es.Commento=Análisis look-through de carteras de ETF UCITS
it.NomeGuida=Guida
en.NomeGuida=Guide
fr.NomeGuida=Guide
de.NomeGuida=Handbuch
es.NomeGuida=Guía
it.CommentoGuida=Guida all'uso (si apre con il browser)
en.CommentoGuida=User guide (opens in the browser)
fr.CommentoGuida=Guide d'utilisation (s'ouvre dans le navigateur)
de.CommentoGuida=Benutzerhandbuch (öffnet sich im Browser)
es.CommentoGuida=Guía de uso (se abre en el navegador)
it.Avvia=Avvia %1
en.Avvia=Launch %1
fr.Avvia=Lancer %1
de.Avvia=%1 starten
es.Avvia=Iniciar %1
it.CancellaDati=Vuoi cancellare anche i dati del programma?%n%nPortafogli salvati, dati scaricati, notizie, esportazioni e report nella cartella:%n%1%n%nScegli No per conservarli: servono se reinstalli il programma o se usi la versione portatile.
en.CancellaDati=Do you also want to delete the program's data?%n%nSaved portfolios, downloaded data, news, exports and reports in the folder:%n%1%n%nChoose No to keep them: they are needed if you reinstall the program or use the portable version.
fr.CancellaDati=Voulez-vous aussi supprimer les données du programme ?%n%nPortefeuilles enregistrés, données téléchargées, actualités, exportations et rapports dans le dossier :%n%1%n%nChoisissez Non pour les conserver : ils servent si vous réinstallez le programme ou si vous utilisez la version portable.
de.CancellaDati=Möchten Sie auch die Daten des Programms löschen?%n%nGespeicherte Portfolios, heruntergeladene Daten, Nachrichten, Exporte und Berichte im Ordner:%n%1%n%nWählen Sie Nein, um sie zu behalten: Sie werden benötigt, wenn Sie das Programm neu installieren oder die portable Version verwenden.
es.CancellaDati=¿Quieres borrar también los datos del programa?%n%nCarteras guardadas, datos descargados, noticias, exportaciones e informes en la carpeta:%n%1%n%nElige No para conservarlos: se necesitan si vuelves a instalar el programa o si usas la versión portátil.

[Tasks]
Name: "desktopicon"; Description: "{cm:IconaDesktop}"; GroupDescription: "{cm:IconeAggiuntive}"; Flags: unchecked

[InstallDelete]
; Aggiornamento: via i file della versione precedente (librerie non più usate)
Type: filesandordirs; Name: "{app}\_internal"
; (1.12.0) e le licenze di librerie che la versione nuova non contiene più
Type: filesandordirs; Name: "{app}\licenze"
; e i collegamenti alla guida di una lingua scelta in un'installazione precedente
; (solo «ImieiETF - <guida>.lnk»: l'icona del programma, «ImieiETF.lnk», non ha « - »)
Type: files; Name: "{autoprograms}\{#AppNome} - *.lnk"
; Dalla 1.13.0: chi aggiorna da una versione con il nome di prima (ETF Portfolio
; Analyzer, fino alla 1.12.0). Il vecchio eseguibile resterebbe nella cartella del
; programma accanto a ImieiETF.exe, e le vecchie icone (programma e guida nel menu
; Start, desktop) resterebbero accanto a quelle nuove, con il nome di prima (quella
; del programma porterebbe a un eseguibile che non c'è più). Si tolgono qui, prima
; di copiare i file e di creare le icone con il nome nuovo. I nomi sono scritti per
; esteso: non devono seguire AppNome. Portafogli, dati e impostazioni non stanno
; nella cartella del programma: restano e si usano subito.
Type: files; Name: "{app}\ETFPortfolioAnalyzer.exe"
Type: files; Name: "{autoprograms}\ETF Portfolio Analyzer.lnk"
Type: files; Name: "{autoprograms}\ETF Portfolio Analyzer - *.lnk"
Type: files; Name: "{autodesktop}\ETF Portfolio Analyzer.lnk"

[Files]
Source: "{#Sorgente}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Dalla 1.12.0: le licenze anche accanto al programma, dove si trovano senza
; aprirlo. La cartella "licenze" è quella che build.spec mette nel programma,
; con i testi di tutte le librerie incluse: se manca, la compilazione si ferma.
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Sorgente}\_internal\licenze\*"; DestDir: "{app}\licenze"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppNome}"; Filename: "{app}\{#AppExe}"; Comment: "{cm:Commento}"
Name: "{autoprograms}\{#AppNome} - {cm:NomeGuida}"; Filename: "{#Guide}\guida.html"; Comment: "{cm:CommentoGuida}"; Languages: it
Name: "{autoprograms}\{#AppNome} - {cm:NomeGuida}"; Filename: "{#Guide}\guida_en.html"; Comment: "{cm:CommentoGuida}"; Languages: en
Name: "{autoprograms}\{#AppNome} - {cm:NomeGuida}"; Filename: "{#Guide}\guida_fr.html"; Comment: "{cm:CommentoGuida}"; Languages: fr
Name: "{autoprograms}\{#AppNome} - {cm:NomeGuida}"; Filename: "{#Guide}\guida_de.html"; Comment: "{cm:CommentoGuida}"; Languages: de
Name: "{autoprograms}\{#AppNome} - {cm:NomeGuida}"; Filename: "{#Guide}\guida_es.html"; Comment: "{cm:CommentoGuida}"; Languages: es
Name: "{autodesktop}\{#AppNome}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
; Dalla 1.9.0: la lingua scelta qui diventa quella del programma, ma solo per un
; utente nuovo (nessuna impostazione salvata, vedi UtenteNuovo): chi aggiorna da
; una versione precedente resta in italiano, chi l'ha già scelta la tiene.
Root: HKCU; Subkey: "Software\ETFPortfolioAnalyzer\ETFPortfolioAnalyzer\interfaccia"; ValueType: string; ValueName: "lingua"; ValueData: "{language}"; Flags: createvalueifdoesntexist; Check: UtenteNuovo
; Dalla 1.12.0: la lingua è già stata scelta qui, il programma non la richiede
; alla prima apertura (app/i18n: interfaccia/lingua_chiesta). Stesse condizioni
; della riga sopra: solo a un utente nuovo e solo se il valore non c'è.
Root: HKCU; Subkey: "Software\ETFPortfolioAnalyzer\ETFPortfolioAnalyzer\interfaccia"; ValueType: string; ValueName: "lingua_chiesta"; ValueData: "true"; Flags: createvalueifdoesntexist; Check: UtenteNuovo

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:Avvia,{#AppNome}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Code]
{ Dalla 1.9.0: nessuna impostazione salvata da una versione precedente.
  Dalla 1.12.0 si guarda una volta sola, all'avvio dell'installatore: le righe
  di [Registry] chiamano UtenteNuovo una alla volta e la prima, creando la
  chiave, farebbe sembrare "non nuovo" l'utente alla seconda. }
var
  UtenteNuovoAllAvvio: Boolean;

function InitializeSetup: Boolean;
begin
  UtenteNuovoAllAvvio := not RegKeyExists(HKCU, 'Software\ETFPortfolioAnalyzer\ETFPortfolioAnalyzer');
  Result := True;
end;

function UtenteNuovo: Boolean;
begin
  Result := UtenteNuovoAllAvvio;
end;

{ Alla fine della disinstallazione: cancellare anche i dati? Predefinito NO,
  perché servono alla versione portatile e a una reinstallazione. }
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Dati: String;
begin
  if CurUninstallStep <> usPostUninstall then
    exit;
  Dati := ExpandConstant('{localappdata}\ETFPortfolioAnalyzer');
  if UninstallSilent or not DirExists(Dati) then
    exit;
  if MsgBox(FmtMessage(CustomMessage('CancellaDati'), [Dati]),
            mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
  begin
    DelTree(Dati, True, True, True);
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\ETFPortfolioAnalyzer');
  end;
end;
