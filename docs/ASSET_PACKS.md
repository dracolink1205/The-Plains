# Asset Packs — The Plains

Les nouveaux packs utilisent `pack.yml` (ou `pack.yaml`). `manifest.json` reste accepté pour la compatibilité avec les anciens packs. Dans une archive ZIP, placez le manifeste à la racine.

## Types

- `all` : textures et sons du jeu.
- `texture` : textures uniquement.
- `sounds` : sons uniquement.
- `skin` : skins additionnels (ne remplace jamais le skin natif).
- `shader`, `ui`, `language`, `data` : types réservés aux extensions futures.

Un pack de type `skin` peut ajouter des images dans `assets/skins/`. Formats acceptés : PNG, JPG, JPEG et WebP. Les skins doivent respecter l'atlas UV attendu par le modèle joueur actuel (format Minecraft classique 64×64 recommandé). Les skins natifs restent disponibles.

## Exemple : pack de skins

```yaml
id: forest_skins
name: Forest Skins
version: 1.0.0
author: Example Author
description: Quelques skins additionnels.
pack-type: skin
```

Arborescence :

```text
ForestSkins.zip
├── pack.yml
└── assets/
    └── skins/
        ├── ranger.png
        └── druid.png
```

## Exemple : textures et sons

```yaml
id: soft_world
name: Soft World
version: 1.0.0
pack-type: all
texture_overrides:
  blocks/stone.png: textures/stone_soft.png
sound_overrides:
  background/musics/ambiance.ogg: music/soft_ambience.ogg
```

Les chemins des overrides sont relatifs à `assets/textures/` et `assets/sounds/` dans le pack. Les fichiers absents doivent retomber sur les ressources originales du jeu.

## Sécurité et compatibilité

- Le YAML est lu avec `yaml.safe_load` ; les tags Python arbitraires ne sont pas exécutés.
- Les chemins contenant `..`, les séparateurs Windows et les chemins absolus sont rejetés par les routes de ressources.
- Les fichiers de skin sont limités à 8 Mio par réponse ; les ressources générales de pack conservent leur limite serveur existante.
- `manifest.json` reste pris en charge afin de ne pas casser les packs historiques.
