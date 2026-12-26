# P2 — Qualification de clôture conditionnelle

21 décembre 2026. Cette note consolide [P2.10](P210-qualification-locale.md), [P2.11](P211-diagnostic-strategie.md), [P2.12](P212-acquisition-annotation-reelle.md), la [mise en service locale](P212bis-mise-en-service.md) et le [lot d'intégration P2/P3](P2-P3-lot-accelere1.md). Elle n'invente ni captures ni annotations réelles. **P2 ne peut pas être clos scientifiquement tant que le pilote réel n'est pas annoté et vérifié.** P4 et le frontend React ne sont pas engagés.

## Vérifications sans nouveau corpus

- Webcam physique : OpenCV 5.1 sous Windows a ouvert la caméra DSHOW et lu une frame transitoire 640 × 480, puis l'a libérée sans fichier. L'enregistrement d'une séquence réelle reste à faire par l'utilisateur.
- MP4 : FFmpeg a lu un MP4 synthétique existant à 12 fps. L'import P2.12 dans un dossier temporaire a produit une frame non dupliquée, un manifeste valide et un ZIP CVAT ; aucun MP4 personnel réel n'était disponible.
- Capture produit : [live_capture.py](../../scripts/v3_cv/live_capture.py) a corrigé la perspective d'une facture synthétique, enregistré SHA-256 et métadonnées, puis publié un `.ready` idempotent. La soumission directe au lot V2 a retourné le même ID de lot sur une répétition et le worker a fini `succeeded` en une tentative.
- Le parcours acquisition synthétique → OCR → extraction → contrôle financier s'est terminé avec `requires_review=true`, `financial_approval=false` et facture `pending`. Les champs non lisibles ont été laissés vides. Aucune décision humaine n'a été fabriquée. L'interface et les routes de décision existent mais leur exercice humain réel reste à confirmer.
- Quatorze tests ciblés passent pour corpus/CVAT, collecte, sélection, déduplication, secours manuel et publication. Le test du secours vérifie que la frame manuelle reste entière même si OpenCV détecte un quadrilatère. L'export CVAT du pilote requiert cinq frames et au moins deux sources réelles dans chacune des douze strates.

## Qualification ciblée de la capture

Sans recalculer les 528 frames P2.10, trois vidéos synthétiques existantes de huit frames ont exercé le **nouveau module de capture** avec intervalle 0,3 s et quota de cinq :

| Vidéo P2.5 | Captures retenues | Rejets observés | Lecture |
| --- | ---: | --- | --- |
| Facture `reference` | 1 | 1 qualité | Perspective corrigée ; déduplication utile. |
| Facture `low_light` | 1 | 1 sans document | Présence instable selon frame ; aucune généralisation réelle démontrée. |
| Négatif `negative_distractor` | **1 fausse capture** | 1 doublon | Confirme le risque connu d'écran clair. |

Les mesures complètes P2.10 restent la référence scientifique : OpenCV apparié a 50 % de faux positifs sur le DEV historique et 60,8 % sur le nouveau DEV ; U-Net P2.10 a encore 50 % sur l'historique et échoue aux seuils d'IoU, rappel, contours et latence. Les seuils P2.5 n'ont pas été modifiés. Cette vérification ciblée sert au comportement du code de capture, pas à réestimer ces métriques.

## Verdict par composant

| Composant | Décision actuelle | Motif et prochaine preuve |
| --- | --- | --- |
| Environnement OpenCV/FFmpeg/GUI Windows | **GO technique** | Imports, backend FFmpeg, interface WIN32UI et webcam transitoire vérifiés. |
| Acquisition webcam complète réelle | **En attente** | Enregistrer une courte vidéo de facture fictive, vérifier durée, cadrage et absence de données personnelles. |
| Import MP4, sélection, dHash et fréquence | **GO technique sur synthétique** | MP4 décodé, métadonnées et SHA valides, 14 tests ; comportement sur MP4 réellement filmé à confirmer. |
| Correction de perspective OpenCV | **GO assisté, NO-GO autonome** | Utile sur facture détectée, mais faux positifs massifs sur distracteurs. Revue humaine de toute capture avant traitement sensible. |
| Secours manuel | **GO technique** | Conserve l'original, n'invente pas de coins, marque revue requise. Contrôle humain du cadrage nécessaire. |
| Liaison OCR V2 et contrôle financier | **GO technique sur synthétique** | Deux lots synthétiques ont fini `succeeded` ; factures laissées `pending`, jamais approuvées. Première facture réelle autorisée à vérifier. |
| Pilote réel 60 frames et CVAT | **En attente, 0/60** | Douze strates × cinq frames, au moins deux sources physiques par strate, revue et double annotation selon P2.12. Aucun export humain reçu. |
| U-Net P2.10 | **NO-GO déploiement** | Reste expérimental ; aucun nouvel entraînement ni téléchargement. |

## Porte avant décision sur un nouvel entraînement

1. Recevoir des MP4 réellement filmés, autorisés, incluant une facture fictive en bonne lumière, une variante faible lumière et un distracteur écran clair ou livre. Les traiter sous identifiants de source/session distincts ; vérifier d'abord le fonctionnement, sans consulter TEST.
2. Compléter le pilote 60 frames P2.12 et son contrôle `pilot-check` : 12 strates, 60 revues humaines, double revue des 15 frames critiques, IoU inter-annotateurs ≥ 0,90 et erreur des coins observables ≤ 5 px.
3. Comparer les erreurs réelles par source aux échecs P2.10. Si elles confirment les manques de faible lumière et les faux positifs de distracteurs, estimer coût d'annotation, temps GPU disponible et valeur d'un entraînement contrôlé P2.13–P2.14. Sans ces preuves, **NO-GO pour déclencher une nouvelle campagne U-Net dans le délai**, car un entraînement sur les seuls DEV synthétiques risquerait de répéter le décalage de distribution. Cette décision de préparation ne modifie pas les critères GO/NO-GO scientifiques.

Le dossier [P212-collecte-reelle](</C:/Users/nassi/OneDrive/Desktop/P212-collecte-reelle>) contient le plan de 24 MP4, 24 fiches de capture et douze factures fictives imprimables. Le corpus réel `data/p212_real/manifest-v1.json` contient encore zéro frame et aucun MP4 n'a été fourni. CVAT Community 2.86.0 répond sur `http://localhost:8088`. Les actions de prise de vue et d'annotation reviennent à l'utilisateur ; les scripts de validation, de masques et de ZIP CVAT sont prêts. Sans exemples réels revus, la comparaison P2.14 reste celle des DEV synthétiques existants et l'intégration P2.15 demeure assistée et non qualifiée sur le terrain. Aucun service d'un autre projet n'a été arrêté, aucun accès à TEST, aucun commit ou push.
