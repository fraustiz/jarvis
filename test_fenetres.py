"""Sur une petite fenêtre d'essai seulement ; ne touche pas aux autres."""
import subprocess, sys, time
import fenetres as f
sys.stdout.reconfigure(encoding="utf-8")
T = "Essai Jarvis fenetre"
p = subprocess.Popen([sys.executable, "-c", f"import tkinter as t; r=t.Tk(); r.title('{T}'); r.geometry('500x300+600+400'); r.mainloop()"])
c = lambda action, **a: f.commander({"action": action, "fenetre": T, **a})
try:
    time.sleep(2)
    l = c("lister"); print("écrans", l["ecrans"], ";", len(l["fenetres"]), "fenêtres")
    assert any(x["titre"] == T for x in l["fenetres"])
    f.u.SetThreadDpiAwarenessContext(-4)
    h = f.trouver(T)["id"]
    for e in f.ecrans():
        for pos in ("gauche", "droite", "bas_droite"):
            c("placer", position=pos, ecran=e["nom"]); f.u.SetThreadDpiAwarenessContext(-4); time.sleep(.2)
            r, (x, y, lg, ht) = f.cadre(h), f.POSITIONS[pos]
            voulu = [e["x"] + x * e["l"], e["y"] + y * e["ht"], lg * e["l"], ht * e["ht"]]
            ecart = max(abs(a - b) for a, b in zip([r.left, r.top, r.right - r.left, r.bottom - r.top], voulu))
            print("ok " if ecart <= 2 else "ÉCHEC", e["nom"], pos, "écart", ecart, "px")
    print(c("agrandir")); assert f.u.IsZoomed(h)
    print(c("reduire")); time.sleep(.3); assert f.u.IsIconic(h)
    print(c("activer")); assert f.u.GetForegroundWindow() == h
    print(c("fermer")); assert not f.u.IsWindow(h)
    print("fenetres ok")
finally:
    p.kill()
