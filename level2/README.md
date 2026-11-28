# Ask for a validator seat (level 2 node)

A level 2 node is a level 1 node that also takes part in the network's decisions: it produces blocks in its turn and signs finality votes with its own post-quantum key (SPHINCS+). It gets there by a vote of the validators already seated, not by anyone's administrator key.

This is a test network. A seat earns nothing and costs nothing beyond the machine.

## What you need

- A running, up to date level 1 node on this machine ([../level1/README.md](../level1/README.md)).
- A public IPv4 address, with TCP port 30333 open to the internet.
- 16 GB RAM, or 8 GB at the least; processor and disk as for level 1.
- A machine that stays on. A validator that is absent slows the others down.
- `sudo`: the node's keystore lives inside Docker's own directory.

## One command

```bash
cd quantum-harmony-node-public/level2
sudo ./join-validator.sh --node-name your-institution --organisation "Your organisation" \
     --email you@example.org --key-storage file
```

It does these steps in order, and each one is skipped when the chain shows it is already done, so you can stop it and run it again at any time:

| Step | What happens | Who acts |
|---|---|---|
| 1 | The two small tools (key generator, offline signer) are checked against sha256 values pinned in the script | the script |
| 2 | The validator key is made in the node's own keystore: one copy, on your machine, never printed, never sent | the script |
| 3 | A request file is written: who asks, how to reach you, where the key is kept. No secret is in it. **Send it to Paraxiom** | you |
| 4 | The script waits until the network has funded your node's account | the network's operator |
| 5 | Your node registers its session keys, signed with its own key | the script |
| 6 | Your node asks to join: this opens a vote | the script |
| 7 | A small service is installed that will restart the node as a validator when the seat is given | the script |
| 8 | The script waits for the vote, then for the seat, and says where things stand | the validators, then the network |

The vote passes when a majority of the seated validators have voted yes; it closes with the ballot that decides it. The seat is given two session changes after that, which is 6 to 12 hours. A node refuses to start as a validator before its key is in the set, which is why step 7 exists: you do not have to be awake for it.

At any time, to see where things stand without changing anything:

```bash
sudo ./join-validator.sh --check
```

## What the key is, and where it is

One file in the node's keystore, inside the Docker volume, readable by root only. `state/validator-public.json` holds the public part and the path of that file. There is no second copy and no backup by design: if the key is lost, a new one is made and voted in again. Do not copy it to another machine that runs a node: two nodes with one key can sign two conflicting votes.

## If something goes wrong

- **The validator start fails.** The seat service puts the level 1 node back within three minutes, writes `state/SEAT-FAILED`, and keeps the reason in `state/take-seat.log`. Send us that log. The network keeps running: the other validators do not need yours to finalize, as long as enough of them are present.
- **You want to leave.** Write to us. A validator is removed the way it was added, by a vote; the network never votes itself below three validators.
- **The vote says no.** The script says so and stops. Your node keeps running as a level 1 node.

## What has been run, and what has not

- 27 November 2026: steps 2 to 6 were done by hand on the live test network for a fourth validator, on a rented machine in Germany, and approved by two of the three validators. This script was then run on that same machine: it found every step done, installed the seat service and waited.
- The seat was given that night at block 3,916,800. The seat service restarted the node by itself, the validator start failed on one start-up option (`--rpc-external`, which a validator refuses), and the service put the level 1 node back after three minutes as designed. The option was corrected by hand six minutes after the seat and the node then started as a validator: it produced its first block at 3,916,899 and the three other validators counted its votes. The template in this folder carries the corrected option; it has not yet been through a seat from the start.
- Not yet run from start to finish on a fresh machine by someone outside Paraxiom. If you are the first, tell us what was unclear.
- Known cost of an old snapshot: after a level 1 install, the node's first finalization goes through every block since the snapshot and it takes no new block meanwhile. With a snapshot two months old this took hours. Wait for `../level1/verify.sh --status` to report an up to date node before starting here; the script refuses to start otherwise.

## Contact

Sylvain Cormier, Paraxiom Technologies inc., sylvain@paraxiom.org, 514 804-8434.
