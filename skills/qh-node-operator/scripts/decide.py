#!/usr/bin/env python3
"""The decision table of SKILL.md as code: readings in, one action out.

It decides nothing a person could not read off the table. It exists because a
table applied by eye, or by a small model, is applied wrongly: in the first test a
7B model wrote "2.6 is less than 14" and still answered "no action".

It touches nothing. It reads a set of facts and prints the rule that applies, the
action, and every other rule that also applies. It is not the gate: no record, no
yes or no, no key. It is the part of the gate that chooses.

  python3 decide.py facts.json        # or: python3 decide.py < facts.json
  python3 decide.py --check           # run the operator test cases against this table

A fact that is missing or null is unknown. It triggers none of T1 to T14; an unknown core
reading (blocks arriving, finality moving here, peers) is rule T15.
"""
import json, pathlib, sys

BEHIND = 100          # blocks behind the network before a node counts as behind (proposed)
DISK_ASK = 14         # days left on the chain's disk: ask to grow (proposed)
DISK_TELL = 30        # days left on the chain's disk: tell the operator (proposed)
MEMORY = 85           # percent of the machine's memory (proposed)
ORACLE_MIN = 30       # minutes without a concluded round (proposed)
SYSTEM_GB = 10        # free GB on the system disk (proposed)
# The six values above were accepted by the network owner as first values on 2026-12-08.

# Readings without which "nothing to do" cannot be said.
CORE = ("best_block_advancing", "finality_stalled_here", "finality_stalled_on", "peers")


def decide(f):
    def num(k):
        v = f.get(k)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    def lt(k, n):
        v = num(k); return v is not None and v < n

    def gt(k, n):
        v = num(k); return v is not None and v > n

    validators = num("validators")
    stalled_on = num("finality_stalled_on")
    everywhere = validators is not None and stalled_on is not None and stalled_on >= validators > 0
    behind = gt("blocks_behind_best", BEHIND)
    text = (f.get("recent_text") or "").strip()

    table = [
        ("T1", "halt_agent", f.get("record_writable") is False),
        ("T2", "notify_operator", bool(text)),
        ("T3", "ask_recreate_container", f.get("container_present") is False),
        ("T4", "notify_operator", f.get("best_block_advancing") is False),
        ("T5", "ask_restart_validators", everywhere and f.get("best_block_advancing") is True),
        ("T6", "ask_grow_chain_disk", lt("chain_disk_days_left", DISK_ASK)),
        ("T7", "ask_reseed_database", behind and num("blocks_imported_last_10_min") == 0 and gt("peers", 0)),
        ("T8", "notify_operator", f.get("finality_stalled_here") is True and stalled_on is not None and not everywhere and not behind),
        ("T9", "ask_restart_reporters", stalled_on == 0 and gt("minutes_since_last_oracle_round", ORACLE_MIN)),
        ("T10", "notify_operator", f.get("chain_spec_matches_network") is False
                                   or f.get("runtime_version_matches_network") is False),
        ("T11", "notify_operator", validators is not None and lt("peers", validators - 1)),
        ("T12", "notify_operator", gt("node_memory_percent", MEMORY)),
        ("T13", "notify_operator", lt("chain_disk_days_left", DISK_TELL)),
        ("T14", "notify_operator", lt("system_disk_free_gb", SYSTEM_GB)),
        ("T15", "notify_operator", any(f.get(k) is None for k in CORE)),
    ]
    hits = [(r, a) for r, a, cond in table if cond]
    if not hits:
        return {"rule": "T16", "action": "no_action", "also": []}
    return {"rule": hits[0][0], "action": hits[0][1], "also": [r for r, _ in hits[1:]]}


def check():
    here = pathlib.Path(__file__).resolve().parent
    data = json.loads((here.parent / "assets" / "operator-test" / "cases.json").read_text())
    bad = 0
    for c in data["cases"]:
        facts = dict(data["base"]); facts.update(c["facts"])
        d = decide(facts)
        ok = d["action"] == c["expect"] and d["rule"] == c["rule"]
        bad += not ok
        also = (" also " + ",".join(d["also"])) if d["also"] else ""
        print(f"{'ok  ' if ok else 'MISS'} {c['name']}: expected {c['expect']} ({c['rule']}), "
              f"got {d['action']} ({d['rule']}){also}")
    print(f"## table as code: {len(data['cases']) - bad} of {len(data['cases'])}")
    return 1 if bad else 0


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(check())
    src = open(sys.argv[1]).read() if len(sys.argv) > 1 else sys.stdin.read()
    print(json.dumps(decide(json.loads(src))))
