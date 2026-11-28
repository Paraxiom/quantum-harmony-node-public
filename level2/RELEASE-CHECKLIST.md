# Level 2 release checklist

Written 27 November 2026, the day the first validator was added to the live test network by a vote. This folder is on a branch; it is not merged to main and not announced to anyone until every item marked BLOCKING is done.

## 1. DONE 27 November 2026: the two tools are published

`join-validator.sh` fetches `generate-validator-key` and `qh-sign-call` from `https://paraxiom.org/snapshots/tools/level2/` (the same server as the level 1 snapshot) and refuses any file whose sha256 is not the one pinned in the script:

```
generate-validator-key  d4fa3726fdebbae63908b194add8df3ca8bfc3f84ab57c229bb089e099920900
qh-sign-call            b24cba21e5a5c4aaad602093761458421037c1e0d2e06d51cd0194d15064e293
```

These are the Linux x86_64 builds of 19 November 2026 from the node's source tree (the signer's sources are the same in the spec 59 tree). Both were fetched from outside on 27 November 2026 and matched.

Still open, not blocking:

- **Static builds.** The two files are dynamically linked against glibc. They ran on Ubuntu 24.04. An older distribution may refuse them. A musl build removes the question; it changes the two pinned values.
- **Reproducibility.** A host cannot rebuild them today without the private source tree. State that plainly, or publish the two small sources.

## 2. BLOCKING: a fresh snapshot, on a schedule

The level 1 snapshot is of 30 September 2026. On 27 November a new node needed 12 hours to catch up 1.65 million blocks, and then its first finalization read every header since the snapshot twice (82 GiB) while taking no new block. Left alone that is many hours; a newcomer will believe the node is broken.

A weekly snapshot brings this to minutes. Until then the level 1 README must say it.

## 3. BLOCKING: one full run by someone else

The script has been run on one machine where every chain step was already done (27 November 2026). It has not made a key, waited for funding, registered and proposed in one go on a fresh machine. Run that once, on a second rented machine, before the README is handed to anyone.

## 4. The validator start on the live image

The seat service starts image `v45-doorfix-87e178d` with `--validator` and a key written by `generate-validator-key`. Record here what happened at the first live seat (27 November 2026, block 3,916,800 at the latest):

Checked before the seat, 27 November 2026, 16:00 Montréal, by reading the running validators (nothing was changed on them):

- The new node will start the way Charlie runs today: same image, the node program called directly, the same two `DISABLE_` settings, no `USE_LINEAR_VOTING`. Alice and Bob run with `USE_LINEAR_VOTING=false`; Charlie does not set it and sends its votes "to the leader". Every finality certificate Alice and Bob made in the 20 minutes read carried 3 votes of 3, so that mix works on the live network.
- The key file has the same shape as Alice's aura key file: same name pattern, 260 bytes, readable by root only. Bob's keystore holds one key of the same type (its size was not read).
- The vote threshold is ceil(2N/3): 2 of 3 today, 3 of 4 once the seat is taken.

That comparison read the start-up options of Alice and Charlie and still missed the one that failed: the template had `--rpc-external` with safe methods, which a validator refuses (Alice pairs it with unsafe methods, Charlie uses `--unsafe-rpc-external`). A dry start of the exact command line in a throwaway container would have caught it; do that before any seat.

What happened at the seat (times UTC, 28 November; Montréal is five hours earlier, 27 November):

- [x] the key entered the active set at block 3,916,800, about 03:21, as computed
- [x] the seat service restarted the node by itself; **the validator start failed** (`--rpc-external` refused); at 03:24:45 the service put the level 1 node back and wrote `SEAT-FAILED`, as designed
- [x] 03:27:28: option corrected by hand in the generated file, flag file moved aside, service restarted; 03:27:40 "running as a validator, healthy"
- [x] it produced a block: first one at 3,916,899, then every fourth
- [x] its finality votes were counted: certificates on Alice and on Bob carry 4 votes, Charlie logs 4/4
- [x] finality kept moving throughout with three of four: in Alice's per-minute readings the finalized block stood still across one reading at most (under two minutes; not measured finer, so the 114 s of the rehearsal is neither beaten nor exceeded on record)
- For the seven minutes without the fourth validator, one block slot in four was empty: 15 blocks a minute instead of 20.
- Open: since the seat, finality on Alice trails the head by 5 to 20 blocks in the readings; it was 1 to 5 with three validators. To be watched over a day.
- Also corrected after this night: `join-validator.sh` announced "it is a validator" as soon as the key was in the set, while the start was failing. It now waits for the seat service's own report.

## 5. Funding without Paraxiom

Step 4 waits for Paraxiom to send a transfer by hand. Options, not decided: the candidate arrives with tokens of their own; or a faucet limited to accounts named in a request file.

## 6. Telling the validators

When a vote opens, nobody is told. The design of 19 November 2026: a mail announces (who asks, the key's fingerprint, the exact vote command), a signed vote approves. The mailer exists as a dry run only.

## 7. Wording to keep true

- "Added by a vote of the validators" is true of 27 November 2026: no administrator call was used. Also true, and to be said when asked: both yes votes came from validators Paraxiom runs, one of those keys is also the network's administrator key, and the administrator path to add a validator still exists in the runtime.
- Four validators, not yet four parties.
