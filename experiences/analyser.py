"""Analyse des campagnes : métriques par exécution, agrégats avec intervalles de confiance, figures.

Usage : python experiences/analyser.py            (toutes les campagnes présentes dans resultats/brut)
Sorties : resultats/tableaux/*.csv et resultats/figures/*.{pdf,png}

Métriques (fenêtre = profil après préchauffage) :
  p95, p99      latence de bout en bout côté client (Locust), toutes requêtes
  violations    p95 glissante sur W = 30 s, évaluée toutes les 5 s, comparée au seuil L* ;
                durée cumulée en violation et nombre d'épisodes
  coût          réplicas-heures des services pilotés (réplicas prêts × Δ)
  stabilité     changements de consigne par heure (tous services pilotés)
  surcoût       durée de calcul de l'agent par cycle (M1 et M2)
"""
import json
import pathlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

RACINE = pathlib.Path(__file__).resolve().parent.parent
BRUT = RACINE / "resultats" / "brut"
TAB = RACINE / "resultats" / "tableaux"
FIG = RACINE / "resultats" / "figures"
W, PAS = 30.0, 5.0
GRAINES_RODAGE = {11}  # campagne principale : exécutions de rodage (hôte chargé par d'autres calculs), exclues

NOMS = {"C1_hpa": "C1 HPA natif", "C1b_reactif": "C1b Plancher seul", "C2_regle": "C2 Prédictif (règle)",
        "C3_mpc": "C3 Prédictif (MPC)", "C4_hybride": "C4 Hybride"}
COULEURS = {"C1_hpa": "#7f7f7f", "C1b_reactif": "#bcbd22", "C2_regle": "#ff7f0e", "C3_mpc": "#1f77b4",
            "C4_hybride": "#2ca02c"}
ORDRE = list(NOMS)


def seuil_slo():
    import yaml
    return float(yaml.safe_load((RACINE / "agent" / "config.yaml").read_text()).get("slo_p95_ms", 500))


def charger_execution(dossier):
    meta = json.loads((dossier / "meta.json").read_text())
    if not meta.get("termine"):
        return None
    loc = pd.read_csv(dossier / "locust.csv")
    if (dossier / "locust_cible.csv").exists():
        loc = pd.concat([loc, pd.read_csv(dossier / "locust_cible.csv")])
    ag = pd.read_csv(dossier / "agent.csv")
    return meta, loc.sort_values("t"), ag


def p95_glissante(loc, t0, t1):
    pts = np.arange(t0 + W, t1 + 1e-9, PAS)
    t, lat = loc.t.values, loc.latence_ms.values
    res = []
    for p in pts:
        m = (t > p - W) & (t <= p)
        res.append(np.percentile(lat[m], 95) if m.sum() >= 5 else np.nan)
    return pts, np.array(res)


def metriques(meta, loc, ag, L_etoile):
    t0 = meta["debut_charge"] + meta["prechauffage_s"]
    t1 = meta["fin_charge"]
    fen = loc[(loc.t >= t0) & (loc.t <= t1)]
    pts, p95g = p95_glissante(loc, t0, t1)
    viol = p95g > L_etoile
    episodes = int(np.sum(np.diff(np.concatenate([[0], viol.astype(int)])) == 1))
    a = ag[(ag.t >= t0) & (ag.t <= t1)]
    delta = meta["config_agent"]["periode_s"]
    changements = 0
    for _, g in ag[(ag.t >= t0 - delta) & (ag.t <= t1)].groupby("service"):
        c = g.sort_values("t").consigne.values
        changements += int(np.sum(c[1:] != c[:-1]))
    duree_h = (t1 - t0) / 3600
    par_cycle = a.groupby("cycle").agg(m1=("duree_m1_ms", "first"), m2=("duree_m2_ms", "sum"))
    # témoin de bruit : pendant le préchauffage, toutes les configurations sont identiques (1 réplica, base)
    prech = loc[(loc.t >= meta["debut_charge"] + 30) & (loc.t < t0)]
    return {
        "campagne": meta["campagne"], "profil": meta["profil"], "config": meta["config"],
        "graine": meta["graine"], "q": meta["q"], "rodage": meta["campagne"] == "principal" and meta["graine"] in GRAINES_RODAGE,
        "psi_moyenne": meta.get("psi_moyenne", np.nan), "p95_prechauffage_ms": prech.latence_ms.quantile(.95),
        "requetes": len(fen), "erreurs_pct": 100 * (1 - fen.ok.mean()),
        "p50_ms": fen.latence_ms.quantile(.5), "p95_ms": fen.latence_ms.quantile(.95),
        "p99_ms": fen.latence_ms.quantile(.99),
        "violation_s": PAS * int(np.nansum(viol)), "violation_pct": 100 * np.nanmean(viol),
        "episodes_violation": episodes,
        "replicas_heures": a.prets.sum() * delta / 3600,
        "replicas_moyens": a.groupby("cycle").prets.sum().mean(),
        "changements_par_h": changements / duree_h,
        "decision_ms": (par_cycle.m1 + par_cycle.m2).mean(),
        "prevision_ms": par_cycle.m2.mean(),
        "repli_pct": 100 * a["mode"].astype(str).str.startswith("repli").mean(),
    }


def ic95(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return (np.nan, np.nan)
    h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
    return (x.mean() - h, x.mean() + h)


def agreger(df):
    lignes = []
    cles = ["campagne", "profil", "config", "q"]
    for k, g in df.groupby(cles, dropna=False):
        ligne = dict(zip(cles, k))
        ligne["n"] = len(g)
        for m in ["p95_ms", "p99_ms", "violation_s", "violation_pct", "episodes_violation", "replicas_heures",
                  "replicas_moyens", "changements_par_h", "erreurs_pct", "decision_ms", "prevision_ms",
                  "repli_pct", "psi_moyenne", "p95_prechauffage_ms"]:
            ligne[m + "_moy"] = g[m].mean()
            ligne[m + "_med"] = g[m].median()
            lo, hi = ic95(g[m])
            ligne[m + "_ic_bas"], ligne[m + "_ic_haut"] = lo, hi
        lignes.append(ligne)
    return pd.DataFrame(lignes)


# ------------------------------------------------------------------ figures
def sauver(fig, nom):
    FIG.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIG / f"{nom}.pdf", bbox_inches="tight")
    fig.savefig(FIG / f"{nom}.png", bbox_inches="tight", dpi=160)
    plt.close(fig)


def fig_chronogramme(execs, campagne, profil, graine, L_etoile, services=("frontend", "cartservice"), nom=None):
    choix = {m["config"]: (m, loc, ag) for m, loc, ag in execs
             if m["campagne"] == campagne and m["profil"] == profil and m["graine"] == graine}
    if not choix:
        return
    configs = [c for c in ORDRE if c in choix]
    fig, axes = plt.subplots(2 + len(services), 1, figsize=(7.2, 2.0 * (2 + len(services))), sharex=True)
    m0, loc0, _ = choix[configs[0]]
    prof = pd.read_csv(RACINE / "charge" / "profils" / campagne / f"{profil}_g{graine}.csv")
    axes[0].plot(prof.t_s - m0["prechauffage_s"], prof.utilisateurs, color="black", lw=1,
                 label="charge générale" if m0.get("cible") else None)
    if m0.get("cible"):  # second générateur, centré sur le panier, lancé en même temps
        pc = pd.read_csv(RACINE / "charge" / "profils" / campagne / f"{m0['cible']}_g{graine}.csv")
        axes[0].plot(pc.t_s - m0["prechauffage_s"], pc.utilisateurs, color="#d62728", lw=1, ls="--",
                     label="rafales panier (2e générateur)")
        axes[0].legend(fontsize=7, loc="upper left")
    axes[0].set_ylabel("charge offerte\n(utilisateurs)")
    for c in configs:
        m, loc, ag = choix[c]
        t0 = m["debut_charge"] + m["prechauffage_s"]
        for i, s in enumerate(services):
            g = ag[(ag.service == s) & (ag.t <= m["fin_charge"])]
            axes[1 + i].step(g.t - t0, g.prets, where="post", color=COULEURS[c], label=NOMS[c], lw=1.3)
            axes[1 + i].set_ylabel(f"réplicas prêts\n{s}")
        pts, p95g = p95_glissante(loc, m["debut_charge"], m["fin_charge"])
        axes[-1].plot(pts - t0, p95g, color=COULEURS[c], lw=1.2, label=NOMS[c])
    pannes = m0["config_agent"].get("panne_prevision") or []
    if pannes:  # fenêtre de panne injectée, exprimée en temps de l'agent (t_rel) : on la ramène à l'axe
        _, _, ag0 = choix[configs[0]]
        t_agent0 = (ag0.t - ag0.t_rel).median()
        t0 = m0["debut_charge"] + m0["prechauffage_s"]
        for debut, fin in pannes:
            for ax in axes:
                ax.axvspan(t_agent0 + debut - t0, t_agent0 + fin - t0, color="#d62728", alpha=0.08, lw=0)
        axes[0].text(t_agent0 + pannes[0][0] - t0 + 3, axes[0].get_ylim()[1] * 0.92, "panne de prévision injectée",
                     fontsize=7, color="#d62728", va="top")
    axes[-1].axhline(L_etoile, color="red", ls="--", lw=1, label="seuil SLO $L^*$")
    axes[-1].set_yscale("log")
    axes[-1].set_ylabel("p95 glissante\n(ms, 30 s)")
    axes[-1].set_xlabel("temps depuis la fin du préchauffage (s)")
    for ax in axes:
        ax.set_xlim(-m0["prechauffage_s"], m0["fin_charge"] - m0["debut_charge"] - m0["prechauffage_s"])
        ax.axvline(0, color="grey", lw=0.6, ls=":")
        ax.grid(alpha=0.3)
    axes[1].legend(fontsize=7, ncol=3, loc="upper left")
    sauver(fig, nom or f"chronogramme_{campagne}_{profil}_g{graine}")


def fig_barres(res, campagne, profil, nom):
    r = res[(res.campagne == campagne) & (res.profil == profil)].set_index("config")
    configs = [c for c in ORDRE if c in r.index]
    if not configs:
        return
    mets = [("p95_ms", "latence p95 (ms)"), ("p99_ms", "latence p99 (ms)"),
            ("violation_s", "durée en violation (s)"), ("replicas_heures", "coût (réplicas·h)"),
            ("changements_par_h", "changements de consigne / h")]
    fig, axes = plt.subplots(1, len(mets), figsize=(12, 2.8))
    for ax, (m, titre) in zip(axes, mets):
        moy = r.loc[configs, m + "_moy"].values
        err = np.vstack([moy - r.loc[configs, m + "_ic_bas"].values, r.loc[configs, m + "_ic_haut"].values - moy])
        err = np.nan_to_num(np.clip(err, 0, None))
        ax.bar(range(len(configs)), moy, yerr=err, color=[COULEURS[c] for c in configs], capsize=3)
        ax.set_xticks(range(len(configs)))
        ax.set_xticklabels([c.split("_")[0] for c in configs])
        ax.set_title(titre, fontsize=9)
        ax.grid(axis="y", alpha=0.3)
    sauver(fig, nom)


def fig_cout_slo(df, nom):
    d = df[df.profil.isin(["rafales"]) & df.campagne.isin(["principal", "quantile"])]
    if d.empty:
        return
    fig, ax = plt.subplots(figsize=(5.2, 3.6))
    for c in ORDRE:
        g = d[(d.config == c) & (d.campagne == "principal")]
        if len(g):
            ax.scatter(g.replicas_heures, g.violation_s, color=COULEURS[c], label=NOMS[c], s=28)
    q = d[d.campagne == "quantile"]
    if len(q):
        m = q.groupby("q")[["replicas_heures", "violation_s"]].mean().sort_index()
        ax.plot(m.replicas_heures, m.violation_s, "k--", lw=1, marker="^",
                label="C4, balayage de q (moyenne, graines 61–62)")
        for qq, row in m.iterrows():
            ax.annotate(f"q={qq}", (row.replicas_heures, row.violation_s), fontsize=7, xytext=(3, 3),
                        textcoords="offset points")
    ax.set_xlabel("coût (réplicas·heures)")
    ax.set_ylabel("durée en violation du SLO (s)")
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.01), frameon=False)
    sauver(fig, nom)


def fig_prevision_en_ligne(execs, nom):
    """Charge mesurée et borne haute prévue (décalée de k_start pas) pour le frontend, en ligne."""
    for m, loc, ag in execs:
        if m["campagne"] == "principal" and m["config"] == "C4_hybride":
            g = ag[ag.service == "frontend"].sort_values("cycle").reset_index(drop=True)
            delta = m["config_agent"]["periode_s"]
            ks = max(1, int(np.ceil(m["config_agent"]["t_start_s"]["frontend"] / delta)))
            t0 = m["debut_charge"] + m["prechauffage_s"]
            fig, ax = plt.subplots(figsize=(7.2, 2.6))
            ax.plot(g.t - t0, g.lam, color="black", lw=1.2, label="débit mesuré λ(t)")
            ax.plot(g.t - t0 + ks * delta, pd.to_numeric(g.lam_q_ks, errors="coerce"), color="#2ca02c", lw=1.2,
                    label=f"borne haute prévue $\\hat\\lambda^q_{{t+k_{{start}}}}$ (k={ks})")
            ax.plot(g.t - t0 + ks * delta, pd.to_numeric(g.lam_med_ks, errors="coerce"), color="#2ca02c", lw=0.8,
                    ls=":", label="médiane prévue")
            ax.set_xlabel("temps (s)")
            ax.set_ylabel("requêtes/s (frontend)")
            ax.grid(alpha=0.3)
            ax.legend(fontsize=7)
            sauver(fig, nom)
            return


def couverture_en_ligne(execs):
    """Couverture empirique de la borne haute à k_start pendant les campagnes (tous services, C3/C4)."""
    lignes = []
    for m, loc, ag in execs:
        if m["config"] not in ("C3_mpc", "C4_hybride", "C2_regle"):
            continue
        delta = m["config_agent"]["periode_s"]
        for s, g in ag.groupby("service"):
            g = g.sort_values("cycle").reset_index(drop=True)
            ks = max(1, int(np.ceil(m["config_agent"]["t_start_s"][s] / delta)))
            prevu = pd.to_numeric(g.lam_q_ks, errors="coerce").values[:-ks]
            reel = pd.to_numeric(g.lam, errors="coerce").values[ks:]
            ok = ~np.isnan(prevu) & ~np.isnan(reel) & (reel > 0.5)
            if ok.sum():
                lignes.append({"campagne": m["campagne"], "profil": m["profil"], "config": m["config"],
                               "q": m["q"], "graine": m["graine"], "service": s, "n": int(ok.sum()),
                               "couverture": float(np.mean(reel[ok] <= prevu[ok]))})
    return pd.DataFrame(lignes)


def main():
    L_etoile = seuil_slo()
    execs = []
    for meta_f in sorted(BRUT.glob("*/*/meta.json")):
        if meta_f.parent.parent.name == "essai" and "--essai" not in sys.argv:
            continue
        r = charger_execution(meta_f.parent)
        if r:
            execs.append(r)
    if not execs:
        print("aucune exécution terminée")
        return
    df = pd.DataFrame([metriques(m, loc, ag, L_etoile) for m, loc, ag in execs])
    TAB.mkdir(parents=True, exist_ok=True)
    df.to_csv(TAB / "par_execution.csv", index=False)
    # statistiques sans les exécutions de rodage (elles restent dans par_execution.csv)
    execs = [(m, loc, ag) for m, loc, ag in execs
             if not (m["campagne"] == "principal" and m["graine"] in GRAINES_RODAGE)]
    df = df[~df.rodage]
    res = agreger(df)
    res.to_csv(TAB / "resume.csv", index=False)
    couv = couverture_en_ligne(execs)
    if len(couv):
        couv.to_csv(TAB / "couverture_en_ligne.csv", index=False)
    pd.set_option("display.width", 220)
    # résumé compact (tient dans un terminal de 100 colonnes) ; tout le détail est dans resume.csv
    cols = {"campagne": "campagne", "config": "config", "q": "q", "n": "n", "p95_ms_moy": "p95 ms",
            "p99_ms_moy": "p99 ms", "violation_s_moy": "viol. s", "replicas_heures_moy": "coût r.h",
            "changements_par_h_moy": "chang./h", "decision_ms_moy": "décision ms"}
    court = res[list(cols)].rename(columns=cols).round({"p95 ms": 0, "p99 ms": 0, "viol. s": 0, "coût r.h": 2,
                                                         "chang./h": 0, "décision ms": 0})
    for c in ["p95 ms", "p99 ms", "viol. s", "chang./h", "décision ms"]:
        court[c] = court[c].astype("Int64")
    print(court.to_string(index=False))
    for camp, prof in df[["campagne", "profil"]].drop_duplicates().itertuples(index=False):
        if camp == "quantile":  # une seule configuration (C4) à plusieurs q : voir cout_slo et le tableau
            continue
        fig_barres(res, camp, prof, f"barres_{camp}_{prof}")
        g = sorted(df[(df.campagne == camp) & (df.profil == prof)].graine.unique())[0]
        services = ("frontend", "cartservice") if camp != "panier" else ("cartservice", "frontend")
        fig_chronogramme(execs, camp, prof, g, L_etoile, services=services)
    fig_cout_slo(df, "cout_slo")
    fig_prevision_en_ligne(execs, "prevision_en_ligne")
    print(f"\nfigures : {FIG.relative_to(RACINE)}/   tableaux : {TAB.relative_to(RACINE)}/")


if __name__ == "__main__":
    main()
