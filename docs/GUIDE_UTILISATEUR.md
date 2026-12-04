# Guide utilisateur — Gestion Labo v1.0

L’interface est en français, les montants en MAD et les horaires suivent Africa/Casablanca.
La démonstration contient uniquement des données fictives. Les comptes et le parcours complet sont dans [DEMO_GUIDE.md](../DEMO_GUIDE.md).
Un message en haut de l’écran confirme chaque opération ou explique son échec ; vérifier ce message avant de recommencer.

## Responsable du laboratoire

- **Tableau de bord** : cartes d’indicateurs et graphiques interactifs (survol = détail, « Voir les données » = tableau). Un clic sur une étape ouvre les commandes filtrées ; sur une personne, son planning ; sur un mois ou les impayés, la facturation.
- Ouvrir **À faire** pour agir (page d’accueil ; les alertes du laboratoire y figurent en haut), **Commandes** pour retrouver un dossier ou **Tableau de bord** pour superviser.
- Filtrer la file par poste et ouvrir le dossier concerné : la zone **Votre action** présente l’étape actuelle.
- Dans **Planning**, consulter les affectations, les disponibilités et les réservations ; documenter toute intervention anticipée.
- Dans **Personnel** (responsable seulement), voir qui est en poste, absent ou indisponible, les contrats, l’ancienneté, les compétences et la charge de la semaine. Le filtre « Qui peut faire cette tâche ? » liste les personnes qui ont la compétence valide. **Nouveau collaborateur** ajoute une personne en une étape (identité, contrat, horaires, compétences, diplômes) ; elle apparaît aussitôt dans le planning. Les diplômes et certifications sont des fiches sans document joint ; une certification expirée affiche un avertissement mais ne bloque pas le planning.
- Dans **Personnel**, une fiche permet aussi d’ajouter des **postes secondaires** (par exemple CAO + FAO), de **déclarer une absence** et de **réaffecter** en un clic les tâches d’une personne absente au remplaçant proposé par le planning. Si vous démarrez vous-même la tâche d’un technicien, le motif de l’intervention est demandé et enregistré.
- Dans **Configuration**, gérer les machines, le stock, les cabinets et l’identité du laboratoire (l’équipe se gère uniquement dans **Personnel**) qui figurera sur les nouveaux documents.
- Dans **Facturation**, consulter les relevés, factures, encaissements et retards ; la clôture produit une facture définitive.
- Les validations cliniques restent des décisions explicites ; une machine terminée ne vaut pas contrôle conforme.

## Alertes, stocks et comptes

- Chaque alerte n’apparaît qu’aux postes qui peuvent agir : stock et péremption (responsable, FAO, réception), maintenance (responsable, FAO), contrats, qualifications et certifications (responsable seulement).
- **Stocks et lots → Matériaux → Réapprovisionner** ouvre le mouvement déjà prérempli. Le **seuil** est la quantité minimale : à ce niveau ou en dessous, la matière est en « Stock faible ». Aucun prix n’est demandé pour les stocks.
- **Personnel → fiche → Compte de connexion** relie un compte créé par l’administrateur à un collaborateur.
- Après une absence ou un changement d’équipe, la fiche affiche « Replanification en cours » puis la liste à jour.
- Dans le planning, une échéance non encore dépassée mais intenable est annoncée « Retard prévu ».

## Techniciens (Réception, CAO, FAO, Qualité)

- L’espace est réduit à **À faire**, **Mon planning** (vos tâches des 7 prochains jours) et **Commandes** ; Stocks et lots reste disponible pour la FAO et la réception.
- Si le responsable vous a donné un poste secondaire, les tâches de ce poste apparaissent aussi dans votre « À faire ».

## Réception et préparation des modèles

- Commencer dans **À faire** ; ouvrir une demande pour **Accepter et analyser**.
- Confirmer l’analyse, puis enregistrer la réception après la remise physique ou le dépôt du STL.
- Vérifier chaque critère du contrôle d’entrée ; **Tout conforme** coche localement, sans enregistrer.
- Cliquer ensuite l’action de validation ou enregistrer la non-conformité avec motif et photo exigée.
- Réaliser les opérations de modèle/scan, contrôler le résultat et choisir le parcours et la date lors de la planification.
- Le menu de motifs prépare un texte ; le modifier au besoin et confirmer soi-même l’action.

## Conception CAO

- Consulter **À faire** et ouvrir un dossier affecté à la conception.
- Lire les consignes et les dents concernées avant de démarrer ou terminer la tâche.
- Dans **Votre action**, choisir le **Fichier de design** puis **Téléverser le design** ; la version est sélectionnée automatiquement.
- Lorsqu’une validation est demandée, soumettre la version au dentiste ; le délai est suspendu pendant cette attente.
- Une correction crée une nouvelle version ; reprendre la conception et demander à nouveau la validation.
- Utiliser **Signaler un problème** pour une pause ou une reprise documentée, avec une cause précise.

## Fabrication FAO et finition

- Consulter **À faire**, vérifier les consignes et le parcours ; à la préparation, créer le lot directement dans **Votre action** (**Créer et lier le lot**).
- **Pourquoi cette affectation ?** explique le choix du planning (qualification, charge, continuité).
- Démarrer la tâche seulement après les contrôles et les affectations nécessaires.
- Pour un équipement : confirmer chargement, lancement du cycle, fin réelle, début puis fin du déchargement.
- Pendant le cycle autonome, le technicien est libéré mais la machine reste réservée jusqu’au déchargement confirmé.
- Terminer les tâches manuelles, dont la finition, avec l’action présentée dans le dossier.
- En cas d’écart, déclarer le problème, l’étape responsable et les pertes réellement mesurées ; aucune perte n’est devinée.

## Contrôle qualité

- Ouvrir la tâche dans **À faire** et vérifier les sept critères du contrôle final.
- Utiliser **Tout conforme** uniquement après examen ; il reste possible de décocher un critère.
- La photo de preuve n’est demandée qu’en cas d’échec ou d’écart ; la note est facultative quand tout est conforme.
- Une non-conformité ne valide pas la qualité ; enregistrer la reprise vers l’étape en cause.
- Après conformité, effectuer le conditionnement et terminer la tâche pour rendre le dossier prêt à expédier.
- Consulter **Dossier → Historique et preuves** pour retrouver le contrôle enregistré.

## Comptabilité

- En haut de **Facturation** : indicateurs (livré, facturé, encaissé, reste à encaisser, plus de 60 jours), chiffre d’affaires par mois (un clic choisit le mois des commandes livrées) et impayés par ancienneté (un clic ouvre le détail par cabinet).
- Arriver dans **Facturation** : **Commandes livrées** du mois en cours (travail, service, montant, statut, total) ; cliquer une référence ouvre le dossier.
- Le relevé du mois est présélectionné ; **Ajuster** ouvre la contestation ou l’exclusion d’une ligne.
- Vérifier les lignes et leurs éventuelles contestations avant toute clôture définitive.
- Enregistrer les encaissements en les affectant exactement aux factures du même cabinet.
- En cas de chèque impayé ou d’erreur, enregistrer une annulation motivée ; l’écriture d’origine reste visible.
- Lire les retards par ancienneté et garder les **Trop-perçus à régulariser** séparés des créances.
- Consulter le tableau de bord financier et télécharger les PDF ; l’identité du laboratoire est en lecture seule.

## Coursier

- Ouvrir **Collectes et livraisons** et choisir la remise concernée.
- Scanner le QR signé, ou **Importer l’image du QR** (photo ou étiquette), pour la collecte ; enregistrer séparément l’arrivée au laboratoire.
- Pour l’expédition, scanner le QR de sortie du dossier prêt et vérifier le destinataire.
- À la remise au cabinet, saisir le PIN fourni par celui-ci et confirmer la livraison.
- Une collecte, un dépôt et une livraison sont des événements distincts ; ne pas les confondre.
- Lire le message de confirmation ; un QR ou PIN refusé ne change pas le statut.

## Dentiste

- Créer une **Nouvelle prescription** : choisir le cabinet et la référence anonyme, puis toucher les dents sur le schéma ; choisir fonction, forme, teinte (VITA) et matériau dans les listes (« Autre… » pour un cas particulier) (**Appliquer à toutes les dents** recopie la première).
- Choisir l’empreinte physique ou un fichier STL réel et confirmer la désinfection.
- Lire l’estimation de capacité provisoire ; une alerte permet de choisir un délai plus long ou d’envoyer quand même.
- **Mes commandes** (page d’accueil) montre l’étape de chaque dossier et la date de livraison prévue.
- Depuis **Mes commandes**, approuver explicitement un design ou demander une correction motivée.
- Fournir le PIN lors de la livraison, puis enregistrer le résultat de l’essayage.
- Consulter le solde de ses propres factures ; un essayage non conforme demande une reprise documentée.

## Administrateur de la plateforme

- Se connecter au portail d’administration avec son propre compte autorisé.
- Créer ou désactiver les comptes et vérifier leur laboratoire et leur poste.
- Un dentiste ne consulte que les dossiers de ses cabinets ; un compte laboratoire reste limité à son laboratoire.
- Vérifier les affectations avant de confier un poste à un utilisateur.
- Ne pas modifier les données de démonstration protégées pour contourner un contrôle.
- La publication en production, les appareils et l’envoi externe nécessitent un travail et une autorisation distincts.

## Pendant la présentation

Préserver **MY-TEST-001**, déjà clôturé. Utiliser les nouveaux dossiers **V1-** ou créer une nouvelle prescription.
Le jeu V1 montre des positions du parcours : les contrôles sont des décisions fictives explicites et aucun temps réel de fabrication n’est revendiqué.
Les relevés de novembre du projet principal restent ouverts sans autorisation du propriétaire.
Arrêter proprement avec la commande **stop** du guide ; conserver les volumes pour retrouver les données.
