---
name: graph-workflow-design
description: Design or review a graph-engineering-based agentic workflow — a durable, enforced state graph for a multi-phase automation lifecycle. Use when defining workflow phases and transitions, adding resume or recovery semantics, choosing forced-recovery escape hatches, or reviewing whether a state machine's edges and doc-to-runtime contracts are sound.
---

# Graph Workflow Design

Model a multi-phase automation as a directed graph with one runtime source of truth, then make every phase resumable and every illegal move refused, never patched.

## Workflow

1. Enumerate every phase the real lifecycle passes through, including failure and recovery phases — not just the happy path.
2. Decide which phases are terminal (empty outgoing edge sets) and which are recoverable.
3. Declare edges narrowly: add an edge only when a caller genuinely needs it, never pre-wire every phase to every other phase "just in case."
4. Put the phase/edge table in one piece of code. Nothing else — prompts, docs, agents — restates it; everything else queries or cites it.
5. Choose which transitions require a recorded reason (typically failure and cancellation targets) and which forced recoveries are legal, and from where.
6. Give every non-terminal phase a resume route: a command, or an explicit user decision, that a new session can look up from the current phase alone.
7. Persist state atomically, validate the full history on every read, and treat a best-effort activity log as optional decoration on top of it.
8. Write contract tests that assert every phase and edge your prompts describe actually exists in the runtime table, before writing more prose about it.

## Guardrails

- One transition table, one file. If a second place describes phases or edges, it must be generated from or tested against the first — never hand-maintained in parallel.
- An illegal transition is refused with a distinct signal and no write, not silently coerced to the nearest legal one.
- `--force` (or any override) is a narrow, audited escape hatch — never a general bypass for a caller that doesn't want to wait for review, evidence, or acceptance.
- Every reason-requiring transition (blocked, cancelled, forced) fails closed without a non-empty reason.
- State validation runs on every read, not just on write — a file that fails validation is refused, never auto-repaired into something valid.
- Callers query legal destinations before transitioning; they never hardcode "phase X always goes to phase Y" in a second location.
- A resumed session reads recorded decisions from disk before re-deriving or re-asking them.
- Observability (logs, journals, dashboards) must be able to fail without corrupting or blocking the durable state it describes.

## Model the lifecycle as a graph, not prose

Phases are nodes; legal transitions are declared edges. Terminal phases have empty edge sets. This is the single artifact every other piece of the system reads from — never restate it in a second location that can drift.

```python
TRANSITIONS = {
    "created":     {"validating", "cancelled"},
    "validating":  {"awaiting_payment", "rejected", "cancelled"},
    "rejected":    set(),                                    # terminal
    "awaiting_payment": {"fulfilling", "blocked", "cancelled"},
    "fulfilling":  {"shipped", "blocked", "cancelled"},
    "blocked":     {"cancelled"},                             # + a narrow forced escape, see below
    "shipped":     set(),                                     # terminal
    "cancelled":   set(),                                     # terminal
}
```

A prompt or design doc may *cite* `TRANSITIONS["awaiting_payment"]`, but must never re-declare `"awaiting_payment goes to fulfilling or cancelled"` as an independent fact — that sentence and the dict entry will eventually disagree, and prose never notices when it does.

```python
# GOOD — a doc references the runtime table
"""Legal transitions are whatever `transitions_payload()` returns for the
current phase; consult it, don't assume."""

# BAD — a doc restates the graph from memory
"""From awaiting_payment you can go to fulfilling, or cancel."""
# ^ true today; silently wrong the day someone adds a "refunding" edge
# to the table and forgets this sentence exists.
```

## Durable state, not conversation memory

State that only lives in a conversation disappears the moment the session ends, gets compacted, or crashes mid-step. Persist it to disk, and make every write and read defend the invariant that the file on disk is always either valid or absent — never partially written or silently wrong.

```python
def atomic_write(path: Path, payload: bytes) -> None:
    descriptor, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())        # bytes survive a crash before rename
    os.replace(tmp_name, path)           # atomic on POSIX: no partial file is ever visible
```

```python
# BAD — a crash between these two lines leaves a truncated or empty file,
# and the next reader has no way to tell "empty" from "corrupt" from "new"
def naive_write(path: Path, state: dict) -> None:
    path.write_text(json.dumps(state))
```

Guard concurrent writers with a file lock around read-modify-write, not with an in-process mutex — two separate processes (a scheduled run and an interactive session) can both target the same state file.

```python
@contextmanager
def state_lock(lock_path: Path):
    with lock_path.open("a+b") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
```

History is append-only: every transition adds one record (`from`, `to`, `timestamp`, `forced`, optional `reason`) to a list that is never edited or truncated. On every read, replay the whole chain and reject anything that doesn't form one continuous, correctly-ordered path ending at the recorded current phase:

```python
def validate_history(history: list[dict], status: str) -> list[dict]:
    previous_target = None
    for record in history:
        if record["from"] != previous_target:
            raise StateError("history is not a continuous transition chain")
        if not record["forced"] and record["to"] not in TRANSITIONS[record["from"] or "created"]:
            raise StateError(f"invalid recorded transition: {record['from']} -> {record['to']}")
        previous_target = record["to"]
    if previous_target != status:
        raise StateError("history must end at the recorded status")
    return history
```

A file that fails this check is refused with an error, not "helpfully" reset to a fresh initial state — a workflow's history is evidence, and evidence that looks tampered with should stop the workflow, not get quietly discarded.

## Legality enforcement: refuse, don't repair

An illegal edge must be rejected with a signal the caller can branch on, and it must not write anything. Conflating "wrote successfully" with "did what was asked" is how a workflow ends up in a phase nobody intended.

```python
def transition(state_path: Path, target: str, *, force: bool = False, reason: str | None = None) -> dict:
    with state_lock(lock_path_for(state_path)):
        state = read_state(state_path)              # raises if the file is invalid
        source = state["status"]
        if target not in allowed_transitions(source) and not force:
            raise IllegalTransition(f"{source} -> {target} is not a declared edge")
        # ... build the new record, write atomically, return the new state
```

```bash
# GOOD — the caller checks the exit code and routes from what the runtime says,
# never from what it assumed the phase would be
python3 workflow_state.py --repo "$REPO" transition fulfilling
if [ $? -eq 5 ]; then
    STATUS=$(python3 workflow_state.py --repo "$REPO" status | jq -r .status)
    # route from $STATUS — do not retry the same transition, do not add --force
fi
```

```bash
# BAD — retrying harder or reaching for a bypass on any non-zero exit
python3 workflow_state.py --repo "$REPO" transition fulfilling || \
    python3 workflow_state.py --repo "$REPO" transition fulfilling --force --reason "retry"
# ^ turns "this edge isn't legal" into "force it anyway" — exactly the
# safeguard the graph exists to enforce
```

Use distinct exit codes for "the edge is illegal" versus "the state itself is untrustworthy" (missing, corrupt, wrong schema version) — a caller needs to tell "route elsewhere" apart from "stop and escalate, something is actually broken":

| Exit code | Meaning | Caller response |
|---|---|---|
| `0` | Transition succeeded | Continue from the new phase |
| `5` | Requested edge is not declared (`IllegalTransition`) | Re-read status, route from the real phase |
| `2` | State is missing, corrupt, or fails validation (`StateError`) | Stop and escalate — do not reinitialize silently |

## Query before you transition

Callers ask the runtime which edges are legal from the *current* phase, then transition — they never hardcode "phase X always goes to phase Y" as a second fact:

```bash
python3 workflow_state.py --repo "$REPO" init                    # idempotent: no-op if state exists
python3 workflow_state.py --repo "$REPO" status                  # {"version":2,"status":"awaiting_payment","history":[...]}
python3 workflow_state.py --repo "$REPO" transitions awaiting_payment   # {"awaiting_payment":["blocked","cancelled","fulfilling"]}
python3 workflow_state.py --repo "$REPO" transition fulfilling          # transitions, or exits 5/2 on failure
```

This is what keeps a long-lived automation safe to re-run: a caller that queries first can never attempt an edge it invented, and the query itself doubles as documentation that stays correct because it's generated from the same table the transition call enforces.

## Escape hatches must be narrow and audited

Real workflows get stuck on something outside the graph's control — a failed external check, a human veto. Give that exactly one exit: a `blocked` phase, reached only with a recorded reason, from which recovery is either (a) an unforced transition back to the exact phase the workflow was blocked from, or (b) a reviewed forced transition into a short, explicit allow-list of non-terminal recovery targets, always with a reason recorded as `forced: true` in history.

```python
FORCED_RECOVERY_TARGETS = {"validating", "awaiting_payment", "fulfilling"}  # never a terminal phase

def allowed_transitions_for_status(status: str, history: list[dict]) -> set[str]:
    allowed = set(TRANSITIONS[status])
    if status == "blocked" and history:
        predecessor = history[-1]["from"]           # unforced recovery back to where it was blocked from
        if predecessor is not None:
            allowed.add(predecessor)
    return allowed
```

```python
# GOOD — force is only legal from blocked, only into the recovery allow-list,
# and never without a reason
if force and (source != "blocked" or target not in FORCED_RECOVERY_TARGETS):
    raise IllegalTransition("--force is only legal from blocked into a recovery phase")
if (force or target in REASON_REQUIRED_STATUSES) and not reason:
    raise StateError("forced, blocked, and cancelled transitions require a reason")
```

```python
# BAD — force accepted from anywhere, into anywhere, no reason required
def transition(state, target, force=False):
    if force or target in TRANSITIONS[state["status"]]:
        state["status"] = target   # bypasses the graph entirely once force=True exists
```

The narrower the allow-list and the more consistently reasons are enforced, the more a forced transition in the history log means something when someone reads it back later — a workflow whose escape hatch can reach any phase from any phase has no graph left to enforce.

## Resume routers: one phase, one route

Every non-terminal phase maps to exactly one place a resumed session (or a fresh one) looks up what to do next. Decisions made mid-run — which of two valid next commands was chosen, why a review round was skipped — get written to an on-disk artifact, not left in the conversation that made them, so a resumed session reads the answer instead of re-asking the question.

| Phase | Resume route |
|---|---|
| `validating` | `/validate` |
| `awaiting_payment` | `/collect-payment` |
| `fulfilling` | `/fulfill` (re-invoke; it detects partial progress from history) |
| `blocked` | Read the recorded reason, then recover per the escape-hatch rules above |

```python
# GOOD — the choice is recorded once, and every later resume reads it back
if "Selected route" not in artifact_text:
    route = ask_user_once()
    append_to_artifact(f"Selected route: {route}")
# a resumed session: read artifact_text, find "Selected route: ...", use it directly

# BAD — the choice lives only in this conversation
route = ask_user_once()   # a resumed session with no memory of this turn asks again,
                           # and may get a different answer the second time
```

A router that can't name the single next command for a given phase is a sign the phase boundary is wrong — split it, or merge it with its neighbor, rather than teaching the router to guess.

## Observability is additive, never load-bearing

A best-effort activity journal (append-only JSONL, one line per transition) is useful for humans skimming what happened, but it must never be part of the correctness story. If the journal write fails, the transition that already committed to durable state must still stand.

```python
def append_activity_event(directory: Path, record: dict) -> None:
    """Best-effort event journal; a journal failure never invalidates persisted state."""
    try:
        path = directory / "workflow-activity.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": "transition", **record}) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        print("warning: activity event could not be recorded", file=sys.stderr)
        # deliberately no re-raise — state.json already reflects the transition
```

```python
# BAD — journal write inside the same critical section as the state write,
# with no exception boundary: a full disk now corrupts a transition that
# would otherwise have succeeded
def transition(state, target):
    write_state(state, target)
    with open("activity.jsonl", "a") as handle:      # unguarded
        handle.write(json.dumps(record))              # raises -> caller sees a failed
                                                        # transition that actually happened
```

Call the write from *after* the durable state write returns, wrap it in its own exception boundary, and log-and-continue on failure rather than propagating it.

## Contract tests pin docs to runtime

Prose drifts from code the moment nobody's watching. Write tests that read the actual transition table and check every phase and edge your commands or prompts describe against it — so a stale sentence fails CI instead of misleading the next reader.

```python
def test_documented_phase_names_are_runtime_states():
    workflow = load_workflow_module()
    known_phases = set(workflow.TRANSITIONS)
    for command_doc in glob("commands/*.md"):
        mentioned = set(re.findall(r"`([a-z_]+)`", read(command_doc)))
        assert mentioned & PHASE_LOOKING_TOKENS <= known_phases, command_doc

def test_documented_transition_edges_are_legal():
    workflow = load_workflow_module()
    for phase, target in extract_transition_pairs(read("commands/fulfill.md")):
        assert target in workflow.TRANSITIONS[phase], f"illegal edge: {phase} -> {target}"

def test_resume_table_covers_every_nonterminal_phase():
    workflow = load_workflow_module()
    nonterminal = {p for p, edges in workflow.TRANSITIONS.items() if edges}
    assert nonterminal <= set(RESUME_ROUTES)
```

These tests are cheap to write because the table is the only ground truth — there's exactly one place to import from, and any doc claim that can't be checked against it mechanically is a claim worth rewriting until it can.

## Evolving the schema without breaking history

A workflow schema will change — a phase gets renamed, split, or gains a new required field. Version the persisted state and migrate old records deterministically on read, rather than either rejecting every workflow that predates the change or silently reinterpreting old data under new rules.

```python
VERSION = 2
LEGACY_VERSION = 1

def read_state(path: Path) -> dict:
    data = json.loads(path.read_text())
    if data.get("version") == LEGACY_VERSION:
        return migrate_legacy_state(data)   # deterministic, auditable, produces a valid VERSION-2 record
    return validate_state(data)             # already current; validate and return
```

```python
def migrate_legacy_state(data: dict) -> dict:
    records = [{"from": None, "to": "created", "timestamp": data["migrated_at"], "forced": False}]
    for source, target in zip(data["history"], data["history"][1:]):
        forced = target not in LEGACY_TRANSITIONS.get(source, set())
        record = {"from": source, "to": target, "timestamp": data["migrated_at"], "forced": forced}
        if forced:
            record["reason"] = "migrated from workflow-state version 1"
        records.append(record)
    return validate_state({"version": VERSION, "status": data["status"], "history": records})
```

Migration must be lossless (every old transition still appears in the new history) and auditable (a migrated record is distinguishable from one the runtime produced natively, e.g. via its reason text). Reject a state whose version is neither current nor a known legacy version — an unrecognized version is a sign the file came from somewhere untrusted, not a hint to guess a compatible shape.

## Checklist: designing a new graph

1. List every phase the real process passes through, including the ones only failure paths reach — a graph missing its failure phases will need a bypass later, which is worse than modeling it now.
2. Decide terminals first: which phases are genuinely final, with no outgoing edge.
3. Declare edges narrowly — add one when a concrete caller needs it, not speculatively; an edge nobody uses is an untested escape route.
4. Decide which transitions require a recorded reason (typically anything that represents failure, cancellation, or a forced override) and enforce it in code, not by convention.
5. Give every non-terminal phase exactly one recovery or resume path — if two are equally valid, record the decision once and route from it, never re-derive it per session.
6. Put the table in one file; write the contract tests that pin every doc, prompt, and command to it before writing more prose about the graph.

## Key conventions

1. One transition table is the source of truth; every doc, prompt, or command cites it, never restates it independently.
2. Terminal phases have empty edge sets — explicit, not implied by "nothing transitions from here in practice."
3. Every write is atomic (temp file, fsync, rename) and guarded by a file lock; every read validates the full history chain before trusting it.
4. An illegal transition is refused with a distinct signal and no write — never coerced, retried harder, or silently repaired.
5. Callers query legal destinations before transitioning, and route from the phase the runtime actually returns after any failure.
6. Forced transitions are legal only from a narrow, explicit set of source/target pairs, always require a recorded reason, and are always marked `forced: true` in history.
7. Every non-terminal phase maps to exactly one resume route; decisions made mid-run are recorded on disk so a resumed session never re-asks them.
8. A best-effort activity journal may fail without invalidating durable state — observability is additive, never load-bearing.
9. Contract tests assert every phase and edge named in prose actually exists in the runtime table, so documentation and implementation can't silently diverge.
10. Schema changes are versioned; old records are migrated deterministically on read, never silently reinterpreted or rejected outright.
