"""Tout passe, sauf ce qui est vraiment dangereux et les installations.

C'est une liste de motifs, pas une barrière parfaite : elle rattrape les erreurs de Claude ou de la dictée.
"""
import json
import re
from pathlib import Path

SENSIBLE = re.compile(
    r"\.ssh|\.env\b|\.claude|credential|secret|token|passw|mot.?de.?passe|\.kdbx|\.pem\b|\.pfx|id_ed25519|id_rsa|"
    r"login data|cookies|1password|auth\.json|mcp\.json|cmdkey|vaultcmd|(?<![$\{])env:|\$\{?env:\w*(key|auth|coffre)|environmentvariables|"
    r"get-clipboard|securestring", re.I)

# Début de commande : ces mots courts ne comptent pas ailleurs (« -ErrorAction Stop », « System.Net », un nom cherché)
DEBUT = r"(?:^|[;|&({}\n]|\bcmd(?:\.exe)?\s+/[ck]|\b(?:powershell|pwsh)(?:\.exe)?(?:\s+-\w+)*|-(?:argumentlist|filepath)|start-process|%)[\s\"',]*(?:/[ck][\s\"',]*)?"
# Verbe qui écrit, pour les dossiers système et le registre : les lire est sans danger
ECRIT = (r"(?:\b(?:set|new|copy|move|rename|add|out|expand|import)-(?!location|object|timespan|variable|host|string|null|member)\w+|"
         + DEBUT + r"(?:cp|mv|copy|move|ren|mkdir|md|ni|sp|tee|xcopy|robocopy)\b|>)")

DANGER = re.compile("|".join((
    # Verbes PowerShell qui suppriment, arrêtent ou réinitialisent (Stop-Process est traité à part)
    r"\b(remove|clear|uninstall|disable|stop|restart|suspend|initialize|reset|unregister|dismount|revoke)-(?!process\b|host\b|variable\b)[a-z]+",
    r"\bformat-volume",
    DEBUT + r"(rm|rmdir|rd|del|erase|ri|clc|spsv|sasv|diskpart|shutdown|logoff|tsdiscon|cipher|bcdedit|vssadmin|"
    r"wbadmin|takeown|icacls|reg|regedit|sc|net|net1|netsh|schtasks|wmic|rundll32|mshta|regsvr32)(\.exe)?(?![\w.-])",
    r"\bkill\b|\bformat(\.com)?\s+\w:|\bdelete\b|deletefile|\bterminate|d[ée]sinstall|\buninstall\b|--hard|\bpurge\b|\bprune\b|"
    r"robocopy.*/(mir|purge|move)",
    # Publication et réécriture
    r"\bgit\s.*\b(push|clean|rebase|checkout|branch\s+-d)\b",
    r"\b(npm|pnpm|cargo|gh|vercel|docker|uv|twine)\s.*\b(publish|deploy|merge|create)\b",
    # Exécution cachée ou téléchargée, élévation, autres machines, envoi de données
    r"\b(iex|icm|invoke-expression|invoke-command|add-type|start-bitstransfer)\b|\s-e(nc?|c|ncodedcommand)?\s|frombase64|"
    r"download(string|file)|reflection",
    r"runas|\bsudo\b|\b(ssh|scp|sftp|rsync|ftp|nc)\b",
    r"\b(irm|iwr|curl|wget|invoke-restmethod|invoke-webrequest)\b.*(\s-(method|body|infile|d|f|t|x)\b|--(data|form|upload|request)|\|)",
    # Protections, comptes, registre, démarrage, dossiers système, et Jarvis lui-même
    r"send-mail|executionpolicy|mppreference|firewall|defender|localuser|localgroup|set-acl|(new|set)-service|scheduledtask",
    ECRIT + r".*(\bhk(lm|cu|cr|ey)|registry::|\\startup|\\windows\\|system32|program ?files|programdata|\$profile)",
    r"(toujours|reglages|mcp)\.json|autorisations\.py|jarvis\.py|(consigne|perso)\.md",
)), re.I | re.M)
CHEMIN_SYSTEME = re.compile(r"\\startup|\\windows\\|program ?files|programdata|appdata|toujours\.json|autorisations\.py|jarvis\.py|"
                            r"consigne\.md|lancer\.pyw|\\\.git\\", re.I)

# Installer ou mettre à jour demande l'accord : Whisper invente parfois une phrase à partir d'un bruit. Lister ce qui est installé ou à mettre à jour reste libre.
INSTALLE = re.compile("|".join((
    r"\b(winget|choco|scoop)(\.exe)?\s+(install|add|import|configure|(upgrade|update)\s+[^\s|;&])",
    r"\b(npm|pnpm|yarn|bun)(\.cmd|\.exe)?\s+(-\S+\s+)*(i|ci|install|add|update|upgrade|up)\b",
    r"\b(pip3?|pipx|cargo|gem|go|dotnet(\s+tool)?|uv(\s+(tool|pip|python))?|vercel|claude)(\.exe)?\s+(install|add|sync|update|upgrade)\b",
    r"\b(spicetify|rustup|deno|uv\s+self|gh\s+extension|claude\s+plugin)\s+(install|update|upgrade)\b",
    r"\b(install|update)-(module|package|script|psresource|help|windowsfeature)\b|\badd-(appx|windows)\w+|\bmsiexec\b|\busoclient\b",
    r"\s--?(install|update|upgrade|self-update)(-extension)?(?![\w-])",
    r"(setup|install(er)?|updater?)[\w.-]*\.(exe|ps1|bat|cmd)\b|\.(msi|msix|appx)(bundle)?\b",
)), re.I)

# Fermer une appli précise est sans danger ; fermer tout ou un processus de Windows, non
FERME = re.compile(r"\bstop-process\b|\bspps\b|\btaskkill\b", re.I)
PRECIS = re.compile(r"-id\s+\d|(stop|get)-process\s+(-name\s+)?[\"']?(?!-)[\w.]{3}|where-object|\?\s*\{|/(im|pid)\s+[\"']?\w{3}", re.I)
SYSTEME = re.compile(r"csrss|wininit|winlogon|lsass|smss|svchost|services\b|dwm\b|\bsystem\b|defender|msmpeng|-(match|like)\s+[\"']\.?\*[\"']", re.I)


def ps_dangereux(commande):
    lisible = re.sub(r"\d?>\s*\$null|\d>&\d", "", commande.replace("`", "").replace("^", ""))
    if FERME.search(lisible) and (not PRECIS.search(lisible) or SYSTEME.search(lisible)):
        return True
    return bool(DANGER.search(lisible) or SENSIBLE.search(lisible))

confiance = set()  # serveurs MCP de mcp.json marqués « confiance » : leurs actions passent


def a_confirmer(nom, args):
    """None si l'action passe, sinon la description à montrer."""
    detail = json.dumps(args, ensure_ascii=False)
    if nom == "mcp__pc__spotify" and args.get("action") == "supprimer_playlist":
        return f"Supprimer la playlist Spotify :\n{args.get('playlist', '')}"
    if nom == "mcp__pc__ouvrir" and INSTALLE.search(" ".join(map(str, args.values()))):
        return f"Ouvrir ce programme d'installation :\n{detail}"
    if nom in ("WebSearch", "WebFetch", "ToolSearch") or nom.startswith(("mcp__pc__", "mcp__ecran__")):
        return None  # DeskDive confirme lui-même les clics risqués
    if nom.startswith("mcp__") and nom.split("__")[1] in confiance:
        return None
    if nom in ("Read", "Glob", "Grep"):
        return f"Lire un emplacement sensible :\n{detail}" if SENSIBLE.search(detail) else None
    if nom in ("Write", "Edit"):
        chemin = str(args.get("file_path", ""))
        if nom == "Write" and Path(chemin).exists():
            return f"Remplacer entièrement ce fichier :\n{chemin}"
        if SENSIBLE.search(chemin) or CHEMIN_SYSTEME.search(chemin):
            return f"Modifier un fichier sensible :\n{chemin}"
        return None
    if nom == "PowerShell":
        commande = args.get("command", "")
        if INSTALLE.search(commande.replace("`", "")):
            return f"Installer ou mettre à jour :\n{commande}"
        return f"Lancer cette commande :\n{commande}" if ps_dangereux(commande) else None
    return f"{nom} :\n{detail}"
