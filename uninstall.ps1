# ClearCut - una app de Qhero (https://qhero.net) - MIT
# Quita ClearCut de raiz en Windows, aunque la app ya no abra. / Removes ClearCut completely on Windows.
#
#   irm https://raw.githubusercontent.com/qhero256/clearcut/main/uninstall.ps1 | iex
#
# Borra el programa, su Python, los modulos de IA, los ajustes y el acceso del menu Inicio. Tus videos y proyectos no se
# tocan. Lo mismo que "Ajustes > Desinstalar" (AutoSuite/core/uninstall.py).
$ccBien = & {
    Set-StrictMode -Version 2
    $ErrorActionPreference = 'Stop'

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
    $ajustes = Join-Path $env:APPDATA 'ClearCut'
    $acceso = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\ClearCut.lnk'

    if (Abierto) { return $false }
    if (-not (@($datos, $ajustes, $acceso) | Where-Object { Test-Path -LiteralPath $_ })) {
        Di 'ClearCut no est\u00e1 instalado: no hay nada que quitar.' 'ClearCut is not installed: there is nothing to remove.'
        return $true
    }
    $suelta = -not (Test-Path -LiteralPath (Join-Path $datos 'app'))

    if (Test-Path -LiteralPath $ajustes) {      # un video que se quedo sin guardar es tuyo, no de ClearCut
        $n = 0
        foreach ($f in @(Get-ChildItem -LiteralPath $ajustes -Filter 'recuperar*.clearcut' -File)) {
            do { $n++; $g = Join-Path $env:USERPROFILE "ClearCut-sin-guardar-$n.clearcut" } while (Test-Path -LiteralPath $g)
            Copy-Item -LiteralPath $f.FullName -Destination $g
            Di "Ten\u00edas un video sin guardar. Queda en tu carpeta personal: ClearCut-sin-guardar-$n.clearcut" "You had an unsaved video. It is in your home folder: ClearCut-sin-guardar-$n.clearcut" Yellow
        }
    }

    # Las claves de IA estan en el Administrador de credenciales: se borran con el mismo Python que las guardo, antes de quitarlo.
    $py = Join-Path $datos 'venv\Scripts\python.exe'
    $lista = Join-Path $ajustes 'settings.json'
    if ((Test-Path -LiteralPath $py) -and (Test-Path -LiteralPath $lista)) {
        & $py -c @'
import contextlib, json, sys
with contextlib.suppress(Exception):
    import keyring
    for n in json.load(open(sys.argv[1], encoding='utf-8')).get('ai_keys', []):
        with contextlib.suppress(Exception):
            keyring.delete_password('ClearCut', n)
'@ $lista | Out-Null
    }
    foreach ($d in 'app', 'app.nueva', 'app.vieja', 'venv', 'packs', 'models', 'bin', 'sonidos', 'python') { Borra (Join-Path $datos $d) }
    Borra (Join-Path $datos 'instalando.lock')
    Borra $ajustes
    Borra $acceso
    if ((Test-Path -LiteralPath $datos) -and -not @(Get-ChildItem -LiteralPath $datos -Force).Count) { Remove-Item -LiteralPath $datos -Force }
    Get-ChildItem -LiteralPath ([IO.Path]::GetTempPath()) -Filter 'clearcut*' -Force | Where-Object { $_.Name -match '^clearcut[_-]' } | ForEach-Object { Borra $_.FullName }

    if (@($ajustes, $acceso, (Join-Path $datos 'app'), (Join-Path $datos 'venv'), (Join-Path $datos 'python')) | Where-Object { Test-Path -LiteralPath $_ }) {
        Di "Algo est\u00e1 en uso y no se pudo borrar. Reinicia el equipo y vuelve a ejecutar esta orden." 'Something is in use and could not be deleted. Restart the computer and run this command again.' Yellow
        return $false
    }
    Di 'ClearCut se ha quitado del todo. Tus videos y proyectos siguen donde estaban.' 'ClearCut is completely gone. Your videos and projects are where they were.' Green
    if ($suelta) { Di 'Si lo descargaste en ZIP, borra tambi\u00e9n esa carpeta.' 'If you downloaded the ZIP, delete that folder too.' }
    return $true
}
if ($PSCommandPath -and -not $ccBien) { exit 1 }
Remove-Variable ccBien
