# Runbooks

Each procedure says when it applies, what to prepare, the steps, how to verify, and the way back. Every one of them starts with "Before any change" and ends with a record.

Figures are from the test network in 2026 and are dated. Measure on your own machine before you promise a duration.

## Contents

0. Before any change (every time)
1. Planned restart of one node
2. Recreate a container
3. Grow the chain's disk
4. The system disk is filling
5. Reseed: a fresh database with the same keys
6. Finality stopped on every validator
7. Reporters stalled
8. A node that will not start
9. Install a level 1 node
10. Take a validator seat
11. A new node binary on the validators
12. A runtime upgrade

## 0. Before any change (every time)

1. **Know where you are.** `hostname`, then `docker ps -a` with mounts. Name the node's container on this machine from what it mounts and runs, not from what you expect it to be called.
2. **Save the settings.** `docker inspect <name> > inspect-<name>-<date>.json`. It is the record a recreate is generated from and the proof of what was there.
3. **Take the before picture.** Finality, movement, peers, the node's peer id (`system_localPeerId`), the hash of the first block, the runtime version.
4. **Count the voters.** Stopping a validator removes a vote. If that takes the network under the number finality needs, finality stops for as long as the node is down. That can be acceptable for a short, announced pause; it is the operator's decision and it goes in the record.
5. **Pause the cleanup jobs.** Any scheduled job that prunes Docker or restarts the node on a failed probe. Save the schedule to a file (`crontab -l > crontab-backup-<date>`), pause the job, and afterwards restore from that file instead of retyping the line.
6. **Prepare the way back** and write it in the question you put to the operator.
7. **Use the guard where it exists.** On machines that have the guard tool `qh-op`, stops, removals, restarts and volume commands go through it with the reason written out. It refuses a production target without a recorded reason.
8. **One pair of hands.** Only one person or assistant acts on the validators at a time. If someone else is at work on them, read only.

## 1. Planned restart of one node

When: on the operator's yes, for a reason that a restart is known to address (see T5 and T12).

```bash
docker restart -t 60 <name>
```

Give the node a full minute to close its database. After a container was removed by force in May 2026, its database was judged corrupt and had to be set aside.

Verify: the container is back (12 to 93 seconds in the restarts of November and December 2026), same peer id, same first block hash, finality moving again (see "After a restart" in `reading-a-node.md`). Restore the paused jobs from the backup file and check the schedule is identical to before.

Way back: none is needed for a restart. If the node does not come back, go to runbook 8; do not recreate it as a reflex.

## 2. Recreate a container

A restart keeps the container. A recreate builds a new one from the image and the settings, so anything that lived only inside the old container is gone, and any setting you forget is an outage.

1. **Check what the image holds.** Compare the version the running node reports with the version in the image. In 2026 a corrected binary lived for weeks only inside a running container; a recreate would have returned that validator to the faulty one.
2. **A node run by a kit** is recreated by the kit's own command, after checking that the kit's files still give the settings in the saved inspection.
3. **A node started by hand** is recreated from a command generated out of the saved inspection: image, user, restart policy, ports, mounts, environment, log limits, networks with their aliases. Do not type it. One missing field (the user) cost two minutes of outage; an alias added afterwards with `docker network connect` and no `--alias` is silently dropped.
4. **Check the mounted chain specification** is a real file with the expected checksum. An empty file under the right name was found on two machines.
5. **Keep the old container**, stopped and renamed, as the way back until the new one is verified. Make sure no cleanup job will prune it.
6. The data volume is reused as is. `docker rm` leaves named volumes alone; commands with `-v`, `volume rm` or `--volumes` do not.

Verify as for a restart, plus: the settings of the new container are identical to the saved ones except what was meant to change.

Way back: stop the new container, start the old one.

## 3. Grow the chain's disk

When: T6, on the operator's yes. Done on 8 December 2026 on three machines with the nodes running.

1. At the provider, resize the volume. Nothing is detached. If the provider's guide ends with "detach and reattach", skip that part.
2. Check on the machine that the kernel shows the new size, and that you have the right device: volume id, mount point, file system type.
3. Grow the file system online. For ext4 written straight onto the disk: `resize2fs /dev/<device>`. A disk with a partition table needs its partition grown first.
4. Read `df` from inside the container.

If the provider's plan has a ceiling, say so as soon as T13 applies. Moving a node to another machine takes days, not minutes.

Way back: none needed. A file system is not shrunk.

## 4. The system disk is filling

1. Find what fills it: Docker's container logs, volumes and containers left by tests, archives, old databases moved aside.
2. Logs: set a size limit (see "The system disk and Docker's logs" in `reading-a-node.md`).
3. Test leftovers: remove them one by one, by exact name, after inspecting each. Tests carry a prefix of their own (`qh-test-`, `qh-devnet-`, `qh-smoke-`). Anything else is not yours to remove.
4. An old database kept as a way back or as evidence is removed only on the operator's word.

Never a prune with volumes, and never any prune while the node's container is stopped (never list, 10 and 11).

## 5. Reseed: a fresh database with the same keys

When: T7, on the operator's yes, after the serving side has been ruled out.

The node's base path holds three things under `chains/<chain id>/`: the database (`paritydb`), the key store (`keystore`) and the network identity (`network/secret_ed25519`). A reseed replaces the first and keeps the other two.

1. **Choose the source**: a healthy node the operator trusts. Note its finalized block and hash.
2. **Get a consistent copy.** Either a snapshot of the source's disk at the provider, with no downtime, or a copy taken from the source while it is stopped. Never from a running node. A stop of the source is announced and recorded; see step 4 of "Before any change".
3. **Pause cleanup jobs and watchdogs** on both machines.
4. **On the target**: stop the node. Back up `keystore` and `network`. Move the old `paritydb` aside if there is room; it is the way back.
5. **Bring in the database only.** Stream the copy into place instead of staging an archive beside it. Do not bring the source's `keystore` or `network`: that would make two machines sign as one validator.
6. **Start the same container** (`docker start`), not a new one.
7. **Run long transfers detached** on the remote machine. The session that watches them will time out; the transfer must not depend on it.

Verify: the same block hash at a common height on the target, the source and a third node, and the target's finalized head is the block the healthy nodes have at that height.

Then restore the jobs from their backup files.

For scale: in August 2026 the database was 45.6 GB and the source was down 4 minutes 23 seconds for a local copy. In December 2026 it was about 250 GB.

## 6. Finality stopped on every validator

When: T5. Based on the stop of 6 to 7 December 2026 (14 hours 41 minutes).

1. Confirm on each validator by `chain_getFinalizedHead`, never by the log line.
2. On each, read the vote list, the memory, and the binary's version.
3. Read how many votes each node holds per block against the threshold it logs.
4. Ask. Restart one validator and confirm it is back.
5. Do not judge after the first restart. A single restarted node votes on the newest blocks but holds one or two votes per block; finality moves only when enough validators vote in time. In December, with three votes of four needed, it returned two minutes after the third restart.
6. Restart the others one at a time. Nodes then catch up on their own.
7. Read the reporters (runbook 7).

Record the time finality stopped, the time it returned, and each restart with its duration.

## 7. Reporters stalled

When: T9, on the operator's yes.

1. Confirm finality is healthy. If it is not, this is a consequence: go back to the table.
2. Find the stalled reporters by comparing counts (see "Oracle reporters" in `reading-a-node.md`).
3. Restart one stalled reporter service with a plain service restart. Check it resumes at the chain's count.
4. Restart the others that are stalled. Leave the healthy ones.
5. Check that each feed concludes a round.

Use the plain service restart. A management tool that also uploads the newest reporter program does more than was asked.

## 8. A node that will not start

Read the log in this order: `Error:` lines, then `panicked at`, then `Essential task ... failed`. The reverse order was taken once: the panic was chased while an `Error:` line gave the cause.

Causes seen, with the line that gives them away:

| Line | Cause |
|---|---|
| `The same bootnode is registered with two different peer ids` | the chain specification and the command line name the same address with different identities; one of them is stale |
| `IO Error: Permission denied` on the database | the container runs as a different user from the one that owns the data |
| a diagnostic listing key store keys against the validator list | the node was started as a validator with a key that is not in the list |
| `txpool-background` then `SelectNextSome polled after terminated` | usually a consequence of a network setup error above it; read upward |
| no error, zero peers | wrong chain specification, or stale addresses of the first peers |

Report the line and the cause. The cure is an action from the list or a matter for the operator.

## 9. Install a level 1 node

A level 1 node is a full copy of the registry. It verifies everything, signs nothing and holds no key of consequence.

Follow the public kit, which checks the chain specification against a checksum and the archive against a signature:

```bash
git clone https://github.com/Paraxiom/quantum-harmony-node-public.git
cd quantum-harmony-node-public/level1
NODE_NAME=your-institution ./join.sh
./verify.sh --status
```

After a reboot or an image update: `./join.sh --start`.

Needs, from the kit: an x86_64 machine, 4 virtual processors, 8 GB of memory, Linux with Docker and Compose, outbound access to port 30333 of the validators, no inbound port.

Two points the kit's page did not yet reflect on 8 December 2026:
- **Disk.** The chain data was about 250 GB and grew 70 to 80 GB a month. Plan 1 TB, on an offer where the disk can grow.
- **The archive.** The published archive was still the one of 30 September 2026. On 26 and 27 November 2026 a node installed from it caught up about 1.65 million blocks in about 12 hours (about 39 blocks a second). At its first finalization it then stopped importing: no new block, no log line, the interface still answering. That pause lasted 1 h 20 on that machine with the reading sped up by hand, and was estimated at several hours without; the node then resumed by itself. Both waits grow with the archive's age. A node in that state looks stopped: say what you see and ask before any restart. Ask the network owner whether a newer archive exists before you install.

## 10. Take a validator seat

State on 8 December 2026: rehearsed on test networks, and done once on the live network for a fourth machine run by Paraxiom. Not yet done with an outside party. Removal by vote exists in the runtime and has not been used on the live network.

A seat cannot be taken from the candidate's side alone. The order matters: three of these steps, done out of order, have each failed once (4, 8 and 9).

1. Run a full node first and let it reach the tip.
2. The machine needs a fixed public IPv4 address and port 30333 open inbound.
3. Make the validator key on that machine. It never leaves it.
4. The candidate's account must exist on the chain (it receives a small amount of the test token, which has no value). Without it the key registration fails inside its block and only the events show it.
5. The candidate's own node sends its key registration.
6. The sitting validators vote. A strict majority approves, and the vote closes at the ballot that decides it.
7. The seat starts two session boundaries later, 6 to 12 hours on the live network.
8. Only then does the node run as a validator. Started earlier with `--validator`, it refuses to start.
9. The candidate must be online and voting when the seat starts (never list, 21).

A known gap, noted on 19 November 2026 and not rechecked since: the public kit's image did not contain the key generator.

## 11. A new node binary on the validators

The network owner's operation. The form that worked on 8 December 2026:

1. Rehearse on a local network with old and new nodes mixed.
2. No runtime change in the same operation.
3. One validator at a time. Each is confirmed back (same peer id, same first block, settings identical) and watched for ten minutes: the same block hash on all validators at every sample, no refused vote, no panic.
4. Keep the way back on each machine: the old image under a dated tag, and the old container or the old kit file.
5. The ways back are removed only on the owner's word.

## 12. A runtime upgrade

Not an operator action. The network owner applies it in a planned window. What an operator does: be on a binary that supports the new runtime, watch finality and the runtime version across the change, and report what was seen.

Two facts worth knowing when you are asked about it. The version number only goes up, so the way back is a newer version that carries the old code, and it must be built and rehearsed before the upgrade. And a planned window is announced: an upgrade nobody announced is something to report.
