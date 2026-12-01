# Agent hybride d'autoscaling de microservices

**Projet 8 — Réseaux Haut Débit et Applications (INSAT, RT4, 2026-2027), encadré par Kamel Karoui.**

Ce dépôt contient tout le nécessaire pour déployer et exécuter notre solution sur un seul poste Linux :

- un cluster Kubernetes local (**kind**, 2 nœuds) qui héberge l'application de microservices **Online Boutique** (Google) ;
- l'observabilité : **Linkerd** (débit et latence par service, sans toucher au code), **Prometheus**, **Grafana** et **metrics-server** ;
- un générateur de charge **Locust**, qui rejoue des profils synthétiques et une trace publique (Wikipédia) ;
- **l'agent hybride**. À chaque période Δ = 10 s, il prévoit la charge avec une borne haute d'incertitude (régression quantile conformalisée), décide du nombre de réplicas par **contrôle prédictif (MPC)**, puis applique un **plancher réactif** et une **stabilisation des descentes** ;
- les scripts de calibration, de campagnes comparatives (HPA natif contre agent) et d'analyse statistique.

Rien n'est installé sur le système : les outils (kind, kubectl, linkerd) sont téléchargés dans `outils/`, l'environnement Python dans `.venv/`, et le kubeconfig reste dans `outils/kubeconfig` (le `~/.kube` de l'utilisateur n'est pas touché). `./nettoyer.sh` supprime tout ce qui a été créé hors du dossier.

```
                 requêtes HTTP                  « scrape » 5 s
  Locust ──────────────────▶ Online Boutique ──────────────▶ Prometheus
 (ns bench)                  (ns boutique,                  (ns monitoring)
                              proxys Linkerd)                    │ PromQL
                                   ▲                             ▼
                                   │ patch scale          ┌──────────────────────────────────────┐
                                   └───── API Kubernetes ◀─│ Agent hybride (ns autoscaling), Δ=10 s │
                                                          │ M1 perception → M2 prévision quantile │
                                                          │ → M3 MPC  ┐                           │
                                                          │ M4 plancher réactif ┘→ M5 arbitrage   │
                                                          │ → M6 stabilisation → M7 application   │
                                                          └──────────────────────────────────────┘
                                                                      │ traces CSV (volume de l'hôte)
                                                                      ▼
                                                                 resultats/brut/
```

---

## 1. Prérequis

| Élément | Minimum | Testé avec |
|---|---|---|
| Système | Linux x86-64 | EndeavourOS (noyau 7.3) |
| Docker | 24 ou plus, démon démarré, utilisateur dans le groupe `docker` | Docker 29.1 |
| Processeur / mémoire | 4 cœurs, 16 Go de RAM (le cluster en utilise ~4 Go) | i5-1235U (12 threads), 32 Go |
| Disque | 10 Go libres (images Docker) | |
| Python | 3.12 ou plus, avec le module `venv` | Python 3.14 |
| Réseau | Internet lors de la première installation (≈3 Go d'images) | |
| Outils système | `bash`, `curl`, `sha256sum`, `watch`, `xdg-open` (facultatif) | |

> La latence mesurée dépend du CPU disponible. Avant chaque exécution, le banc attend que la pression CPU de l'hôte (Linux PSI) retombe sous 25 %, puis l'enregistre comme variable de contrôle. Les mesures sont plus nettes si le poste n'exécute rien de lourd pendant les campagnes.

---

## 2. Installation pas à pas (≈ 15 min la première fois)

### 2.1 Récupérer le projet

```bash
git clone https://github.com/Ahmedxsaad/rhd-autoscaling-hybride.git   # dépôt privé : accès sur invitation
cd rhd-autoscaling-hybride
```

### 2.2 Tout installer d'un coup

```bash
./installer.sh
```

Le script est **idempotent** : on peut le relancer sans risque. Il enchaîne les 7 étapes ci-dessous, que l'on peut aussi lancer une par une :

| Étape | Commande | Ce qu'elle fait | Durée |
|---|---|---|---|
| 1 | `./scripts/01-outils.sh` | Télécharge kind v0.33.0, kubectl v1.37.0 et linkerd edge-26.10.2 dans `outils/`, en vérifiant leurs sommes SHA-256 | 30 s |
| 2 | `./scripts/02-cluster.sh` | Crée le cluster kind `autoscaling` (control-plane + worker, Kubernetes 1.37) ; `resultats/` et `charge/` sont montés dans le worker | 2 min |
| 3 | `./scripts/03-linkerd.sh` | Installe les CRD Gateway API, puis Linkerd (certificats générés sur place) et lance `linkerd check` | 2 min |
| 4 | `./scripts/04-observabilite.sh` | Installe metrics-server (nécessaire au HPA natif), Prometheus (collecte toutes les 5 s) et Grafana | 2 min |
| 5 | `./scripts/05-boutique.sh` | Déploie Online Boutique v0.10.7 dans le namespace `boutique` avec injection Linkerd et nos réglages (limites CPU, sondes) | 3-5 min |
| 6 | (dans `installer.sh`) | Crée `.venv/` et installe `requirements.txt` | 1 min |
| 7 | `./scripts/06-agent.sh` | Entraîne le modèle de prévision s'il n'existe pas (≈2 min), construit l'image `agent-hybride:1.0`, la charge dans kind, applique le RBAC et le Deployment de l'agent (0 réplica) | 3 min |

Si tout s'est bien passé, le script se termine par `Installation terminée.`

### 2.3 Vérifier le déploiement

```bash
./verifier.sh
```

Le script contrôle point par point les outils, les 2 nœuds, Linkerd, les 11 services d'Online Boutique, Prometheus, la présence des métriques par service, l'image et le modèle de l'agent, les **tests de contrat** des modules (15 tests), le **moindre privilège** RBAC de l'agent et, s'ils existent, les résultats. Chaque ligne affiche ✓ ou ✗.

Pour travailler à la main avec le cluster, chargez d'abord l'environnement du projet :

```bash
source env.sh          # kubectl, kind et linkerd du dossier, kubeconfig local
kubectl get pods -A
```

---

## 3. Exécuter et démontrer le système

Tout passe par `./demo.sh <commande>` (`./demo.sh` sans argument affiche l'aide).

Scénario conseillé, dans deux terminaux :

```bash
./demo.sh etat            # 1. état du cluster : nœuds, Linkerd, boutique, Prometheus, agent
./demo.sh boutique        # 2. ouvre la boutique sur http://localhost:8080
./demo.sh grafana         # 3. ouvre le tableau de bord sur http://localhost:3000
./demo.sh agent           # 4. démarre l'agent hybride (C4)
./demo.sh suivre          # 5. (terminal 2) décisions de l'agent, cycle par cycle
./demo.sh rafale          # 6. (terminal 1) envoie trois rafales de charge (≈8 min) et affiche les réplicas
./demo.sh arreter         # 7. arrête la charge et l'agent, remet 1 réplica par service
```

Autres commandes :

| Commande | Rôle |
|---|---|
| `./demo.sh agent regle` / `mpc` / `reactif` / `observateur` | démarre l'agent avec une autre stratégie (C2, C3, C1b, observation seule) |
| `./demo.sh repli` | démarre l'agent hybride avec une **panne de prévision injectée** entre t = 60 s et t = 180 s : le mode passe à `repli`, le plancher réactif prend le relais et la boucle continue |
| `./demo.sh hpa` | remplace l'agent par le **HPA natif** de Kubernetes (référence C1) |
| `./demo.sh resultats` | régénère les tableaux et figures à partir des campagnes et ouvre le dossier |

Dans `./demo.sh suivre`, chaque cycle affiche par service : débit mesuré λ, latence p95, réplicas prêts, borne haute prévue λ̂q à k_start, les consignes `r_pred` (MPC), `r_react` (plancher) et `r_cible` (après arbitrage et stabilisation), le mode (`nominal` ou `repli`), le verdict SLO et le service le plus probablement saturé.

---

## 4. Reproduire les expériences

Les commandes suivantes utilisent l'environnement Python du projet (`.venv/bin/python`).

| Étape | Commande | Sorties | Durée |
|---|---|---|---|
| Calibration : capacité µ par réplica, délai de démarrage T_start | `.venv/bin/python experiences/calibrer.py rampe regime demarrage` | `resultats/calibration/` | ≈ 20 min |
| Entraînement et évaluation hors ligne de la prévision | `.venv/bin/python experiences/entrainer_prevision.py` | `agent/modele/prevision.pkl`, `resultats/prevision/evaluation.json` | ≈ 2 min |
| Campagne principale (rafales, 5 configurations, graines 11 à 15 ; la 11 sert de rodage) | `.venv/bin/python experiences/campagne.py principal` | `resultats/brut/principal/` | ≈ 3 h 45 |
| Autres campagnes (32 exécutions) | `… campagne.py repli paliers wikimedia panier quantile` | `resultats/brut/<plan>/` | ≈ 4 h 50 |
| Essai rapide de la chaîne (une exécution courte) | `… campagne.py principal --essai --seulement C4_hybride` | `resultats/brut/essai/` | 5 min |
| Analyse : métriques, intervalles de confiance, figures | `.venv/bin/python experiences/analyser.py` | `resultats/tableaux/`, `resultats/figures/` | 15 s |
| Comparaisons appariées (Wilcoxon), chiffres et tableaux du rapport | `.venv/bin/python experiences/chiffres_rapport.py` | `rapport/chiffres.tex`, `rapport/generes/` | 5 s |
| Figures de calibration et des profils | `.venv/bin/python experiences/figures_rapport.py` | `resultats/figures/` | 10 s |

Les campagnes reprennent là où elles se sont arrêtées : une exécution terminée n'est jamais relancée. Pour en refaire une, supprimez son dossier dans `resultats/brut/`.

**Configurations comparées** (mêmes bornes [1, 8], même cible ρ* = 50 %, mêmes profils et graines) :

| Config. | Mécanisme | Rôle dans l'ablation |
|---|---|---|
| C1 HPA natif | HPA Kubernetes sur le CPU (cible 50 %), l'agent ne fait qu'observer | méthode classique seule (référence de l'état de l'art) |
| C1b Plancher seul | plancher réactif + stabilisation, sur le même signal que l'agent (débit / capacité) | classique sur notre signal |
| C2 Prédictif (règle) | prévision quantile + équation (2), sans plancher | IA seule, stratégie simple |
| C3 Prédictif (MPC) | prévision quantile + MPC simplifié (équation 3), sans plancher | IA seule |
| C4 Hybride | prévision + MPC + plancher réactif + stabilisation (équation 4) | agent hybride |

**Métriques** : latences p95 et p99 de bout en bout (côté client) ; durée en violation du SLO (p95 glissante sur 30 s > L* = 500 ms) ; coût en réplicas-heures ; changements de consigne par heure (stabilité) ; temps de décision de l'agent (surcoût).

### Résultats obtenus (57 exécutions, décembre 2026)

Comparaisons appariées : chaque paire reçoit exactement la même charge (même profil, même graine). Test des rangs signés de Wilcoxon.

| Comparaison | Durée en violation du SLO | Latence p95 | Coût (réplicas-heures) |
|---|---|---|---|
| C4 hybride vs C1 HPA natif (12 paires) | **−39 %** (p = 0,023) | **−18 %** (p = 0,021) | +40 % |
| C3 IA seule vs C1 HPA natif (10 paires) | −24 % (n.s.) | **−26 %** (p = 0,010) | +27 % |
| C4 hybride vs C3 IA seule (10 paires) | −25 % (n.s.), changements de consigne −41 % (p = 0,002) | +8 % (n.s.) | +11 % |

- Rampes et plateaux, trace Wikipédia jamais vue : **aucune violation** pour C4 sur toutes les graines (le HPA et l'IA seule en ont).
- Panne de prévision injectée : 15 s de violation pour C4 (le plancher prend le relais) contre 45 s pour C3 (consigne figée).
- Le HPA ne met jamais `cartservice` à l'échelle (saturation par la concurrence, CPU bas) ; l'agent le monte à 3 réplicas.
- Surcoût de l'agent : 85 ms par cycle pour 5 services (< 1 % de Δ).

Détail, figures et limites : `rapport/rapport.pdf`, sections 8 et 9.

---

## 5. Paramètres (`agent/config.yaml`)

| Paramètre | Valeur | Signification |
|---|---|---|
| `periode_s` | 10 | Δ, période de la boucle de contrôle |
| `horizon` | 6 | H, nombre de pas prévus (60 s > T_start maximal de 26 s) |
| `quantile` | 0.9 | q, niveau de la borne haute de prévision |
| `rho_cible` | 0.5 | ρ*, utilisation visée par réplica (identique à la cible du HPA natif) |
| `r_min`, `r_max` | 1, 8 | bornes du nombre de réplicas |
| `mu` | mesuré | µ_s, débit soutenable par réplica (req/s), issu de la calibration |
| `t_start_s` | mesuré | délai de démarrage d'un réplica, issu de la calibration |
| `mpc` | c_r = 1, c_v = 8, c_Δ = 0,5 | poids du coût, du déficit de capacité et du changement |
| `stabilisation` | 60 s, 1 réplica/cycle | temporisation et pas maximal des descentes |
| `slo_p95_ms` | 500 | seuil SLO L* |

---

## 6. Organisation du dépôt

```
installer.sh  verifier.sh  demo.sh  nettoyer.sh  env.sh  requirements.txt
scripts/        étapes d'installation 01 à 06
cluster/        configuration du cluster kind
k8s/            manifestes : boutique/ (Online Boutique + nos réglages), linkerd/, monitoring/
                (Prometheus, Grafana), metrics-server/, agent/ (RBAC + Deployment)
agent/          code de l'agent : agent_hybride/ (M1 à M7), tests/, Dockerfile, config.yaml
charge/         locustfile.py, profils de charge, trace Wikimedia (donnees/)
experiences/    calibrer.py, entrainer_prevision.py, campagne.py, analyser.py, chiffres_rapport.py,
                figures_rapport.py, suivre.py, banc.py
resultats/      calibration/, prevision/, tableaux/, figures/ (brut/ : traces de chaque exécution)
rapport/        rapport (article scientifique, LaTeX + PDF) ; compiler.sh
video/          vidéos : scènes de terminal réelles (scenes/, sessions/), diapositives (diapos/),
                narrations (scenarios/), rendu et montage (rendu_terminal.py, assembler.py)
sujet/          énoncé, livrable de conception
```

### Régénérer les livrables

| Livrable | Commande | Remarque |
|---|---|---|
| Rapport (PDF) | `rapport/compiler.sh` | nécessite une distribution LaTeX (pdflatex, bibtex) |
| Vidéo d'installation et de test | `video/enregistrer.sh` puis `.venv/bin/python video/assembler.py video/scenarios/installation.yaml video/installation.mp4` | l'enregistrement réinstalle le cluster (≈ 25 min) ; voix de synthèse piper (`~/.local/bin/piper`, modèle `fr_FR-tom-medium` dans `video/voix/`) et ffmpeg |
| Pitch | `.venv/bin/python video/assembler.py video/scenarios/pitch.yaml video/pitch.mp4` | diapositives : `video/diapos/pitch.tex` |
| README au format Word | `scripts/readme-word.sh` | LibreOffice, avec un profil temporaire |

---

## 7. Désinstallation

```bash
./nettoyer.sh          # supprime le cluster kind, le réseau Docker « kind » s'il est inutilisé et l'image de l'agent
./nettoyer.sh --tout   # supprime aussi l'image kindest/node
```

Les résultats et le code restent dans le dossier. Pour tout effacer, supprimez ensuite le dossier lui-même.

---

## 8. Dépannage

| Symptôme | Cause probable / solution |
|---|---|
| `permission denied … docker.sock` | l'utilisateur n'est pas dans le groupe `docker` (ou le démon n'est pas démarré) |
| `kind create cluster` échoue avec « too many open files » | limites inotify trop basses : `sudo sysctl fs.inotify.max_user_instances=512 fs.inotify.max_user_watches=524288` |
| des pods restent en `ContainerCreating` | premier téléchargement des images : attendre, puis relancer `./installer.sh` |
| `linkerd check` échoue | relancer `./scripts/03-linkerd.sh` ; vérifier que les CRD Gateway API sont installées |
| latences très élevées même au repos | CPU de la machine saturé par d'autres applications : les fermer |
| `./demo.sh boutique` : port 8080 occupé | libérer le port ou modifier le port dans `demo.sh` |
| le cluster ne répond plus après un redémarrage du poste | `docker start autoscaling-control-plane autoscaling-worker`, attendre 1 min, puis `./verifier.sh` ; en cas d'échec, `./nettoyer.sh && ./installer.sh` |
| l'agent reste en mode `repli` | normal pendant les 2 premières minutes (historique de 12 mesures nécessaire), sinon voir `kubectl -n autoscaling logs deploy/agent-hybride` |

---

## 9. Versions utilisées

kind v0.33.0 · Kubernetes v1.37.0 (kindest/node) · kubectl v1.37.0 · Linkerd edge-26.10.2 · Gateway API v1.5.1 ·
Online Boutique v0.10.7 · Prometheus v3.16.0 · Grafana 13.3.1 · metrics-server v0.9.1 · Locust 2.47.0 ·
Python 3.14 · scikit-learn 1.9.1 · numpy 2.5.5 · pandas 3.1.2 · client Kubernetes Python 37.0.3.
