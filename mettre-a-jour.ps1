# Met Jarvis à jour depuis GitHub. Réglages, voix apprise et modèles vocaux sont gardés.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ici = $PSScriptRoot
$depot = 'fraustiz/jarvis'
$marque = Join-Path $ici '.version'
$tmp = Join-Path $env:TEMP "jarvis-maj-$PID"
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Jarvis.lnk'

try {
    if (Test-Path "$ici\.git") { throw 'Ce dossier est un dépôt git : utilise « git pull », puis « uv sync ».' }
    $env:Path += ";$([Environment]::GetEnvironmentVariable('Path', 'User'));$HOME\.local\bin"
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv est introuvable : lance installer.cmd.' }

    Write-Host 'Recherche d''une nouvelle version…'
    $c = Invoke-RestMethod "https://api.github.com/repos/$depot/commits/main" -Headers @{ 'User-Agent' = 'jarvis' }
    if ($c.sha -notmatch '^[0-9a-f]{40}$') { throw 'Réponse de GitHub inattendue.' }
    if ((Test-Path $marque) -and (Get-Content $marque -Raw).Trim() -eq $c.sha) { Write-Host 'Jarvis est déjà à jour.' -ForegroundColor Green; exit 0 }
    Write-Host "Nouvelle version : $(($c.commit.message -split "`n")[0])"
    if ((Read-Host 'Installer ? (o/n)') -notmatch '^\s*[oOyY]') { Write-Host 'Rien n''a été changé.'; exit 0 }

    # Tout est téléchargé et vérifié avant de toucher à l'installation
    New-Item -ItemType Directory $tmp | Out-Null
    curl.exe -L --fail --silent --show-error --retry 3 -o "$tmp\jarvis.zip" "https://github.com/$depot/archive/$($c.sha).zip"
    if ($LASTEXITCODE) { throw 'Téléchargement raté. Rien n''a été changé.' }
    Expand-Archive "$tmp\jarvis.zip" "$tmp\neuf"
    $neuf = "$tmp\neuf\jarvis-$($c.sha)"
    foreach ($f in 'jarvis.py', 'lancer.pyw', 'uv.lock', 'whisper\whisper-server.exe') {
        if (-not (Test-Path "$neuf\$f")) { throw "Version incomplète ($f manque). Rien n'a été changé." }
    }

    $marche = @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -and $_.CommandLine.Contains("$ici\lancer.pyw") })
    foreach ($p in $marche) { Stop-Process -Id $p.ProcessId -Force }  # Whisper s'arrête avec lui
    if ($marche) { Write-Host 'Jarvis est arrêté pendant la mise à jour.'; Start-Sleep 3 }

    Remove-Item $marque -ErrorAction SilentlyContinue  # si la copie est coupée, la prochaine fois recommence
    Copy-Item "$neuf\*" $ici -Recurse -Force
    Push-Location $ici
    uv sync --frozen --no-dev
    $code = $LASTEXITCODE
    Pop-Location
    if ($code) { throw 'Les bibliothèques Python n''ont pas pu être mises à jour. Relance la mise à jour.' }
    [IO.File]::WriteAllText($marque, $c.sha)
    Write-Host 'Jarvis est à jour.' -ForegroundColor Green

    if ($marche -and (Test-Path $menu) -and (New-Object -ComObject WScript.Shell).CreateShortcut($menu).Arguments.Contains($ici)) {
        explorer.exe $menu
        Write-Host 'Il redémarre (environ 10 secondes).'
    } else { Write-Host 'Lance-le depuis le menu Démarrer.' }
} catch {
    Write-Host "`nArrêt : $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
}
