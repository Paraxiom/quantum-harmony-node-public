# Lire un nœud

Lisez d'abord à l'interface du nœud lui-même. Les journaux viennent ensuite, les tableaux de bord en dernier. Pour chaque lecture : quoi demander, ce qui est normal, et le piège où quelqu'un est tombé.

## Sommaire

1. Interroger le nœud
2. La finalité
3. La chaîne avance-t-elle
4. La synchronisation et l'import
5. Les pairs
6. La même chaîne que tout le monde
7. Le disque de la chaîne
8. Le disque système et les journaux de Docker
9. La mémoire
10. La liste des votes
11. Le conteneur
12. Les rapporteurs de l'oracle
13. Votre propre journal
14. Après un redémarrage

## 1. Interroger le nœud

Le nœud répond à des appels de procédure à distance (RPC) sur son interface locale, `127.0.0.1:9944` pour un nœud installé avec la trousse publique.

```bash
rpc() { curl -s -H 'Content-Type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" \
  http://127.0.0.1:9944; }
```

Piège : sur certaines machines, le port 9944 de l'hôte n'est pas du tout l'interface du nœud (un mandataire arrêté, une adresse de conteneur qui a changé après un redémarrage). Un chien de garde a ainsi jugé mort un validateur sain, trois fois l'heure. Avant de déclarer un nœud injoignable, trouvez où son interface répond sur cette machine (`docker inspect <nom>` montre les ports et les adresses), et recoupez : le conteneur tourne-t-il, un pair le voit-il, son numéro de bloc avance-t-il.

Les numéros de bloc reviennent en hexadécimal.

## 2. La finalité

```bash
rpc chain_getFinalizedHead            # une empreinte de bloc
rpc chain_getHeader '["<cette empreinte>"]'  # son numéro
rpc chain_getHeader                    # le meilleur bloc
```

Le retard de finalité est le meilleur bloc moins le bloc finalisé.

- Normal : de quelques blocs à quelques dizaines. Sur des réseaux d'essai locaux de trois validateurs, le retard est resté entre 0 et 36 blocs pendant six heures (novembre 2026) ; les lectures consignées sur le réseau d'essai réel après un redémarrage sont 4, 5 et 14.
- Plus de 50 : à noter. Plus de 500, ou un numéro finalisé qui n'a pas bougé entre deux lectures à dix minutes d'écart : la finalité s'est arrêtée. Ces deux nombres viennent du premier programme de surveillance (avril 2026) ; la règle des dix minutes est une première valeur.

Piège : la ligne de journal `✨ Finalized #N` n'est pas cette lecture. Voir « Les lectures qui trompent » dans `LISEZMOI.md`.

Pour savoir si la finalité s'est arrêtée sur un nœud ou sur tous, prenez la même lecture sur un autre nœud. La passerelle publique de lecture nommée dans le LISEZMOI de la trousse répond à ces appels (vérifié le 8 décembre 2026 ; elle en refuse d'autres, dont la version du runtime).

Le nœud écrit dans son journal le nombre de votes qu'il lui faut, par exemple `threshold 3/4`. La finalité demande ce nombre de validateurs qui votent à temps. Quand il y en a moins, la finalité ne peut pas avancer, quoi qu'on fasse sur un seul nœud.

## 3. La chaîne avance-t-elle

Lisez le meilleur bloc deux fois, à une minute d'écart. Le rythme normal est d'un bloc toutes les trois secondes, donc une vingtaine de blocs nouveaux. Si le numéro n'a pas bougé, lisez un deuxième nœud avant de dire que la chaîne s'est arrêtée : un nœud qui a cessé d'importer montre le même numéro figé.

Piège : quand toute la chaîne s'arrête, le meilleur bloc égale le bloc finalisé et le retard vaut zéro. Une vérification du seul retard a manqué exactement cela en avril 2026. Lisez toujours le mouvement en plus du retard.

## 4. La synchronisation et l'import

```bash
rpc system_health      # peers, isSyncing
rpc system_syncState   # startingBlock, currentBlock, highestBlock
```

- `currentBlock` monte vers `highestBlock` : le nœud rattrape. Mesurez le rythme sur quelques minutes avant de dire quoi que ce soit. En octobre 2026 un nœud en retard de 18 400 blocs a rattrapé en trois minutes environ.
- `currentBlock` égal à `startingBlock` pendant dix minutes ou plus, avec des pairs présents et `highestBlock` qui monte : le nœud n'a rien importé depuis son démarrage. C'est le blocage structurel d'août 2026. Un redémarrage ne le guérit pas (on l'a essayé ; la lecture était la même après).

Piège : « très en retard » ne veut pas dire « sur une autre chaîne ». Le nœud bloqué d'août était sur la bonne chaîne, bloc pour bloc, et il lui a quand même fallu une base neuve. Vérifiez avec la section 6 avant de parler de fourche.

## 5. Les pairs

`system_health` donne le compte. Un validateur devrait voir au moins tous les autres validateurs : le nombre de validateurs moins un.

Piège : toute alarme écrite avec un nombre fixe de pairs devient fausse le jour où le nombre de validateurs change. Un seuil de 3 sur un réseau de trois validateurs (chacun en voit 2) a consigné une alarme toutes les trente secondes sur une chaîne saine. Recalculez le seuil à chaque changement de la liste des validateurs.

## 6. La même chaîne que tout le monde

```bash
rpc chain_getBlockHash '[0]'         # le premier bloc : le même sur tous les nœuds de cette chaîne
rpc chain_getBlockHash '[<hauteur>]'  # à comparer à une hauteur que les deux nœuds ont
rpc state_getRuntimeVersion          # specVersion
```

La même empreinte à la même hauteur sur deux nœuds veut dire la même histoire jusque-là. C'est aussi la vérification qui prouve qu'un réensemencement a réussi.

Un nœud démarré avec la mauvaise spécification de chaîne ne trouve aucun pair et ne donne aucune erreur claire. Comparez la somme de contrôle du fichier de spécification que monte le conteneur avec celle que le `join.sh` de la trousse a vérifiée.

## 7. Le disque de la chaîne

Sur une machine bien montée, les données de la chaîne sont sur leur propre disque ou volume. C'est celui-là qu'il faut surveiller.

```bash
docker inspect -f '{{json .Mounts}}' <nom>     # où les données de la chaîne sont montées
docker exec <nom> df -h <ce chemin>            # ce que le nœud lui-même voit
```

Les jours restants, c'est l'espace disponible divisé par la croissance par jour. Mesurez la croissance sur votre propre nœud avec deux lectures à un jour d'écart. Pour repère, le réseau d'essai grossissait d'environ 2,7 Go par jour au début de décembre 2026, avant la fermeture de trois flux de démonstration ; le chiffre d'après n'avait pas été mesuré au moment d'écrire ceci. Plus de la moitié vient du sceau de chaque bloc (environ 50 Ko toutes les trois secondes, 1,44 Go par jour).

- Moins de 30 jours : le dire à l'opérateur.
- Moins de 14 jours : demander d'agrandir le disque.

Pièges :
- Un chien de garde qui surveille le disque système ne dit rien de celui-ci. En décembre 2026 un disque de chaîne n'avait plus d'espace pour les utilisateurs ordinaires pendant que le chien de garde, qui lisait le disque système, consignait 46 pour cent.
- `df` lancé par un utilisateur ordinaire peut cacher la part réservée à root. Lisez-le comme root ou depuis l'intérieur du conteneur.

## 8. Le disque système et les journaux de Docker

```bash
df -h /
docker inspect -f '{{.HostConfig.LogConfig}}' <nom>
cat /etc/docker/daemon.json
```

Un conteneur démarré sans limite de taille sur son journal a rempli une machine avec 79 Go de journal. Il faut une limite, soit sur le conteneur (`max-size`, `max-file`), soit dans les réglages du démon Docker.

Les volumes d'essai oubliés sont l'autre cause habituelle. Cherchez-les par leur nom avant toute chose (`docker volume ls`, `docker ps -a`). Ce qu'il faut en faire est dans les procédures ; ce qu'il ne faut jamais faire est dans la liste des jamais.

## 9. La mémoire

```bash
pid=$(docker inspect -f '{{.State.Pid}}' <nom>)
grep -E 'RssAnon|VmSwap' /proc/$pid/status
journalctl -k | grep -i -E 'out of memory|oom'
```

Lisez la mémoire anonyme plus la mémoire d'échange. La mémoire résidente totale comprend des fichiers de la base que le noyau peut reprendre, et elle a fait surestimer la croissance.

Pièges :
- Quand le noyau tue le nœud faute de mémoire, Docker le redémarre en moins d'une seconde et rapporte `OOMKilled=false`, parce que l'arrêt vient de la machine et non d'une limite du conteneur. Seul le journal du noyau le montre.
- La mémoire d'un nœud qui vient de redémarrer ne prouve rien pendant des heures. Lisez plutôt la liste des votes.

## 10. La liste des votes

Le code de finalité garde les votes qu'il a reçus. Jusqu'en décembre 2026 rien ne les retirait : la mémoire propre du nœud grossissait d'environ 0,7 Go par jour, et le 6 décembre 2026 la finalité s'est arrêtée sur tous les nœuds, la liste approchant 50 000 blocs.

```bash
docker logs --since 2m <nom> 2>&1 | grep -m1 'gadget-cache'
```

- Un binaire corrigé (version `0.1.0-1e6ae12` ou plus récente) imprime `[gadget-cache] ... votes N blocks`. N reste autour de 14 à 20.
- Un binaire plus ancien imprime `Supermajority check attempt 1: N blocks in votes map`. N ne fait que grandir. Il écrit aussi une ligne de journal par entrée (856 000 lignes en trois minutes ont été comptées sur un nœud en marche depuis onze jours) : gardez la fenêtre de temps courte et arrêtez-vous à la première ligne trouvée.

Ce nombre est le compteur de ce défaut. Il a été confirmé sur des réseaux d'essai et dans les premières heures du déploiement réel ; il faut un jour de lectures ou plus pour conclure.

## 11. Le conteneur

```bash
docker ps -a --format '{{.Names}}\t{{.Status}}\t{{.Image}}'
docker inspect <nom>     # image, montages, utilisateur, politique de redémarrage, environnement, réseaux
docker events --since 24h --filter container=<nom>
```

« Up » ne veut pas dire « fonctionne », et un compte de redémarrages dans les milliers est une panne que personne n'a lue. Gardez une copie de la sortie de `docker inspect` avant tout changement : c'est le relevé à partir duquel une recréation se génère.

## 12. Les rapporteurs de l'oracle

Un flux conclut une ronde quand assez de rapports valides arrivent (trois, sur le réseau d'essai). Quand les rondes s'arrêtent alors que la finalité est saine, regardez les rapporteurs avant le nœud.

La vérification qui a trouvé la cause en décembre 2026 : comparer le compte que chaque rapporteur tient de ses envois avec le compte de son compte sur la chaîne. Un rapporteur dont le compte est en avance sur la chaîne est bloqué ; il continue de compter et rien n'arrive. Cela se produit après un long retard de finalité, et il faut s'y attendre encore tant que le programme du rapporteur n'est pas corrigé.

## 13. Votre propre journal

Avant toute action, vérifiez que votre journal peut être écrit et qu'il grandit. Un agent a agi sur un validateur pendant plus de quatre mois alors que chaque écriture dans son journal échouait avec « permission refusée ». Personne n'a pu dire ensuite ce qu'il avait fait.

## 14. Après un redémarrage

- Après un redémarrage planifié en novembre 2026, la finalité avait rattrapé en 22 secondes. Après un redémarrage en mai 2026 le nœud a montré « 1 votes, threshold 3/4 » pendant six à huit minutes avant que les votes arrivent. Laissez dix minutes avant d'y voir un problème.
- Vérifiez que le nœud a gardé son identité : même identifiant de pair, même empreinte du premier bloc, mêmes réglages qu'avant.
- Après un long retard de finalité, lisez les rapporteurs (section 12).
