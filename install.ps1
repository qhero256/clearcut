# ClearCut - una app de Qhero (https://qhero.net) - MIT
# Instala ClearCut o lo pone al dia en Windows 10 y 11. / Installs ClearCut or updates it on Windows 10 and 11.
#
#   irm https://raw.githubusercontent.com/qhero256/clearcut/main/install.ps1 | iex
#
# Baja la version publicada por https, comprueba su suma y la deja en la carpeta de datos de tu usuario. No pide permisos
# de administrador. Todo corre dentro de un bloque: no cambia nada de tu ventana de PowerShell ni la cierra.
$ccBien = & {
    Set-StrictMode -Version 2
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'    # con la barra, la descarga tarda diez veces mas

    $version = '5.1.1'
    $suma = '2239dd649ad3920c283cf0880cd71d218eb3b5f3881d6e8fe3df1a6d7c33371e'
    $url = "https://github.com/qhero256/clearcut/releases/download/v$version/ClearCut-$version.zip"

    function Di([string]$es, [string]$en, [string]$color = 'Cyan') {      # este archivo va sin tildes (\u00f3): asi lo leen igual todos los PowerShell
        $x = if ((Get-UICulture).TwoLetterISOLanguageName -eq 'es') { $es } else { $en }
        Write-Host ("`n  " + [regex]::Unescape($x)) -ForegroundColor $color
    }
    function Abierto {
        $py = @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" | Where-Object {
            $_.ExecutablePath -and $_.ExecutablePath.StartsWith("$datos\", [StringComparison]::OrdinalIgnoreCase) })
        if ($py.Count) { Di 'ClearCut est\u00e1 abierto: ci\u00e9rralo y vuelve a ejecutar esta orden.' 'ClearCut is open: close it and run this command again.' Yellow }
        return [bool]$py.Count
    }
    function Borra([string]$que) {      # rmdir entiende los enlaces de carpetas de Python; la ruta va como variable, no dentro de la orden
        if (-not (Test-Path -LiteralPath $que)) { return }
        $env:CC_BORRA = $que
        if (Test-Path -LiteralPath $que -PathType Container) { & "$env:SystemRoot\System32\cmd.exe" /d /c 'rmdir /s /q "%CC_BORRA%"' 2>&1 | Out-Null }
        else { Remove-Item -LiteralPath $que -Force -ErrorAction SilentlyContinue }
        Remove-Item Env:\CC_BORRA
    }
    $datos = if ($env:CLEARCUT_DATA) { $env:CLEARCUT_DATA } else { Join-Path $env:LOCALAPPDATA 'ClearCut' }
    $app = Join-Path $datos 'app'
    $tmp = Join-Path ([IO.Path]::GetTempPath()) ('clearcut_' + [Guid]::NewGuid().ToString('N'))
    $antes = $env:CC_DATA

    if (Abierto) { return $false }
    try {
        [void](New-Item -ItemType Directory -Force -Path $datos, $tmp)
        $zip = Join-Path $tmp 'c.zip'
        if ($env:CLEARCUT_SOURCE) {             # un archivo que ya esta en este equipo: pruebas, o un PC sin internet
            Copy-Item -LiteralPath $env:CLEARCUT_SOURCE -Destination $zip
        } else {
            Di "Descargando ClearCut $version..." "Downloading ClearCut $version..."
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072     # TLS 1.2
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $zip
            if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash -ne $suma) { throw 'La descarga no coincide con la original / The download does not match the original' }
        }
        Borra "$app.nueva"; Borra "$app.vieja"
        Expand-Archive -LiteralPath $zip -DestinationPath "$app.nueva"      # en el mismo disco: PowerShell no mueve carpetas de uno a otro
        $nueva = Join-Path "$app.nueva" 'ClearCut'
        if (-not (Test-Path -LiteralPath (Join-Path $nueva 'AutoSuite\main.py'))) { throw 'ZIP' }
        if (Test-Path -LiteralPath $app) { Move-Item -LiteralPath $app -Destination "$app.vieja" }
        try { Move-Item -LiteralPath $nueva -Destination $app }
        catch {
            if (Test-Path -LiteralPath "$app.vieja") { Move-Item -LiteralPath "$app.vieja" -Destination $app }
            throw
        }
        Borra "$app.vieja"; Borra "$app.nueva"

        if (-not (Test-Path -LiteralPath (Join-Path $datos 'venv'))) {
            Di 'Preparando los componentes: son unos 300 MB y solo se bajan la primera vez.' 'Setting up its components: about 300 MB, downloaded only the first time.'
        }
        $env:CC_DATA = $datos
        $py = Join-Path $datos 'venv\Scripts\python.exe'
        $ErrorActionPreference = 'Continue'     # PowerShell 5 toma por fallo cualquier aviso de un programa
        $sirve = $false
        if (Test-Path -LiteralPath $py) { & $py -c 'pass' 2>&1 | Out-Null; $sirve = $LASTEXITCODE -eq 0 }
        if (-not $sirve) {
            & "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $app 'AutoSuite\core\preparar.ps1') | Out-Host
            if ($LASTEXITCODE -ne 0) { throw 'Python' }
        }
        & $py (Join-Path $app 'AutoSuite\main.py') --comprobar | Out-Host
        if ($LASTEXITCODE -ne 0) { throw 'pip' }
        Di 'Listo. Busca ClearCut en el men\u00fa Inicio.' 'Done. Look for ClearCut in the Start menu.' Green
        if (-not $env:CLEARCUT_SOURCE) { Start-Process -FilePath (Join-Path $datos 'venv\Scripts\pythonw.exe') -ArgumentList ('"' + (Join-Path $app 'AutoSuite\main.py') + '"') }
        return $true
    } catch {
        Di 'No se pudo terminar. Revisa la conexi\u00f3n a internet y el espacio en el disco, y vuelve a ejecutar esta orden.' 'It could not finish. Check your internet connection and free disk space, and run this command again.' Yellow
        Write-Host "  ($($_.Exception.Message))"
        return $false
    } finally {
        $env:CC_DATA = $antes
        Borra $tmp
    }
}
if ($PSCommandPath -and -not $ccBien) { exit 1 }    # guardado en un archivo: que quien lo llame sepa que fallo
Remove-Variable ccBien
