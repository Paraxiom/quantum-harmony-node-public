# Héberger une copie du registre (nœud de niveau 1)

English version: [README.md](README.md)

Un nœud de niveau 1 est une copie complète du registre public QuantumHarmony, sur votre machine, dans votre réseau. Il vérifie chaque nouveau bloc qu'il reçoit. Il ne signe rien, ne détient aucune clé de validateur, ne rapporte rien et ne coûte rien de plus que la machine. Sa raison d'être : que le registre ne soit pas gardé par une seule partie. `verify.sh` compare votre dernier bloc finalisé à celui de la passerelle publique.

## Ce qu'il vous faut

- Une machine, physique ou virtuelle, **x86_64 (amd64)** : 4 vCPU, 8 Go de mémoire, disque SSD. L'image du nœud est construite pour amd64 seulement ; sur un Mac Apple Silicon ou une autre machine ARM, elle tournerait en émulation, ce qui n'a pas été testé.
- Disque : la chaîne faisait environ 116 Go le 2 octobre 2026 et grossit d'environ 1,3 Go par jour ; prévoyez 500 Go. La première installation demande environ 240 Go libres d'un coup avec l'instantané du 30 septembre (le téléchargement, puis son extraction), et davantage avec les instantanés suivants. Avec Docker Desktop, augmentez d'abord la limite de disque (Settings > Resources) ; elle est de 64 Go par défaut.
- Le téléchargement est l'instantané signé, environ 116 Go pour celui du 30 septembre : des heures sur une connexion résidentielle. S'il s'interrompt, relancez `./join.sh` et il reprend où il était.
- Linux avec Docker et Docker Compose v2 (`docker compose version`). Aussi `curl`, `gpg`, `python3`.
- Sous Windows, utilisez une machine virtuelle Linux (Hyper-V, VMware ou un fournisseur infonuagique). WSL2 avec Docker Desktop devrait aussi fonctionner, mais n'a pas encore été testé.
- Des connexions sortantes en TCP vers le port 30333 des trois validateurs (51.79.26.123, 51.79.26.168, 209.38.225.4). Aucun port entrant. Aucune modification de pare-feu.
- Environ 2 h 15 en tout, mesuré sur une machine d'essai avec une connexion résidentielle le 12 octobre 2026 : 1 h 04 pour télécharger l'instantané, 31 min pour le vérifier avec la somme de contrôle signée, 38 min pour l'extraire. Presque tout se fait sans vous.
- **Après l'installation, l'attente dépend de l'âge de l'instantané, et aujourd'hui elle est longue.** L'instantané date du 30 septembre 2026. Les 26 et 27 novembre 2026, un nouveau nœud a mis environ 12 heures à rattraper les 1,65 million de blocs produits depuis, puis sa première finalisation a parcouru chacun de ces blocs sans accepter de nouveau bloc : des heures de plus, pendant lesquelles le nœud semble figé. Il n'est pas en panne ; laissez-le tourner. `./verify.sh --status` indique quand il est à jour. Un instantané récent ramènera cette attente à quelques minutes ; il n'est pas encore publié.

## Étapes

```bash
git clone https://github.com/Paraxiom/quantum-harmony-node-public.git
cd quantum-harmony-node-public/level1
NODE_NAME=votre-organisme ./join.sh        # chainspec, instantané signé, démarrage
./verify.sh --status                        # quelques minutes plus tard
```

`join.sh` récupère le chainspec et vérifie son sha256 ainsi que son identifiant de chaîne, récupère la clé de signature de Paraxiom et vérifie son empreinte, télécharge l'instantané et vérifie sa signature GPG et son sha256, le place dans un volume Docker, démarre le nœud, puis vérifie le bloc de genèse que votre nœud a réellement construit. Cette dernière vérification compte : un sha256 conforme prouve seulement que les octets sont ceux attendus, pas qu'ils construisent le réseau que vous vouliez rejoindre. `verify.sh` vérifie d'abord la genèse, puis prend le dernier bloc finalisé de votre nœud et demande à la passerelle publique le haché qu'elle a à la même hauteur. `MATCH` : votre copie concorde avec le réseau. `DIVERGENCE` : elle ne concorde pas à cette hauteur, et c'est un constat qui compte ; gardez les données et écrivez-nous. `WRONG CHAIN` : votre nœud n'est pas sur ce réseau, en général un chainspec périmé ; relancez `join.sh` et signalez-le si cela persiste.

Après un redémarrage ou une mise à jour de l'image : `./join.sh --start`.

## Utiliser le registre : vérifier un document

Une fois le nœud à jour :

```sh
./verifier.sh
```

La page « Vérifier un document » s'ouvre dans votre navigateur. Déposez un fichier : son empreinte est calculée sur votre appareil, le fichier n'est envoyé nulle part, et c'est votre propre nœud qui répond s'il a été inscrit, par quel compte, et quand.

Pour essayer : déposez `verifier/exemples/proces-verbal-exemple.txt`, inscrit par Paraxiom (démonstration). La page répond « Inscrit ». Déposez ensuite `proces-verbal-exemple-modifie.txt`, où un seul montant diffère : « Aucune inscription pour ce fichier exact ». Le registre garde l'empreinte de chaque document, avec un court libellé, pas le document lui-même.

Inscrire vos propres documents se ferait avec le rapporteur, un outil en développement.

## Ce que le nœud fait et ne fait pas

- Il garde une copie complète et vérifie les sceaux de blocs SPHINCS+ et les votes de finalité SPHINCS+. Les signatures Falcon-512 des inscriptions sont stockées, pas vérifiées.
- Il ne produit pas de blocs, ne vote pas, n'a ni clé de validateur, ni compte. Il n'y a rien à voler dessus.
- Son RPC répond sur 127.0.0.1:9944 seulement, méthodes sûres seulement. Rien n'est exposé à Internet.
- Le registre porte des empreintes de documents avec un court libellé, pas les documents. Aucune donnée personnelle n'y est inscrite aujourd'hui, mais le libellé est du texte libre : la chaîne ne l'impose pas.
- Il n'envoie aucune télémétrie.

## État réel du réseau, octobre 2026

Réseau d'essai. Trois validateurs, tous exploités par Paraxiom. La version 51 du runtime est en service depuis le 9 octobre. Un correctif de finalisation a été déployé le 22 septembre et n'a pas encore été testé de façon indépendante. Un nouveau nœud ne peut pas encore se synchroniser depuis le bloc de genèse, d'où le départ sur un instantané signé. Le transport entre validateurs est classique aujourd'hui ; le relais post-quantique n'est pas encore en service. Six divergences de chaîne sont survenues en 2026, chacune diagnostiquée. Rien de cela ne change ce qu'est un nœud de niveau 1 : une copie vérifiée, et un témoin.

## Niveau 2, plus tard

Un siège de validateur (cosigner les blocs et la finalité) pourrait être proposé par cohorte, une fois l'inscription des validateurs entièrement verrouillée par le runtime et le quatrième validateur en service depuis un trimestre. Héberger un nœud de niveau 1 en serait le préalable.

## Arrêter, mettre à jour, retirer

```bash
docker compose -f docker-compose.yml down          # arrêter
docker compose -f docker-compose.yml pull && ./join.sh --start   # mettre à jour l'image
docker volume rm level1_qh-level1-data             # effacer les données (irréversible)
```

## Contact

Sylvain Cormier, Paraxiom Technologies inc., sylvain@paraxiom.org, 514 804-8434.
Passerelle publique de lecture utilisée par `verify.sh` : https://validateurs.paraxiom.org/rpc.
