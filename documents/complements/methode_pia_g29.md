# Compléments — Méthode PIA de la CNIL et critères du G29

> ATTENTION : ce fichier est un RÉSUMÉ DE TRAVAIL rédigé pour le projet. Il comble un manque :
> les PDF `documents/cnil/` (guides « IA et RGPD ») ne contiennent ni la méthode PIA ni les
> neuf critères du G29, dont les agents 3 et 4 ont besoin.
> À VÉRIFIER puis REMPLACER par les documents officiels : guides PIA de la CNIL (cnil.fr) et
> lignes directrices WP248 du G29 / CEPD. Il suffit de déposer ces PDF dans `documents/cnil/`
> (et de supprimer ce fichier) : le RAG les prendra en compte automatiquement.
> Format des titres à conserver : `## [SOURCE] Référence — Titre`.

## [CNIL] Méthode PIA — Démarche en quatre parties
Une AIPD (PIA) suit quatre étapes : 1) délimiter et décrire le contexte du traitement (finalités, enjeux, responsable, données, cycle de vie, supports) ; 2) analyser les principes fondamentaux : proportionnalité et nécessité (finalités, base légale, minimisation, exactitude, durées de conservation) et protection des droits des personnes (information, consentement, droits d'accès, de rectification, d'effacement, d'opposition, sous-traitants, transferts) ; 3) apprécier les risques sur la vie privée liés à la sécurité des données ; 4) valider l'AIPD : plan d'action, avis du DPO et des personnes concernées, décision du responsable.

## [CNIL] Méthode PIA — Les trois risques
Les risques sur la vie privée sont appréciés selon trois événements redoutés : l'accès illégitime à des données (atteinte à la confidentialité), la modification non désirée de données (atteinte à l'intégrité) et la disparition de données (atteinte à la disponibilité). Pour chacun, on identifie les sources de risque (humaines internes ou externes, sources non humaines), les menaces, les impacts potentiels sur les personnes et les mesures existantes ou prévues.

## [CNIL] Méthode PIA — Échelle de gravité et de vraisemblance
Chaque risque est estimé en gravité (ampleur des impacts sur les personnes) et en vraisemblance (possibilité qu'il se réalise), sur une échelle à quatre niveaux : 1 négligeable, 2 limitée, 3 importante, 4 maximale. Les risques sont reportés sur une cartographie gravité × vraisemblance ; les risques de gravité et vraisemblance importantes ou maximales doivent être réduits en priorité par des mesures complémentaires. Un risque résiduel élevé impose la consultation préalable de la CNIL (art. 36 RGPD).

## [CNIL] Critères du G29 — Quand une AIPD est-elle obligatoire ?
Les lignes directrices du G29 (WP248), reprises par la CNIL, listent neuf critères : 1) évaluation ou notation, y compris le profilage ; 2) décision automatique avec effet juridique ou effet similaire ; 3) surveillance systématique ; 4) données sensibles ou à caractère hautement personnel ; 5) données personnelles traitées à grande échelle ; 6) croisement ou combinaison d'ensembles de données ; 7) données concernant des personnes vulnérables (patients, personnes âgées, enfants, salariés) ; 8) usage innovant ou application de nouvelles solutions technologiques ou organisationnelles ; 9) traitement qui empêche les personnes d'exercer un droit ou de bénéficier d'un service ou d'un contrat. Un traitement qui remplit au moins deux critères doit en principe faire l'objet d'une AIPD.

## [CNIL] Liste des traitements soumis à AIPD
La CNIL publie une liste de types d'opérations pour lesquels une AIPD est requise, par exemple : traitements de données de santé à grande échelle, profilage de personnes à des fins de gestion des ressources humaines, surveillance constante de l'activité des employés, traitements de données biométriques, traitements de géolocalisation à grande échelle, profilage à grande échelle de mineurs.
