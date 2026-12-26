# Cas d'utilisation

Quatre rôles imposés côté serveur (`backend/app/security/rbac.py`). Les cas d'utilisation reprennent exactement les permissions de la matrice.

```mermaid
flowchart LR
    ADM(["Administrateur"])
    OPE(["Opérateur"])
    VAL(["Validateur"])
    AUD(["Auditeur"])
    PRO(["Fournisseur externe<br/>Drive · OneDrive · Outlook"])

    subgraph Acquisition
        UC1["Importer PDF / images<br/>(unitaire, multiple, lot idempotent)"]
        UC2["Capturer : webcam ou vidéo MP4<br/>confirmer les 4 coins · redresser"]
        UC3["Configurer / connecter un connecteur<br/>(OAuth PKCE, lecture seule)"]
        UC4["Déclencher une synchronisation"]
        UC5["Planifier la synchronisation périodique<br/>(double verrou, désactivée par défaut)"]
    end

    subgraph Traitement["Traitement et revue"]
        UC6["Consulter documents, champs extraits,<br/>provenance OCR, anomalies"]
        UC7["Rapprocher facture / commande / livraison"]
        UC8["Corriger un champ<br/>(motif obligatoire, historique)"]
        UC9["Approuver ou rejeter une facture<br/>(authentifié, motif, 4 yeux)"]
        UC10["Exporter JSON / CSV"]
    end

    subgraph Gouvernance
        UC11["Gérer les comptes et les rôles"]
        UC12["Consulter le journal d'audit<br/>et vérifier sa chaîne"]
        UC13["Surveiller l'état du système"]
    end

    OPE --- UC1
    OPE --- UC2
    OPE --- UC4
    OPE --- UC6
    OPE --- UC7
    OPE --- UC8
    ADM --- UC3
    ADM --- UC4
    ADM --- UC5
    ADM --- UC6
    ADM --- UC10
    ADM --- UC11
    ADM --- UC12
    ADM --- UC13
    VAL --- UC6
    VAL --- UC7
    VAL --- UC8
    VAL --- UC9
    VAL --- UC10
    AUD --- UC6
    AUD --- UC10
    AUD --- UC12
    AUD --- UC13
    UC3 -. "autorisation" .-> PRO
    UC4 -. "lecture incrémentale" .-> PRO
```

Règles transverses : aucun cas d'utilisation n'est accessible sans session valide (sauf la connexion et l'état de vivacité) ; l'administrateur ne corrige ni n'approuve de facture ; **personne ne peut approuver automatiquement** une facture ; l'opérateur ne peut pas décider ; l'auteur d'une correction ne peut pas approuver la même facture.
