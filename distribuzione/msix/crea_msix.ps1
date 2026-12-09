<#
.SYNOPSIS
  Crea il pacchetto MSIX di ImieiETF da inviare al Microsoft Store.

.DESCRIPTION
  Parte dalla versione "a cartella" del programma (quella dell'installatore,
  ETFPA_BUILD_CARTELLA=1 in build.spec), aggiunge i loghi e il manifest compilato
  con i dati di Partner Center e crea il pacchetto con MakeAppx (Windows SDK,
  gia' presente sulle macchine windows-latest di GitHub). Accanto al pacchetto
  mette StoreIcon300.png, l'icona da caricare a mano nella scheda dello Store
  (Store listings > Store logos > 1:1 App tile icon): non fa parte del pacchetto.

  Il pacchetto e' uno solo e chiede soltanto la capacita' "runFullTrust": il
  programma riconosce da solo di essere un'app dello Store e tiene dati e
  impostazioni separati da quelli della versione classica.

  Dalla 1.13.0 il programma si chiama ImieiETF: la cartella di partenza deve
  contenere ImieiETF.exe e il pacchetto si chiama ImieiETF_<versione>_x64.msix.

  Il pacchetto NON va firmato: lo firma Microsoft quando lo pubblica nello Store.
  Per provarlo sul proprio PC prima dell'invio: Modalita' sviluppatore di Windows
  attiva, questo script con -SoloLayout, poi
  Add-AppxPackage -Register <cartella indicata dallo script>\AppxManifest.xml

.EXAMPLE
  ./distribuzione/msix/crea_msix.ps1 -Cartella cartella/ImieiETF -Versione 1.13.0 `
      -IdentityName 12345Nome.ImieiETF -Publisher "CN=XXXXXXXX-XXXX-XXXX-XXXX-XXXXXXXXXXXX" `
      -PublisherDisplayName "Nome editore" -Uscita msix

.EXAMPLE
  # Solo la cartella del pacchetto, senza MakeAppx (per controllarla o registrarla)
  ./distribuzione/msix/crea_msix.ps1 ... -SoloLayout
#>
param(
    [Parameter(Mandatory = $true)] [string] $Cartella,
    [Parameter(Mandatory = $true)] [string] $Versione,
    [Parameter(Mandatory = $true)] [string] $IdentityName,
    [Parameter(Mandatory = $true)] [string] $Publisher,
    [Parameter(Mandatory = $true)] [string] $PublisherDisplayName,
    [string] $DisplayName = "ImieiETF",
    [string] $Uscita = "msix",
    [string] $Python = "python",
    # Prepara la cartella del pacchetto e si ferma prima di MakeAppx.
    [switch] $SoloLayout
)

$ErrorActionPreference = 'Stop'
$qui = $PSScriptRoot
$radice = (Resolve-Path (Join-Path $qui '..\..')).Path
$icona = Join-Path $radice 'resources\app.ico'

# --- controlli -------------------------------------------------------------------
if ($Versione -notmatch '^\d+\.\d+\.\d+$') {
    throw "Versione '$Versione' non valida: serve x.y.z (per esempio 1.13.0)"
}
# Lo Store vuole 4 numeri con l'ultimo a 0 (lo riserva a se').
$versione4 = "$Versione.0"
if ($Publisher -notmatch '^CN=') {
    throw "Publisher deve essere il valore 'CN=...' di Partner Center (Product management > Product identity)"
}
$exe = Join-Path $Cartella 'ImieiETF.exe'
if (-not (Test-Path $exe)) {
    throw "Programma non trovato: $exe (serve la versione a cartella, ETFPA_BUILD_CARTELLA=1)"
}

# --- cartella del pacchetto --------------------------------------------------------
$layout = Join-Path ([IO.Path]::GetTempPath()) ("etfpa-msix-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $layout | Out-Null
Copy-Item -Path (Join-Path $Cartella '*') -Destination $layout -Recurse

Write-Host "Loghi:"
& $Python (Join-Path $qui 'crea_loghi.py') $icona (Join-Path $layout 'Assets')
if ($LASTEXITCODE -ne 0) { throw "Loghi non creati" }

function ConvertTo-TestoXml([string] $testo) { [Security.SecurityElement]::Escape($testo) }

$manifest = [IO.File]::ReadAllText((Join-Path $qui 'AppxManifest.xml'), [Text.Encoding]::UTF8)
# i commenti del modello servono a chi lo legge qui, non nel pacchetto
$manifest = [regex]::Replace($manifest, '(?s)<!--.*?-->\r?\n?', '')
$valori = [ordered]@{
    '{{IDENTITY_NAME}}'          = $IdentityName
    '{{PUBLISHER_DISPLAY_NAME}}' = $PublisherDisplayName
    '{{PUBLISHER}}'              = $Publisher
    '{{VERSIONE}}'               = $versione4
    '{{DISPLAY_NAME}}'           = $DisplayName
}
foreach ($chiave in $valori.Keys) {
    $manifest = $manifest.Replace($chiave, (ConvertTo-TestoXml $valori[$chiave]))
}
if ($manifest -match '\{\{[A-Z_]+\}\}') { throw "Segnaposto non compilato nel manifest: $($Matches[0])" }
[xml] $manifest | Out-Null      # deve essere XML valido
[IO.File]::WriteAllText((Join-Path $layout 'AppxManifest.xml'), $manifest, (New-Object Text.UTF8Encoding $false))

if ($SoloLayout) {
    Write-Host "Cartella del pacchetto pronta (MakeAppx non eseguito): $layout"
    return
}

# --- icona per la scheda dello Store (fuori dal pacchetto) -------------------------
New-Item -ItemType Directory -Force -Path $Uscita | Out-Null
$uscitaVera = (Resolve-Path $Uscita).Path
Write-Host "Icona per la scheda dello Store:"
& $Python (Join-Path $qui 'crea_loghi.py') --scheda $icona $uscitaVera
if ($LASTEXITCODE -ne 0) { throw "Icona per la scheda dello Store non creata" }

# --- MakeAppx (Windows SDK) -------------------------------------------------------
$makeappx = (Get-Command makeappx.exe -ErrorAction SilentlyContinue).Source
if (-not $makeappx) {
    $kit = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
    $makeappx = Get-ChildItem -Path $kit -Filter makeappx.exe -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.Directory.Name -eq 'x64' } |
        Sort-Object { $_.FullName } -Descending |
        Select-Object -First 1 -ExpandProperty FullName
}
if (-not $makeappx) {
    throw "MakeAppx non trovato: installa il Windows SDK (gratuito) o usa il flusso di GitHub"
}

$pacchetto = Join-Path $uscitaVera "ImieiETF_${Versione}_x64.msix"
& $makeappx pack /o /h SHA256 /d $layout /p $pacchetto
if ($LASTEXITCODE -ne 0) { throw "MakeAppx non riuscito" }
Remove-Item -Recurse -Force $layout
Write-Host "FATTO: $pacchetto"
