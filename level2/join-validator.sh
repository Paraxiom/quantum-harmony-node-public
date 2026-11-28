#!/usr/bin/env bash
# QuantumHarmony level 2: ask for a validator seat, from a machine that already runs
# a level 1 node (../level1/join.sh). One command, from nothing to a seat.
#
#   sudo ./join-validator.sh --node-name NAME --organisation ORG --email ADDRESS \
#        --key-storage encrypted-file|file|hardware-module [--public-ip A.B.C.D]
#   sudo ./join-validator.sh --check      where things stand and what comes next; changes nothing
#
# What it does, in order, and where it waits:
#   1. checks the two small tools (key generator, offline signer) against pinned sha256;
#   2. makes the validator key in the node's own keystore, if there is none
#      (one copy, on this machine, never printed, never sent);
#   3. writes the request file (who asks, how to reach them, where the key is kept;
#      no secret in it) and tells you where to send it;
#   4. WAITS until the network has funded this node's account;
#   5. registers the node's session keys, signed here with the node's own key;
#   6. asks to join: opens the vote of the validators;
#   7. installs the seat service: when the network gives the seat, it restarts the node
#      as a validator by itself (a node refuses to start as a validator before that);
#   8. WAITS for the vote, then for the seat (two session changes after the vote,
#      6 to 12 hours), saying where things stand.
#
# It can be stopped and started again at any point: each step is skipped when the
# chain shows it is done. Nothing here needs, reads or sends anyone else's key.
#
# What this script trusts: the two tools by the sha256 pinned below; the chain by the
# level 1 node on this machine (its genesis was checked by ../level1/join.sh).

set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LEVEL1="$HERE/../level1"
STATE="$HERE/state"
RPC="http://127.0.0.1:9944"
CONTAINER="qh-level1"
VOLUME="level1_qh-level1-data"
CHAIN_ID="dev3"
SESSION_BLOCKS=7200
OPERATOR_CONTACT="sylvain@paraxiom.org"

# The tools, built for Linux x86_64 from the node's own source tree.
# Published beside the level 1 snapshot since 27 November 2026 (RELEASE-CHECKLIST.md item 1);
# a copy placed by hand in bin/ is checked the same way.
TOOLS_URL="${QH_TOOLS_URL:-https://paraxiom.org/snapshots/tools/level2}"
KEYGEN_SHA256="d4fa3726fdebbae63908b194add8df3ca8bfc3f84ab57c229bb089e099920900"
SIGNER_SHA256="b24cba21e5a5c4aaad602093761458421037c1e0d2e06d51cd0194d15064e293"

say()  { printf '%s\n' "$*"; }
step() { printf '\n[%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
die()  { printf 'STOP: %s\n' "$*" >&2; exit 1; }
need() { command -v "$1" >/dev/null 2>&1 || die "missing command: $1"; }

CHECK=0; NAME=""; ORG=""; EMAIL=""; STORAGE=""; PUBLIC_IP=""
while [ $# -gt 0 ]; do
    case "$1" in
        --check) CHECK=1; shift ;;
        --node-name) NAME="${2:?}"; shift 2 ;;
        --organisation) ORG="${2:?}"; shift 2 ;;
        --email) EMAIL="${2:?}"; shift 2 ;;
        --key-storage) STORAGE="${2:?}"; shift 2 ;;
        --public-ip) PUBLIC_IP="${2:?}"; shift 2 ;;
        -h|--help) sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) die "unknown option $1 (see --help)" ;;
    esac
done

need docker; need curl; need python3; need sha256sum
[ "$(id -u)" -eq 0 ] || die "run this with sudo: the node's keystore is inside Docker's own directory"
[ -f "$LEVEL1/docker-compose.yml" ] || die "../level1 is missing: this script runs from the kit's level2 folder"

rpc() { curl -s -m 10 -H 'Content-Type: application/json' -d "{\"id\":1,\"jsonrpc\":\"2.0\",\"method\":\"$1\",\"params\":${2:-[]}}" "$RPC" 2>/dev/null; }
num() { python3 -I -c 'import sys,json; r=json.load(sys.stdin).get("result"); print(int(r["number"],16) if r else -1)' 2>/dev/null || echo -1; }

# ── The level 1 node ────────────────────────────────────────────────────────
node_state() {
    # Prints: "down", "syncing BEST", "behind BEST FINALIZED" or "level BEST FINALIZED".
    local health best fin fh
    health=$(rpc system_health) || true
    case "$health" in *'"result"'*) ;; *) echo down; return ;; esac
    best=$(rpc chain_getHeader | num)
    case "$health" in *'"isSyncing":true'*) echo "syncing $best"; return ;; esac
    fh=$(rpc chain_getFinalizedHead | python3 -I -c 'import sys,json; print(json.load(sys.stdin).get("result") or "")' 2>/dev/null || true)
    fin=$(rpc chain_getHeader "[\"$fh\"]" | num)
    if [ "$fin" -ge 0 ] && [ $((best - fin)) -le 600 ]; then echo "level $best $fin"; else echo "behind $best $fin"; fi
}
explain_node() {
    case "$1" in
        down)     say "  the level 1 node does not answer on $RPC. Start it: (cd ../level1 && ./join.sh --start)" ;;
        syncing*) say "  the level 1 node is still catching up (block ${1#syncing }). Wait until ../level1/verify.sh --status says it is up to date." ;;
        behind*)  set -- $1; say "  the node has the blocks (best $2) but its finalized block is far behind ($3)."
                  say "  After an install from the snapshot the first finalization goes through every block since the"
                  say "  snapshot and the node takes no new block meanwhile: hours with an old snapshot. Wait for it." ;;
    esac
}

# ── Where the pieces are ────────────────────────────────────────────────────
MOUNT=$(docker volume inspect -f '{{.Mountpoint}}' "$VOLUME" 2>/dev/null) || die "the level 1 data volume ($VOLUME) does not exist: run ../level1/join.sh first"
KEYSTORE="$MOUNT/chains/$CHAIN_ID/keystore"
PUBLIC="$STATE/validator-public.json"
REQUEST="$STATE/validator-request.json"
OVERRIDE="$STATE/docker-compose.validator.yml"
KEYGEN="$HERE/bin/generate-validator-key"
export QH_SIGN_CALL="$HERE/bin/qh-sign-call"
AV=(python3 -I "$HERE/add-validator.py" --rpc "$RPC" --candidate-key-file "$PUBLIC" --session-blocks "$SESSION_BLOCKS")
ERRLOG="$STATE/status-errors.log"
status() { "${AV[@]}" status 2>>"$ERRLOG" || true; }
has()    { status | grep -q "$1"; }

tool_ok() { [ -x "$1" ] && [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]; }
seat_service_state() {
    if [ -f "$STATE/SEAT-TAKEN" ]; then echo taken
    elif [ -f "$STATE/SEAT-FAILED" ]; then echo failed
    elif command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet qh-validator-seat.service; then echo waiting
    else echo absent; fi
}

# ── --check: read only ──────────────────────────────────────────────────────
if [ "$CHECK" -eq 1 ]; then
    ERRLOG=/dev/null
    say "QuantumHarmony level 2, where things stand ($(date -u '+%Y-%m-%d %H:%M UTC')). Nothing is changed."
    ns=$(node_state); say "node:  $ns"; explain_node "$ns"
    if tool_ok "$KEYGEN" "$KEYGEN_SHA256" && tool_ok "$QH_SIGN_CALL" "$SIGNER_SHA256"; then say "tools: present, sha256 as pinned"
    else say "tools: not here yet, or not the pinned files (the full run fetches and checks them)"; fi
    if [ -f "$PUBLIC" ]; then
        say "key:   made; public part in $PUBLIC"
        case "$ns" in down) ;; *) status | sed 's/^/  /' ;; esac
    else
        say "key:   none yet"
    fi
    say "seat service: $(seat_service_state)"
    if   [ ! -f "$PUBLIC" ]; then nxt="make the key and write the request (run without --check)"
    elif [ "${ns%% *}" = down ]; then nxt="start the node"
    elif ! has "1. account exists on chain:            yes"; then nxt="send $REQUEST to $OPERATOR_CONTACT; the network funds the account"
    elif ! has "2. session keys registered:            yes"; then nxt="register the session keys (run without --check)"
    elif has "4. producing and voting now:           YES"; then nxt="nothing: this node is a validator"
    elif has "3. in the validator set pallet's list: yes"; then nxt="wait for the seat; the seat service restarts the node as a validator"
    elif status | grep -q "vote [0-9]*: open"; then nxt="wait for the validators' vote"
    else nxt="ask to join (run without --check)"; fi
    say "next:  $nxt"
    exit 0
fi

# ── The full run ────────────────────────────────────────────────────────────
mkdir -p "$STATE" "$HERE/bin"; chmod 700 "$STATE"

step "1/8  the tools"
for t in generate-validator-key:$KEYGEN_SHA256 qh-sign-call:$SIGNER_SHA256; do
    name=${t%%:*}; sum=${t##*:}; f="$HERE/bin/$name"
    if ! tool_ok "$f" "$sum"; then
        [ -e "$f" ] && die "$f is not the pinned file (sha256 differs). Remove it and run again."
        say "  fetching $name"
        curl -fsS --connect-timeout 30 -o "$f.part" "$TOOLS_URL/$name" || die "could not fetch $TOOLS_URL/$name. Place the file in $HERE/bin/ by hand; it is checked against the pinned sha256 either way."
        [ "$(sha256sum "$f.part" | cut -d' ' -f1)" = "$sum" ] || { rm -f "$f.part"; die "$name from $TOOLS_URL does not have the pinned sha256: not used"; }
        mv "$f.part" "$f"; chmod 755 "$f"
    fi
done
say "  both tools match their pinned sha256"

ns=$(node_state)
case "$ns" in
    level*) ;;
    *) explain_node "$ns"; die "the level 1 node is not ready (state: $ns). Run this again when it is; nothing was changed." ;;
esac

step "2/8  the validator key"
if [ -f "$PUBLIC" ]; then
    say "  already made"
else
    [ -d "$MOUNT/chains/$CHAIN_ID" ] || die "the chain folder is not in the data volume ($MOUNT/chains/$CHAIN_ID)"
    "$KEYGEN" --keystore-dir "$KEYSTORE" --public-out "$PUBLIC"
    chmod 600 "$PUBLIC"
fi
ACCOUNT=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["account_id"])' "$PUBLIC")
say "  this node's account: $ACCOUNT"

step "3/8  the request"
if [ ! -f "$REQUEST" ]; then
    [ -n "$NAME" ] && [ -n "$ORG" ] && [ -n "$EMAIL" ] && [ -n "$STORAGE" ] || die "the request needs --node-name, --organisation, --email and --key-storage (see --help)"
    "${AV[@]}" request --node-name "$NAME" --organisation "$ORG" --email "$EMAIL" --key-storage "$STORAGE" --out "$REQUEST"
fi
say "  send this file to $OPERATOR_CONTACT (it holds no secret):"
say "    $REQUEST"

step "4/8  the account"
told=0
until has "1. account exists on chain:            yes"; do
    [ $told = 1 ] || { say "  waiting for the network to fund $ACCOUNT (this script can be stopped and run again)"; told=1; }
    sleep 12
done
say "  the account exists"

step "5/8  the session keys"
if has "2. session keys registered:            yes"; then say "  already registered"
else "${AV[@]}" register-keys | sed 's/^/  /'; fi

step "6/8  the ask"
if has "3. in the validator set pallet's list: yes"; then say "  already in the validator set's list"
elif status | grep -q "vote [0-9]*: open"; then say "  a vote is already open"
else "${AV[@]}" propose | sed 's/^/  /'; fi

step "7/8  the seat service"
if [ ! -f "$OVERRIDE" ]; then
    if [ -z "$PUBLIC_IP" ]; then
        PUBLIC_IP=$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<NF;i++) if($i=="src") print $(i+1)}' | head -1)
        case "$PUBLIC_IP" in ""|10.*|192.168.*|172.1[6-9].*|172.2[0-9].*|172.3[01].*|127.*)
            die "could not find this machine's public address (found '${PUBLIC_IP:-none}'). Give it: --public-ip A.B.C.D" ;; esac
    fi
    NODE_NAME_NOW=$(docker inspect -f '{{join .Args " "}}' "$CONTAINER" | tr ' ' '\n' | sed -n 's/^--name=//p' | head -1)
    sed -e "s|@NODE_NAME@|${NODE_NAME_NOW:-validator}|" -e "s|@PUBLIC_IP@|$PUBLIC_IP|" "$HERE/docker-compose.validator.yml.in" > "$OVERRIDE"
    say "  validator start-up written for $PUBLIC_IP: port 30333 of this address must be open to the internet"
fi
case "$(seat_service_state)" in
    taken)   say "  the seat is already taken" ;;
    failed)  die "an earlier validator start failed: read $STATE/take-seat.log, then remove $STATE/SEAT-FAILED to try again" ;;
    waiting) say "  already running" ;;
    absent)
        command -v systemctl >/dev/null 2>&1 || die "this machine has no systemd. Run level2/take-seat.sh under your own supervisor, then run this again."
        cat > /etc/systemd/system/qh-validator-seat.service <<EOF
[Unit]
Description=QuantumHarmony: take the validator seat when the network gives it
After=docker.service
Wants=docker.service
[Service]
Type=simple
ExecStart=$HERE/take-seat.sh
Restart=on-failure
RestartSec=30
[Install]
WantedBy=multi-user.target
EOF
        systemctl daemon-reload; systemctl enable --now qh-validator-seat.service >/dev/null 2>&1
        say "  installed and started (systemctl status qh-validator-seat; log: $STATE/take-seat.log)" ;;
esac

step "8/8  the vote, then the seat"
last=""
until has "4. producing and voting now:           YES"; do
    # While the node restarts as a validator its RPC is down for a moment and the status is empty.
    now=$(status | grep -E "vote [0-9]+:|in the validator set pallet|expected at block" | tr -s ' ' | tr '\n' ';' || true)
    [ -n "$now" ] || { sleep 5; continue; }
    if [ "$now" != "$last" ]; then
        status | sed 's/^/  /'; last="$now"
        if ! has "3. in the validator set pallet's list: yes" && status | grep -q "vote [0-9]*: closed" && ! status | grep -q "vote [0-9]*: open"; then
            say; say "The vote closed and this node was NOT approved. It keeps running as a level 1 node."
            exit 3
        fi
    fi
    [ -f "$STATE/SEAT-FAILED" ] && die "the validator start failed and the node went back to level 1: read $STATE/take-seat.log"
    sleep 30
done
# The key is in the active set. That is the network's half; the node's half is the restart
# as a validator, which the seat service does and reports by a flag file. Judge by that.
say; say "The network has given this node its seat. Waiting for the seat service to restart it as a validator."
for _ in $(seq 1 40); do
    case "$(seat_service_state)" in taken|failed) break ;; esac
    sleep 10
done
case "$(seat_service_state)" in
    taken)  say; say "This node runs as a validator. Check its own log for blocks it produces: docker logs --since 5m $CONTAINER | grep Pre-sealed" ;;
    failed) die "the seat is given but the validator start failed, and the node went back to level 1. Until it is fixed the network runs with one validator absent: send $STATE/take-seat.log to $OPERATOR_CONTACT now." ;;
    *)      die "the seat is given but the seat service has not reported after 7 minutes: systemctl status qh-validator-seat; log: $STATE/take-seat.log" ;;
esac
