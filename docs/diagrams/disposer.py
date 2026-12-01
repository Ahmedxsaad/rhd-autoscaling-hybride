"""Place le schéma d'architecture sur une grille compacte (banc d'essai en haut, agent en dessous).

Le constructeur Excalidraw (ELK) range la boucle en une bande très large (6:1) avec une flèche de retour qui
traverse tout le schéma : illisible une fois réduit à la largeur d'une diapositive ou d'une page. On garde tout
ce qu'il produit (style, couleurs, icônes, pastilles, légende) et on ne change que la géométrie : boîtes de même
taille sur une grille de six colonnes, flèches orthogonales, légende sur une seule ligne. La liste des étapes
(FLOW) est retirée : les pastilles donnent l'ordre, la légende de la figure ou la narration le détaille.

Usage : python3 disposer.py entree.excalidraw sortie.excalidraw [écart entre colonnes, 110 par défaut]
(version imprimée du rapport : sans icônes ni pastilles, écart réduit pour agrandir le texte)
"""
import json
import sys

ECART = 110              # entre deux colonnes : flèche + pastille (sans pastille, 50 suffit)
X0 = 40                  # marge intérieure des zones
BADGE = 44
GRILLE = {"prom": (0, "banc"), "app": (2.5, "banc"), "api": (5, "banc"),
          "m1": (0, "agent"), "m2": (1, "agent"), "m3": (2, "agent"),
          "m5": (3, "agent"), "m6": (4, "agent"), "m7": (5, "agent"), "m4": (1.5, "plancher")}


def main(entree, sortie, ECART=ECART):
    scene = json.load(open(entree))
    els = scene["elements"]
    par_id = {e["id"]: e for e in els}
    # largeur commune : le plus long texte + une marge (les boîtes du constructeur font au moins 200 px)
    L = -(-(max(par_id[f"{n}-label"]["width"] for n in GRILLE) + 28) // 10) * 10
    H = max(par_id[n]["height"] for n in GRILLE)
    pas = L + ECART
    largeur = X0 + 6 * L + 5 * ECART + X0
    y_banc = 70
    y_zone_agent = y_banc + H + 40 + (90 if ECART > 60 else 60)
    rangees = {"banc": y_banc, "agent": y_zone_agent + 70, "plancher": y_zone_agent + 70 + H + 70}
    zones = {"banc": (0, 0, largeur, y_banc + H + 40),
             "agent": (0, y_zone_agent, largeur, rangees["plancher"] + H + 40 - y_zone_agent)}
    pos = {n: (X0 + c * pas, rangees[r]) for n, (c, r) in GRILLE.items()}

    def bords(n):
        x, y = pos[n]
        return {"g": x, "d": x + L, "h": y, "b": y + H, "cx": x + L / 2, "cy": y + H / 2}

    def trajet(src, dst):
        a, b = bords(src), bords(dst)
        if (src, dst) == ("m1", "m4"):
            return [(a["cx"], a["b"]), (a["cx"], b["cy"]), (b["g"], b["cy"])]
        if (src, dst) == ("m4", "m5"):
            return [(a["d"], a["cy"]), (b["cx"], a["cy"]), (b["cx"], b["b"])]
        if abs(a["cy"] - b["cy"]) < 1:
            return [(a["d"], a["cy"]), (b["g"], b["cy"])] if a["cx"] < b["cx"] else [(a["g"], a["cy"]), (b["d"], b["cy"])]
        if a["cy"] < b["cy"]:
            return [(a["cx"], a["b"]), (b["cx"], b["h"])]
        return [(a["cx"], a["h"]), (b["cx"], b["b"])]

    # 1. boîtes : même taille, déplacées avec leur texte et leur icône
    for n, (x, y) in pos.items():
        r = par_id[n]
        dx = x + L / 2 - (r["x"] + r["width"] / 2)
        dy = y + H / 2 - (r["y"] + r["height"] / 2)
        for e in els:
            if e is not r and (f"{n}-group" in e.get("groupIds", []) or e.get("containerId") == n):
                e["x"] += dx
                e["y"] += dy
        r.update(x=x, y=y, width=L, height=H)

    # 2. zones ; le titre de l'agent commence au-dessus de M2 (la flèche 1 descend dans M1, à gauche)
    for z, (x, y, w, h) in zones.items():
        par_id[z].update(x=x, y=y, width=w, height=h)
        par_id[f"{z}-title"].update(x=(X0 + pas if z == "agent" else x + 20), y=y + 18)

    # 3. flèches orthogonales ; étiquette et pastille au milieu du plus long segment
    for e in els:
        if e["type"] != "arrow" or not e["id"].startswith("arrow-"):
            continue
        _, src, dst, idx = e["id"].split("-")
        pts = trajet(src, dst)
        x0, y0 = pts[0]
        rel = [[px - x0, py - y0] for px, py in pts]
        xs, ys = [p[0] for p in rel], [p[1] for p in rel]
        e.update(x=x0, y=y0, points=rel, width=max(xs) - min(xs), height=max(ys) - min(ys))
        (x1, y1), (x2, y2) = max(zip(pts, pts[1:]), key=lambda s: abs(s[1][0] - s[0][0]) + abs(s[1][1] - s[0][1]))
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if lab := par_id.get(f"{e['id']}-label"):
            lab.update(x=mx - lab["width"] / 2, y=my - lab["height"] / 2)
        for b in els:
            if b["type"] == "ellipse" and b["id"].startswith("step-") and b["id"].endswith(f"-{idx}"):
                dx, dy = mx - BADGE / 2 - b["x"], my - BADGE / 2 - b["y"]
                b.update(x=b["x"] + dx, y=b["y"] + dy)
                t = par_id[f"{b['id']}-label"]
                t.update(x=t["x"] + dx, y=t["y"] + dy)

    # 4. légende sur une ligne, sous le schéma ; la pastille 1 de l'ancienne liste devient une entrée
    a_retirer = {e["id"] for e in els if e["id"].startswith(("legend-flow", "legend-step-"))
                 and not e["id"].startswith("legend-step-1")}
    els[:] = [e for e in els if e["id"] not in a_retirer]
    if t := par_id.get("legend-step-1-text"):
        texte = "ordre des étapes d'un cycle"
        t.update(text=texte, originalText=texte, width=round(len(texte) * t["fontSize"] * 0.52))
    titre = par_id["legend-title"]
    titre.update(text="LÉGENDE", originalText="LÉGENDE", width=round(7 * titre["fontSize"] * 0.62))
    entrees = [("legend-solid", "legend-solid-text"), ("legend-hl", "legend-highlight-text"),
               ("legend-color-ai", "legend-color-ai-text"), ("legend-color-orange", "legend-color-orange-text"),
               ("legend-color-green", "legend-color-green-text"), ("legend-step-1", "legend-step-1-text")]
    entrees = [(m, t) for m, t in entrees if m in par_id and m not in a_retirer]
    total = titre["width"] + 40 + sum(par_id[m]["width"] + 14 + par_id[t]["width"] + 44 for m, t in entrees) - 44
    x = (largeur - total) / 2
    y = zones["agent"][1] + zones["agent"][3] + 45           # ligne médiane de la légende
    titre.update(x=x, y=y - titre["height"] / 2)
    x += titre["width"] + 40
    for m, t in entrees:
        marque, texte = par_id[m], par_id[t]
        dx, dy = x - marque["x"], y - (marque["y"] + marque["height"] / 2)
        marque.update(x=marque["x"] + dx, y=marque["y"] + dy)
        if lab := par_id.get(f"{m}-label"):
            lab.update(x=lab["x"] + dx, y=lab["y"] + dy)
        x += marque["width"] + 14
        texte.update(x=x, y=y - texte["height"] / 2)
        x += texte["width"] + 44

    scene["source"] = "rhd-autoscaling-hybride/docs/diagrams/disposer.py"
    json.dump(scene, open(sortie, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], *(int(a) for a in sys.argv[3:4]))
