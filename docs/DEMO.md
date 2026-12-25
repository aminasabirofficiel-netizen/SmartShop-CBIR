# Scénario de démonstration (5 à 7 minutes) et questions du professeur

**Avant** : lancez `python run.py`, attendez le message de fin de préchauffage (ou ouvrez `/api/health` : `model_loaded: true`). Préparez 3 images : une **caméra** (ex. `data/images/test/electronique/cameras/T001.jpg`), un **produit de mode** (ex. dossier `data/images/test/mode/`), et un **fichier texte renommé en `faux.jpg`**. Ouvrez aussi une photo prise au téléphone si possible.

| Temps | Action | Message à faire passer |
|---|---|---|
| 0:00 | Accueil : titre, zone de recherche, suggestions. Cliquez *Autres suggestions* | page dynamique, produits aléatoires de plusieurs catégories |
| 0:45 | Section catégories → *Mode* | 5 catégories réelles, 500 produits |
| 1:15 | Catalogue : filtre sous-catégorie, prix max, tri par prix, pagination, *Réinitialiser* ; message « aucun résultat » (ex. mot absurde) | filtres côté API, données de SQLite |
| 2:00 | Recherche textuelle « samsung » puis « electronique » (sans accent) | recherche nom/marque/catégorie/description |
| 2:30 | Fiche produit : image, marque, catégorie, prix (mention « prix de démonstration ») | rien d'inventé : données de la base |
| 3:00 | **Recherche par image – caméra** : glisser T001 dans la zone, aperçu, *Rechercher* | spinner, puis résultats classés, rang, score cosinus, temps |
| 4:00 | Expliquer le score (encadré) : « ce n'est pas une probabilité » ; ouvrir une fiche depuis un résultat | cosinus = proximité des vecteurs |
| 4:30 | **Recherche par image – mode** (image du dossier test/mode) ; ajouter le texte « sac » : recherche combinée | texte filtre le catalogue, image classe |
| 5:30 | **Fichier invalide** : `faux.jpg` → message d'erreur clair ; essayer un PDF | validation côté serveur (format réel) |
| 6:00 | Fiche produit → *Rechercher des produits similaires* ; puis page À propos (schéma, étapes) ; `/api/health` | Flask ↔ moteur CBIR ; complémentarité Data Science + web |
| 6:45 | Mentionner limites (proxy de pertinence, photos réelles) | honnêteté scientifique |

**Répartition à l'oral** : partie 1 (dataset, vecteurs, évaluation) = membre Data Science ; partie 2 (API, interface, intégration, tests) = membre web. Point de jonction : l'appel `search_similar_products()` dans `backend/services/search_service.py`.

## Questions techniques probables
1. **Classification ou recherche d'images similaires ?** La classification prédit une étiquette parmi des classes fixes ; ici aucune étiquette n'est prédite, on compare des vecteurs et on classe le catalogue.
2. **Pourquoi retirer la couche finale de MobileNetV2 ?** Elle sert à prédire les 1 000 classes d'ImageNet. L'avant-dernière couche (après pooling) donne une représentation générale de 1 280 valeurs, utile pour comparer.
3. **Qu'est-ce que le vecteur de caractéristiques ?** Un résumé numérique de l'apparence (formes, textures, couleurs).
4. **Pourquoi la similarité cosinus ?** Elle compare la direction des vecteurs, insensible à leur longueur ; avec des vecteurs normalisés L2, c'est un produit scalaire (rapide).
5. **Le score 0,8 veut-il dire 80 % de chances ?** Non : ce n'est pas une probabilité, seulement un moyen de classer.
6. **Pourquoi pré-calculer les vecteurs ?** Éviter de réanalyser 500 images à chaque requête : seul le vecteur de la requête est calculé.
7. **Où est chargé le modèle ?** Une seule fois (singleton `get_extractor`), préchauffé au démarrage par `run.py`.
8. **Comment la recherche combinée évite-t-elle de filtrer seulement le top 10 ?** Le texte filtre d'abord tout le catalogue dans SQLite ; l'image classe ensuite uniquement ces candidats (`combined_search`).
9. **Comment sécurisez-vous l'upload ?** Extension, format réel (Pillow), taille pendant l'écriture, dimensions, nom aléatoire, suppression dans un `finally`, SQL paramétré, échappement HTML.
10. **Pourquoi vérifier aussi côté serveur ?** Le navigateur n'est pas fiable : un client peut contourner le JavaScript (exigence du sujet).
11. **Que se passe-t-il si le modèle est indisponible ?** Réponse 503 en français ; catalogue et recherche textuelle restent utilisables.
12. **Comment avez-vous évalué le moteur ?** Precision@K sur 50 images de test, pertinence approchée par la catégorie/sous-catégorie (limite : pas de jugement humain). P@10 catégorie = 0,71.
13. **Limites ?** Proxy de pertinence, images de test proches du catalogue, objets d'apparence proche mais de catégories différentes, prix fictifs.
14. **Pour un catalogue de 100 000 produits ?** Remplacer le produit matriciel exact par un index FAISS (approximatif) sans changer l'API.
15. **Pourquoi Flask et SQLite ?** Simples, adaptés à un prototype pédagogique, conformes au sujet.
