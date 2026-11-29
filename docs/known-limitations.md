# Limites connues

## Capture Windows

- Le code WGC / DXGI / GDI n'a pas été exécuté sur Windows dans l'environnement
  de développement Linux. Il doit être validé sur le PC cible.
- `windows-capture` et `dxcam` sont optionnels. Sans eux, seul GDI peut être
  utilisé ; l'interface affiche le backend réel.
- DXGI ne capture que les écrans, pas les fenêtres.
- Une fenêtre minimisée peut ne produire aucune image avec WGC. Le repli GDI
  (`PrintWindow`) est tenté une fois, mais certains jeux/minimisations restent
  noirs.
- Les fenêtres élevées (UAC) ou certains contenus protégés peuvent ne pas être
  énumérables ou capturables.
- Le plein écran exclusif de certains jeux peut empêcher WGC/GDI.
- Le recadrage GDI utilise la zone client ; les bordures ne sont pas incluses.

## Modèle

- Seulement 8 classes : iso, jett, neon, phoenix, raze, reyna, waylay, yoru.
  Les autres agents sont `unknown`.
- Le modèle détecte des personnages, pas des points anatomiques.
- La tête est une estimation géométrique (`top + 0.14 × hauteur`, centre X),
  avec une confiance plafonnée à 0,65. Elle n'est jamais présentée comme une
  détection réelle de visage.
- Les performances dépendent de la résolution, du matériel et du backend.

## Performances

- CPU Linux 4 vCPU, entrée 640 : P50 225 ms, environ 5,4 images/s. Ce n'est pas
  une mesure du Ryzen 5 9600X.
- DirectML n'a pas été mesuré. Aucun gain GPU n'est annoncé.
- La boucle garde uniquement l'image la plus récente (`LatestSlot`) et compte les
  images abandonnées ; elle ne construit pas de file qui accumule du retard.

## Interface

- Testée offscreen sous Linux. Le rendu Windows, le DPI et le multi-écrans
  restent à vérifier visuellement.
- Aucune commande de souris ou de tir n'est envoyée. Le logiciel ne fait
  qu'afficher des mesures.
