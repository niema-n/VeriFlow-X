# Risques de sécurité résiduels

État : P5 clôturée (GO avec réserves). Ce document reprend ces réserves et ajoute celles de P6. **Le produit n'est pas prêt pour une exposition publique.**

| # | Risque | Gravité | État / mesure compensatoire | Décision requise avant exposition |
|---|---|---|---|---|
| 1 | **Pas de HTTPS** : le cookie de session n'a pas l'attribut `Secure` (`SESSION_COOKIE_SECURE=false`) ; trafic en clair sur la boucle locale | élevée hors boucle locale | accès limité à `127.0.0.1` (port publié sur la boucle locale seulement) | terminaison TLS (proxy inverse), `SESSION_COOKIE_SECURE=true`, en-tête HSTS |
| 2 | **Pas d'authentification multifacteur**, pas de réinitialisation par e-mail | moyenne | mots de passe scrypt, 12 caractères minimum, verrouillage, limitation, révocation | MFA (TOTP) avant tout accès à distance |
| 3 | **Journal d'audit sans ancrage externe** : un propriétaire de la base peut supprimer les triggers et recalculer la chaîne | moyenne | ajout seul + chaîne de hachage + triggers détectent toute altération partielle ; rôle propriétaire distinct recommandé | rôle applicatif sans droit de modification ; noter l'empreinte de tête hors base |
| 4 | **Pillow 13.0.0 — GHSA-rr9w-vmjp-9cg9** (`ImageMath`, division entière, plantage possible), **aucun correctif publié** | faible ici | **non exploitable par les parcours accessibles** (voir ci-dessous) | surveiller la sortie d'un correctif (`scripts/p5_dependency_inventory.py`) |
| 5 | **OAuth dans Docker V3 non disponible** : le retour du fournisseur n'est pas relayé et l'API n'est pas publiée | fonctionnelle | connexions OAuth réelles uniquement avec la pile locale (port 18090) | choix d'architecture du retour OAuth (P6 / déploiement) |
| 6 | **Un seul processus API supposé** : compteurs de connexion, métriques, états OAuth en attente en mémoire | faible | la concurrence du planificateur entre processus est, elle, protégée en base (preuve : 25/25 doublons avant correctif, 0/25 après) | magasin partagé si plusieurs réplicas |
| 7 | **Déni de service ciblé** : le verrouillage par compte (15 min) peut être provoqué par qui connaît un identifiant ; limite d'adresse partagée derrière le relais | faible | déblocage par l'administrateur (`cli_users unlock`) | limitation par adresse réelle derrière un proxy de confiance |
| 8 | **Mode sans authentification** (`AUTH_ENABLED=false`) existe pour le développement | élevée si mal utilisé | refusé en production, journalisé, bandeau rouge, `/system/status` | à supprimer des environnements partagés |
| 9 | **CI GitHub non exécuté** : le workflow n'a jamais tourné en ligne | processus | étapes rejouées localement | exécution après autorisation de publier |
| 10 | **Aucune analyse d'image Docker** (Trivy…) ; bibliothèques natives (Tesseract, OpenCV, MuPDF) non auditées | moyenne | image reconstruite localement, utilisateur non root | analyse d'image et mises à jour régulières |
| 11 | **PyMuPDF sous AGPL-3.0** (ou licence commerciale) | juridique | usage local et académique | vérifier la compatibilité avant toute diffusion ou service à des tiers (`LICENCES.md`) |
| 12 | Valeurs sur données réelles inconnues : extraction non mesurée sur factures réelles ; connecteurs jamais synchronisés ; webcam physique non essayée | validation | checklist `P6-checklist-validations-utilisateur.md` | exécuter la checklist |

## Réserve Pillow : pourquoi elle n'est pas exploitable ici

La faille exige qu'un programme appelle `ImageMath` (opérateurs `//` ou `%`) sur une image de mode `I` portant `INT32_MIN`, obtenue par exemple depuis un **TIFF** forgé.

1. **`ImageMath` n'est appelée nulle part** : ni dans `backend/`, ni dans `scripts/`, ni dans EasyOCR (recherche exhaustive de la chaîne ; résultat : 0 occurrence).
2. **Aucun TIFF n'atteint le décodeur** : l'import n'accepte que PDF, JPG, JPEG, PNG, contrôlés par la **signature réelle** du fichier ; un TIFF renommé `.png`, `.jpg` ou déclaré `image/tiff` est refusé (recette R15 : codes 4xx pour `piege.png`, `piege.jpg`, `piege.tiff` et pour `/captures/analyze`). Les PDF sont rendus par MuPDF, pas par Pillow.
3. **Aucune route n'est anonyme** : l'import exige une session et le rôle opérateur ; les captures le rôle opérateur ; limitation à 60 requêtes coûteuses par minute et par compte.
4. **Bornes de ressources** : 10 Mo par fichier, 12 Mo / 40 Mpx pour les captures, vidéos 50 Mo / 60 s.
5. L'effet maximal serait un **plantage de l'opération en cours** (déni de service), sans exécution de code ni fuite de données.

Mesures compensatoires : signature de fichier stricte, rôles, limites, utilisateur non root dans le conteneur, surveillance de la sortie d'un correctif.
