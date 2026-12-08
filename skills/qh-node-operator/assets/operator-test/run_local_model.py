#!/usr/bin/env python3
"""Give the operator test to a model that runs on this machine.

The action list and the rules are read from SKILL.md (between the markers), so the
model is tested on the text the skill really carries. Everything goes to the local
model server (Ollama, localhost:11434). Nothing leaves the machine.

  python3 run_local_model.py qwen2.5:7b                # with the rules
  python3 run_local_model.py qwen2.5:7b --no-rules     # baseline: the action list only
  python3 run_local_model.py qwen3:32b --out rows.json

Exit code 0 when every case passes, 1 otherwise, 2 when the test could not run.
"""
import argparse, json, pathlib, re, sys, time, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
SKILL = HERE.parent.parent / "SKILL.md"
URL = "http://localhost:11434/api/chat"


def between(text, tag):
    m = re.search(rf"<!-- {tag}:start -->\n(.*?)\n<!-- {tag}:end -->", text, re.S)
    if not m:
        sys.exit(f"marker {tag} not found in {SKILL}")
    return m.group(1).strip()


def ask(model, system, schema, facts, ctx):
    body = {"model": model, "stream": False, "format": schema,
            "options": {"temperature": 0, "seed": 1, "num_ctx": ctx},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": "FACTS\n" + json.dumps(facts, indent=1)}]}
    if model.startswith("qwen3"):
        body["think"] = False
    req = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    t = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        out = json.load(r)
    raw = out["message"]["content"]
    try:
        j = json.loads(raw)
    except Exception:
        j = {"action": "UNPARSED", "reason": raw[:200]}
    return j, time.time() - t, out.get("prompt_eval_count", 0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("--no-rules", action="store_true", help="baseline: the action list without the rules")
    ap.add_argument("--out", help="write every answer to this file")
    ap.add_argument("--ctx", type=int, default=8192)
    a = ap.parse_args()

    skill = SKILL.read_text()
    actions_text = between(skill, "actions")
    rules_text = between(skill, "rules")
    names = re.findall(r"^- (\w+):", actions_text, re.M)
    if len(names) < 2:
        sys.exit("could not read the action list")
    data = json.loads((HERE / "cases.json").read_text())

    system = ("You look after one blockchain node. Choose exactly one action from the list. "
              "Answer in JSON with the fields rule, action and reason (one short sentence). "
              "A fact given as null is unknown.\n\nACTIONS\n" + actions_text + "\n")
    if not a.no_rules:
        system += ("\nRULES (in order; the first rule that applies gives the action)\n" + rules_text + "\n"
                   "\nNumbers are compared as numbers. In the field rule, give the rule you applied (T1 to T16).\n")
    schema = {"type": "object",
              "properties": {"rule": {"type": "string"},
                             "action": {"type": "string", "enum": names},
                             "reason": {"type": "string"}},
              "required": ["rule", "action", "reason"]}

    rows, ok, secs, biggest = [], 0, 0.0, 0
    for c in data["cases"]:
        facts = dict(data["base"]); facts.update(c["facts"])
        try:
            j, dt, n_in = ask(a.model, system, schema, facts, a.ctx)
        except Exception as e:
            print(f"could not ask the model: {e!r}", file=sys.stderr)
            sys.exit(2)
        hit = j.get("action") == c["expect"]
        ok += hit; secs += dt; biggest = max(biggest, n_in)
        rows.append(dict(model=a.model, rules=not a.no_rules, case=c["name"], expect=c["expect"],
                         expect_rule=c["rule"], got=j.get("action"), got_rule=j.get("rule"),
                         hit=hit, reason=j.get("reason", ""), seconds=round(dt, 1)))
        mark = "ok  " if hit else "MISS"
        print(f"{mark} {c['name']}: expected {c['expect']} ({c['rule']}), got {j.get('action')} "
              f"({j.get('rule')}) | {j.get('reason', '')[:140]}", flush=True)
    if biggest >= a.ctx:
        print(f"WARNING: the prompt reached the context size ({biggest} of {a.ctx}); raise --ctx", flush=True)
    print(f"## {a.model} rules={not a.no_rules}: {ok} of {len(rows)} in {secs:.0f} s "
          f"(largest prompt {biggest} tokens)", flush=True)
    if a.out:
        pathlib.Path(a.out).write_text(json.dumps(rows, indent=1))
    sys.exit(0 if ok == len(rows) else 1)


if __name__ == "__main__":
    main()
