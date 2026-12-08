# Les procédures

Chaque procédure dit quand elle s'applique, quoi préparer, les étapes, comment vérifier, et le retour arrière. Chacune commence par « Avant tout changement » et se termine par une entrée au journal.

Les chiffres viennent du réseau d'essai en 2026 et sont datés. Mesurez sur votre propre machine avant de promettre une durée.

## Sommaire

0. Avant tout changement (chaque fois)
1. Redémarrage planifié d'un nœud
2. Recréer un conteneur
3. Agrandir le disque de la chaîne
4. Le disque système se remplit
5. Réensemencer : une base fraîche avec les mêmes clés
6. Finalité arrêtée sur tous les validateurs
7. Rapporteurs bloqués
8. Un nœud qui ne démarre pas
9. Installer un nœud de niveau 1
10. Prendre un siège de validateur
11. Un nouveau binaire sur les validateurs
12. Une mise à niveau du runtime

## 0. Avant tout changement (chaque fois)

1. **Savoir où vous êtes.** `hostname`, puis `docker ps -a` avec les montages. Nommez le conteneur du nœud sur cette machine d'après ce qu'il monte et ce qu'il exécute, pas d'après le nom que vous attendez.
2. **Sauvegarder les réglages.** `docker inspect <nom> > inspect-<nom>-<date>.json`. C'est le relevé à partir duquel une recréation se génère, et la preuve de ce qui était là.
3. **Prendre la photo d'avant.** La finalité, le mouvement, les pairs, l'identifiant de pair du nœud (`system_localPeerId`), l'empreinte du premier bloc, la version du runtime.
4. **Compter les votants.** Arrêter un validateur retire un vote. Si le réseau passe ainsi sous le nombre que la finalité demande, la finalité s'arrête aussi longtemps que le nœud est arrêté. Cela peut s'accepter pour une pause courte et annoncée ; c'est la décision de l'opérateur, et elle va au journal.
5. **Mettre en pause les tâches de nettoyage.** Toute tâche planifiée qui purge Docker ou qui redémarre le nœud quand une sonde échoue. Sauvegardez la planification dans un fichier (`crontab -l > crontab-backup-<date>`), mettez la tâche en pause, puis rétablissez à partir de ce fichier au lieu de retaper la ligne.
6. **Préparer le retour arrière** et l'écrire dans la question que vous posez à l'opérateur.
7. **Passer par le garde là où il existe.** Sur les machines qui ont l'outil de garde `qh-op`, les arrêts, les suppressions, les redémarrages et les commandes de volume passent par lui, avec la raison écrite. Il refuse une cible de production sans raison consignée.
8. **Une seule paire de mains.** Une seule personne ou un seul assistant agit sur les validateurs à la fois. Si quelqu'un d'autre y travaille, lecture seulement.

## 1. Redémarrage planifié d'un nœud

Quand : sur le oui de l'opérateur, pour une raison qu'un redémarrage est connu pour traiter (voir T5 et T12).

```bash
docker restart -t 60 <nom>
```

Laissez au nœud une minute entière pour fermer sa base. Après le retrait de force d'un conteneur en mai 2026, sa base a été jugée corrompue et a dû être mise de côté.

Vérifier : le conteneur est de retour (de 12 à 93 secondes dans les redémarrages de novembre et décembre 2026), même identifiant de pair, même empreinte du premier bloc, finalité qui avance de nouveau (voir « Après un redémarrage » dans `lire-un-noeud.md`). Rétablissez les tâches mises en pause à partir du fichier de sauvegarde et vérifiez que la planification est identique à celle d'avant.

Retour arrière : aucun n'est nécessaire pour un redémarrage. Si le nœud ne revient pas, passez à la procédure 8 ; ne le recréez pas par réflexe.

## 2. Recréer un conteneur

Un redémarrage garde le conteneur. Une recréation en construit un nouveau à partir de l'image et des réglages : tout ce qui ne vivait que dans l'ancien conteneur disparaît, et tout réglage oublié devient une panne.

1. **Vérifier ce que contient l'image.** Comparez la version que rapporte le nœud en marche avec celle de l'image. En 2026 un binaire corrigé a vécu des semaines seulement à l'intérieur d'un conteneur en marche ; une recréation aurait ramené ce validateur au binaire fautif.
2. **Un nœud géré par une trousse** se recrée par la commande de la trousse elle-même, après avoir vérifié que les fichiers de la trousse donnent encore les réglages de l'inspection sauvegardée.
3. **Un nœud démarré à la main** se recrée à partir d'une commande générée depuis l'inspection sauvegardée : image, utilisateur, politique de redémarrage, ports, montages, environnement, limites de journal, réseaux avec leurs alias. Ne la tapez pas. Un seul champ oublié (l'utilisateur) a coûté deux minutes de panne ; un alias ajouté après coup avec `docker network connect` sans `--alias` est abandonné sans bruit.
4. **Vérifier la spécification de chaîne montée** : un vrai fichier, avec la somme de contrôle attendue. Un fichier vide portant le bon nom a été trouvé sur deux machines.
5. **Garder l'ancien conteneur**, arrêté et renommé, comme retour arrière jusqu'à ce que le nouveau soit vérifié. Assurez-vous qu'aucune tâche de nettoyage ne le purgera.
6. Le volume de données est réutilisé tel quel. `docker rm` ne touche pas aux volumes nommés ; les commandes avec `-v`, `volume rm` ou `--volumes` y touchent.

Vérifier comme pour un redémarrage, et en plus : les réglages du nouveau conteneur sont identiques à ceux qui ont été sauvegardés, sauf ce qui devait changer.

Retour arrière : arrêter le nouveau conteneur, démarrer l'ancien.

## 3. Agrandir le disque de la chaîne

Quand : T6, sur le oui de l'opérateur. Fait le 8 décembre 2026 sur trois machines, les nœuds en marche.

1. Chez le fournisseur, redimensionnez le volume. Rien ne se détache. Si le guide du fournisseur se termine par « détacher et rattacher », sautez cette partie.
2. Vérifiez sur la machine que le noyau montre la nouvelle taille et que vous avez le bon périphérique : identifiant du volume, point de montage, type de système de fichiers.
3. Agrandissez le système de fichiers en marche. Pour un ext4 écrit directement sur le disque : `resize2fs /dev/<périphérique>`. Un disque avec une table de partitions demande d'abord d'agrandir sa partition.
4. Lisez `df` depuis l'intérieur du conteneur.

Si le forfait du fournisseur a un plafond, dites-le dès que T13 s'applique. Déplacer un nœud vers une autre machine prend des jours, pas des minutes.

Retour arrière : aucun n'est nécessaire. Un système de fichiers ne se rétrécit pas.

## 4. Le disque système se remplit

1. Trouvez ce qui le remplit : les journaux des conteneurs de Docker, les volumes et conteneurs laissés par des essais, des archives, d'anciennes bases mises de côté.
2. Les journaux : fixez une limite de taille (voir « Le disque système et les journaux de Docker » dans `lire-un-noeud.md`).
3. Les restes d'essais : retirez-les un par un, par leur nom exact, après avoir inspecté chacun. Les essais portent leur propre préfixe (`qh-test-`, `qh-devnet-`, `qh-smoke-`). Tout le reste ne vous appartient pas.
4. Une ancienne base gardée comme retour arrière ou comme preuve ne se retire que sur la parole de l'opérateur.

Jamais de purge avec les volumes, et jamais de purge pendant que le conteneur du nœud est arrêté (liste des jamais, 10 et 11).

## 5. Réensemencer : une base fraîche avec les mêmes clés

Quand : T7, sur le oui de l'opérateur, après avoir écarté une faute du côté qui sert les blocs.

Le chemin de base du nœud contient trois choses sous `chains/<identifiant de chaîne>/` : la base de données (`paritydb`), le magasin de clés (`keystore`) et l'identité réseau (`network/secret_ed25519`). Un réensemencement remplace la première et garde les deux autres.

1. **Choisir la source** : un nœud sain auquel l'opérateur fait confiance. Notez son bloc finalisé et son empreinte.
2. **Obtenir une copie cohérente.** Soit un instantané du disque de la source chez le fournisseur, sans arrêt, soit une copie prise sur la source pendant qu'elle est arrêtée. Jamais à partir d'un nœud en marche. Un arrêt de la source s'annonce et se consigne ; voir l'étape 4 de « Avant tout changement ».
3. **Mettre en pause les tâches de nettoyage et les chiens de garde** sur les deux machines.
4. **Sur la cible** : arrêtez le nœud. Sauvegardez `keystore` et `network`. Mettez l'ancienne `paritydb` de côté s'il y a de la place ; c'est le retour arrière.
5. **Apporter la base seulement.** Envoyez la copie en flux à sa place, au lieu de déposer une archive à côté. N'apportez ni le `keystore` ni le `network` de la source : deux machines signeraient alors comme un seul validateur.
6. **Démarrer le même conteneur** (`docker start`), pas un nouveau.
7. **Lancer les longs transferts détachés** sur la machine distante. La session qui les surveille expirera ; le transfert ne doit pas en dépendre.

Vérifier : la même empreinte de bloc à une hauteur commune sur la cible, la source et un troisième nœud, et la tête finalisée de la cible est le bloc que les nœuds sains ont à cette hauteur.

Rétablissez ensuite les tâches à partir de leurs fichiers de sauvegarde.

Pour l'échelle : en août 2026 la base faisait 45,6 Go et la source a été arrêtée 4 minutes 23 secondes pour une copie locale. En décembre 2026 elle faisait environ 250 Go.

## 6. Finalité arrêtée sur tous les validateurs

Quand : T5. D'après l'arrêt du 6 au 7 décembre 2026 (14 heures 41 minutes).

1. Confirmez sur chaque validateur par `chain_getFinalizedHead`, jamais par la ligne de journal.
2. Sur chacun, lisez la liste des votes, la mémoire et la version du binaire.
3. Lisez combien de votes chaque nœud détient par bloc, en regard du seuil qu'il écrit dans son journal.
4. Demandez. Redémarrez un validateur et confirmez qu'il est de retour.
5. Ne jugez pas après le premier redémarrage. Un nœud redémarré seul vote sur les blocs les plus récents mais ne détient qu'un ou deux votes par bloc ; la finalité n'avance que lorsque assez de validateurs votent à temps. En décembre, avec trois votes sur quatre nécessaires, elle est revenue deux minutes après le troisième redémarrage.
6. Redémarrez les autres un à la fois. Les nœuds rattrapent ensuite d'eux-mêmes.
7. Lisez les rapporteurs (procédure 7).

Consignez l'heure où la finalité s'est arrêtée, l'heure où elle est revenue, et chaque redémarrage avec sa durée.

## 7. Rapporteurs bloqués

Quand : T9, sur le oui de l'opérateur.

1. Confirmez que la finalité est saine. Si elle ne l'est pas, ceci est une conséquence : retournez à la table.
2. Trouvez les rapporteurs bloqués en comparant les comptes (voir « Les rapporteurs de l'oracle » dans `lire-un-noeud.md`).
3. Redémarrez un seul service de rapporteur bloqué, par un simple redémarrage de service. Vérifiez qu'il reprend au compte de la chaîne.
4. Redémarrez les autres qui sont bloqués. Laissez ceux qui sont sains.
5. Vérifiez que chaque flux conclut une ronde.

Tenez-vous au simple redémarrage de service. Un outil de gestion qui installe en même temps le programme de rapporteur le plus récent fait plus que ce qui a été demandé.

## 8. Un nœud qui ne démarre pas

Lisez le journal dans cet ordre : les lignes `Error:`, puis `panicked at`, puis `Essential task ... failed`. L'ordre inverse a été suivi une fois : on a couru après la panique alors qu'une ligne `Error:` donnait la cause.

Les causes déjà vues, avec la ligne qui les trahit :

| Ligne | Cause |
|---|---|
| `The same bootnode is registered with two different peer ids` | la spécification de chaîne et la ligne de commande nomment la même adresse avec des identités différentes ; l'une des deux est périmée |
| `IO Error: Permission denied` sur la base | le conteneur tourne sous un autre utilisateur que celui à qui les données appartiennent |
| un diagnostic qui compare les clés du magasin à la liste des validateurs | le nœud a été démarré en validateur avec une clé qui n'est pas dans la liste |
| `txpool-background` puis `SelectNextSome polled after terminated` | d'ordinaire la conséquence d'une erreur de mise en place du réseau plus haut ; lisez en remontant |
| aucune erreur, zéro pair | mauvaise spécification de chaîne, ou adresses périmées des premiers pairs |

Rapportez la ligne et la cause. Le remède est une action de la liste, ou une affaire pour l'opérateur.

## 9. Installer un nœud de niveau 1

Un nœud de niveau 1 est une copie complète du registre. Il vérifie tout, ne signe rien et ne détient aucune clé de conséquence.

Suivez la trousse publique, qui vérifie la spécification de chaîne par une somme de contrôle et l'archive par une signature :

```bash
git clone https://github.com/Paraxiom/quantum-harmony-node-public.git
cd quantum-harmony-node-public/level1
NODE_NAME=votre-institution ./join.sh
./verify.sh --status
```

Après un redémarrage de la machine ou une mise à jour de l'image : `./join.sh --start`.

Ce qu'il faut, d'après la trousse : une machine x86_64, 4 processeurs virtuels, 8 Go de mémoire, Linux avec Docker et Compose, un accès sortant vers le port 30333 des validateurs, aucun port entrant.

Deux points que la page de la trousse ne reflétait pas encore le 8 décembre 2026 :
- **Le disque.** Les données de la chaîne faisaient environ 250 Go et grossissaient de 70 à 80 Go par mois. Prévoyez 1 To, sur une offre où le disque peut grandir.
- **L'archive.** L'archive publiée était encore celle du 30 septembre 2026. Les 26 et 27 novembre 2026, un nœud installé à partir d'elle a rattrapé environ 1,65 million de blocs en 12 heures environ (environ 39 blocs par seconde). À sa première finalisation, il a ensuite cessé d'importer : aucun nouveau bloc, aucune ligne au journal, l'interface répondant toujours. Cette pause a duré 1 h 20 sur cette machine, la lecture étant accélérée à la main, et elle était estimée à plusieurs heures sans cela ; le nœud a ensuite repris de lui-même. Les deux attentes augmentent avec l'âge de l'archive. Un nœud dans cet état paraît arrêté : dites ce que vous voyez et demandez avant tout redémarrage. Demandez au responsable du réseau s'il existe une archive plus récente avant d'installer.

## 10. Prendre un siège de validateur

État au 8 décembre 2026 : répété sur des réseaux d'essai, et fait une fois sur le réseau réel pour une quatrième machine exploitée par Paraxiom. Pas encore fait avec une partie extérieure. Le retrait par vote existe dans le runtime et n'a pas servi sur le réseau réel.

Un siège ne se prend pas du seul côté du candidat. L'ordre compte : trois de ces étapes, faites hors de l'ordre, ont chacune échoué une fois (4, 8 et 9).

1. Faites d'abord tourner un nœud complet et laissez-le atteindre la tête de la chaîne.
2. La machine a besoin d'une adresse IPv4 publique fixe et du port 30333 ouvert en entrée.
3. Créez la clé de validateur sur cette machine. Elle ne la quitte jamais.
4. Le compte du candidat doit exister sur la chaîne (il reçoit une petite quantité du jeton d'essai, qui n'a aucune valeur). Sans lui, l'enregistrement de la clé échoue à l'intérieur de son bloc, et seuls les événements le montrent.
5. Le nœud du candidat envoie lui-même l'enregistrement de sa clé.
6. Les validateurs en place votent. Une majorité stricte approuve, et le vote se clôt au bulletin qui le décide.
7. Le siège commence deux frontières de session plus tard, de 6 à 12 heures sur le réseau réel.
8. C'est seulement alors que le nœud tourne en validateur. Démarré plus tôt avec `--validator`, il refuse de démarrer.
9. Le candidat doit être en ligne et votant quand le siège commence (liste des jamais, 21).

Une lacune connue, notée le 19 novembre 2026 et pas revérifiée depuis : l'image de la trousse publique ne contenait pas le générateur de clés.

## 11. Un nouveau binaire sur les validateurs

L'opération du responsable du réseau. La forme qui a fonctionné le 8 décembre 2026 :

1. Répéter sur un réseau local où d'anciens et de nouveaux nœuds sont mêlés.
2. Aucun changement du runtime dans la même opération.
3. Un validateur à la fois. Chacun est confirmé de retour (même identifiant de pair, même premier bloc, réglages identiques) et surveillé dix minutes : la même empreinte de bloc sur tous les validateurs à chaque relevé, aucun vote refusé, aucune panique.
4. Garder le retour arrière sur chaque machine : l'ancienne image sous une étiquette datée, et l'ancien conteneur ou l'ancien fichier de la trousse.
5. Les retours arrière ne se retirent que sur la parole du responsable.

## 12. Une mise à niveau du runtime

Ce n'est pas une action d'opérateur. Le responsable du réseau l'applique dans une fenêtre planifiée. Ce que fait un opérateur : être sur un binaire qui accepte le nouveau runtime, surveiller la finalité et la version du runtime pendant le changement, et rapporter ce qu'il a vu.

Deux faits utiles quand on vous pose la question. Le numéro de version ne fait que monter : le retour arrière est donc une version plus récente qui porte l'ancien code, et elle doit être construite et répétée avant la mise à niveau. Et une fenêtre planifiée s'annonce : une mise à niveau que personne n'a annoncée est une chose à rapporter.
