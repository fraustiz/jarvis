# Installe Jarvis pour l'utilisateur en cours. Relançable sans risque : ce qui est déjà là est gardé.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$ici = $PSScriptRoot
$donnees = Join-Path $env:LOCALAPPDATA 'Jarvis'
$reglages = Join-Path $donnees 'reglages.json'

function Write-Etape($texte) { Write-Host "`n$texte" -ForegroundColor Cyan }
function Read-OuiNon($question) { (Read-Host "$question (o/n)") -match '^\s*[oOyY]' }
function Update-Chemin {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') + ";$HOME\.local\bin"
}
function Install-Paquet($id, $nom) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "winget est absent : installe $nom à la main, puis relance." }
    winget install --id $id --exact --source winget --accept-source-agreements --accept-package-agreements
    Update-Chemin
}
function Get-Fichier($url, $sortie, $sha256) {
    if ((Test-Path $sortie) -and (Get-FileHash $sortie).Hash -eq $sha256) { Write-Host "Déjà là : $(Split-Path $sortie -Leaf)"; return }
    $partiel = "$sortie.partiel"
    curl.exe -L --fail --retry 3 -C - -o $partiel $url
    if ($LASTEXITCODE) { throw "Téléchargement raté : $url. Relance l'installation, elle reprendra où elle s'est arrêtée." }
    if ((Get-FileHash $partiel).Hash -ne $sha256) { Remove-Item $partiel; throw "Le fichier reçu n'est pas le bon : $url" }
    Move-Item $partiel $sortie -Force
}

try {
    Set-Location $ici
    Update-Chemin
    Write-Host "Installation de Jarvis dans $ici"
    Write-Host "Garde ce dossier : Jarvis tourne depuis là."

    Write-Etape '1/5  Programmes nécessaires'
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
        if (-not (Read-OuiNon 'Installer uv, qui gère Python ?')) { throw 'uv est nécessaire.' }
        Install-Paquet 'astral-sh.uv' 'uv'
    }
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv reste introuvable : ferme cette fenêtre et relance.' }
    if (-not (Test-Path "$env:SystemRoot\System32\vcomp140.dll") -or -not (Test-Path "$env:SystemRoot\System32\msvcp140.dll")) {
        if (-not (Read-OuiNon 'Installer les bibliothèques Visual C++ de Microsoft ?')) { throw 'Elles sont nécessaires à la reconnaissance vocale.' }
        Install-Paquet 'Microsoft.VCRedist.2015+.x64' 'Visual C++ Redistributable x64'
    }
    if (-not (Test-Path "$env:SystemRoot\System32\vulkan-1.dll")) {
        throw 'Vulkan est absent : mets à jour le pilote de ta carte graphique (AMD, NVIDIA ou Intel), puis relance.'
    }
    if (-not (Get-Command claude.exe -ErrorAction SilentlyContinue)) {
        if (-not (Read-OuiNon 'Installer Claude Code ? Il faut un abonnement Claude payant')) { throw 'Claude Code est nécessaire.' }
        Install-Paquet 'Anthropic.ClaudeCode' 'Claude Code'
    }
    if (-not (Get-Command claude.exe -ErrorAction SilentlyContinue)) { throw 'Claude Code reste introuvable : ferme cette fenêtre et relance.' }

    Write-Etape '2/5  Connexion à Claude'
    $etat = ''
    try { $etat = (claude.exe auth status | Out-String | ConvertFrom-Json).loggedIn } catch {}
    if ($etat -ne $true) {
        Write-Host 'Ton navigateur va s''ouvrir : connecte-toi avec ton compte Claude.'
        claude.exe auth login
        if ($LASTEXITCODE) { throw 'Connexion à Claude non terminée.' }
    } else { Write-Host 'Déjà connecté.' }

    Write-Etape '3/5  Réglages'
    New-Item -ItemType Directory -Force $donnees | Out-Null
    if (Test-Path $reglages) { Write-Host "Réglages gardés : $reglages"; $r = Get-Content $reglages -Raw -Encoding UTF8 | ConvertFrom-Json }
    else {
        $nom = (Read-Host 'Ton prénom').Trim()
        $leger = Read-OuiNon "Version légère ? Conseillée si ta carte graphique a 4 Go ou moins : plus rapide, mais comprend un peu moins bien"
        $r = [pscustomobject]@{ nom = $nom; whisper_leger = $leger }
        [IO.File]::WriteAllText($reglages, ($r | ConvertTo-Json))
    }

    Write-Etape '4/5  Téléchargements'
    uv sync --frozen --no-dev
    if ($LASTEXITCODE) { throw 'Python : installation ratée.' }
    $hf = 'https://huggingface.co/ggerganov/whisper.cpp/resolve/main'
    Write-Host 'Reconnaissance vocale (0,6 Go)'
    Get-Fichier "$hf/ggml-large-v3-turbo-q5_0.bin" "$ici\whisper\ggml-large-v3-turbo-q5_0.bin" '394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2'
    if (-not $r.whisper_leger) {
        Write-Host 'Reconnaissance vocale précise (1,1 Go)'
        Get-Fichier "$hf/ggml-large-v3-q5_0.bin" "$ici\whisper\ggml-large-v3-q5_0.bin" 'd75795ecff3f83b5faa89d1900604ad8c780abd5739fae406de19f23ecd98ad1'
    }
    $dd = Join-Path $env:LOCALAPPDATA 'DeskDive\bin'
    if (-not (Test-Path "$dd\deskdive.exe") -and (Read-OuiNon "Installer DeskDive, pour que Jarvis voie l'écran et clique ? (facultatif)")) {
        $zip = Join-Path $env:TEMP 'deskdive-0.4.2.zip'
        Get-Fichier 'https://github.com/lymvista/DeskDive/releases/download/v0.4.2/deskdive-x86_64-pc-windows-msvc.zip' $zip '1f327ca41c5c63f5c1246e41d80a4d2813bb3d4949fbf4a8949c67f90bc01003'
        $tmp = Join-Path $env:TEMP 'deskdive-0.4.2'
        Expand-Archive $zip $tmp -Force
        New-Item -ItemType Directory -Force $dd | Out-Null
        Copy-Item (Get-ChildItem $tmp -Recurse -Filter deskdive.exe | Select-Object -First 1).FullName $dd
        Remove-Item $zip, $tmp -Recurse -Force
    }

    Write-Etape '5/5  Raccourcis'
    $python = (& "$ici\.venv\Scripts\python.exe" -c 'import sys; print(sys.base_prefix)').Trim()
    $shell = New-Object -ComObject WScript.Shell
    $menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Jarvis.lnk'
    $liens = @($menu)
    if (Read-OuiNon 'Lancer Jarvis au démarrage de Windows ?') { $liens += Join-Path ([Environment]::GetFolderPath('Startup')) 'Jarvis.lnk' }
    foreach ($l in $liens) {
        $s = $shell.CreateShortcut($l)
        $s.TargetPath = "$python\pythonw.exe"; $s.Arguments = "-s `"$ici\lancer.pyw`""; $s.WorkingDirectory = $ici
        $s.Save()
    }

    Write-Etape 'Terminé'
    if (Read-OuiNon 'Apprendre ta voix maintenant ? Conseillé, environ 4 minutes') { & "$ici\.venv\Scripts\python.exe" "$ici\apprendre.py" }
    explorer.exe $menu
    Write-Host "Jarvis démarre (environ 10 secondes). Dis « Jarvis, quelle heure est-il ? »"
    Write-Host "Son icône est près de l'horloge. Plus tard, lance-le depuis le menu Démarrer."
} catch {
    Write-Host "`nArrêt : $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
