"""Fenêtres et souris de Windows, sans regarder l'écran. Coordonnées en vrais pixels sur chaque écran."""
import ctypes
import difflib
import os
import re
import time
from ctypes import wintypes as w

u, dwm = ctypes.WinDLL("user32", use_last_error=True), ctypes.windll.dwmapi
u.SetThreadDpiAwarenessContext.argtypes, u.SetThreadDpiAwarenessContext.restype = [ctypes.c_void_p], ctypes.c_void_p
for f in ("SetForegroundWindow", "ShowWindow", "IsIconic", "IsZoomed", "IsWindow", "GetWindowTextLengthW", "BringWindowToTop"):
    getattr(u, f).argtypes = [w.HWND] + ([ctypes.c_int] if f == "ShowWindow" else [])
u.GetForegroundWindow.restype = u.MonitorFromWindow.restype = w.HANDLE
u.SetWindowPos.argtypes = [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]
u.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
u.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
dwm.DwmGetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]
ENUM = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
ENUM_ECRAN = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HANDLE, w.HDC, ctypes.POINTER(w.RECT), w.LPARAM)


class Infos(ctypes.Structure):
    _fields_ = [("taille", w.DWORD), ("tout", w.RECT), ("utile", w.RECT), ("drapeaux", w.DWORD), ("peripherique", w.WCHAR * 32)]


def processus(h):
    pid, nom, n = w.DWORD(), ctypes.create_unicode_buffer(500), w.DWORD(500)
    u.GetWindowThreadProcessId(w.HWND(h), ctypes.byref(pid))
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = w.HANDLE
    p = k.OpenProcess(0x1000, False, pid)
    if p:
        k.QueryFullProcessImageNameW(w.HANDLE(p), 0, nom, ctypes.byref(n))
        k.CloseHandle(w.HANDLE(p))
    return pid.value, os.path.basename(nom.value).removesuffix(".exe")


def lister():
    """Fenêtres ouvertes, de la plus en avant à la plus en arrière."""
    trouvees = []

    def voir(h, _):
        n, masquee, classe = u.GetWindowTextLengthW(h), w.DWORD(), ctypes.create_unicode_buffer(99)
        u.GetClassNameW(w.HWND(h), classe, 99)
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(masquee), 4)
        if u.IsWindowVisible(w.HWND(h)) and n and not masquee.value and not u.GetWindowLongW(h, -20) & 0x80 \
                and classe.value not in ("Progman", "WorkerW", "Shell_TrayWnd"):
            titre = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(w.HWND(h), titre, n + 1)
            pid, appli = processus(h)
            if pid != os.getpid() and appli not in ("deskdive",):
                trouvees.append({"id": h, "titre": titre.value, "appli": appli, "reduite": bool(u.IsIconic(h))})
        return True
    u.EnumWindows(ENUM(voir), 0)
    return trouvees


def ecrans():
    """Écrans de gauche à droite, avec un nom compréhensible à l'oral."""
    liste = []

    def voir(h, *_):
        i = Infos(taille=ctypes.sizeof(Infos))
        u.GetMonitorInfoW(w.HANDLE(h), ctypes.byref(i))
        r = i.utile
        liste.append({"h": h, "x": r.left, "y": r.top, "l": r.right - r.left, "ht": r.bottom - r.top, "principal": bool(i.drapeaux & 1), "id": i.peripherique})
        return True
    u.EnumDisplayMonitors(None, None, ENUM_ECRAN(voir), 0)
    p = next(e for e in liste if e["principal"])
    for e in liste:
        dx, dy = e["x"] + e["l"] / 2 - p["x"] - p["l"] / 2, e["y"] + e["ht"] / 2 - p["y"] - p["ht"] / 2
        e["nom"] = "principal" if e is p else ("droite" if dx > 0 else "gauche") if abs(dx) > abs(dy) else ("bas" if dy > 0 else "haut")
    return liste


def trouver(nom):
    if not nom:
        h = u.GetForegroundWindow()
        return next((f for f in lister() if f["id"] == h), None) or next(f for f in lister() if not f["reduite"])
    n, toutes = nom.lower(), lister()
    for test in (lambda f: f["appli"].lower() == n, lambda f: n in f["titre"].lower() or n in f["appli"].lower()):
        if r := next(filter(test, toutes), None):
            return r
    mots = {m: f for f in reversed(toutes) for m in re.findall(r"\w+", (f["titre"] + " " + f["appli"]).lower())}
    if p := difflib.get_close_matches(n, mots, 1, 0.75):
        return mots[p[0]]
    raise LookupError(f"pas de fenêtre « {nom} ». Ouvertes : " + ", ".join(sorted({f["appli"] for f in toutes})))


def activer(h):
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    # Windows n'autorise le changement qu'à l'appli active : on se rattache à elle un instant.
    # (Simuler Alt marche aussi, mais ouvre le menu de la fenêtre et la bloque.)
    k = ctypes.windll.kernel32
    moi, elle = k.GetCurrentThreadId(), u.GetWindowThreadProcessId(w.HWND(u.GetForegroundWindow()), None)
    lie = elle and elle != moi and u.AttachThreadInput(moi, elle, True)
    u.BringWindowToTop(h)
    u.SetForegroundWindow(h)
    if lie:
        u.AttachThreadInput(moi, elle, False)
    if u.GetForegroundWindow() != h:
        u.keybd_event(0xE8, 0, 0, 0)  # touche sans effet
        u.keybd_event(0xE8, 0, 2, 0)
        u.SetForegroundWindow(h)
    time.sleep(0.15)
    return u.GetForegroundWindow() == h


def cadre(h):
    r = w.RECT()
    dwm.DwmGetWindowAttribute(h, 9, ctypes.byref(r), 16)
    return r


POSITIONS = {  # x, y, largeur, hauteur en parts de l'écran
    "gauche": (0, 0, .5, 1), "droite": (.5, 0, .5, 1), "haut": (0, 0, 1, .5), "bas": (0, .5, 1, .5),
    "haut_gauche": (0, 0, .5, .5), "haut_droite": (.5, 0, .5, .5), "bas_gauche": (0, .5, .5, .5), "bas_droite": (.5, .5, .5, .5),
    "centre": (.15, .1, .7, .8), "plein": (0, 0, 1, 1)}


def placer(h, position, ecran):
    if u.IsIconic(h) or u.IsZoomed(h):
        u.ShowWindow(h, 9)
    px, py, pl, ph = POSITIONS["centre" if position == "plein" else position]
    x, y, l, t = (round(v) for v in (ecran["x"] + px * ecran["l"], ecran["y"] + py * ecran["ht"], pl * ecran["l"], ph * ecran["ht"]))
    for _ in range(2):  # deux fois : l'échelle, donc la bordure invisible, change d'un écran à l'autre
        ext, vis = w.RECT(), cadre(h)
        u.GetWindowRect(w.HWND(h), ctypes.byref(ext))
        g, hb, d, b = vis.left - ext.left, vis.top - ext.top, ext.right - vis.right, ext.bottom - vis.bottom
        if not u.SetWindowPos(h, None, x - g, y - hb, l + g + d, t + hb + b, 0x14):
            raise PermissionError("Windows refuse de déplacer cette fenêtre (sans doute lancée en administrateur)")
        time.sleep(0.1)
    if position == "plein":
        u.ShowWindow(h, 3)


def ecran_voulu(nom, h):
    tous = ecrans()
    if nom:
        if e := next((e for e in tous if e["nom"] == nom), None):
            return e
        raise LookupError("écran inconnu. Écrans : " + ", ".join(e["nom"] for e in tous))
    actuel = u.MonitorFromWindow(h, 2)
    return next(e for e in tous if e["h"] == actuel)


def nom_ecran(h):
    m = u.MonitorFromWindow(h, 2)
    return next((e["nom"] for e in ecrans() if e["h"] == m), "?")


def commander(a):
    ancien = u.SetThreadDpiAwarenessContext(-4)
    try:
        return _commander(a)
    finally:
        u.SetThreadDpiAwarenessContext(ancien)


def _commander(a):
    act = a["action"]
    if act == "lister":
        return {"ecrans": [e["nom"] for e in ecrans()], "fenetres": [
            {**{k: f[k] for k in ("appli", "titre", "reduite")}, "ecran": nom_ecran(f["id"])} for f in lister()]}
    if act == "tout_reduire":
        for f in lister():
            if not f["reduite"]:
                u.ShowWindow(f["id"], 6)
        return "toutes les fenêtres sont réduites"
    if act == "cote_a_cote":
        f1, f2 = trouver(a.get("fenetre")), trouver(a["avec"])
        e = ecran_voulu(a.get("ecran"), f1["id"])
        for f, p in ((f2, "droite"), (f1, "gauche")):
            placer(f["id"], p, e)
            activer(f["id"])
        return f"{f1['appli']} à gauche, {f2['appli']} à droite"
    if act in ("defiler", "cliquer", "souris_vers_ecran"):
        return souris(a)
    f = trouver(a.get("fenetre"))
    h, nom = f["id"], f"{f['appli']} ({f['titre'][:60]})"
    if act == "activer":
        return f"{nom} au premier plan, écran {nom_ecran(h)}" if activer(h) else f"Échec : Windows n'a pas voulu mettre {nom} au premier plan"
    if act == "placer":
        placer(h, a.get("position", "centre"), ecran_voulu(a.get("ecran"), h))
        activer(h)
        return f"{nom} placée"
    if act == "reduire":
        u.ShowWindow(h, 6)
        return f"{nom} réduite"
    if act == "agrandir":
        u.ShowWindow(h, 3)
        activer(h)
        return f"{nom} agrandie"
    if act == "restaurer":
        u.ShowWindow(h, 9)
        return f"{nom} restaurée"
    if act in ("toujours_visible", "plus_toujours_visible"):
        u.SetWindowPos(h, w.HWND(-1 if act == "toujours_visible" else -2), 0, 0, 0, 0, 0x13)
        return "fait pour " + nom
    if act == "fermer":
        u.PostMessageW(h, 0x10, 0, 0)  # comme la croix : l'appli peut proposer d'enregistrer
        for _ in range(20):
            time.sleep(0.1)
            if not (ouverte := bool(u.IsWindow(h) and u.IsWindowVisible(w.HWND(h)))):
                break
        return f"{nom} est encore ouverte, elle attend peut-être une réponse" if ouverte else f"{nom} fermée"
    return "Échec : action inconnue"


def souris(a):
    act = a["action"]
    if act == "defiler":
        n = a.get("crans", 5)
        u.mouse_event(0x800, 0, 0, ctypes.c_ulong(-120 * n if a.get("sens", "bas") == "bas" else 120 * n), 0)
        return "fait"
    if act == "souris_vers_ecran":
        e = next((e for e in ecrans() if e["nom"] == a.get("ecran", "principal")), None)
        if not e:
            return "Échec : écran inconnu. Écrans : " + ", ".join(e["nom"] for e in ecrans())
        u.SetCursorPos(e["x"] + e["l"] // 2, e["y"] + e["ht"] // 2)
        return "souris sur l'écran " + e["nom"]
    bas, haut = {"gauche": (2, 4), "droit": (8, 16), "milieu": (32, 64)}[a.get("bouton", "gauche")]
    for _ in range(2 if a.get("double") else 1):
        u.mouse_event(bas, 0, 0, 0, 0)
        u.mouse_event(haut, 0, 0, 0, 0)
        time.sleep(0.05)
    return "clic fait"


SCHEMA = {"type": "object", "required": ["action"], "properties": {
    "action": {"type": "string", "enum": ["lister", "activer", "placer", "cote_a_cote", "reduire", "agrandir", "restaurer", "tout_reduire", "fermer",
                                          "toujours_visible", "plus_toujours_visible", "defiler", "cliquer", "souris_vers_ecran"]},
    "fenetre": {"type": "string", "description": "Nom de l'appli ou mot du titre. Absent : la fenêtre active."},
    "avec": {"type": "string", "description": "cote_a_cote : la fenêtre de droite."},
    "position": {"type": "string", "enum": list(POSITIONS), "description": "placer. Moitié ou quart d'écran, centre, plein."},
    "ecran": {"type": "string", "enum": ["principal", "gauche", "droite", "haut", "bas"], "description": "Écran visé. Absent : celui de la fenêtre."},
    "sens": {"type": "string", "enum": ["haut", "bas"]}, "crans": {"type": "integer", "description": "defiler : 5 par défaut, 15 pour beaucoup."},
    "bouton": {"type": "string", "enum": ["gauche", "droit", "milieu"]}, "double": {"type": "boolean"}}}
