# PHASE 1/2 — Questions bloquantes (à répondre avant le développement)

> Règle du cahier des charges (§21) : « Si une information manque, demande la documentation nécessaire plutôt que de l'inventer. »
> Les points ci‑dessous ne peuvent pas être devinés sans produire de faux résultats. Répondre à ceux marqués **[BLOQUANT]** est nécessaire pour les phases indiquées.

---

## A. Le jeu de test

1. **[BLOQUANT — phases 3,9,10,12]** Où se trouve le **jeu de test autonome** ? Fournir l'exécutable (build Windows), et/ou un dépôt/documentation.
2. **[BLOQUANT]** Le jeu tourne‑t‑il en **fenêtré sans bordure** ou en plein écran exclusif ? (WGC ne capture pas le plein écran exclusif.)
3. Le jeu expose‑t‑il une **source de capture officielle** (texture partagée, flux vidéo, socket d'images) ? Si oui, format et accès ?
4. Le jeu a‑t‑il des **bots / personnages / hitboxes** documentés ? Fournir la liste des classes/IDs à détecter.

## B. L'interface d'entrée autorisée (le point le plus critique)

5. **[BLOQUANT — phase 7]** Quelle est l'**interface d'entrée documentée et autorisée** pour déplacer la visée ?
   - API HTTP/WebSocket ? Endpoint + schéma (ex. `{"dyaw":…, "dpitch":…}`) ?
   - Périphérique d'entrée virtuel ? (nom, protocole)
   - API interne / SDK du jeu ?
   - Télémétrie en lecture seule (position viseur) via shared memory / fichier / socket ?
6. **[BLOQUANT]** Comment **lire la position actuelle du viseur** (yaw/pitch ou coordonnées écran) via une interface autorisée ?
7. Le jeu expose‑t‑il un **état de tir** (tir maintenu) pour que l'activation respecte « le joueur conserve le contrôle du tir » ?

> Si aucune de ces interfaces n'existe : je m'arrête à la phase 6 (math) et je rédige une **proposition d'intégration** pour les développeurs (exigence §11). Je n'inventerai pas d'API.

## C. Calibration visée (nécessaire au module mathématique)

8. **[BLOQUANT — phase 6]** **FOV** du jeu (horizontal / vertical, en degrés) ?
9. **Sensibilité** in‑game (et unité : eDPI, degrés/compteur, multiplicateur) ?
10. Existe‑t‑il une **procédure de calibration** fournie par le jeu (ex. viser un point, mesurer le delta) ? Sinon j'en proposerai une.

## D. Données & modèle de détection

11. **[BLOQUANT — phase 4]** Fournir un **dataset** ou des **frames de référence** du jeu (personnages, têtes, occlusions), avec annotations si possible.
12. Contraintes de classes : combien de **types de personnages**, quelles **couleurs/équipes** à distinguer (adversaire vs allié) ?
13. Un **modèle pré‑entraîné** est‑il imposé (YOLO/RT‑DETR/pose) ou libre choix ?
14. Y a‑t‑il des **hitboxes** exposées par le jeu (fichier de config, API) pour servir de vérité terrain ?

## E. Cible matérielle Windows

15. **[BLOQUANT — phases 3,7,12]** Caractéristiques de la **machine Windows 11 cible** : CPU, **modèle exact du GPU**, VRAM, RAM.
16. Résolution(s) et **fréquence d'écran** visées (ex. 1920×1080 @ 144 Hz, 2560×1440 @ 240 Hz) ?
17. Contraintes d'installation : accès administrateur ? installation offline ? signature de l'exécutable requise ?

## F. Scénarios de validation (§16)

18. Le jeu fournit‑il un **mode entraînement / bots scriptables** pour les 10 scénarios (immobile, mouvement, multi, changement brusque, occlusion, cibles proches, disparition, réapparition, résolutions, session longue) ?
19. Comment **observer objectivement** le mouvement de visée (télémétrie du jeu, enregistrement vidéo, logs) ?

## G. Périmètre & conformité

20. **[BLOQUANT]** Confirmez‑vous que la cible est **exclusivement** le jeu de test autonome de vos développeurs (et non un jeu multijoueur commercial en production) ?
21. Confirmez‑vous l'usage **uniquement** d'interfaces documentées/autorées (pas d'injection, pas de lecture mémoire, pas de DMA) ?

---

### Priorité minimale pour démarrer réellement

Sans A1, B5, B6, C8, C9, D11, E15 : je peux seulement livrer le **banc synthétique + briques pures testées ici** (math, tracking, sélection, UI, métriques). Toutes les phases « réelles » (capture réelle, détection réelle, contrôleur réel, E2E) resteront **bloquées et signalées comme telles**.
