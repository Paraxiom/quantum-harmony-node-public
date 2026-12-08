# Reading a node

Read from the node's own interface first. Logs come second and dashboards third. For each reading: what to ask, what is normal, and the trap that caught someone.

## Contents

1. Asking the node
2. Finality
3. Is the chain moving
4. Sync and import
5. Peers
6. The same chain as everyone else
7. The chain's disk
8. The system disk and Docker's logs
9. Memory
10. The vote list
11. The container
12. Oracle reporters
13. Your own record
14. After a restart

## 1. Asking the node

The node answers remote procedure calls (RPC) on its local interface, `127.0.0.1:9944` on a node installed from the public kit.

```bash
rpc() { curl -s -H 'Content-Type: application/json' \
  -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"$1\",\"params\":${2:-[]}}" \
  http://127.0.0.1:9944; }
```

Trap: on some machines port 9944 of the host is not the node's interface at all (a stopped proxy, a container address that changed after a restart). A watchdog once judged a healthy validator dead three times an hour for that reason. Before you call a node unreachable, find where its interface answers on this machine (`docker inspect <name>` shows ports and addresses), and cross check: is the container running, does a peer see it, is its block number moving.

Block numbers come back in hexadecimal.

## 2. Finality

```bash
rpc chain_getFinalizedHead            # a block hash
rpc chain_getHeader '["<that hash>"]'  # its number
rpc chain_getHeader                    # the best block
```

Finality lag is best minus finalized.

- Normal: a few blocks to a few tens. On local test networks of three validators the lag stayed between 0 and 36 blocks over six hours (November 2026); the readings on record from the live test network after a restart are 4, 5 and 14.
- Over 50: worth a note. Over 500, or a finalized number that has not moved between two readings ten minutes apart: finality has stopped. These two numbers come from the first monitoring program (April 2026); the ten minute rule is proposed.

Trap: the log line `✨ Finalized #N` is not this reading. See "Readings that lie" in SKILL.md.

To know whether finality stopped on one node or on all, take the same reading on another node. The public read gateway named in the kit's README answers these calls (checked on 8 December 2026; it refuses some others, the runtime version among them).

The node logs the number of votes it needs, for example `threshold 3/4`. Finality needs that many validators voting in time. When fewer are present and voting, finality cannot move, whatever is done on one node.

## 3. Is the chain moving

Read the best block twice, a minute apart. One block every three seconds is the normal pace, so about twenty new blocks. If the number has not moved, read a second node before you say the chain has stopped: a node that has stopped importing shows the same frozen number.

Trap: when the whole chain stops, best equals finalized and the lag reads zero. A check on lag alone missed exactly this in April 2026. Always read movement as well as lag.

## 4. Sync and import

```bash
rpc system_health      # peers, isSyncing
rpc system_syncState   # startingBlock, currentBlock, highestBlock
```

- `currentBlock` rising toward `highestBlock`: the node is catching up. Measure the pace over a few minutes before you say anything. In October 2026 a node 18,400 blocks behind caught up in about three minutes.
- `currentBlock` equal to `startingBlock` for ten minutes or more, with peers present and `highestBlock` rising: the node has imported nothing since it started. This is the structural stall of August 2026. A restart does not cure it (it was tried; the reading was the same after).

Trap: "far behind" does not mean "on another chain". The stalled node of August was on the right chain, block for block, and still needed a fresh database. Check with section 6 before you say fork.

## 5. Peers

`system_health` gives the count. A validator should see at least every other validator: validators minus one.

Trap: any alarm written as a fixed number of peers is wrong the day the number of validators changes. A threshold of 3 on a network of three validators (each sees 2) logged an alarm every thirty seconds on a healthy chain. Recompute it at every change of the validator list.

## 6. The same chain as everyone else

```bash
rpc chain_getBlockHash '[0]'         # the first block: same on every node of this chain
rpc chain_getBlockHash '[<height>]'  # compare at a height both nodes have
rpc state_getRuntimeVersion          # specVersion
```

The same hash at the same height on two nodes means the same history up to there. This is also the check that proves a reseed worked.

A node started with the wrong chain specification finds no peers and gives no clear error. Compare the checksum of the specification file the container mounts with the one the kit's `join.sh` checked.

## 7. The chain's disk

The chain data sits on its own disk or volume on a well set up machine. That is the one to watch.

```bash
docker inspect -f '{{json .Mounts}}' <name>     # where the chain data is mounted
docker exec <name> df -h <that path>            # what the node itself sees
```

Days left is available space divided by growth per day. Measure the growth on your own node with two readings a day apart. For reference, the test network grew about 2.7 GB a day in early December 2026, before three demonstration feeds were closed; the figure after that had not been measured when this was written. More than half of it is the seal on each block (about 50 KB every three seconds, 1.44 GB a day).

- Under 30 days: tell the operator.
- Under 14 days: ask to grow the disk. Both lines are proposed.

Traps:
- A watchdog that watches the system disk says nothing about this one. In December 2026 a chain disk had no space left for ordinary users while the watchdog, which read the system disk, logged 46 percent.
- `df` as an ordinary user can hide the part reserved for root. Read it as root or from inside the container.

## 8. The system disk and Docker's logs

```bash
df -h /
docker inspect -f '{{.HostConfig.LogConfig}}' <name>
cat /etc/docker/daemon.json
```

A container started without a size limit on its log filled a machine with 79 GB of log. A limit must exist either on the container (`max-size`, `max-file`) or in the Docker daemon's settings.

Test volumes left behind are the other usual cause. Look for them by name before anything else (`docker volume ls`, `docker ps -a`). What to do about them is in the runbooks; what never to do is in the never list.

## 9. Memory

```bash
pid=$(docker inspect -f '{{.State.Pid}}' <name>)
grep -E 'RssAnon|VmSwap' /proc/$pid/status
journalctl -k | grep -i -E 'out of memory|oom'
```

Read anonymous memory plus swap. Total resident memory includes database files the kernel can take back, and it overstated the growth.

Traps:
- When the kernel kills the node for memory, Docker restarts it within a second and reports `OOMKilled=false`, because the kill came from the machine and not from a container limit. Only the kernel's journal shows it.
- Memory of a node that has just restarted proves nothing for hours. Read the vote list instead.

## 10. The vote list

The finality code keeps the votes it has received. Until December 2026 nothing removed them: the node's own memory grew by about 0.7 GB a day, and on 6 December 2026 finality stopped on every node with the list near 50,000 blocks.

```bash
docker logs --since 2m <name> 2>&1 | grep -m1 'gadget-cache'
```

- A binary with the correction (version `0.1.0-1e6ae12` or later) prints `[gadget-cache] ... votes N blocks`. N stays near 14 to 20.
- An older binary prints `Supermajority check attempt 1: N blocks in votes map`. N only grows. It also writes one log line per entry (856,000 lines in three minutes were counted on a node up for eleven days), so keep the time window short and stop at the first match.

This number is the meter for that defect. It was confirmed on test networks and on the first hours of the live rollout; a day or more of readings is what settles it.

## 11. The container

```bash
docker ps -a --format '{{.Names}}\t{{.Status}}\t{{.Image}}'
docker inspect <name>     # image, mounts, user, restart policy, environment, networks
docker events --since 24h --filter container=<name>
```

"Up" is not "working", and a restart count in the thousands is a failure nobody read. Keep a copy of `docker inspect` output before any change: it is the record a recreate is generated from.

## 12. Oracle reporters

A feed concludes a round when enough valid reports arrive (three, on the test network). When rounds stop while finality is healthy, look at the reporters before the node.

The check that found the cause in December 2026: compare each reporter's own count of reports sent with its account's count on the chain. A reporter whose own count runs ahead of the chain has stalled; it keeps counting and nothing lands. This happens after a long finality lag, and it should be expected again until the reporter program is corrected.

## 13. Your own record

Before any action, check that your record can be written and is growing. One agent acted on a validator for more than four months while every write to its record failed with "permission denied". Nobody could later say what it had done.

## 14. After a restart

- After a planned restart in November 2026 finality had caught up within 22 seconds. After one restart in May 2026 the node showed "1 votes, threshold 3/4" for six to eight minutes before votes arrived. Allow ten minutes before you call it a problem.
- Check the node kept its identity: same peer id, same first block hash, same settings as before.
- After a long finality lag, read the reporters (section 12).
