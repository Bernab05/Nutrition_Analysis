# Chef Gratin : figurine de rat cuisinier à imprimer en 3D (200 mm)

![Plan coté](plan_cote_chef_gratin.png)

## 1. Contexte et hypothèses

| Élément | Choix retenu | Justification |
|---|---|---|
| Personnage | **Création originale « Chef Gratin »** : rat cuisinier dodu et **souriant**, tablier à poche, foulard noué, cuillère en bois, socle garni de légumes de ratatouille (tomate, aubergine, courgettes) | Le personnage du film *Ratatouille* est protégé par le droit d'auteur : on ne le reproduit pas. Le thème (un rat chef) est conservé. |
| « 20 cm de haut » | **Hauteur totale de 200,0 mm, toque comprise** (socle posé à z = 0) | C'est la lecture la plus probable. Une toque seule de 20 cm donnerait une figurine d'environ 65 cm. |
| Format | STL binaire, en mm, maillages fermés (*watertight*) | Format accepté par tous les slicers (Cura, PrusaSlicer, Bambu Studio, OrcaSlicer). |

## 2. Livrables

| Fichier | Contenu | Dimensions (mm) | Volume | PLA estimé* |
|---|---|---|---|---|
| `stl/chef_gratin_monobloc.stl` | Figurine complète en une pièce | 96,9 × 96,9 × 200,0 | 374 cm³ | ≈ 145 g |
| `stl/chef_gratin_corps.stl` | Version 2 pièces : corps avec ergot de centrage | 96,9 × 96,9 × 150,2 | 289 cm³ | ≈ 115 g |
| `stl/chef_gratin_toque.stl` | Version 2 pièces : toque avec logement de l'ergot | 56,6 × 56,6 × 61,5 | 84 cm³ | ≈ 30 g |
| `plan_cote_chef_gratin.png` | Plan coté : face, profil, vue éclatée, cartouche | n/a | n/a | n/a |
| `apercus/*.png` | Rendus de contrôle (3/4, visage, sourire, socle, dos, éclaté) | n/a | n/a | n/a |
| `generate_chef_gratin.py` | Générateur paramétrique (SDF + marching cubes) | n/a | n/a | n/a |

\*Hypothèses : 3 périmètres de 0,42 mm, remplissage gyroïde à 15 %, densité du PLA 1,24 g/cm³, supports non compris (prévoir +10 à 15 %).

## 3. Options d'impression

| Critère | A. Monobloc | B. 2 pièces (recommandée) |
|---|---|---|
| Hauteur d'impression requise | 200 mm | 150 mm (corps) |
| Compatible Bambu A1 mini / Prusa MINI (Z = 180 mm) | ❌ | ✅ |
| Compatible Ender-3, Prusa MK4, Bambu A1/P1/X1 | ✅ | ✅ |
| Bicolore sans AMS (toque blanche, rat caramel) | ❌ | ✅ |
| Supports sous la toque | Oui (bouffant en surplomb) | Oui, mais faciles à retirer |
| Finition / peinture | Toque difficile à masquer | Chaque pièce se peint séparément |
| Assemblage | Aucun | Ergot Ø 9,7 mm, jeu de 0,24 mm, plus une goutte de colle cyanoacrylate |

**Recommandation : option B.** Elle passe sur toutes les imprimantes courantes, donne une toque blanche sans changement de filament et simplifie la peinture. L'option A convient si vous voulez une pièce unique sans collage et que votre imprimante dépasse 200 mm en Z.

## 4. Paramètres slicer conseillés

| Paramètre | Valeur | Commentaire |
|---|---|---|
| Matériau | PLA ou PLA mat | PLA « silk » possible pour la toque |
| Buse / hauteur de couche | 0,4 mm / **0,12 à 0,16 mm** | Pour le détail du visage et de la gravure |
| Parois | 3 périmètres | Solidité de la cuillère et des moustaches |
| Remplissage | 10 à 15 %, gyroïde | Figurine décorative |
| Supports | **Arborescents (tree), touchant le plateau uniquement si possible** | Zones : dessous du museau et du menton, moustaches, coude droit, bas du manche de cuillère, dessous du bouffant de toque (~5 % de la surface en surplomb > 45°) |
| Adhérence | Bordure (*brim*) de 3 à 5 mm, facultative | Le socle de Ø 97 mm offre 75 cm² de contact |
| Orientation | Debout, socle sur le plateau ; toque debout, bandeau sur le plateau | Déjà orientés dans les fichiers |
| Durée indicative | Monobloc : environ 8 à 12 h (CoreXY récente), 18 à 26 h (cartésienne classique) | Ordre de grandeur : vérifiez dans votre slicer |

## 5. Expression du visage

Le sourire est sculpté pour rester lisible sous tous les angles, y compris vu de dessus (figurine posée sur une table) :

- une **bouche ouverte** sous le museau, avec deux incisives et une langue à peindre en rose ;
- un **sillon souriant** qui remonte de chaque côté du museau jusqu'aux joues, terminé par une **fossette** ;
- des **pommettes arrondies** qui accompagnent le sourire, et des pupilles légèrement relevées pour un regard joyeux.

## 6. Mise en couleur suggérée

| Zone | Couleur |
|---|---|
| Pelage | Caramel ou marron noisette |
| Tablier, toque | Blanc cassé |
| Foulard | Rouge tomate |
| Nez, intérieur des oreilles, langue | Rose |
| Incisives | Blanc ivoire |
| Cuillère | Bois clair |
| Légumes | Rouge (tomate), violet (aubergine), vert et jaune pâle (courgettes) |

## 7. Risques et limites

| Risque | Niveau | Mitigation |
|---|---|---|
| Moustaches (Ø 2,4 mm) cassantes au retrait des supports | Moyen | Supports arborescents à faible densité d'interface ; retrait à la pince plate |
| Supports accrochés dans la bouche ouverte (2,8 mm de profondeur) | Faible | Dans le slicer, peindre « pas de support » sur la bouche : le plafond est court et s'imprime en pont |
| Manche de cuillère (Ø 5 mm, 60 mm de haut) qui vibre en fin d'impression | Faible | Ralentir les petites couches (temps de couche minimal de 8 à 10 s) |
| Gravure du socle peu lisible en couche de 0,28 mm | Faible | Rester à 0,16 mm ou moins sur cette zone |
| Mise à l'échelle forte (< 70 %) | Moyen | Le jeu de l'ergot diminue avec l'échelle : poncer légèrement ou coller directement |

## 8. Plan d'action

1. Choisir l'option (B recommandée) et importer les STL dans le slicer.
2. Activer les supports arborescents, puis vérifier l'aperçu couche par couche (museau, coude, toque).
3. Imprimer d'abord la **toque** (~30 g, 2 à 3 h) pour valider les réglages.
4. Imprimer le corps, retirer les supports, poncer légèrement l'ergot si besoin.
5. Coller la toque, puis peindre (sous-couche, aplats, puis détails des yeux et du nez).

## 9. Régénérer ou modifier le modèle

```bash
pip install numpy scipy scikit-image trimesh pymeshlab fast-simplification matplotlib pillow
python generate_chef_gratin.py --hauteur 200 --pas 0.3 --faces 450000
```

- `--hauteur` : hauteur totale en mm (mise à l'échelle uniforme)
- `--pas` : résolution du maillage (0,3 par défaut ; 0,25 donne plus de détails, mais un calcul plus long)
- Toutes les formes (oreilles, toque, légumes, texte gravé) sont définies dans `build_character()`.
