# Primer arranque de ClearCut en Windows. Lo llama ClearCut.bat.
#
# Descarga uv (comprobando su suma) y con él un Python propio en la carpeta de
# datos del usuario: no toca el del sistema ni pide permisos de administrador.
# Guardar en UTF-8 con BOM: sin él, PowerShell 5 lee mal las tildes.
Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'    # con la barra, la descarga tarda diez veces más

$uv = '0.14.0'
$suma = '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'
$url = "https://github.com/astral-sh/uv/releases/download/$uv/uv-x86_64-pc-windows-msvc.zip"
$datos = $env:CC_DATA
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('clearcut-' + [Guid]::NewGuid().ToString('N'))

function Avisa([string]$texto) {
    Write-Host "`n  $texto`n" -ForegroundColor Yellow
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [void][Windows.Forms.MessageBox]::Show($texto, 'ClearCut', 'OK', 'Error')
    } catch { }
}

function Di([string]$es, [string]$en) { if ((Get-UICulture).TwoLetterISOLanguageName -eq 'es') { $es } else { $en } }

$turno = New-Object Threading.Mutex($false, 'Local\ClearCut-preparar')     # dos clics seguidos no lo hacen dos veces
if (-not $turno.WaitOne(0)) { exit 1 }
$fase = Di 'No se pudo descargar. Revisa la conexión a internet y vuelve a abrir ClearCut.' `
        'Could not download. Check your internet connection and open ClearCut again.'
try {
    if (-not [Environment]::Is64BitOperatingSystem) {
        $fase = Di 'ClearCut necesita un Windows de 64 bits.' `
        'ClearCut needs a 64-bit Windows.'
        throw 'x86'
    }
    [void](New-Item -ItemType Directory -Force -Path $datos, $tmp)
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072     # TLS 1.2
    $zip = Join-Path $tmp 'uv.zip'
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip
    if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $suma) {
        $fase = Di 'La descarga no coincide con la original y se ha descartado. Vuelve a intentarlo.' `
        'The download does not match the original and was discarded. Try again.'
        throw 'suma'
    }
    Expand-Archive -LiteralPath $zip -DestinationPath $tmp
    $fase = Di 'No se pudo preparar Python. Revisa la conexión y el espacio en el disco, y vuelve a abrir ClearCut.' `
        'Could not set up Python. Check your connection and disk space, and open ClearCut again.'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $datos 'python'
    $env:UV_CACHE_DIR = Join-Path $tmp 'cache'
    $env:UV_PYTHON_DOWNLOADS = 'automatic'
    $env:UV_PYTHON_INSTALL_REGISTRY = '0'       # ni una línea en el registro de Windows
    $env:UV_PYTHON_INSTALL_BIN = '0'
    $ErrorActionPreference = 'Continue'     # uv escribe avisos por stderr y PowerShell 5 los toma por fallos
    & (Join-Path $tmp 'uv.exe') venv --no-config --no-project --quiet --clear --seed --python-preference only-managed --python cpython-3.12-windows-x86_64-none (Join-Path $datos 'venv')
    if ($LASTEXITCODE -ne 0) { throw 'uv' }
    $bien = $true
} catch {
    $bien = $false
    Avisa "$fase`n`n($($_.Exception.Message))"
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
    $turno.ReleaseMutex()
}
if ($bien) { exit 0 } else { exit 1 }
