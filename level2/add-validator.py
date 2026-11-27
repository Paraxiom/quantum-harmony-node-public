#!/usr/bin/env python3
"""add-validator.py: the steps that bring a new validator into the set, each
one checked on chain before the next.

A call that a node accepts into a block can still fail inside it, and says so
only in the block's events. In November 2026 a rehearsal changed nothing for
hours for that reason: the newcomer's account did not exist, so its key
registration failed with NoAccount, and a validator with no keys is never
taken into the set. This tool reads the chain's state after every step and
stops, loudly, when the step did not take.

Who does what:
  status         anyone       where a candidate stands, and when it would sit
  fund           the network  gives the candidate's account what it needs to exist
  register-keys  the candidate  registers its own session keys, signed by itself
  add            the network  adds the candidate to the validator set (sudo):
                              the short way, for a test network or an emergency
  request        the candidate  writes the request file: who asks, how to reach
                              them, where the validator key is kept. No secret
                              goes in it. It is sent to the network's operator.
  propose        the candidate  asks to join: opens a vote of the validators
  vote           a validator  votes yes or no, signed with its own key
  finalize       anyone       closes the vote when its period has ended; with yes
                              from a majority of the validators, the candidate
                              is added

Signing is done on this machine by the offline signer `qh-sign-call`: the
secret key is read from its file by that program, and only the signed
transaction goes to the node (author_submitExtrinsic). No secret key is put
in a request or on a command line. It also works with a node that is older
than the runtime, whose own signing RPC refuses calls it does not know. The
signer is looked for in $QH_SIGN_CALL, beside this script, and in
../target/release.

Standard library only.
"""
import argparse
import atexit
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

# ── xxHash64, for the storage key hashes (twox) of the chain ────────────────
P1, P2, P3, P4, P5 = 11400714785074694791, 14029467366897019727, 1609587929392839161, 9650029242287828579, 2870177450012600261
M = (1 << 64) - 1


def _rotl(x, r):
    return ((x << r) | (x >> (64 - r))) & M


def _round(acc, v):
    return (_rotl((acc + v * P2) & M, 31) * P1) & M


def xxh64(data, seed):
    n, i = len(data), 0
    if n >= 32:
        v = [(seed + P1 + P2) & M, (seed + P2) & M, seed, (seed - P1) & M]
        while i <= n - 32:
            for k in range(4):
                v[k] = _round(v[k], int.from_bytes(data[i:i + 8], "little"))
                i += 8
        h = (_rotl(v[0], 1) + _rotl(v[1], 7) + _rotl(v[2], 12) + _rotl(v[3], 18)) & M
        for k in range(4):
            h = ((h ^ _round(0, v[k])) * P1 + P4) & M
    else:
        h = (seed + P5) & M
    h = (h + n) & M
    while i <= n - 8:
        h = (_rotl(h ^ _round(0, int.from_bytes(data[i:i + 8], "little")), 27) * P1 + P4) & M
        i += 8
    if i <= n - 4:
        h = (_rotl(h ^ (int.from_bytes(data[i:i + 4], "little") * P1 & M), 23) * P2 + P3) & M
        i += 4
    while i < n:
        h = (_rotl(h ^ (data[i] * P5 & M), 11) * P1) & M
        i += 1
    h ^= h >> 33
    h = (h * P2) & M
    h ^= h >> 29
    h = (h * P3) & M
    h ^= h >> 32
    return h


def twox128(text):
    b = text.encode()
    return xxh64(b, 0).to_bytes(8, "little") + xxh64(b, 1).to_bytes(8, "little")


def prefix(pallet, item):
    return (twox128(pallet) + twox128(item)).hex()


def blake2_128_concat(raw):
    return hashlib.blake2b(raw, digest_size=16).hexdigest() + raw.hex()


def twox64_concat(raw):
    return xxh64(raw, 0).to_bytes(8, "little").hex() + raw.hex()


# How a closed vote ended, as the runtime records it (ValidatorGovernance.Results).
REJECTED, CARRIED_OUT, REFUSED = 0, 1, 2


# ── The chain, through one node's RPC ───────────────────────────────────────
class Chain:
    def __init__(self, url):
        self.url = url
        self.sent = {}

    def call(self, method, params=None):
        body = json.dumps({"id": 1, "jsonrpc": "2.0", "method": method, "params": params or []}).encode()
        req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        try:
            answer = json.load(urllib.request.urlopen(req, timeout=20))
        except OSError as e:
            sys.exit(f"STOP: the node at {self.url} does not answer ({e})")
        if "error" in answer:
            sys.exit(f"STOP: {method} was refused by the node: {answer['error']}")
        return answer["result"]

    def best(self):
        return int(self.call("chain_getHeader")["number"], 16)

    def storage(self, key, finalized=False):
        at = [self.call("chain_getFinalizedHead")] if finalized else []
        return self.call("state_getStorage", ["0x" + key] + at)

    def account_exists(self, account, finalized=False):
        """With `finalized`, in the last finalized block and not only in the newest one.
        The difference matters to whoever signs next with that account: a node re-checks
        the transactions it holds against the last FINALIZED block, and throws out, with
        no message, one signed by an account that does not exist there yet."""
        raw = bytes.fromhex(account)
        key = prefix("System", "Account") + hashlib.blake2b(raw, digest_size=16).hexdigest() + account
        return self.storage(key, finalized) is not None

    def has_session_keys(self, account):
        """The account's own entry of Session.NextKeys, read by its key."""
        return self.storage(prefix("Session", "NextKeys") + twox64_concat(bytes.fromhex(account))) is not None

    def keys(self, base):
        """Every storage key under `base`, page after page."""
        out, start = [], None
        while True:
            page = self.call("state_getKeysPaged", ["0x" + base, 500] + ([start] if start else []))
            out += page
            if len(page) < 500:
                return out
            start = page[-1]

    def in_validators(self, account):
        """In the validator set pallet's list: it will sit after the next boundaries."""
        value = self.storage(prefix("ValidatorSet", "Validators"))
        return bool(value) and account in value

    @staticmethod
    def _proposal(number, raw):
        return {
            "id": number,
            "candidate": raw[0:32].hex(),
            "proposed_at": int.from_bytes(raw[32:36], "little"),
            "yes": int.from_bytes(raw[68:72], "little"),
            "no": int.from_bytes(raw[72:76], "little"),
            "finalized": raw[76] == 1,
        }

    def proposals(self):
        """Every proposal: id, candidate, block proposed, yes, no, finalized, and
        whether it asks to remove the validator instead of adding it."""
        removals = {int.from_bytes(bytes.fromhex(k[-8:]), "little")
                    for k in self.keys(prefix("ValidatorGovernance", "RemovalProposals"))}
        out = []
        for key in self.keys(prefix("ValidatorGovernance", "Proposals")):
            raw = bytes.fromhex(self.storage(key[2:])[2:])
            if len(raw) < 77:
                continue
            out.append(self._proposal(int.from_bytes(bytes.fromhex(key[-8:]), "little"), raw))
            out[-1]["removal"] = out[-1]["id"] in removals
        return sorted(out, key=lambda p: p["id"])

    def open_proposal(self, account, removal=False):
        found = [p for p in self.proposals()
                 if p["candidate"] == account and not p["finalized"] and p["removal"] == removal]
        return found[-1] if found else None

    def proposal(self, number):
        """One proposal, read by its number, with how it ended when the runtime recorded it."""
        at = blake2_128_concat(number.to_bytes(4, "little"))
        raw = self.storage(prefix("ValidatorGovernance", "Proposals") + at)
        if not raw:
            sys.exit(f"STOP: there is no vote {number} on this chain")
        p = self._proposal(number, bytes.fromhex(raw[2:]))
        p["removal"] = self.storage(prefix("ValidatorGovernance", "RemovalProposals") + at) == "0x01"
        result = self.storage(prefix("ValidatorGovernance", "Results") + at)
        p["result"] = int(result, 16) if result else None
        return p

    def has_voted(self, number, voter):
        """Whether `voter`'s own ballot on vote `number` is recorded."""
        return self.storage(prefix("ValidatorGovernance", "Votes") + blake2_128_concat(number.to_bytes(4, "little"))
                            + blake2_128_concat(bytes.fromhex(voter))) == "0x01"

    def ended(self, p, account):
        """How the closed vote `p` about `account` ended: CARRIED_OUT, REFUSED or REJECTED.
        A runtime older than spec 59 does not record it: then it is read from the validator list."""
        if p.get("result") is not None:
            return p["result"]
        return CARRIED_OUT if self.in_validators(account) != p["removal"] else REJECTED

    def validators_count(self):
        value = self.storage(prefix("ValidatorSet", "Validators"))
        return (len(value) - 2) // 64 if value else 0

    def authorities(self):
        """The public keys that produce and vote now."""
        return self.call("state_call", ["AuraApi_authorities", "0x"])

    def session_index(self):
        value = self.storage(prefix("Session", "CurrentIndex"))
        return int.from_bytes(bytes.fromhex(value[2:]), "little") if value else 0

    def nonce(self, account):
        """The account's next transaction number: the first four bytes of its
        record, plus what this run has already sent and is not in a block yet."""
        raw = bytes.fromhex(account)
        value = self.storage(prefix("System", "Account") + hashlib.blake2b(raw, digest_size=16).hexdigest() + account)
        on_chain = int.from_bytes(bytes.fromhex(value[2:10]), "little") if value else 0
        sent = self.sent.get(account, on_chain)
        return max(on_chain, sent)

    def submit(self, call_hex, secret_file, account, what):
        """Signs `call_hex` offline with the key in `secret_file` and hands the
        signed transaction to the node."""
        signer = find_signer()
        version = self.call("chain_getRuntimeVersion")
        genesis = self.call("chain_getBlockHash", [0])
        nonce = self.nonce(account)
        done = subprocess.run(
            [signer, secret_file, call_hex, str(nonce), str(version["specVersion"]),
             str(version["transactionVersion"]), genesis],
            capture_output=True, text=True)
        if done.returncode != 0:
            sys.exit(f"STOP: {what} could not be signed: {done.stderr.strip()}")
        extrinsic = done.stdout.strip().splitlines()[-1]
        body = json.dumps({"id": 1, "jsonrpc": "2.0", "method": "author_submitExtrinsic", "params": [extrinsic]}).encode()
        req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        try:
            answer = json.load(urllib.request.urlopen(req, timeout=30))
        except OSError as e:
            sys.exit(f"STOP: the node at {self.url} does not answer ({e})")
        if "error" in answer:
            sys.exit(f"STOP: {what} was not accepted by the node: {answer['error']}")
        self.sent[account] = nonce + 1

    def is_local(self):
        host = self.url.split("//", 1)[-1].split("/", 1)[0].rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost", "[::1]")

    DROPPED = ("Either the call entered a block and failed inside it, or the node dropped it before\n"
               "      any block: it does that, with no message, to a transaction signed by an account funded\n"
               "      in a block that is not finalized yet, or signed in the minute after a runtime upgrade.\n"
               "      Run `status`, then the same step again.")

    def wait_for(self, what, check, blocks=8, why=DROPPED):
        """A call takes a block or two to be included: look for its effect for a few blocks.
        It also stops when the chain itself stops: 90 seconds with no new block."""
        start = last = self.best()
        seen = time.time()
        while last <= start + blocks:
            if check():
                return
            time.sleep(3)
            now = self.best()
            if now != last:
                last, seen = now, time.time()
            elif time.time() - seen > 90:
                sys.exit(f"STOP: {what}\n      And the chain has produced no block for 90 seconds (the last is {last}). "
                         "Nothing more was sent.")
        sys.exit(f"STOP: {what}" + (f"\n      {why}" if why else ""))


def find_signer():
    here = os.path.dirname(os.path.abspath(__file__))
    for path in (os.environ.get("QH_SIGN_CALL"), os.path.join(here, "qh-sign-call"),
                 os.path.join(here, "..", "target", "release", "qh-sign-call")):
        if path and os.access(path, os.X_OK):
            return path
    sys.exit("STOP: the offline signer qh-sign-call was not found (set QH_SIGN_CALL to its path)")


def signer_of(path):
    """Who signs with the key file `path`: its account, and a file that holds
    the secret key for the offline signer. With the public file written by
    generate-validator-key, that file is the node's keystore file, the one
    copy. With a test network's key file, which holds the secret inside, a
    private temporary copy is made and removed when this program ends."""
    try:
        data = json.load(open(path))
        account = data["account_id"].lower().removeprefix("0x")
        if "keystore_file" in data:
            return account, data["keystore_file"]
        fd, tmp = tempfile.mkstemp(prefix="qh-key-")
        with os.fdopen(fd, "w") as f:
            f.write('"' + data["secret_key"] + '"')
        atexit.register(lambda: os.path.exists(tmp) and os.remove(tmp))
        return account, tmp
    except (OSError, KeyError, ValueError) as e:
        sys.exit(f"STOP: {path}: not a key file this tool reads ({e})")


def read_key(path, field):
    """A field of a key file. Two shapes are read: the test network's
    (account_id, public_key, secret_key in one file) and the public file
    written by generate-validator-key, where the secret key is not in the
    file: it is read from the node's keystore file it names, the one copy."""
    try:
        data = json.load(open(path))
        if field == "secret_key" and "secret_key" not in data and "keystore_file" in data:
            value = open(data["keystore_file"]).read().strip().strip('"')
        else:
            value = data[field]
    except (OSError, KeyError, ValueError) as e:
        sys.exit(f"STOP: {path}: no {field} ({e})")
    return value[2:] if value.startswith("0x") else value


def hexarg(text, nbytes, what):
    value = text[2:] if text.startswith("0x") else text
    try:
        ok = len(bytes.fromhex(value)) == nbytes
    except ValueError:
        ok = False
    if not ok:
        sys.exit(f"STOP: {what} takes {nbytes} bytes in hex")
    return value.lower()


def compact(n):
    """SCALE compact encoding of a balance."""
    if n < 1 << 6:
        return bytes([n << 2]).hex()
    if n < 1 << 14:
        return ((n << 2) | 1).to_bytes(2, "little").hex()
    if n < 1 << 30:
        return ((n << 2) | 2).to_bytes(4, "little").hex()
    raw = n.to_bytes((n.bit_length() + 7) // 8, "little")
    return (bytes([((len(raw) - 4) << 2) | 3]) + raw).hex()


KEY_STORAGE = {
    "file": "a key file on the node's disk, readable by the node's account only",
    "encrypted-file": "a key file encrypted with a passphrase typed at each start",
    "hardware-module": "a hardware security module; the key never leaves it",
}
KEY_BACKUP = {
    "none": "no copy: if the key is lost, a new one is registered and approved again",
    "offline-copy": "one copy kept offline, never on a second running node",
}


def ask(question, given, choices=None):
    """An answer from the command line, or asked at the terminal."""
    if given:
        return given
    if not sys.stdin.isatty():
        sys.exit(f"STOP: {question} (give it on the command line)")
    while True:
        if choices:
            print(question)
            for k, v in choices.items():
                print(f"  {k}: {v}")
            answer = input("> ").strip()
            if answer in choices:
                return answer
        else:
            answer = input(question + " ").strip()
            if answer:
                return answer


def write_request(a, account, public_key):
    """The request file: public things only. The secret key is not read here."""
    if public_key is None:
        sys.exit("STOP: request needs the public key: give --candidate-key-file or --public-key")
    email = ask("An address where the validators can reach you:", a.email)
    if "@" not in email or " " in email:
        sys.exit("STOP: that is not an address")
    request = {
        "format": "qh-validator-request/1",
        "account": "0x" + account,
        "public_key": "0x" + public_key,
        "node_name": ask("The name of your node:", a.node_name),
        "organisation": ask("Your organisation:", a.organisation),
        "contact_email": email,
        "key_storage": ask("Where is the validator key kept?", a.key_storage, KEY_STORAGE),
        "key_backup": a.key_backup,
        "note": "Declared by the candidate. It holds no secret. The request to join is the vote the "
                "candidate opens on chain with its own key; this file says who is behind it.",
    }
    with open(a.out, "w") as f:
        json.dump(request, f, indent=1)
        f.write("\n")
    fp = hashlib.sha3_256(bytes.fromhex(public_key)).hexdigest()[:32]
    print(f"written: {a.out}")
    print("your key fingerprint, to read to a validator who calls you:")
    print("  " + " ".join(fp[i:i + 4] for i in range(0, 32, 4)))
    print("Send this file to the network's operator. It holds no secret.")
    if request["key_backup"] != "none":
        print("A copy of a validator key must never run on a second node: two nodes signing with one key "
              "is the fault consensus punishes hardest.")


def status(chain, account, public_key, period):
    exists = chain.account_exists(account)
    keys = chain.has_session_keys(account)
    listed = chain.in_validators(account)
    sitting = public_key is not None and public_key in chain.authorities()
    best, index = chain.best(), chain.session_index()
    print(f"block {best}, session {index}")
    print(f"  1. account exists on chain:            {'yes' if exists else 'NO'}")
    print(f"  2. session keys registered:            {'yes' if keys else 'NO'}")
    print(f"  3. in the validator set pallet's list: {'yes' if listed else 'NO'}")
    if public_key is None:
        print("  4. producing and voting now:           give --public-key to know")
    else:
        print(f"  4. producing and voting now:           {'YES' if sitting else 'not yet'}")
    if listed and keys and not sitting and period:
        boundary = (best // period + 1) * period
        print(f"     expected at block {boundary + period} at the latest (two session boundaries after the "
              f"addition; a session is {period} blocks, about {period * 3 // 60} min)")
    if listed and not keys:
        print("     WILL NOT SIT: a validator with no session keys is never taken into the set.")
    for p in chain.proposals():
        if p["candidate"] != account:
            continue
        need = chain.validators_count() // 2 + 1
        what = "vote to REMOVE" if p["removal"] else "vote"
        if p["finalized"]:
            print(f"  {what} {p['id']}: closed, yes {p['yes']}, no {p['no']}")
        else:
            print(f"  {what} {p['id']}: open since block {p['proposed_at']}, yes {p['yes']}, no {p['no']}; "
                  f"{need} yes needed (a majority of the validators); it closes with the vote that decides it")
    return exists, keys, listed, sitting


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("step", choices=["status", "fund", "register-keys", "add", "remove", "request", "propose", "propose-removal", "vote", "finalize"])
    ap.add_argument("--node-name", help="request: the node's name")
    ap.add_argument("--organisation", help="request: who runs it")
    ap.add_argument("--email", help="request: where to reach its operator")
    ap.add_argument("--key-storage", choices=sorted(KEY_STORAGE), help="request: where the validator key is kept")
    ap.add_argument("--key-backup", choices=sorted(KEY_BACKUP), default="none", help="request: copies of the key")
    ap.add_argument("--out", default="validator-request.json", help="request: the file to write")
    ap.add_argument("--voter-key-file", help="JSON with account_id and secret_key of the validator that votes, or of whoever finalizes")
    ap.add_argument("--yes", action="store_true", help="vote yes")
    ap.add_argument("--no", action="store_true", help="vote no")
    ap.add_argument("--removal", action="store_true", help="vote, finalize: the vote to remove this validator, not to add it")
    ap.add_argument("--rpc", default="http://127.0.0.1:9944", help="the node to ask (default: this machine's)")
    ap.add_argument("--account", help="the candidate's account, 32 bytes in hex")
    ap.add_argument("--public-key", help="the candidate's aura public key, 64 bytes in hex")
    ap.add_argument("--candidate-key-file", help="JSON with account_id, public_key and secret_key (register-keys)")
    ap.add_argument("--authority-key-file", help="JSON with secret_key of the sudo account (fund, add)")
    ap.add_argument("--amount", type=int, default=10**18, help="what fund sends, in the smallest unit")
    ap.add_argument("--even-if-below-three", action="store_true", help="remove: allow a set of fewer than three")
    ap.add_argument("--session-blocks", type=int, default=7200, help="blocks in a session (7200 live, 20 on the devnet build)")
    a = ap.parse_args()
    chain = Chain(a.rpc)

    if a.candidate_key_file:
        account = read_key(a.candidate_key_file, "account_id").lower()
        public_key = read_key(a.candidate_key_file, "public_key").lower()
    else:
        account = hexarg(a.account or sys.exit("STOP: give --account or --candidate-key-file"), 32, "--account")
        public_key = hexarg(a.public_key, 64, "--public-key") if a.public_key else None

    if a.step == "status":
        status(chain, account, public_key, a.session_blocks)
        return

    if a.step == "request":
        write_request(a, account, public_key)
        return

    if a.step == "fund":
        who, key = signer_of(a.authority_key_file or sys.exit("STOP: fund needs --authority-key-file"))
        if chain.account_exists(account):
            print("the account already exists: nothing to send")
            return
        # Balances (pallet 5) transfer_keep_alive (call 3) to MultiAddress::Id.
        chain.submit("0x050300" + account + compact(a.amount), key, who, "the transfer")
        chain.wait_for("the candidate's account still does not exist after the transfer.", lambda: chain.account_exists(account))
        # The candidate signs the next step. Its transaction is only safe in a node's pool
        # once the block that funded it is finalized: see account_exists.
        chain.wait_for("the transfer is in a block, but that block is still not finalized: finality is not advancing.",
                       lambda: chain.account_exists(account, finalized=True), blocks=80, why="")
        print("done: the candidate's account exists, in a finalized block")

    elif a.step == "register-keys":
        if not a.candidate_key_file:
            sys.exit("STOP: register-keys needs --candidate-key-file: the candidate signs this step with its own key")
        if not chain.account_exists(account):
            sys.exit("STOP: the candidate's account does not exist on chain yet. Registering keys would fail "
                     "inside its block (NoAccount). Ask the network to run `fund` first.")
        if chain.has_session_keys(account):
            print("the candidate's session keys are already registered")
            return
        if not chain.account_exists(account, finalized=True):
            print("the block that funded the account is not finalized yet: waiting for it")
            chain.wait_for("the block that funded the candidate's account is still not finalized: finality is not advancing.",
                           lambda: chain.account_exists(account, finalized=True), blocks=80, why="")
        who, key = signer_of(a.candidate_key_file)
        # Session (pallet 3) set_keys (call 0): the keys, then an empty proof.
        chain.submit("0x0300" + public_key + "00", key, who, "the key registration")
        chain.wait_for("no session keys on chain for the candidate after set_keys.", lambda: chain.has_session_keys(account))
        print("done: the candidate's session keys are registered")

    elif a.step == "add":
        who, key = signer_of(a.authority_key_file or sys.exit("STOP: add needs --authority-key-file"))
        if not chain.account_exists(account):
            sys.exit("STOP: the candidate's account does not exist on chain. Run `fund` first.")
        if not chain.has_session_keys(account):
            sys.exit("STOP: the candidate has no session keys on chain. Added now, it would never sit, and "
                     "nothing would say why. The candidate runs `register-keys` first.")
        if chain.in_validators(account):
            print("the candidate is already in the validator set's list")
        else:
            # Sudo (pallet 7) sudo (call 0) of ValidatorSet (pallet 22) add_validator (call 0).
            chain.submit("0x07001600" + account, key, who, "the addition")
            chain.wait_for("the candidate is not in the validator set's list after add_validator.", lambda: chain.in_validators(account))
            print("done: the candidate is in the validator set's list")
        status(chain, account, public_key, a.session_blocks)


    elif a.step == "remove":
        who, key = signer_of(a.authority_key_file or sys.exit("STOP: remove needs --authority-key-file"))
        if not chain.in_validators(account):
            print("this account is not in the validator set's list: nothing to remove")
        else:
            left = chain.validators_count() - 1
            if left < 3 and not a.even_if_below_three:
                sys.exit(f"STOP: this would leave {left} validators. With fewer than three, one that stops "
                         "halts the chain. Give --even-if-below-three to do it anyway.")
            # Sudo (pallet 7) sudo (call 0) of ValidatorSet (pallet 22) remove_validator (call 1).
            chain.submit("0x07001601" + account, key, who, "the removal")
            chain.wait_for("the account is still in the validator set's list after remove_validator.",
                           lambda: not chain.in_validators(account))
            print("done: the account is out of the validator set's list. It stops producing and voting "
                  "two session boundaries from now; until then it must keep running.")
        status(chain, account, public_key, a.session_blocks)

    elif a.step == "propose":
        if not a.candidate_key_file:
            sys.exit("STOP: propose needs --candidate-key-file: the candidate asks for itself, signed with its own key")
        if not chain.has_session_keys(account):
            sys.exit("STOP: the candidate has no session keys on chain. Approved like this, it would never sit, "
                     "and nothing would say why. Run `register-keys` first.")
        if chain.in_validators(account):
            sys.exit("STOP: the candidate is already in the validator set's list")
        if chain.open_proposal(account):
            print(f"a vote is already open for this candidate: number {chain.open_proposal(account)['id']}")
            return
        who, key = signer_of(a.candidate_key_file)
        # ValidatorGovernance (pallet 28) propose_validator (call 0).
        chain.submit("0x1c00" + account, key, who, "the proposal")
        chain.wait_for("no vote is open for the candidate after propose_validator.", lambda: chain.open_proposal(account) is not None)
        p = chain.open_proposal(account)
        need = chain.validators_count() // 2 + 1
        print(f"done: vote {p['id']} is open at block {p['proposed_at']}; {need} validators must vote yes")

    elif a.step == "propose-removal":
        voter = a.voter_key_file or sys.exit("STOP: propose-removal needs --voter-key-file: a validator asks for it")
        if not chain.in_validators(account):
            sys.exit("STOP: this account is not in the validator set's list: nothing to remove")
        left = chain.validators_count() - 1
        if left < 3:
            sys.exit(f"STOP: this would leave {left} validators. A vote never brings the set under three; "
                     "below that, one validator that stops halts the chain.")
        if chain.open_proposal(account, removal=True):
            print(f"a vote to remove this validator is already open: number {chain.open_proposal(account, removal=True)['id']}")
            return
        who, key = signer_of(voter)
        # ValidatorGovernance (pallet 28) propose_removal (call 3).
        chain.submit("0x1c03" + account, key, who, "the proposal to remove")
        chain.wait_for("no vote to remove is open after propose_removal: the signer is not a validator, or too few "
                       "validators that can sit would be left.",
                       lambda: chain.open_proposal(account, removal=True) is not None)
        p = chain.open_proposal(account, removal=True)
        need = chain.validators_count() // 2 + 1
        print(f"done: vote {p['id']} to REMOVE is open at block {p['proposed_at']}; {need} validators must vote yes")

    elif a.step == "vote":
        if a.yes == a.no:
            sys.exit("STOP: vote takes --yes or --no")
        voter = a.voter_key_file or sys.exit("STOP: vote needs --voter-key-file: a validator signs its own vote")
        p = chain.open_proposal(account, a.removal) or sys.exit(
            "STOP: no vote is open for this account" + ("" if a.removal else " (for a vote to remove, give --removal)"))
        # ValidatorGovernance (pallet 28) vote (call 1): the proposal, then yes or no.
        call = "0x1c01" + p["id"].to_bytes(4, "little").hex() + ("01" if a.yes else "00")
        who, key = signer_of(voter)
        if chain.has_voted(p["id"], who):
            sys.exit(f"STOP: this validator has already voted on vote {p['id']}. A ballot cannot be changed.")
        chain.submit(call, key, who, "the vote")
        # This validator's own ballot, not the counts: another validator's ballot moves the counts too.
        chain.wait_for("the vote was not counted: the signer is not a validator, or the voting period has ended.",
                       lambda: chain.has_voted(p["id"], who))
        now = chain.proposal(p["id"])
        print(f"done: vote {now['id']} now has yes {now['yes']}, no {now['no']}")
        if now["finalized"]:
            # The ballot that decides a vote closes it, in the same block.
            how = chain.ended(now, account)
            if how == CARRIED_OUT:
                print("this vote decided it: APPROVED and carried out. "
                      + ("The account is out of the validator set's list; it stops producing and voting two "
                         "session boundaries from now, and must keep running until then." if a.removal
                         else "The candidate is in the validator set's list."))
            elif how == REFUSED:
                print("this vote decided it: APPROVED, but the validator set REFUSED the change (too few validators "
                      "would be left, the set is full, or the candidate's session keys are gone); "
                      "closed and NOT carried out; the validator set is unchanged")
            else:
                print("this vote decided it: closed and NOT carried out; the validator set is unchanged")
            status(chain, account, public_key, a.session_blocks)

    elif a.step == "finalize":
        signer = a.voter_key_file or sys.exit("STOP: finalize needs --voter-key-file: any funded account may close a vote")
        p = chain.open_proposal(account, a.removal) or sys.exit(
            "STOP: no vote is open for this account: a decided vote closes by itself")
        # ValidatorGovernance (pallet 28) finalize_proposal (call 2).
        who, key = signer_of(signer)
        chain.submit("0x1c02" + p["id"].to_bytes(4, "little").hex(), key, who, "the closing of the vote")
        chain.wait_for("the vote is still open: it is not decided and its period has not ended yet "
                       "(a day on the live network).",
                       lambda: chain.proposal(p["id"])["finalized"])
        closed = chain.proposal(p["id"])
        how = chain.ended(closed, account)
        if how == REFUSED:
            print(f"closed: approved with yes {closed['yes']}, no {closed['no']}, but the validator set REFUSED "
                  "the change; the validator set is unchanged")
        elif a.removal:
            print(f"closed with yes {closed['yes']}, no {closed['no']}: the account is "
                  + ("out of" if how == CARRIED_OUT else "STILL IN") + " the validator set's list")
        elif how == CARRIED_OUT:
            print(f"done: approved with yes {closed['yes']}, no {closed['no']}; the candidate is in the validator set's list")
            status(chain, account, public_key, a.session_blocks)
        else:
            print(f"closed and NOT approved: yes {closed['yes']}, no {closed['no']}; the validator set is unchanged")


if __name__ == "__main__":
    main()
