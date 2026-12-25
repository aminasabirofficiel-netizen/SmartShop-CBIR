"""SmartShop-CBIR – Phase 2 : moteur de recherche visuelle (CBIR).

Module indépendant de Flask et du front-end. Points d'entrée :

* ``cbir.index_catalog``  : calcule et stocke les vecteurs du catalogue ;
* ``cbir.search``         : ``search_similar_products(image_path, top_k=10)`` ;
* ``cbir.search_cli``     : recherche en ligne de commande + visualisation ;
* ``cbir.evaluate``       : évaluation sur les 50 images de test ;
* ``cbir.validate_cbir``  : contrôles d'intégrité du moteur et des vecteurs.

Les modules ``search`` et ``database`` n'importent TensorFlow qu'à la première extraction.
"""
