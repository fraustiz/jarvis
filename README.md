# Jarvis

Assistant vocal en français pour Windows. Tu dis « Jarvis, … », il le fait : applis, fenêtres, musique, volume, rappels, fichiers, questions.

Ta voix est transcrite sur ton PC. Le texte de tes demandes, et ce que Jarvis doit lire pour y répondre, part chez Claude avec ton abonnement.

## Ce qu'il faut

- Windows 11 ou 10 récent, et un micro
- Un abonnement Claude payant (Pro ou Max) : l'offre gratuite n'inclut pas Claude Code
- Une carte graphique récente (AMD, NVIDIA ou Intel), avec environ 2 Go de mémoire vidéo libre, ou la moitié en version légère
- Environ 4 Go d'espace disque

## Installer

1. Télécharge le [zip](https://github.com/fraustiz/jarvis/archive/refs/heads/main.zip) et décompresse-le là où il restera (Jarvis tourne depuis ce dossier).
2. Double-clique sur `installer.cmd` et réponds aux questions.

Windows peut prévenir que l'éditeur est inconnu : les fichiers ne sont pas signés. Si l'antivirus bloque quelque chose, ne force pas, et [ouvre une issue](https://github.com/fraustiz/jarvis/issues).

L'installeur télécharge, avec ton accord, uv, Claude Code, les bibliothèques de Microsoft et DeskDive (facultatif : il permet à Jarvis de voir l'écran et de cliquer). Les modèles vocaux viennent de Hugging Face et leur empreinte est vérifiée.

## S'en servir

- « Jarvis, quelle heure est-il ? » ou maintiens **Ctrl droit** et parle
- Après une réponse, tu peux enchaîner quelques secondes sans redire « Jarvis »
- « Stop », ou « Jarvis, … », pour l'interrompre. **Échap deux fois** arrête tout
- Icône près de l'horloge : voix, sons, réveil, diagnostic, mise à jour, journal, quitter

**Il t'entend mal ?** Lance `apprendre.cmd` (4 minutes) : il apprend ta façon de dire « Jarvis ». Tes enregistrements ne sont pas gardés. Relance ensuite Jarvis.

## Mettre à jour

Icône près de l'horloge, puis « Mettre à jour » (ou double-clique sur `mettre-a-jour.cmd`). Il montre la nouveauté, demande ton accord, puis relance Jarvis. Tes réglages et ta voix sont gardés. Rien ne se met à jour tout seul.

## Ce qu'il peut faire sans demander

Il agit directement, sauf pour ce qui est dangereux : supprimer, installer, mettre à jour, éteindre, toucher au registre, aux mots de passe ou à un autre PC. Là, il affiche l'action et attend ton clic. C'est une liste de motifs (`autorisations.py`), pas une protection parfaite. Avec DeskDive, les clics risqués sont repérés d'après ce que Claude dit faire : garde un œil sur l'écran.

## Personnaliser

Tout est dans `%LOCALAPPDATA%\Jarvis`. Relance Jarvis après un changement.

- `reglages.json` : `nom`, `micro` (une partie de son nom, vide = celui de Windows), `mots` (noms propres qu'il entend mal, par exemple `["Valorant", "Spicetify"]`), `modele`, `whisper_leger`
- `perso.md` : ce qu'il doit savoir sur toi, en texte libre
- `mcp.json` : d'autres outils (serveurs MCP), par exemple `{"maison": {"command": "…", "args": []}}`. Chaque action demande ton accord, sauf avec `"confiance": true`

Spotify : la commande complète de la musique passe par [Spicetify](https://spicetify.app). Sans lui, Jarvis peut seulement ouvrir Spotify, mettre en pause, changer de titre et régler le volume.

## Un souci

Icône, puis « Diagnostic ». Sinon, regarde `jarvis.log` et `demarrage.log` dans `%LOCALAPPDATA%\Jarvis`. Ils contiennent les commandes lancées : relis-les avant de les envoyer à quelqu'un.

## Désinstaller

Quitte Jarvis, puis supprime ce dossier, `%LOCALAPPDATA%\Jarvis`, et les raccourcis `Jarvis` du menu Démarrer et du démarrage (`shell:startup`).

## Licences

Code : MIT. `whisper/whisper-server.exe` est [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (b5907, MIT) compilé avec Vulkan. Le détecteur de départ a été entraîné uniquement sur des voix de synthèse ([Supertonic](https://github.com/supertone-inc/supertonic)), avec les représentations d'[openWakeWord](https://github.com/dscripka/openWakeWord).
