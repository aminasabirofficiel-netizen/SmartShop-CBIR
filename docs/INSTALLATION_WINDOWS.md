# Guide d'installation – Windows 11 + VS Code + Python 3.11

Le dataset, la base SQLite et les 500 vecteurs sont **déjà dans le ZIP** : aucune reconstruction n'est nécessaire.

## 1. Préparer le projet
1. Décompressez `SmartShop-CBIR-FINAL.zip` (clic droit → *Extraire tout…*), ouvrez le dossier dans VS Code (*Fichier → Ouvrir le dossier*).
2. Ouvrez un terminal : `Ctrl + ù` (ou *Terminal → Nouveau terminal*), de type **PowerShell**.

## 2. Environnement virtuel et dépendances
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-cbir.txt
pip install -r requirements-web.txt
```
(`requirements-cbir.txt` installe TensorFlow 2.21 : le téléchargement est volumineux, patientez.) Les versions de la partie Data Science ne sont pas modifiées ; `requirements-web.txt` ajoute seulement Flask et pytest.

**Si PowerShell bloque l'activation** (« l'exécution de scripts est désactivée ») :
```powershell
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```
ou utilisez `cmd` : `.\.venv\Scripts\activate.bat`.

**Choisir l'interpréteur dans VS Code** : `Ctrl + Maj + P` → *Python: Select Interpreter* → choisir `.\.venv\Scripts\python.exe`. Rouvrez le terminal : `(.venv)` doit apparaître.

## 3. Lancer l'application
```powershell
python run.py
```
Ouvrez **http://127.0.0.1:5000**. Au démarrage, le serveur charge MobileNetV2 et les 500 vecteurs en arrière-plan (quelques secondes à une minute) ; le site est utilisable immédiatement.

**Premier lancement – poids MobileNetV2** : Keras télécharge une fois les poids ImageNet (connexion Internet requise), mis en cache dans `C:\Users\<vous>\.keras`. Si le téléchargement échoue, la recherche par image répond « moteur indisponible » alors que le catalogue et la recherche textuelle fonctionnent ; reconnectez-vous à Internet et relancez `python run.py`.

## 4. Vérifier la base et les vecteurs
* Navigateur : http://127.0.0.1:5000/api/health → `"ok": true`, `products: 500`, `vectors: 500`, `model_loaded: true` (après préchauffage).
* Terminal : `python -m cbir.validate_cbir --skip-model` (contrôles d'intégrité de la partie 1).

## 5. Lancer les tests
```powershell
pytest -m "not integration" -v     # tests rapides (mock du moteur), sans TensorFlow
pytest -m integration -v           # tests réels (vrai MobileNetV2 ; ignorés si les poids sont indisponibles)
pytest -v                          # tous les tests
```
Les tests travaillent sur une copie de la base et vérifient que `data/smartshop.db` n'est pas modifiée.

## 6. Arrêter / redémarrer
* Arrêter : dans le terminal du serveur, `Ctrl + C`.
* Redémarrer : `python run.py` (environnement activé). Autre port : `$env:PORT=5001; python run.py`.
* Sans préchauffage : `$env:SMARTSHOP_WARMUP=0; python run.py`.

## 7. Problèmes fréquents
| Symptôme | Solution |
|---|---|
| `py` n'est pas reconnu | installer Python 3.11 depuis python.org (cocher « Add to PATH » / « py launcher ») |
| `ModuleNotFoundError: flask` / `cbir` | environnement non activé, ou commande lancée hors de la racine du projet |
| Erreur DLL au `import tensorflow` | installer *Microsoft Visual C++ Redistributable 2015-2022 (x64)* |
| « Le moteur de recherche visuelle est momentanément indisponible » (503) | poids non téléchargés : vérifier Internet, relancer ; détails dans `logs\smartshop.log` |
| Port 5000 occupé | `$env:PORT=5001; python run.py` |
| Première recherche lente | normal sans préchauffage (chargement du modèle) ; les suivantes sont rapides |
