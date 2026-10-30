# VeriFlow X

**Intelligent Enterprise Document Verification Platform**

## Présentation

VeriFlow X est une plateforme intelligente destinée à automatiser la vérification et le rapprochement des documents utilisés dans les processus d'achat et de comptabilité fournisseurs.

Le projet vise à faciliter la comparaison des factures, des bons de commande et des bons de livraison, afin de détecter les incohérences, de réduire les contrôles manuels et d'améliorer la traçabilité des opérations.

## Fonctionnalités actuellement développées

- API REST avec FastAPI.
- Base de données PostgreSQL.
- Gestion des documents avec SQLAlchemy.
- Migrations de base de données avec Alembic.
- Importation de documents PDF.
- Enregistrement des métadonnées.
- Consultation et téléchargement des documents.
- Premiers tests automatisés avec Pytest.

## Technologies

- Python 3.11
- FastAPI
- PostgreSQL
- SQLAlchemy
- Alembic
- Pydantic
- Pytest
- HTTPX

## Installation locale

Créer un environnement virtuel :

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Installer les dépendances :

```powershell
python -m pip install -r requirements.txt
```

Configurer le fichier `.env` avec les paramètres de l'application et l'URL de connexion PostgreSQL.

Appliquer les migrations :

```powershell
python -m alembic upgrade head
```

Démarrer le serveur :

```powershell
python -m uvicorn backend.app.main:app --reload
```

Documentation interactive :

http://127.0.0.1:8000/docs

## Tests

```powershell
python -m pytest tests/ -v
```

## État du projet

**En développement — Phase 1 : Backend et gestion documentaire.**

Les prochaines fonctionnalités incluront l'extraction de données des PDF, la reconnaissance OCR, le rapprochement intelligent des documents, la détection des anomalies et les workflows de validation humaine.

## Confidentialité

Les documents importés et les variables d'environnement sont exclus du dépôt Git. Le projet est actuellement destiné au développement et aux tests locaux.