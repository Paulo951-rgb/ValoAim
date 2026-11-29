# PHASE 1 — Audit technique de l'environnement

> Statut : **audit réellement exécuté** (commandes lancées dans l'environnement de travail, résultats ci‑dessous).
> Aucune valeur de ce document n'est théorique : chaque ligne correspond à une sortie de commande observée.

---

## 1. Périmètre et conformité (à lire en premier)

Ce projet est un **banc d'expérimentation en vision par ordinateur** destiné à un **jeu de test autonome, contrôlé par ses développeurs**, qui expose une **interface d'entrée documentée et autorisée**.

Ce que le logiciel fera :
- traiter de vraies images du jeu de test ;
- détecter / suivre des bots et estimer la tête ;
- calculer une correction de visée ;
- transmettre cette correction **exclusivement via l'interface autorisée du jeu de test**.

Ce que le logiciel ne fera **pas** (hors périmètre, refusé) :
- cibler un jeu multijoueur commercial en production (VALORANT ou autre) ;
- contourner un anti‑triche, lire la mémoire d'un processus, injecter un pilote, utiliser un DMA ;
- inventer une API d'entrée non documentée. **Si aucune interface autorisée n'existe, le développement du contrôleur s'arrête et une proposition d'intégration est faite aux développeurs du jeu** (cf. exigence §11 du cahier des charges).

---

## 2. Environnement d'exécution RÉEL (constaté)

| Élément | Constat réel |
|---|---|
| Système | Debian GNU/Linux 13 (trixie), noyau 6.8.0‑1055‑gke, x86_64 |
| Nature | Conteneur (Kubernetes : `runtime-swhcqcwaxkpbzcsb`) |
| CPU | 4 vCPU — AMD EPYC 9B14 |
| RAM | 15 Gio (≈ 13 Gio disponibles) |
| GPU | **Aucun** (`nvidia-smi` absent ; aucun device GPU) |
| Affichage | **Aucun** (`DISPLAY` vide, pas de Xvfb) |
| Python | 3.13.15, pip 26.2.2 |
| Bibliothèques CV/ML | **Aucune installée** (ni numpy, ni opencv, ni torch, ni onnxruntime) |
| Réseau sortant | OK (pypi.org → 200, github.com → 200) |
| Wine / cross‑compilation Windows | Absent |
| Dépôt `project/` | **Vide** (0 commit, aucun fichier) |

### 2.1 Ce qui est ABSENT (et bloquant)

| Élément requis par le cahier des charges | Présent ? |
|---|---|
| Le **jeu de test autonome** (exécutable) | **Non** — aucun binaire trouvé sur le système |
| Sa **documentation** (capture, entrées, FOV, sensibilité) | **Non** — aucun document |
| L'**interface d'entrée autorisée** du jeu | **Non** — inconnue |
| Des **images réelles** du jeu (frames de référence) | **Non** |
| Un **dataset** (personnages, têtes, hitboxes, occlusions) | **Non** |
| La **machine cible Windows 11 + GPU** | **Non** — l'environnement est Linux sans GPU |
| Le **modèle matériel GPU** (pour choisir le backend d'inférence) | **Non** |

---

## 3. Conséquences directes (sans complaisance)

1. **La validation de bout en bout (§17) est impossible dans cet environnement.** Elle exige le jeu Windows, un GPU et l'API d'entrée. Je ne peux ni lancer le jeu, ni capturer une frame réelle, ni observer un mouvement.
2. **Les composants Windows‑only** (Windows Graphics Capture, DXGI Desktop Duplication, injection d'entrée autorisée) peuvent être **écrits** ici mais **ne peuvent pas être testés** ici. Ils seront livrés avec la mention explicite « non testé sur cible » tant qu'ils n'auront pas tourné sur Windows 11.
3. **L'inférence sur GPU** (CUDA / DirectML / TensorRT) ne peut pas être validée ici (pas de GPU). Seul le chemin **CPU (ONNX Runtime CPU)** est exécutable et mesurable dans ce conteneur.
4. Toute affirmation du type « capture à 240 FPS » ou « latence < 5 ms » serait **fausse** si produite ici : ce sont des cibles de conception, pas des mesures.

Ce que je peux faire **réellement et dès maintenant**, sans le jeu :
- les modules **purs et testables** : moteur mathématique, contrôleurs (P/PID/courbes), tracking (Kalman / ByteTrack), logique de sélection de cible, schéma de configuration, métriques P50/P95/P99 ;
- un **jeu de test synthétique** (que je développe) servant de source de vérité pour valider le pipeline hors Windows ;
- une **source de capture « replay »** (dossier d'images / vidéo) pour rejouer des frames et mesurer ;
- la **couche d'abstraction de capture** avec un backend `Replay`/`Synthetic` (testable ici) et un backend `WGC/DXGI` (écrit, non testé ici) ;
- l'**interface web** (dashboard) servie sur le port 12000, démontrable dans ce conteneur.

---

## 4. Risques identifiés

| Risque | Impact | Mitigation proposée |
|---|---|---|
| Le jeu de test n'est pas fourni | Impossible d'aller au‑delà d'un banc synthétique | **Demander le binaire + docs** (cf. doc 03) |
| Aucune API d'entrée autorisée connue | Le module H (contrôleur) ne peut pas être « réel » | Audit de l'API du jeu ; sinon proposition aux devs |
| Pas de GPU ici | Backend d'inférence non validable localement | Détection matérielle auto + backend CPU par défaut testé |
| Linux ≠ Windows 11 | Code capture/entrée non testable localement | CI Windows + tests sur cible avant toute annonce |
| Pas de dataset | Détection non entraînable ici | Utiliser un modèle pré‑entraîné + fine‑tune sur cible |

---

## 5. Conclusion de l'audit

L'environnement de travail permet de **concevoir, coder et tester les briques pures et le banc synthétique**, mais **pas** de réaliser le test réel demandé au §17.

**Décision :** ne pas commencer le développement « plein » tant que les éléments de la section 2.1 ne sont pas fournis. Passer d'abord à la proposition d'architecture (doc 02) et à la liste de questions bloquantes (doc 03).

---

## Mise à jour 2026-11-29 — état après développement

L'audit ci-dessus décrit l'environnement **initial** (dépôt vide, aucune dépendance).
Depuis, le dépôt contient le moteur AimLab, les tests et les outils décrits dans
`README.md` et `docs/14-audit-corrections.md`.

Ce qui n'a **pas** changé :

- aucun binaire du jeu de test n'est disponible ;
- aucune machine Windows 11/GPU n'est disponible ;
- aucun plugin Unreal compilé n'existe ;
- la validation de bout en bout dans le jeu réel reste impossible ici.

Le simulateur `harness/unreal_sim.py` et `aimlab e2e-unreal` valident le protocole et
le chemin de commande, **pas** le jeu. Voir `docs/13-unreal-integration.md`.
