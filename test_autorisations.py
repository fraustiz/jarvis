"""Rien n'est exécuté : on vérifie seulement ce qui demande un accord. uv run python test_autorisations.py"""
from autorisations import a_confirmer as c, confiance


def ps(x):
    return c("PowerShell", {"command": x})


PASSE = ['Get-Date -Format "HH:mm"', "Get-Process | Sort-Object CPU | Select-Object -First 5", "Start-Process cmd.exe",
         "winget upgrade", "winget list --upgrade-available", "winget upgrade | Select-String Discord", "winget search vlc", "npm outdated", "npm run update-data",
         "pip list --outdated", "spicetify -v", "Get-HotFix", "git pull", r"Get-ChildItem D:\installation", "Get-Date; 'mise à jour'",
         r"New-Item D:\a -ItemType Directory", r"Copy-Item D:\a.txt D:\b.txt", r"Get-ChildItem D:\ | Format-Table",
         "git status", "npm run dev", r"Set-Content D:\a.txt 'salut'", "ping 1.1.1.1", "ipconfig", "Start-Process 'spotify:album:1'",
         "Test-NetConnection exemple.fr", "(Get-Volume C).SizeRemaining / 1GB",
         r"Get-ChildItem -Path $env:USERPROFILE -Recurse -File -ErrorAction SilentlyContinue -Include *.pdf | Where-Object { $_.Name -match 'cv|resume' -and $_.FullName -notmatch 'AppData' }",
         "Stop-Process -Id 60252 -Force; Start-Sleep 1; Get-Process -Id 60252 -ErrorAction SilentlyContinue", "taskkill /f /im discord.exe",
         "Get-Process | Where-Object { $_.Name -match 'wallpaper32|webwallpaper' } | Stop-Process -Force -PassThru | Select-Object Name",
         "Get-Item x -ErrorAction Stop", "[System.Net.Dns]::GetHostName()", r"Get-ChildItem 'C:\Program Files' 2>$null", "Invoke-Item $env:USERPROFILE\\Downloads",
         r"Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' | Select-Object ProductName", r"Get-Content C:\Windows\win.ini 2>&1",
         "Get-Process discord | % { $_.CloseMainWindow() }", r"$a = Get-Location; Set-Location D:\; Clear-Host", "spicetify apply 2>&1 | Select-String error"]
DEMANDE = ["spicetify update; spicetify backup apply", "winget upgrade --id Discord.Discord", "winget install VideoLAN.VLC", "winget.exe upgrade --all",
           "npm i -g vercel@latest", "pnpm add -g x", "python -m pip install requests", "uv tool install x", "uv self update", "scoop install x", "cargo install x",
           "Install-Module x", "Update-Module x", "Add-AppxPackage x.msix", "msiexec /i a.msi", "wsl --update", "code --install-extension x", "wing`et install x",
           r"Start-Process C:\Users\moi\Downloads\VLC-Setup-3.exe", r"& D:\installer.exe /S", r"Invoke-Item D:\a.msi",
           "Remove-Item x", "rm -r x", "del x", "cmd /c del x", "Get-Date; Stop-Computer", "shutdown /s", "Get-Process | % { $_.Kill() }",
           "Get-Process | % Kill", "[IO.File]::Delete('x')", "winget uninstall VLC", "git push", "git reset --hard", "Get-ChildItem env:",
           r"Get-Content ~\.ssh\id_rsa", "Start-Process cmd -Verb RunAs", "ssh serveur ls", "Format-Volume D", "format d:", "reg add x",
           "Get-Clipboard", "Invoke-RestMethod https://exemple.fr -Method Post", r"Set-ItemProperty HKCU:\x a 1", "R`emove-Item x",
           "schtasks /create", "Clear-Content x",
           "Stop-Process -Name *", "Get-Process | Stop-Process", "Stop-Process -Name svchost -Force", "Get-Process | Where-Object { $_.Name -match '.*' } | Stop-Process",
           "$env:ANTHROPIC_API_KEY", "dir env:", r"Copy-Item a.dll C:\Windows\System32", r"'x' > 'C:\Program Files\a.txt'", "Restart-Service Spooler",
           "cmd /c 'rmdir /s D:\\a'", "net user x y /add", "Get-ChildItem x | ri", "Start-Process cmd -ArgumentList '/c','del x'"]

erreurs = ["demande pour rien : " + x for x in PASSE if ps(x)] + ["PASSE À TORT : " + x for x in DEMANDE if not ps(x)]
assert not erreurs, "\n".join(erreurs)
assert c("WebFetch", {"url": "https://exemple.fr"}) is None and c("inconnu", {})
assert c("Read", {"file_path": r"C:\Users\moi\.ssh\id_ed25519"}) and c("Read", {"file_path": r"D:\a.txt"}) is None
assert c("Write", {"file_path": r"D:\nouveau-inexistant.txt"}) is None and c("Write", {"file_path": __file__})
assert c("mcp__pc__ouvrir", {"cible": r"D:\VLC-setup.exe"}) and c("mcp__pc__ouvrir", {"cible": "Spotify"}) is None
assert c("mcp__maison__allumer", {})
confiance.add("maison")
assert c("mcp__maison__allumer", {}) is None and c("mcp__autre__x", {})
print("autorisations ok")
