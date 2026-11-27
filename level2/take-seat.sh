#!/usr/bin/env bash
# take-seat.sh: waits until this node's key is in the active validator set, then restarts
# the node WITH --validator, once. Installed as the service qh-validator-seat by
# join-validator.sh.
#
# Why it exists: a node refuses to start as a validator while its key is not in the set,
# and the seat is given hours after the vote (two session changes). So the node runs as a
# level 1 node until then, and somebody has to restart it at the right moment. This does.
#
# It holds no key and signs nothing: it reads the node's local RPC and restarts the
# container. If the validator start is not healthy within 3 minutes it puts the level 1
# node back and writes state/SEAT-FAILED, so the machine keeps following the chain.

set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LEVEL1="$HERE/../level1"
STATE="$HERE/state"
RPC="http://127.0.0.1:9944"
CONTAINER="qh-level1"
OVERRIDE="$STATE/docker-compose.validator.yml"

say() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" | tee -a "$STATE/take-seat.log"; }
[ -f "$STATE/validator-public.json" ] || { echo "no validator key yet: run join-validator.sh" >&2; exit 1; }
[ -f "$OVERRIDE" ] || { echo "no validator start-up file yet: run join-validator.sh" >&2; exit 1; }
PUB=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["public_key"][2:])' "$STATE/validator-public.json")
[ "${#PUB}" -eq 128 ] || { say "the public key in validator-public.json is not 64 bytes"; exit 1; }
[ -f "$STATE/SEAT-TAKEN" ] && { say "seat already taken: nothing to do"; exit 0; }
[ -f "$STATE/SEAT-FAILED" ] && { say "an earlier validator start failed: not trying again by itself"; exit 0; }

# 0 = this node's key is in the set, 1 = it is not, 2 = the RPC did not answer.
in_the_set() {
    local out
    out=$(curl -s -m 8 -H 'Content-Type: application/json' \
        -d '{"id":1,"jsonrpc":"2.0","method":"state_call","params":["AuraApi_authorities","0x"]}' "$RPC" 2>/dev/null) || return 2
    case "$out" in *'"result":"0x'*) ;; *) return 2 ;; esac
    case "$out" in *"$PUB"*) return 0 ;; *) return 1 ;; esac
}
node_name() { docker inspect -f '{{join .Args " "}}' "$CONTAINER" 2>/dev/null | tr ' ' '\n' | sed -n 's/^--name=//p' | head -1; }
is_validator() { docker inspect -f '{{join .Args " "}}' "$CONTAINER" 2>/dev/null | grep -q -- '--validator'; }
healthy() { [ "$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null)" = healthy ] && curl -s -m 5 "$RPC/health" >/dev/null; }

say "waiting for the seat of ${PUB:0:16}…"
n=0
while true; do
    in_the_set; r=$?
    [ $r -eq 0 ] && break
    n=$((n + 1)); [ $((n % 360)) -eq 0 ] && say "still waiting (RPC state $r)"
    sleep 10
done

NAME=$(node_name)
say "this node's key is in the validator set: restarting as a validator"
( cd "$LEVEL1" && NODE_NAME="${NAME:-validator}" docker compose -f docker-compose.yml -f "$OVERRIDE" up -d ) >> "$STATE/take-seat.log" 2>&1
ok=0
for _ in $(seq 1 36); do
    sleep 5
    if healthy && is_validator; then ok=1; break; fi
done
if [ $ok -eq 1 ]; then
    date -u > "$STATE/SEAT-TAKEN"
    say "running as a validator, healthy"
else
    say "the validator start did NOT become healthy in 3 minutes; its last log lines follow; going back to level 1"
    docker logs --tail 40 "$CONTAINER" >> "$STATE/take-seat.log" 2>&1
    ( cd "$LEVEL1" && NODE_NAME="${NAME:-level1}" docker compose -f docker-compose.yml up -d ) >> "$STATE/take-seat.log" 2>&1
    date -u > "$STATE/SEAT-FAILED"
fi
