"""Produit les chiffres et les tableaux du rapport à partir des résultats agrégés (à lancer après analyser.py).

Usage : python experiences/chiffres_rapport.py
Sorties :
  rapport/chiffres.tex      macros \\val{campagne}{config}{métrique} (moyenne) et \\ic{...} (demi-largeur IC 95 %)
  rapport/generes/*.tex     tableaux (principal, autres campagnes, repli, balayage de q)
Une valeur absente s'affiche « ?? » en gras dans le PDF, pour ne jamais passer inaperçue.
"""
import pathlib

import numpy as np
import pandas as pd
from scipy import stats

RACINE = pathlib.Path(__file__).resolve().parent.parent
TAB = RACINE / "resultats" / "tableaux"
RAPPORT = RACINE / "rapport"
GEN = RAPPORT / "generes"

NOMS = {"C1_hpa": "C1 HPA natif", "C1b_reactif": "C1b Plancher seul", "C2_regle": "C2 Prédictif (règle)",
        "C3_mpc": "C3 Prédictif (MPC)", "C4_hybride": "C4 Hybride"}
ORDRE = list(NOMS)
DECIMALES = {"p95_ms": 0, "p99_ms": 0, "violation_s": 0, "violation_pct": 1, "episodes_violation": 1,
             "replicas_heures": 2, "replicas_moyens": 1, "changements_par_h": 0, "erreurs_pct": 2,
             "decision_ms": 0, "prevision_ms": 0, "repli_pct": 0, "psi_moyenne": 1, "p95_prechauffage_ms": 0}
# comparaisons appariées par (campagne, graine), sur toutes les campagnes où les deux configurations existent
PAIRES = [("C4_hybride", "C1_hpa", ["principal", "paliers", "wikimedia", "panier"]),
          ("C4_hybride", "C3_mpc", ["principal", "paliers", "wikimedia"]),
          ("C3_mpc", "C1_hpa", ["principal", "paliers", "wikimedia"]),
          ("C4_hybride", "C1b_reactif", ["principal"])]
METRIQUES_APPARIEES = ["violation_s", "p95_ms", "p99_ms", "replicas_heures", "changements_par_h"]
CAMPAGNES = {"principal": "Rafales", "paliers": "Rampes et plateaux", "wikimedia": "Wikipédia (sem. 5)",
             "panier": "Rafales panier"}


def nombre(x, d=0):
    """Nombre au format français pour LaTeX (virgule décimale, espace fine pour les milliers)."""
    if x is None or pd.isna(x):
        return "--"
    s = f"{x:,.{d}f}".replace(",", "@").replace(".", "{,}").replace("@", "\\,")
    return "$-$" + s[1:] if s.startswith("-") else s


def cle(ligne):
    return ligne.campagne + (f"-q{ligne.q:g}" if ligne.campagne == "quantile" else "")


def comparaisons_appariees(par_exec):
    """Écart relatif des sommes, bilan mieux/égal/pire et test de Wilcoxon (rangs signés) par paire de configurations."""
    d = par_exec[~par_exec.rodage]
    lignes = []
    for a, b, camps in PAIRES:
        x = d[d.campagne.isin(camps)].pivot_table(index=["campagne", "graine"], columns="config",
                                                  values=METRIQUES_APPARIEES)
        if (METRIQUES_APPARIEES[0], a) not in x.columns or (METRIQUES_APPARIEES[0], b) not in x.columns:
            continue
        for m in METRIQUES_APPARIEES:
            paire = x[[(m, a), (m, b)]].dropna()
            diff = paire[(m, a)] - paire[(m, b)]
            try:
                p = stats.wilcoxon(diff).pvalue if (diff != 0).sum() >= 2 else np.nan
            except ValueError:
                p = np.nan
            lignes.append({"a": a, "b": b, "metrique": m, "paires": len(diff),
                           "ecart_pct": 100 * (paire[(m, a)].sum() - paire[(m, b)].sum()) / paire[(m, b)].sum(),
                           "mieux": int((diff < 0).sum()), "egal": int((diff == 0).sum()), "pire": int((diff > 0).sum()),
                           "p": p})
    return pd.DataFrame(lignes)


def valeur_p(p):
    if pd.isna(p):
        return "--"
    return "$<$0{,}001" if p < 0.001 else nombre(p, 3)


def macros(res, par_exec, couv):
    defs = []

    def definir(camp, conf, met, texte):
        defs.append(f"\\expandafter\\def\\csname v@{camp}@{conf}@{met}\\endcsname{{{texte}}}")

    def definir_ic(camp, conf, met, texte):
        defs.append(f"\\expandafter\\def\\csname i@{camp}@{conf}@{met}\\endcsname{{{texte}}}")

    for l in res.itertuples(index=False):
        k = cle(l)
        definir(k, l.config, "n", str(l.n))
        for m, d in DECIMALES.items():
            if not hasattr(l, m + "_moy"):
                continue
            moy, bas, haut = getattr(l, m + "_moy"), getattr(l, m + "_ic_bas"), getattr(l, m + "_ic_haut")
            definir(k, l.config, m, nombre(moy, d))
            if not pd.isna(bas):
                definir_ic(k, l.config, m, nombre((haut - bas) / 2, d))

    # écarts relatifs (en %) entre configurations d'une même campagne, sur les moyennes
    for camp, g in res[res.campagne != "quantile"].groupby("campagne"):
        g = g.set_index("config")
        for a, b in [("C4_hybride", "C1_hpa"), ("C4_hybride", "C3_mpc"), ("C3_mpc", "C1_hpa"),
                     ("C4_hybride", "C1b_reactif"), ("C1b_reactif", "C1_hpa")]:
            if a in g.index and b in g.index:
                for m in ["p95_ms", "p99_ms", "violation_s", "replicas_heures", "changements_par_h"]:
                    va, vb = g.loc[a, m + "_moy"], g.loc[b, m + "_moy"]
                    if vb and not pd.isna(va):
                        definir(camp, f"{a.split('_')[0]}vs{b.split('_')[0]}", m, nombre(100 * (va - vb) / vb, 0))

    # comparaisons appariées par graine : nombre de graines où a fait mieux que b
    pe = par_exec[~par_exec.rodage & (par_exec.campagne != "quantile")]
    for camp, g in pe.groupby("campagne"):
        p = g.pivot_table(index="graine", columns="config", values=["violation_s", "p95_ms", "replicas_heures"])
        for a, b in [("C4_hybride", "C1_hpa"), ("C4_hybride", "C3_mpc"), ("C3_mpc", "C1_hpa")]:
            if ("violation_s", a) in p.columns and ("violation_s", b) in p.columns:
                for m in ["violation_s", "p95_ms", "replicas_heures"]:
                    x = p[(m, a)] - p[(m, b)]
                    x = x.dropna()
                    definir(camp, f"{a.split('_')[0]}vs{b.split('_')[0]}", "mieux_" + m,
                            f"{int((x < 0).sum())}/{len(x)}")

    # couverture en ligne de la borne haute à k_start (tous services)
    if couv is not None and len(couv):
        for (camp, conf), g in couv[couv.campagne != "quantile"].groupby(["campagne", "config"]):
            definir(camp, conf, "couverture", nombre(100 * np.average(g.couverture, weights=g.n), 0))
        for q, g in couv[couv.campagne == "quantile"].groupby("q"):
            definir(f"quantile-q{q:g}", "C4_hybride", "couverture", nombre(100 * np.average(g.couverture, weights=g.n), 0))
        g = couv[couv.campagne.isin(["principal", "paliers", "wikimedia", "panier"]) & (couv.config == "C4_hybride")]
        if len(g):
            definir("toutes", "C4_hybride", "couverture", nombre(100 * np.average(g.couverture, weights=g.n), 0))
            for s, gs in g.groupby("service"):
                definir("toutes", "C4_hybride", "couverture_" + s, nombre(100 * np.average(gs.couverture, weights=gs.n), 0))

    for l in comparaisons_appariees(par_exec).itertuples(index=False):
        k = f"{l.a.split('_')[0]}vs{l.b.split('_')[0]}"
        definir("apparie", k, "paires", str(l.paires))
        definir("apparie", k, l.metrique, nombre(l.ecart_pct, 0))
        definir("apparie", k, "abs_" + l.metrique, nombre(abs(l.ecart_pct), 0))
        definir("apparie", k, "p_" + l.metrique, valeur_p(l.p))
        definir("apparie", k, "pen_" + l.metrique, "--" if pd.isna(l.p) else f"{l.p:.3f}")  # résumé anglais
        definir("apparie", k, "bilan_" + l.metrique, f"{l.mieux}/{l.egal}/{l.pire}")

    entete = ["% Généré par experiences/chiffres_rapport.py — ne pas modifier à la main.",
              "\\newcommand{\\val}[3]{\\ifcsname v@#1@#2@#3\\endcsname\\csname v@#1@#2@#3\\endcsname"
              "\\else\\textbf{??}\\fi}",
              "\\newcommand{\\ic}[3]{\\ifcsname i@#1@#2@#3\\endcsname\\csname i@#1@#2@#3\\endcsname"
              "\\else\\textbf{??}\\fi}",
              "\\newcommand{\\vic}[3]{\\val{#1}{#2}{#3}\\,{\\scriptsize$\\pm$\\ic{#1}{#2}{#3}}}"]
    return "\n".join(entete + defs) + "\n"


def cellule(l, m, meilleur):
    """Moyenne ± demi-largeur de l'IC 95 % ; l est une ligne (Series) de resume.csv."""
    txt = nombre(l[m + "_moy"], DECIMALES[m])
    bas, haut = l[m + "_ic_bas"], l[m + "_ic_haut"]
    if meilleur:
        txt = f"\\textbf{{{txt}}}"
    if not pd.isna(bas):
        txt += f"\\,{{\\scriptsize$\\pm${nombre((haut - bas) / 2, DECIMALES[m])}}}"
    return txt


def tableau_principal(res):
    r = res[res.campagne == "principal"].set_index("config")
    configs = [c for c in ORDRE if c in r.index]
    mets = ["p95_ms", "p99_ms", "violation_s", "episodes_violation", "replicas_heures", "changements_par_h",
            "erreurs_pct"]
    lignes = ["\\begin{tabular}{@{}lrrrrrrrr@{}}", "\\toprule",
              "Configuration & $n$ & p95 (ms) & p99 (ms) & Violation (s) & Épisodes & Coût (r$\\cdot$h) & "
              "Chang./h & Erreurs (\\%) \\\\", "\\midrule"]
    for c in configs:
        l = r.loc[c]
        cells = [NOMS[c], str(int(l.n))]
        for m in mets:
            best = r.loc[configs, m + "_moy"].min()
            cells.append(cellule(l, m, np.isclose(l[m + "_moy"], best)))
        lignes.append(" & ".join(cells) + " \\\\")
    lignes += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lignes) + "\n"


def tableau_campagnes(res):
    mets = ["p95_ms", "violation_s", "replicas_heures", "changements_par_h"]
    lignes = ["\\begin{tabular}{@{}llrrrr@{}}", "\\toprule",
              "Profil & Config. & p95 (ms) & Violation (s) & Coût (r$\\cdot$h) & Chang./h \\\\"]
    for camp in ["paliers", "wikimedia", "panier"]:
        r = res[res.campagne == camp].set_index("config")
        configs = [c for c in ORDRE if c in r.index]
        if not configs:
            continue
        lignes.append("\\midrule")
        for i, c in enumerate(configs):
            cells = [f"\\multirow{{{len(configs)}}}{{*}}{{{CAMPAGNES[camp]}}}" if i == 0 else "", c.split("_")[0]]
            for m in mets:
                best = r.loc[configs, m + "_moy"].min()
                cells.append(cellule(r.loc[c], m, np.isclose(r.loc[c, m + "_moy"], best)))
            lignes.append(" & ".join(cells) + " \\\\")
    lignes += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lignes) + "\n"


def tableau_repli(res):
    r = res[res.campagne == "repli"].set_index("config")
    lignes = ["\\begin{tabular}{@{}lrrrr@{}}", "\\toprule",
              "Config. & p95 (ms) & Viol. (s) & Coût (r$\\cdot$h) & Repli (\\%) \\\\", "\\midrule"]
    for c in [c for c in ORDRE if c in r.index]:
        l = r.loc[c]
        lignes.append(" & ".join([{"C3_mpc": "C3 MPC", "C4_hybride": "C4 Hybride"}.get(c, c), nombre(l.p95_ms_moy), nombre(l.violation_s_moy),
                                  nombre(l.replicas_heures_moy, 2), nombre(l.repli_pct_moy)]) + " \\\\")
    lignes += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lignes) + "\n"


def tableau_quantile(res, couv):
    q = res[res.campagne == "quantile"].sort_values("q")
    ref = res[(res.campagne == "principal") & (res.config == "C4_hybride")]
    lignes = ["\\begin{tabular}{@{}lrrrr@{}}", "\\toprule",
              "$q$ & p95 (ms) & Viol. (s) & Coût (r$\\cdot$h) & Couv. (\\%) \\\\", "\\midrule"]
    rangs = [(l.q, l, couv[(couv.campagne == "quantile") & (couv.q == l.q)] if couv is not None else None)
             for l in q.itertuples(index=False)]
    if len(ref):
        l = next(ref.itertuples(index=False))
        rangs.append((0.9, l, couv[(couv.campagne == "principal") & (couv.config == "C4_hybride")]
                      if couv is not None else None))
    for qq, l, cv in sorted(rangs, key=lambda x: x[0]):
        c = nombre(100 * np.average(cv.couverture, weights=cv.n)) if cv is not None and len(cv) else "--"
        etiquette = f"{qq:g}".replace(".", "{,}") + ("$^\\dagger$" if l.campagne == "principal" else "")
        lignes.append(" & ".join([etiquette, nombre(l.p95_ms_moy), nombre(l.violation_s_moy),
                                  nombre(l.replicas_heures_moy, 2), c]) + " \\\\")
    lignes += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lignes) + "\n"


def tableau_apparie(par_exec):
    c = comparaisons_appariees(par_exec)
    titres = {"violation_s": "Violation", "p95_ms": "p95", "p99_ms": "p99", "replicas_heures": "Coût",
              "changements_par_h": "Changements"}
    lignes = ["\\begin{tabular}{@{}llrrr@{}}", "\\toprule",
              "Comparaison & Métrique & Écart & M/É/P & $p$ \\\\"]
    for (a, b), g in c.groupby(["a", "b"], sort=False):
        lignes.append("\\midrule")
        for i, l in enumerate(g.itertuples(index=False)):
            tete = (f"\\multirow{{{len(g)}}}{{*}}{{\\shortstack[l]{{{a.split('_')[0]} vs {b.split('_')[0]}\\\\"
                    f"\\scriptsize {l.paires} paires}}}}") if i == 0 else ""
            if l.metrique == "changements_par_h":  # écart énorme : un rapport se lit mieux qu'un pourcentage
                ecart = "$\\times$" + nombre(1 + l.ecart_pct / 100, 1)
            else:
                ecart = ("+" if l.ecart_pct > 0 else "") + nombre(l.ecart_pct, 0) + "\\,\\%"
            if not pd.isna(l.p) and l.p < 0.05:
                ecart = f"\\textbf{{{ecart}}}"
            lignes.append(" & ".join([tete, titres[l.metrique], ecart, f"{l.mieux}/{l.egal}/{l.pire}",
                                      valeur_p(l.p)]) + " \\\\")
    lignes += ["\\bottomrule", "\\end{tabular}"]
    return "\n".join(lignes) + "\n"


def main():
    res = pd.read_csv(TAB / "resume.csv")
    par_exec = pd.read_csv(TAB / "par_execution.csv")
    couv = pd.read_csv(TAB / "couverture_en_ligne.csv") if (TAB / "couverture_en_ligne.csv").exists() else None
    GEN.mkdir(exist_ok=True)
    (RAPPORT / "chiffres.tex").write_text(macros(res, par_exec, couv))
    (GEN / "tab_principal.tex").write_text(tableau_principal(res))
    (GEN / "tab_campagnes.tex").write_text(tableau_campagnes(res))
    (GEN / "tab_repli.tex").write_text(tableau_repli(res))
    (GEN / "tab_quantile.tex").write_text(tableau_quantile(res, couv))
    (GEN / "tab_apparie.tex").write_text(tableau_apparie(par_exec))
    print("Comparaisons appariées (même charge, même graine) — écart de la somme, mieux/égal/pire, Wilcoxon :")
    for l in comparaisons_appariees(par_exec).itertuples(index=False):
        if l.metrique in ("violation_s", "p95_ms", "replicas_heures"):
            print(f"  {l.a:12s} vs {l.b:12s} {l.metrique:16s} {l.ecart_pct:+6.0f} %   {l.mieux:2d}/{l.egal}/{l.pire:<2d}"
                  f"  p = {l.p:.3f}   ({l.paires} paires)")
    print(f"écrit : rapport/chiffres.tex et rapport/generes/*.tex")


if __name__ == "__main__":
    main()
