# Limites connues

Cette liste est volontairement explicite. Une fonctionnalité non testée dans son
environnement réel n'est pas déclarée opérationnelle.

## Intégration jeu

- **Plugin Unreal non compilé et non exécuté.** Le code source est fourni dans
  `unreal/ValoAimBridge` et implémente le contrat, mais il doit être compilé,
  branché sur votre `IValoAimTargetProvider` / `IValoAimWeaponUser`, puis validé
  dans votre jeu. Le simulateur Python ne prouve que le protocole.
- Le plugin ne peut pas forcer l'adresse d'écoute du module HTTP Unreal :
  configurez `[HTTPServer.Listeners] DefaultBindAddress=127.0.0.1` (et
  éventuellement `ListenerOverrides=(Port=7777,BindAddress=127.0.0.1)`) dans le
  projet, sinon le serveur peut écouter plus largement. Le client Python refuse
  par défaut un endpoint non local.
- Aucun test contre un vrai jeu, un vrai camp d'entraînement ou de vrais bots.
- Aucun backend de capture Windows validé ici (WGC/DXGI non exécutés).
- Capture d'une zone (crop) : le merge des acteurs natifs est désactivé car
  l'origine du viewport dans la zone n'est pas connue. Utilisez une capture plein
  viewport pour l'assistance native. La capture d'une fenêtre est mise à l'échelle
  en supposant que le client de fenêtre correspond au viewport du jeu.
- Le tir automatique n'a été validé que contre le simulateur et les tests
  unitaires, jamais contre le système d'arme réel du jeu.
- Le plugin exige `IsTrainingRangeActive` **et** `IsTrainingRangeAuthorized`,
  un acteur `bIsBot`, une tête fiable et un joueur vivant. Ces gardes sont
  vérifiées par des tests statiques de source, pas par une exécution Unreal.
- Les commandes `aim`/`fire` portent `command_seq`, `timestamp` et `ttl_ms` ;
  le plugin refuse doublons, ordre inversé et commandes expirées. La validation
  bout en bout de cette enveloppe dans le jeu reste à faire.
- `head_authoritative` est `false` pour une projection anatomique ; le plugin
  abaisse alors la confiance à 0,5. Ne traitez pas cette valeur comme une tête
  native.
- Le plugin envoie `distance_m: null` lorsque la caméra ne permet pas de mesurer
  la distance. ValoAim refuse alors l'assistance et le tir pour cette cible au
  lieu de supposer une distance nulle.
- Le timeout du handler HTTP Unreal attend la fin du travail déjà lancé sur le
  game thread pour ne jamais appliquer une commande en retard. Un game thread
  bloqué peut donc retarder la réponse HTTP ; ce n'est pas un timeout masqué.

## Modèle de détection

- 8 classes seulement : `iso, jett, neon, phoenix, raze, reyna, waylay, yoru`.
  Les autres agents sont `unknown` ; aucune identité n'est inventée.
- Si un modèle n'expose pas ses noms de classes, ValoAim affiche `class_0`,
  `class_1`, etc. Il ne suppose jamais que huit classes sont les huit duellistes.
- Dataset majoritairement Ascent, personnages proches et visibles. Pas de
  validation multi-cartes, multi-distances, multi-résolutions, ni occlusion.
- Le modèle ne fournit **aucune tête**. Les têtes `anatomical` sont une
  approximation (centre X, 14 % de la hauteur depuis le haut) explicitement
  étiquetée, avec une confiance basse.
- Les poids et le dataset ne sont pas redistribués ; voir
  `THIRD_PARTY_NOTICES.md`.

## Performance

- Mesures réalisées sur CPU Linux, sans GPU. Aucun chiffre GPU n'est annoncé.
- ONNX 640 : ~7,5 FPS sur 4 vCPU. Une session à 60 FPS d'analyse n'est pas
  atteignable avec ce matériel et ce modèle ; l'interface le montre.
- Aucune session prolongée (> 1 h) ni mesure de fuite mémoire sur la cible
  Windows.
- La latence de bout en bout inclut capture + inférence + tracking ; elle dépend
  de la source et du modèle.

## Interface

- Trois pages seulement, comme demandé. Les diagnostics détaillés sont dans
  l'overlay de la page Analyse et dans les exports de statistiques.
- Validation visuelle/DPI sous Windows encore ouverte ; les tests GUI utilisent
  Qt offscreen sous Linux.
- Pas de thème clair ; le thème sombre est volontaire.

## Sécurité et légal

- Aucune lecture mémoire, injection, pilote souris ou contournement d'anti-cheat.
- Le pont local écoute en loopback et exige un jeton ; ne l'exposez pas sur le
  réseau.
- L'usage est limité à **votre** jeu et à **votre** camp d'entraînement. Ne
  l'utilisez pas contre des jeux commerciaux ou des joueurs sans autorisation.
- Le dépôt n'a pas de licence explicite ; les poids du modèle et le dataset ont
  leurs propres droits (voir `THIRD_PARTY_NOTICES.md`).
