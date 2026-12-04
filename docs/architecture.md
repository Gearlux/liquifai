# Architecture Decisions

Why liquifai is shaped the way it is. Each record answers one "why does this
exist?" question in the form **Context → Decision → Consequences → Example →
What you may change**.

This file is design *rationale*. How to USE a mechanism belongs in the topic
guides ([commands & DI](commands-and-di.md), [CLI overrides](cli-overrides.md),
[global flags](global-flags.md), [error handling](error-handling.md),
[shell completion](shell-completion.md)) — each of those has a runnable twin in
`examples/`. The records here carry short inline examples instead, because they
illustrate a decision rather than a workflow.

---

## 1. A hand-rolled parser instead of Click or Typer

*2026-07-26*

**Context.** liquifai is a CLI framework in a landscape that already has good
ones. Click and Typer parse arguments, generate `--help`, and ship shell
completion. Adopting one would delete a large amount of code here.

Three requirements do not fit a conventional parser's model:

1. **Config promotion** — the token after a `script_command` is a YAML path,
   resolved through a config-file search (`./`, `./config/`, XDG dirs), and it
   is *optional*: the same command runs from CLI overrides and defaults alone.
2. **An open-ended override vocabulary** — `--trainer.lr 0.1`, `key=value`,
   `+key`, `~key` are not declared parameters. They address arbitrary nodes in
   a config tree the parser has never seen, so there is no fixed option set to
   validate against. Click's `ignore_unknown_options` allows unknown tokens but
   gives no help/completion for them; liquifai derives both from the loaded
   YAML plus the command's own signature.
3. **Signature-driven DI** — a command's parameters are typed with
   `@configurable` classes that the framework constructs. The signature is a
   dependency contract, not a list of CLI options; the two overlap only partly.

**Decision.** Own the parsing. Depend on nothing but `rich`, `loggair` and
`confluid`.

**Consequences.**

- Everything a conventional parser gives free is ours to build: the global-flag
  table ([`grammar.py`](../liquifai/grammar.py)), the walk
  ([`walk.py`](../liquifai/walk.py)), help rendering
  ([`report.py`](../liquifai/report.py)), and ~2,200 lines of shell completion.
  That is the majority of the library, and it is the price of this decision.
- Conveniences a parser would have supplied are absent until deliberately
  added. `--` (record 3) was missing until 2026-07-26. There is still no arity
  (`nargs`), no `--flag`/`--no-flag` pair (the polarity forms `--flag+` /
  `--flag-` cover it), and no parser-level type coercion — values stay strings
  until confluid's `parse_value` and the constructor's schema validate them.
- Every token rule is ours to keep consistent, which is why `grammar.py` is a
  hard single source of truth and why records 3 and 4 exist.

**Example.** The shape no declarative parser expresses — an optional promoted
config, then arbitrary tree-addressing overrides against it:

```bash
myapp train experiment.yaml --trainer.lr 0.05 ~callbacks.early_stop +tag=v2
myapp train --trainer.lr 0.05          # same command, no config file at all
```

**What you may change.** The decision is reversible in principle: the three
requirements above are ~300 lines that compose as a `click.Command` subclass
with `ignore_unknown_options=True`. Revisit it if the maintenance cost of the
parser plus completion outgrows the cost of adapting to a dependency's
opinions. Do not revisit it piecemeal — a half-migrated parser is worse than
either end state.

---

## 2. Shell completion runs out of process, off a JSON cache

*2026-07-26*

**Context.** A liquifai app can be expensive to import — an ML CLI pulls in
torch, a plugin stack, a whole framework — often seconds. Completion must feel
instant. The conventional approach (the shell re-invokes the app with a magic
env var) pays the app's full import cost on every TAB.

**Decision.** Split completion into two processes with a file between them.

- The **app process**, on every `--help` and every successful run, snapshots
  its static command tree to `~/.cache/liquifai/<app>.json`
  ([`completion/tree.py`](../liquifai/completion/tree.py)).
- The **`liquifai-complete` binary** is what the shell actually calls. It reads
  that JSON and computes candidates ([`completion/engine.py`](../liquifai/completion/engine.py)).
  It never imports the app.

**Consequences.**

- Every module under `liquifai/completion/` must stay **stdlib-only at import
  time**. Anything importing confluid, loggair or rich on that path re-imposes
  the cost the split removed. This is why the Rich-using flag interception
  lives in the top-level `completion_cli.py`, outside the package.
- Completion can be **stale**: a command added since the last run is invisible
  until the next `--help` or run rewrites the cache. Accepted; the cache is
  rewritten on both.
- Completion sees a *snapshot*, not the app — so anything it needs must be
  serialized into the tree at snapshot time (collapsed flags, bool-typed flags,
  declared positionals, provider specs). Adding a completion feature usually
  means adding a tree field and bumping `CACHE_VERSION`.
- Dynamic positional values (a dataset name list) cannot be computed on the hot
  path, because that would mean running user code. They are refreshed
  separately and read from a value cache; a stale one self-heals via a detached
  subprocess, never inline.

**Example.** The two halves and the file between them:

```python
# app process (on --help / after a successful run)
from liquifai.completion import write_cache
write_cache(app)                    # -> ~/.cache/liquifai/myapp.json

# liquifai-complete (what the shell calls; stdlib only)
from liquifai.completion import complete_from_tree, read_cache
complete_from_tree(read_cache("myapp"), words, cword)
```

**What you may change.** The cache format is versioned — bump `CACHE_VERSION`
and stale caches are rewritten rather than misread. What you may NOT change is
the stdlib-only rule for the fast path (`_fast_complete.py`, `completion/**`, `walk.py`,
`grammar.py`, `exceptions.py`). `tests/test_fast_path_imports.py` runs
`liquifai-complete`'s entry point in a clean interpreter, for a command, a flag, a cached
positional value and a missing cache, and fails naming any module outside the standard
library it loaded — one `import rich` in `completion/engine.py` fails it with
`assert ['rich'] == []`.

---

## 3. One argv walk, two data shapes

*2026-07-26*

**Context.** Dispatch and completion must agree on what a command line means:
which sub-app it descended into, which command it matched, whether the next
token was that command's promoted config, and which tokens are positionals.
Dispatch reads live `LiquifyApp` objects; completion reads the serialized JSON
tree (record 2) and cannot touch the app.

Both once implemented that descent independently, and the copies drifted. The
observable bug: dispatch resolved a promoted config through confluid's search
tiers, completion did not — so with a `./config/demo.yaml` layout, `myapp run
demo` loaded the file for real but TAB never offered that YAML's override keys,
because it tested `Path("demo.yaml").exists()` in the CWD.

**Decision.** One walk, [`walk.walk_invocation`](../liquifai/walk.py), over a
`Nav` protocol. Each side supplies a small adapter: `router._AppNav` reads a
live app, `engine._TreeNav` reads a tree dict. Where the two genuinely differ —
resolving the promoted config — the difference is an injected callback, not a
forked loop.

**Consequences.**

- A routing rule is written once. Adding one (sub-app aliases, a new stop
  condition) automatically applies to both.
- The one legitimate difference is explicit and narrow: dispatch resolves the
  config eagerly through confluid; completion defers, because resolving means
  importing confluid on the hot path. Completion resolves later, in the branch
  that was going to parse the YAML anyway.
- `Invocation.remaining_tokens` carries `Token`s rather than strings, so later
  phases can still distinguish an option from a post-`--` literal.
- The default command is one more `Nav` question (`default_command()`), so
  `app w.yaml` binds the positional for dispatch AND hints it for TAB from the
  same branch. Because no token equals the command's name in that case, the
  walk reports where the arguments start (`Walk.args_index`) instead of letting
  completion search the line for the name.

**Example.** The adapter is the whole cost of joining the walk:

```python
class _TreeNav:                       # completion side (stdlib only)
    def __init__(self, node): self.node = node
    def sub_app(self, token):
        sub = (self.node.get("sub_apps") or {}).get(token)
        return _TreeNav(sub) if sub is not None else None
    def has_command(self, token): return token in (self.node.get("commands") or [])
    ...

walk = walk_invocation(tokenize(argv), _TreeNav(tree), _peek_config)
```

**What you may change.** Add `Nav` implementations freely (a dry-run explainer,
a docs generator). Do NOT re-implement the descent inline "just for this one
case" — that is exactly how the previous drift started. `tests/test_walk.py`
pins that both adapters answer identically.

### Amendment: a token that names a config file must find one (2026-10-27)

A token after a script command that resolves to no file is left for the positional and override parsers — it
may be a positional or a `key=value`. One that plainly NAMES a config file was left there too: `my-app run
missing.yaml` read `missing.yaml` as a stray override, warned about an unrecognised token and ran the command on no
config at all. `walk.names_a_config` (a `.yaml` / `.yml` suffix, or a `pkg://` reference) is the test: `_prepare`
refuses such a token with `Configuration file not found: <token>` before anything runs. A `pkg://` reference goes to
confluid as text and never through `Path`, which would collapse its `//`. A bare word (`demo`, which gains `.yaml`
only when that file exists) keeps falling through, since nothing says it was meant as a file.

```console
$ my-app run missing.yaml
Error: Configuration file not found: missing.yaml
```

The file is still resolved once, by `confluid.resolve_config_path`: a new place to look is added to confluid's
resolver, never as a second `.exists()` chain here.

---

## 4. Settability is confluid's question, never re-derived here

*2026-07-26*

**Context.** Applying `--lr 0.1` means answering "may this key set this
attribute on this class?". confluid already answers it for YAML — the accept
list covers constructor parameters, settable properties, `__init__`-body slots,
and `**kwargs` targets, with two opt-outs on top (`@configurable(broadcast=False)`
for a class, `NoBroadcast[T]` for a parameter).

liquifai used to compute its own accept list. It was close, and being close was
the problem — the divergences were silent and each one was a bug:

| Case | confluid | liquifai's copy |
|---|---|---|
| `**kwargs` constructor | accepts everything | accepted only the literal name `kw` |
| `__init__`-body slot (`self.optimizer = …`) | reachable | invisible |
| `@configurable(broadcast=False)` | bare keys blocked | **ignored** |
| `NoBroadcast[T]` parameter | that slot blocked | **ignored** |

So a class that declared "no bare key may land on me" still took CLI overrides:
`lr: 0.9` in YAML was correctly refused while `--lr 0.9` went straight through.

**Decision.** Delete the local accept list. confluid exports the two predicates
it uses internally — `accepts_key` (addressed writes) and `accepts_broadcast`
(bare, cascading keys) — and liquifai calls them.

The two CLI forms map onto the two predicates exactly:

| CLI form | Addressing | Predicate |
|---|---|---|
| `--<name>.<key> v` | addressed at the instance named `<name>` | `accepts_key` |
| `--<key> v` | bare, broadcasts to every matching node | `accepts_broadcast` |

**Consequences.**

- A broadcast opt-out declared in code now holds no matter which front-end
  delivers the key. An addressed override still reaches an opted-out class,
  matching confluid's own rule that the opt-out gates cascades, not settability.
- `**kwargs` targets and `__init__`-body slots became CLI-overridable, because
  they always were YAML-overridable.
- liquifai gained a dependency on two more confluid names, and confluid gained
  two public predicates. That is the right direction: the config engine owns
  the config question.
- A Fluid whose target class cannot be resolved (a `!class:` naming a module not
  importable yet) has no accept list to consult, so it falls back to "the key is
  already in the YAML" — a deferred marker stays overridable.

**Example.**

```python
@configurable(broadcast=False)
class Pinned:
    def __init__(self, lr: float = 0.1) -> None: ...

confluid.accepts_key(Pinned, "lr")        # True  -> `--pinned.lr 0.9` applies
confluid.accepts_broadcast(Pinned, "lr")  # False -> `--lr 0.9` skips it
```

**What you may change.** Add override *forms* (a new spelling, a new addressing
mode) — but each one must be classified as addressed or bare and routed to the
matching predicate. Never reintroduce a local accept list, and never read a
`__confluid_*__` marker directly from here; if a new gate is needed, it belongs
in confluid next to the ones it joins.

### Amendment: asking is not the same as delivering

*2026-08-03*

The consequence above — *"`**kwargs` targets became CLI-overridable, because they
always were YAML-overridable"* — was right about **settability** and wrong about
**delivery**, and the gap took a year's worth of confusing failures to surface.

YAML delivers a bare key to a `**kwargs` class as a post-init **attribute**.
liquifai delivered it by writing into `Fluid.kwargs`, which is confluid's
*addressed* channel — so it arrived as a **constructor argument**. Deferring the
question to confluid while re-implementing the answer's delivery put the two back
out of step, in the one place the predicates cannot warn about: for a target with
no accept list, `accepts_broadcast` says yes to **every key in the document**, so
every bare override was handed to somebody else's constructor.

What that looked like in practice: `--run_name x` reached a metric's constructor
and the metric library raised `Unexpected keyword arguments`, from a call site
nowhere near the config; the same flag reached a dataset loader, where nothing
raised at all and it silently became part of a cache key. The tell that this was
liquifai's bug rather than the engine's: a top-level *YAML* `run_name:` had always
been fine, so a working config broke the moment the flag was added.

**Decision.** confluid gained a third predicate, `accepts_any_key(target)` — not
"may this key land?" but "does this target discriminate between keys at all?" —
and the bare branch checks it **first**. A target that answers `True` is skipped
rather than written; `apply_overrides` has already merged the key into the
document, so confluid's own broadcasting delivers it with the right provenance.
A class that *declares* the key is untouched and still receives it as a
constructor argument.

```python
if accepts_any_key(cls):
    continue                      # no accept-list -> let it cascade as a BARE key
elif accepts_broadcast(cls, k):
    data.kwargs[k] = v            # declared -> an argument is what was meant
```

**Consequences.**

- Delivery now follows the same split as settability: liquifai chooses the
  *channel* from the same predicate family confluid uses internally, instead of
  writing into the addressed channel unconditionally.
- Nothing is dropped. A `**kwargs` target still receives the key, as an attribute
   — verified end to end rather than argued: the metric builds *and*
  `metric.run_name` is set.
- The rejected alternative was to catch the constructor's `ValueError`, parse the
  offending keys out of its message, and retry without them. It fails on all
  three counts that matter: it only catches libraries that **validate** (the
  dataset-loader case raised nothing, and that is the more dangerous half), it
  couples liquifai to every upstream library's error-message spelling, and it
  re-runs a constructor that may already have had side effects.

**What you may change.** The narrowing is deliberately minimal — it moves only
the targets that have no accept list. Removing the bare-key write *entirely* (and
letting confluid broadcast every override) is the tidier end state and is on the
backlog, blocked on proving the coverage first: a marker never materialized
against the document would silently stop seeing overrides.

### Amendment: delivering is not the same as winning

*2026-08-04*

Handing a key to confluid's broadcast, as the amendment above decided, makes its
delivery subject to confluid's precedence rule — and confluid has exactly one:
**document order, last spec wins, no specificity tiers**. So a cascading override
does not beat a value addressed at a node by being an override. It beats it by
sitting *later in the document*.

`deep_merge` gives that away for free only when the key is new — a fresh
top-level key is appended, i.e. last. When the document *already declares* the
key, merge replaces it **in place**, and the CLI value inherits that key's
original position:

```yaml
run_name: from_yaml          # line 1 — and the CLI value lands here
runnable:
  metric: !class:SomeMetric  # a **kwargs target
    run_name: addressed_in_yaml
```

`--run_name from_cli` was silently discarded: the marker's own key sits later, so
it won. Nothing warned, because from the engine's side nothing was wrong — the
key *was* used, with the file's value. Only confluid's DEBUG `override:` line
showed the CLI value losing the contest.

**Decision.** Every bare override key is moved to the END of the top-level
mapping after the merge (`overrides._move_cli_keys_last`). The user typed it
after the whole file; document-last is the honest encoding of that.

```python
data = deep_merge(data, parsed)
data = expand_dotted_keys(data)
for key in parsed:                    # the CLI spoke last -> it sits last
    if "." not in key and key in data:
        data[key] = data.pop(key)
```

**Consequences.**

- Precedence stays confluid's single rule. The rejected alternative was to ask
  for a CLI *tier* that outranks document order — which is the specificity
  ladder confluid deliberately does not have, and adding one for a single
  front-end would make "why did my knob not take?" un-answerable from the
  document alone.
- Only **bare** keys move. A dotted `--<name>.<key>` is written straight into the
  target's kwargs, where order does not arbitrate; and moving its expanded block
  would reorder YAML content the user never overrode.
- Positionals are unaffected: they land in `config_data` before overrides, so an
  explicit `--name` still wins over the positional slot.

**What you may change.** If the bare-key write is ever removed entirely (see
above), this repositioning becomes the *only* thing that makes a CLI override
win, not just the thing that makes a cascading one win — so it must be kept and
its pin (`test_flat_override_beats_a_key_the_document_already_declares`) treated
as load-bearing rather than incidental.

### Amendment: a hoisted block has no position

*2026-08-04*

The same root cause, one layer over and on a different code path. DI resolves a
`@configurable` parameter by selecting a config block and copying it into a
synthesized marker's kwargs:

```python
instance = confluid.Target(cls_name)
instance.kwargs.update(config_block)          # <- the block leaves the document
kwargs[name] = confluid.load(instance, context=context.config_data)
```

For a **class-name** block that copy is what breaks precedence. `Trainer: {lr:
0.5}` is confluid's own addressed-block spelling — it reads it out of the context
document, at the position the author wrote it. Hoisted into the marker, it is no
longer *at* any position, and a value with no position cannot lose the one contest
confluid runs. Measured on `{lr: 0.1, Trainer: {lr: 0.5}}` with `--lr 0.9`, after
the repositioning above has correctly produced `['Trainer', 'lr']`:

```
materialize(Instance(Trainer, **block), context=doc)  ->  0.5   # hoisted
materialize(Instance(Trainer),          context=doc)  ->  0.9   # left in place
```

**Decision.** The class-name branch does not hoist. The other two selections keep
copying, because neither has a spelling confluid recognises on its own: a
param-name block (`widget: {size: 7}`) matches by class name or instance `name:`,
and a synthesized marker has neither; the flat-config fallback is the whole
document, which is already the context.

**Consequences.**

- One rule now governs every spelling reaching a DI-injected parameter, so a CLI
  override wins over a class-name block and a bare key written *above* one still
  loses to it. Both directions are pinned — a fix that simply made the bare key
  win would be a specificity tier by another name.
- Behaviour changes for existing configs: a bare key written *after* a class-name
  block now reaches the injected instance where the block previously always won.
  A config that relied on the block winning must move the key above it.
- The empty-block contract is untouched. `Trainer: {}` and YAML-null `Trainer:`
  still mean "construct with defaults" — confluid applies an empty block to
  nothing, which is what the hoist did too.

**What you may change.** The param-name and flat-fallback branches are the
remaining hoists, and they have the same latent shape. Removing them needs a
spelling confluid can match — giving the synthesized marker a `name:` would make
the param-name block addressable — and is only worth doing together with the
`Fluid.kwargs` removal already on the backlog.

### Amendment: the CLI keys are appended in the order typed

*2026-08-13 (supersedes "only bare keys move" above)*

The 2026-08-04 repositioning moved **only bare** override keys to the end. That
forced every bare flag after every dotted flag regardless of what the user
typed, and left a dotted override's expanded block wherever the document put
it. Two measured consequences:

```bash
myapp run c.yaml --lr 0.2 --Trainer.lr 0.1     # doc: two markers
# -> Trainer.lr = 0.2 in BOTH flag orders — the bare key always seated last,
#    so "override all lr, except Trainer's" was unreachable from the CLI.
```

```yaml
Trainer:            # doc line 1
  layers: 8
t: {_target_: Trainer}
lr: 0.9             # doc last line
```
```bash
myapp run c.yaml --Trainer.lr 0.1
# -> Trainer.lr = 0.9. expand_dotted_keys folded the override into the
#    EXISTING block at line 1, so the doc's later bare key silently beat the
#    value the operator typed. With no pre-existing block the same flag WON
#    (the head was appended, i.e. last) — one flag, two outcomes, decided by
#    whether the file happened to declare a block.
```

**Decision.** `_move_cli_keys_last` re-seats **every** override key's top-level
head — bare and dotted-expanded alike — at the end of the mapping, iterating in
typed CLI order; a head mentioned twice seats at its last mention. The CLI's
contract becomes one sentence: *flags behave exactly as if their keys were
appended to the end of the document, in the order typed.* Both cases above now
answer 0.1, and flag order arbitrates where flags overlap (last typed wins) —
which is the shell convention, and the first time the relative order of CLI
flags has meant anything rather than being forged by the mechanism.

**Consequences.**

- Re-seating a PRE-EXISTING block drags its unrelated keys' precedence with it:
  on the doc above plus a trailing `layers: 4`, typing `--Trainer.lr 0.1` moves
  the whole block last, so `layers: 8` beats the bare `layers: 4` the document
  used to win with. Accepted: the alternative (leave pre-existing blocks in
  place) keeps the silent-loss case, which is worse. Both directions are pinned
  in the seating group of `tests/test_override_broadcast.py`.
- Structural dotted overrides (`--run.name pilot` editing a plain `run:`
  mapping) are unaffected — a plain value has no position contest, and the edit
  happens before the re-seat.
- The 2026-08-04 rationale stands unchanged one level up: this is still
  position-encoding, not a "CLI beats YAML" tier, and precedence remains
  answerable from the (effective) document alone.

**What you may change.** Not the no-reorder property: the mechanism may never
change the relative order of the CLI keys again — that is the defect this
amendment removes. The known residual is that order-*independence* (specificity
arbitration: the longest pattern wins regardless of flag order) is not
expressible by seating at all; if that is ever wanted, it is a confluid-side
override channel, not a cleverer seat order.

### Amendment: a flag reaches the file's `${…}` placeholders (2026-10-27)

**Context.** The config was resolved (`confluid.load(until="document")`, every `${…}` filled in) at load time, and
the flags were merged into that resolved document afterwards. A `!ref:`, resolved later, saw a flag; a `${…}` inside
a string never did. Measured on a training config whose folder is `output_dir: ${env:RUN_DIR}/…/${run.name}`:
`--scope smoke run.name=zz` logged the run as `zz` and wrote it into `…/smoke/` — the scope's name, not the one
typed — while the same document with the line `run.name: zz` appended resolved to `…/zz/`.

**Decision.** When flags are given, the raw document read at load time (`LiquifyContext.raw_document`, the host
facts merged in) is resolved AGAIN with the bound positionals and then the flags appended as its last lines, in the
order typed (`LiquifyApp._resolved_with_lines`); `apply_overrides` then runs as before (the merge, the `Fluid`
kwargs, the deletions). No flags, one load, as before.

**Consequences.** Every `${…}` built from a key a flag sets follows the flag; a scope's value is beaten by a flag, a
second typing of a key by the later one, as lines in a file. A document not read from a file is left as it is. The
config is resolved twice when flags are given (milliseconds on the workspace's configs).

**Example.**

```yaml
run:
  name: base
output_dir: /runs/${run.name}
```

```bash
myapp where c.yaml run.name=pilot    # output_dir = /runs/pilot (was /runs/base)
```

**What you may change.** How the second resolve is done, never that a flag reaches a placeholder as a line at the
end of the file would. Pins: `tests/test_override_interpolation.py`, `examples/overrides_app.py`.

---

## 5. Positionals bind as top-level config keys

*2026-07-26*

**Context.** `myapp download foo 1.0` must reach a handler declared as
`def download(name: str = "", version: str = "")`. The handler's parameters are
resolved by DI from the config tree, not by a parser binding argv to a
signature — so a positional has to become config before DI runs.

**Decision.** Write each consumed positional into the top level of the config
under its declared name, before overrides are applied.

**Consequences.**

- Binding is verbatim strings. `1.0` stays `"1.0"`, never float `1.0` — a
  version, a run id, or a zero-padded index survives intact. A handler that
  wants another type coerces in its body.
- A positional lands in the same namespace a bare YAML key would, so it
  **broadcasts** by confluid's rules: `positionals=["threshold"]` reaches every
  configurable in the graph that accepts `threshold`, not just the handler
  parameter. Usually what you want for a single-purpose command; surprising if
  the name is generic. Prefer specific names (`dataset_name` over `name`).
- Because the bind happens *before* overrides, an explicit `--name foo` wins
  over the positional slot, and the three spellings interoperate:
  `download foo`, `download name=foo`, `download --name foo`.
- The declared positional is not advertised as a `--flag` by help or completion
  (the spelling still parses) — a required argument should read as required.

**Example.**

```python
@app.command(name="download", positionals=["name", "version"])
def download(name: str = "", version: str = "") -> None: ...
```

```bash
myapp download foo 1.0          # config gains {"name": "foo", "version": "1.0"}
myapp download foo --version 2  # positional + flag; the flag wins its slot
myapp download -- -5            # `--` for a value that starts with a dash
```

**What you may change.** Binding into a *nested* namespace (per-command rather
than top-level) would remove the broadcast side effect — at the cost of the
flat-config ergonomics the workspace's YAMLs rely on. If you attempt it, it is
a breaking change to every app with positionals, not a refinement.

---

## 6. `liquifai.bridge` sits outside the version contract

*2026-07-26*

**Context.** [`liquifai/bridge/`](../liquifai/bridge/) turns a Python SDK
client's methods into liquifai operations declaratively. It was extracted from
one consumer and, so far, still has one. Its spec vocabulary (`P`, `expose`,
policies, adapters) was designed against that consumer's SDK; a second consumer
is likely to reshape it.

Shipping it as ordinary public API would freeze a design validated once.

**Decision.** Keep the code in this repository, exclude it from the version
contract, and make that exclusion explicit in three places: the module warning,
the `__provisional__` / `__extra__` markers, and a `liquifai[bridge]` extra a
consumer declares.

**Consequences.**

- The subpackage is absent from the top-level exports, so `import liquifai`
  never reaches it and no one depends on it by accident.
- The extra carries no requirements today — the subpackage needs nothing beyond
  liquifai's own core. It is a *contract marker*: a consumer writing
  `liquifai[bridge]` records in its own metadata that it depends on an unstable
  surface, and a future real dependency lands there invisibly.
- A pip extra cannot make a dependency-free subpackage physically absent from
  the wheel. This is a declared boundary, not an enforced one; the enforcement
  that does exist is the top-level export exclusion, pinned by a test.
- Breaking changes here need no deprecation cycle in the 0.x line.

**Example.**

```toml
# a consumer's pyproject.toml
dependencies = ["liquifai[bridge]>=0.1.0"]
```

```python
import liquifai.bridge as bridge
assert bridge.__provisional__ is True    # machine-readable form of the warning
```

**What you may change.** When a second consumer arrives, revisit: either
stabilise the vocabulary against both and fold it into the main contract, or
move it to its own distribution. Until then, do not re-export it from the top
level — that is the one step that would quietly make it public.

---

## 8. Host facts reach a config as a scope AND as an injected key

*(2026-08-22)*

**Context.** Configs need the machine they run on. Two different positions want
that fact and neither substitutes for the other: a *block* that applies only on
one OS (`!scope:os=darwin`, overriding whole keys), and a *value* read inline
(`logdir: /runs/${platform.os}`). Scope activation is a load input; interpolation
reads the document. There is no single place to put a fact that serves both.

The obvious mechanism for the value half — environment variables — was rejected.
Confluid resolves a bare `${NAME}` through `os.getenv`, so exporting `os=darwin`
would make `${os}` work verbatim, and it fails on its own terms: the variables
leak into every child process, and on Windows Python upper-cases env keys, so
setting `os` clobbers the system `%OS%`. A framework should not have to write to
the process environment to answer a question about the process.

**Decision.** Detect `os` and `device` once per run (`liquifai/host.py`) and
publish each one twice:

- **as scope activations**, PREPENDED to the activation list so anything the user
  typed is later and wins confluid's last-write-wins map;
- **as one injected document key**, `platform: {os, device}`, merged UNDER the
  raw document before the interpolation pass, so `${platform.os}` resolves through
  confluid's ordinary config-key path and the author's own keys win per key.

Both come from the same effective value, so `--scope device=cpu` moves the block
that fires *and* what `${platform.device}` reads.

The activation is ADVISORY: confluid raises for a value a declared dimension does
not carry (`No scope block matches os='darwin'`), which is the typo guard a typed
`--scope` must keep — but a detected fact is not a typo, and a Mac must not fail
on a document whose only `os` block names linux. So the auto copy is filtered
against the document's declared values; a value the user typed is not.

**Consequences.**

- Every loaded document gains one top-level key. That is visible in a dumped or
  logged config — useful provenance, and it means an app must not use `platform`
  as a top-level key for something else (a non-mapping one is left alone, with a
  warning).
- The dotted spelling is mandatory. `${platform.os}` works and a bare `${os}`
  cannot, because confluid dispatches a placeholder on its name shape.
- `--os` / `--device` stay ordinary config overrides. Binding them as implicit
  dimension flags would have been more convenient and would silently swallow a
  `--device cpu` aimed at a constructor kwarg — measured: adding one
  `!scope:device=…` block to a document changes `--device cpu` from reaching
  `Trainer(device=...)` to reaching nothing.
- Torch is consulted only when installed, and not at all for a dimension the
  caller forced — `--scope device=cpu` skips the import.
- Known limit: the filter reads positive declarations only, so a dimension with
  both a positive block and a `!notscope:` twin drops the auto value and leaves
  the negation active. The alternative was a second dimension walker here;
  confluid's own scope module warns that two walkers over the same node kinds is
  exactly how its earlier drift arose.

**Example.**

```yaml
# one document, both positions
workers: 8
logdir: /runs/${platform.os}
mac: !scope:os=darwin
  workers: 0
```

```
$ my-app -c cfg.yaml run            # on a Mac: workers=0  logdir=/runs/darwin
$ my-app -c cfg.yaml run            # on Linux: workers=8  logdir=/runs/linux
$ my-app -c cfg.yaml --scope os=windows run
Error: No scope block matches os='windows'. This document declares os with: darwin
```

**What you may change.** The detectors, and the value set `device` may answer.
What must NOT change: the auto activations stay PREPENDED (appending would let a
detected fact beat a typed one), the injected namespace stays merged UNDER the
document, and the filter applies to the auto copy ONLY — filtering a typed value
would delete confluid's typo guard.

## 9. A log flag the user did not type is forwarded UNSET

*(2026-08-22)*

**Context.** liquifai owns four log flags — `--level`, `--console-level`,
`--file-level`, `--log-dir` — and configures the logging engine once, in
`_bootstrap`, before the config file is read. The engine resolves every setting
through its own four-layer hierarchy (`argument > LOGGAIR_* environment variable
> loggair.yaml / pyproject / XDG > built-in default`) and returns on the first
layer that holds a value.

That last clause is the whole decision. An argument is layer one, so ANY value
liquifai passes ends the search — including a value liquifai invented because
the user typed nothing. The bootstrap used to do exactly that:

```python
console_level = self.context.console_level or self.context.log_level or ("DEBUG" if self.context.debug else "INFO")
file_level = self.context.file_level or self.context.log_level or "DEBUG"
```

`"INFO"` and `"DEBUG"` were copies of the engine's own defaults, so a bare run
behaved correctly and the bug stayed invisible — while `LOGGAIR_CONSOLE_LEVEL`
and every `console_level:` config key were dead on arrival. The tell that it was
an accident rather than a policy sat on the next line: `log_dir` was forwarded
unset, which is why `LOGGAIR_DIR` worked all along.

**Decision.** Forward `None` for every log setting no CLI flag named. liquifai
contributes the flag layer and nothing else; the engine resolves the rest. The
defaults are never spelled out here, because a default restated in a second
place is a default that will drift.

**Consequences.**

- The observable order is `flag > environment variable > config file > default`.
  The two middle layers reach a liquifai app for the first time.
- liquifai does not rank the environment against the config file, and must not:
  deferring means taking the engine's order whole. Re-ranking those two layers
  is a change to the engine, for every setting at once — not something the CLI
  may fake for the two it happens to expose.
- A bare run is bit-identical to before, since the removed literals were the
  engine's defaults. This is what makes the fix safe to ship without a flag day.
- `--debug` still raises the console to `DEBUG`, because it IS a typed flag. It
  yields to `--console-level`, which is more specific.
- Adding a fifth layer to the engine needs no change here.

**Example.**

```python
# liquifai/core.py — the flag layer, and only the flag layer
console_level = self.context.console_level or self.context.log_level or ("DEBUG" if self.context.debug else None)
file_level = self.context.file_level or self.context.log_level
```

```console
$ my-app run                                              # console INFO    (default)
$ LOGGAIR_CONSOLE_LEVEL=DEBUG my-app run                  # console DEBUG   (env)
$ LOGGAIR_CONSOLE_LEVEL=DEBUG my-app --level WARNING run  # console WARNING (flag)
```

**What you may change.** Which flags exist, and how they fold into one another —
`--console-level` beating `--level` is liquifai's call, made entirely inside the
flag layer. What must NOT change: an unset flag stays `None`. Never re-read a
`LOGGAIR_*` variable here to forward its value as an argument — it type-checks,
it passes every end-to-end test, and it re-creates this bug the moment the engine
grows a layer liquifai does not mirror. `tests/test_log_levels.py::test_no_level_literal_reaches_loggair_when_no_flag_is_given`
pins the mechanism directly for that reason.

## 10. An operation is registered once and wrapped for each front-end

*(2026-07-14)*

**Context.** The same function often needs two callers: a person at a shell and an LLM
calling a tool. A CLI handler prints; a tool must return data. Writing each surface by hand
means two parameter lists, two sets of defaults and two docstrings for one behaviour, and they
drift: a parameter added to the CLI never reaches the tool schema, or the reverse.

**Decision.** A pure operation is a function that returns a JSON-serializable dict, registered
once with `@app.operation()`. Each front-end gets a thin wrapper around that one function:

- `build_commands()` wraps it as a CLI command. The wrapper asks the CLI context factory for
  the injected first argument (`conn`), calls the operation, and hands the dict to the
  presenter.
- `make_mcp_tools()` wraps it as an MCP tool. The MCP context factory's own parameters are
  prepended to the tool's parameters, and a failure is returned in-band as `{"error": …}` so
  one tool cannot break a session.

Both wrappers get their signature from the same two helpers in `introspection.py`:
`split_context_param` removes the injected `conn` parameter, and `graft_signature` stamps the
wrapper's `__signature__` and `__annotations__`. `@app.command()` stays the decorator for
hand-written CLI handlers only; it takes no `presentation`, so an operation has exactly one
registration path.

**Consequences.**

- A parameter added to an operation appears everywhere at once: as a CLI flag, in `--help`
  and completion, and in the MCP JSON schema. A parameter without a default becomes a CLI
  positional.
- The injected connection is never a caller-visible parameter. A CLI call configures it
  through the CLI context factory, which typically reads `liquifai.get_context()` (so a
  `--dry_run` override reaches it); an MCP call configures it through the MCP factory's
  parameters.
- The connection is passed BY NAME (`introspection.CONTEXT_PARAM`, `conn`), and only to an
  operation that declares it. A positional pass handed it to whatever the first parameter was:
  `def pkg_version(name: str)` came back `{'error': "pkg_version() got multiple values for
  argument 'name'"}`. An operation without `conn` gets no factory call, and its tool advertises
  none of the factory's parameters, since those configure a connection it never receives.
- An MCP tool's advertised parameters are all keyword-only, factory parameters first. A tool is
  only called by keyword, and with positional-or-keyword parameters a factory's defaulted
  `server="PROD"` ahead of an operation's required `name` was an invalid signature, so
  `make_mcp_tools` failed for the whole app. A name both sides declare is refused with a
  `CommandDefinitionError`, because a tool can take each name only once.
- The factory runs inside the tool's `try`: a connection that cannot be built is a tool
  failure like any other, returned as `{"error": …}`.
- The schemas are generated from live annotation objects, so `tools.py` and `bridge/` must not
  use `from __future__ import annotations`: string annotations would reach the schema
  generator unevaluated.
- The guarantee holds only while the surgery stays in one place. A third copy, written for one
  more wrapper, reopens the drift this record exists to prevent.

**Example.**

```python
app = LiquifyApp(name="dataset")

@app.operation(presentation="list", columns=(("name", "Name"),))
def dataset_list(conn: MyConn, *, limit: int = 10) -> dict:   # `conn` is injected
    return {"items": [...], "count": 3}

app.set_context_factory(build_conn)        # CLI: where `conn` comes from
app.set_presenter(render_result)           # CLI: how the dict is printed
app.build_commands()                       # -> `dataset list --limit 5`

app.set_mcp_context_factory(lambda dry_run=False: MyConn(dry_run=dry_run))
for tool in make_mcp_tools(app):           # the same function as an MCP tool
    mcp_server.tool()(tool)                #    schema: {dry_run: bool, limit: int}
```

**What you may change.** You may add a front-end (another wrapper over `_operations`), a
presentation, or operation metadata. Build any new wrapper's signature with
`split_context_param` and `graft_signature`, never by hand, and do not give `@app.command()` a
second way to register an operation.

## 11. A bridge policy names the `@expose` settings it reads

*(2026-10-14)*

**Context.** `@expose(**options)` takes any keyword, so a consumer policy can define settings
the generic bridge knows nothing about (a list policy's `client_filter=`). The same openness
swallowed mistakes: `@expose(verb="info", colums=…, presentaton="fields")` produced a working
operation that printed a bare status line instead of a table, and `client_filter=` on an operation
routed to the `call` policy did nothing. No layer could tell a policy's setting from a typo,
because nothing said which settings exist.

**Decision.** The reader declares them. A policy carries `options: FrozenSet[str]`, the extra
settings it reads from `ExposeSpec.options`; the built-in `call` and `items` policies read none,
and a policy without the attribute reads none. When a group is decorated, any extra setting the
routed policy does not name raises `CommandDefinitionError`, naming the `@expose`'s file and
line, the unknown key with the closest core or declared setting, and what the policy reads. A
wrapping policy declares its own settings plus its inner policy's.

**Consequences.**

- A typo fails when the consumer's module is imported, not as a wrong-looking result in use.
- The engine still never learns what a setting means; it only checks the name against the
  policy's own declaration, so the "an SDK's dialect never lands here" rule (§6) is untouched.
- Adding a setting to a policy is two edits: read it in `build`, name it in `options`.

**Example.**

```python
class MyListPolicy:
    options = frozenset({"client_filter", "extras"})

    def build(self, spec, ctx):
        client_filter = spec.options.get("client_filter", "")
        ...
```

**What you may change.** Any policy's `options` set, and the wording of the refusal. Do not
make an undeclared policy accept every setting again, and do not move the check to call time:
the point is that a declaration mistake is an author's startup error.

## 12. A command that runs its own config names it, and liquifai reads its scopes (2026-10-15)

**Context.** `--scope` activates a scope of the app's own config. A command that hands a YAML of
its own choosing to another tool (a runner of steps) has no app config: `tool compile run2 --scope
onnx` activated `onnx` on nothing, printed nothing, and compiled without it. The only way through
was a passthrough setting (`--settings "[--scope, onnx]"`) that neither help nor completion knew.

**Decision.** `@app.command(config_files=provider)`: the command names the FILES it runs — the
provider takes nothing, or the positionals typed so far as `{name: word}` (`{}` when none is) —
and liquifai reads them (`config_scopes`: raw load, includes followed; bare scopes by name, keyed
ones as `KEY=VAL`). For such a command `_prepare` takes the typed `--scope` values before dimension
binding and host facts, refuses one any named file lacks (`UnknownScopeError`), binds them to the
command's `scopes` parameter like a positional, and activates nothing on the app's config. Help
reads the files for the words on the help line; completion caches their scopes under the slot
`--scope` per prefix of typed positionals (kind `scopes`; `{}` first), so `--scope <TAB>` answers
for the words typed before it.

Rejected: the command listing its scopes itself (a second copy of what the YAML says, which drifts
— a user ruling: liquifai reads the YAML); hiding the scopes a command's own words already choose
(the command would have to declare those, a declaration again — it refuses the clash itself); a
new flag beside `--scope` (two spellings of one idea).

**Consequences.**

- liquifai reads a config's bare scopes through `confluid.discover_boolean_scopes`: its confluid
  floor is the release that has it.
- The typed scopes never reach the app's own config for such a command; host facts still do.
- A provider that raises (an unknown word) skips the check: the command's own refusal names the
  word better than a missing file would.
- `CACHE_VERSION` 7: the tree carries `scope_completions` (`{cmd: {key, typed}}`; `typed` false
  for a provider that reads no words, cached once under `{}`).

**Example.**

```python
@app.command(positionals=["run"], config_files=lambda: [CONFIGS / "compile.yaml"])
def compile(run: str = "", scopes: Optional[List[str]] = None) -> None:
    subprocess.run(["tool", "run", "compile.yaml", *(["--scope", ",".join(scopes)] if scopes else [])])
```

**What you may change.** The help block's wording, the parameter's name (one constant,
`completion.tree.SCOPES_PARAM`). Do not let a `config_files=` command's typed scopes activate on
the app's config as well, and do not read the scopes anywhere but `config_scopes`.

**Amendment 2026-10-30 — removed (user choice).** `config_files=`, `config_scopes`, `UnknownScopeError`, the help
block and the `--scope <TAB>` slot are gone, unreleased. Its one user, a runner of steps, became workflow configs
run by the config runner, so every `--scope` is again a scope of the config on the command line, which confluid
refuses when no block declares it (confluid §1 amendment 2026-10-30). Its reader was also wrong in two cases:
reading the file raw, it refused a `scope_aliases:` name and a scope declared in a scope block's own include, both
of which confluid loads. `CACHE_VERSION` 12 drops `scope_completions`.

## 13. The second TAB lists the options grouped, drawn by the wrapper (2026-10-27)

**Context.** liquifai-complete always sent the global options first and the command's own after them, but bash's
readline sorts what it lists: `annotaide serve --<TAB><TAB>` printed one alphabetical grid, `--auto_port` beside
`--config`, and nothing said which options were the command's. Readline has no groups, no headers and no
descriptions; `compopt -o nosort` keeps the order but lays it out down columns, so the second group starts mid-column.

**Decision.** On the listing TAB (`COMP_TYPE` 63) at a list of options alone, the bash wrapper prints liquifai's
listing itself — `global options`, then `options of <app> <command>`, a row per option with its help, as
`report.show_global_options` and the `Args:` docstrings give it — redraws `${PS1@P}` and the line, and leaves
`COMPREPLY` empty with `compopt +o default`, so readline lists nothing and the line stays readline's. zsh gets the
same groups through its own listing (`compadd -V <group> -X <header> -l -d <rows>`, short spellings `-n`: completable,
unlisted). The wire carries it only to a wrapper that sets `LIQUIFAI_COMPLETE_WIRE=2`: a `\x1f<header>` line, then
`candidate<TAB>row`; a tab is read only after a header, so a value is never split. `LIQUIFAI_COMPLETION_LIST=plain`
(read on every TAB) gives today's output byte for byte. The engine's `complete_with_listing` returns the same
candidates as `complete_from_tree` plus the listing; the listing exists only where the candidates are options alone
and more than one.

Rejected: header entries inside readline's grid (`<global options>` as a display-only candidate, with `nosort`) —
the second group still starts mid-column and there is no room for help; `print-completions-horizontally` — a
setting of the user's readline, not liquifai's.

**Consequences.**

- bash draws its own grid instead whenever the drawing could be wrong: the cursor inside the line, a line wider
  than `COLUMNS`, a list taller than `LINES`, bash older than 4.4 (no `${PS1@P}`), `/dev/tty` not writable. Each is
  driven in a real terminal by `tests/test_completion_shells.py`.
- The redraw is the prompt's text: a prompt whose `PROMPT_COMMAND` changes it per line shows its last value.
- Only the listing TAB is drawn: the first TAB (`COMP_TYPE` 9), `show-all-if-ambiguous` (33) and `menu-complete`
  (37) stay readline's.
- `CACHE_VERSION` 9: the tree carries `option_docs` (`{cmd: [[path, --flag, help]]}`) and `option_shorts`.
- An installed script predating the listing keeps the old list until `--install-completion` runs again.

**Example.**

```python
candidates, listing = complete_with_listing(tree, ["my-app", "serve", "--b"], cword=2, width=100)
# listing == [("options of my-app serve", [("--background", "  -b, --background  run detached"), ...])]
print("\n".join(wire_lines(candidates, listing)))  # what liquifai-complete prints for a v2 wrapper
```

**What you may change.** The headers' wording (`engine.GLOBAL_HEADER`, the `options of` line), the row layout,
the limits that hand the list back to readline. Do not let readline list after liquifai has drawn (the stray
`--` line and a second prompt), and do not draw at a list that is not options alone.

**Amendment (2026-10-28): every candidate list, and the arguments' state.** The user's first try was
`annotaide <TAB><TAB>`: a bare prompt mixes command names, the default command's `<workspace>` and the options, and
the listing — options alone — handed it to readline's sorted grid. The listing now exists wherever more than one
candidate is offered but at an option's value, in the order the user chose: `commands of <app> <sub-app…>` (each
command's first docstring line, each sub-app's description), `arguments of <app> <command>`, `global options`,
`options of <app> <command>`. At the user's request the arguments group lists every positional — a typed one with
its value, one given as its flag said so, a missing one as `<name>` with its `Args:` help, the next one's values or a
script command's config files indented under it — and stays above the options, so the missing ones show after `--`
too. Such a line is no candidate: `("", row)` in the listing, `\x1e<row>` on the wire; zsh folds those lines into its
group's header (`compadd -X`, or `-x` for a group of notes alone). `CACHE_VERSION` 10 adds the node's
`description`, `command_docs` and `positional_docs`.

```console
$ my-app fetch alpha --<TAB><TAB>
arguments of my-app fetch
  name                          alpha
  <version>                     its version
global options
  …
```

**Amendment (2026-10-28): colour, defaults, the next argument.** The user asked for colour, chose the palette of
`--help` with the commands set apart in blue after seeing it on a dark and a light background, and asked for each
value option's default and a mark on the next argument. A row is built from pieces, each with a role
(`engine.Role`); `_paint` wraps a piece in its SGR code from `COLOURS` only when the listing is in colour, so the
padding stays plain, the width and the cut at `width - 1` are counted on the visible text, and the listing with the
codes removed equals the plain one (pinned). Colour is decided per TAB by `shells.completion_colour`:
`LIQUIFAI_COMPLETION_COLOR=always|never`, else `auto` — no `NO_COLOR` (no-color.org) and a `TERM` that is set and not
`dumb`; the wrapper's output goes to the terminal bash reads, so `TERM` is the terminal's. zsh prints the codes in
`compadd -d` rows and `-X` titles as they are (measured), so both shells get the same rows. A flag (a `bool`) shows
no `(False)` and an empty default nothing: they add noise, not information. `CACHE_VERSION` 11 adds the default to
each `option_docs` row.

```python
complete_with_listing(tree, ["my-app", "fetch", "alpha", "--"], cword=3, colour=True)
# arguments: "  \x1b[32mname\x1b[0m … \x1b[32malpha\x1b[0m", "\x1b[33m▸ \x1b[0m\x1b[33m<version>\x1b[0m …"
```

**Amendment (2026-10-28): the global options last; zsh's width.** The user corrected the order: the global options
come after the command's own (`commands`, `arguments`, `options of …`, `global options`) — the first request had
been read as an order. And zsh, measured, counts a row's colour codes as characters: a coloured row near the edge
made it write `\x1b[ \x08` and garble the line. Its wrapper now says `LIQUIFAI_COMPLETE_SHELL=zsh`, and the cut counts
the codes (`codes_count`), so a long row ends in `…` about twenty characters earlier in zsh; bash measures the visible
text and keeps the full width.

**Amendment (2026-10-30): a config's own settings first, with their help.** The user asked for the settings a
config's author put at the top of the file — `setup_datasets`, `catalog_csv`, the `quick` scope — to come first,
with help written as comments in the YAML. With a config on the line the listing adds `options of <config>` (the
top-level keys written in that file, in file order, the command's own parameters left out) and `scopes of <config>`
(its scope blocks, `-s <activation>`, rows that complete nothing) between the arguments and the command's options;
`--help` and `--docs` render the same blocks before the flowed table, and fold a list of objects into one row
(`--datasets`, its class's help) where the instance walk reported a field per item. The help is
`completion.config_help.read_config_help`: a key's comment (`confluid.document_notes`), else the docstring of the
parameter it feeds (`!ref:` or its name), read from source (`confluid.source_param_docs`) — importing the class took
2.7 s, the whole TAB now takes 0.3 s. The TAB still imports confluid only once a config is on the line.

```python
read_config_help(Path("catalog.yaml"), exclude=["runnable"]).focused[0]
# FocusedKey(path='setup_folders', help='The folders searched (below them too) …', value='[]')
```

**Amendment (2026-10-30, later): a group per `!class:` block, every parameter of its class.** The shortened flags
(`runnable.workers` → `--workers`) hid which block a flag belongs to, and a parameter the config never writes
(`overwrite`) was not offered at all. The user chose a group per block, titled `<path> (<Class>)`, the shallowest
first, then in document order (one of three shown: per block, one indented group, depth-sorted flat), and the
unwritten parameters too: `read_config_help` adds every constructor parameter of each block's class from its source
(`confluid.source_params` — still no import; the catalog TAB stays at 0.28 s), with the written value or the
literal default; a yes/no parameter shows none. `--help` splits its flowed table the same way, a table per object
titled by the keys that reach it and its class (`runnable.render (RenderViews)`), the "Applies to" column gone.

```python
read_config_help(Path("catalog.yaml")).blocks
# [('render_views', 'RenderViews'), ('runnable', 'BuildSignalStudioCatalog')]
```

**Amendment (2026-10-30, last): a parameter is listed once.** With every parameter of a block listed, the catalog
showed `--setup_datasets` with the config and `--datasets` with `runnable` — one setting under two names, since
`datasets: !ref:setup_datasets`. The user ruled that the listing, not the YAML, removes the second: a block parameter
a top-level key feeds — written as `!ref:<key>`, or not written by the block and named like a top-level key (which
is broadcast into it) — is neither a candidate nor a row of its block (`ConfigHelp.fed`); `--help` drops it from its
object's table by `(class, parameter)`. A parameter the block writes itself stays with the block.

```python
read_config_help(Path("catalog.yaml")).fed
# {('BuildSignalStudioCatalog', 'datasets'), ('RenderViews', 'modes'), …}
```

**Amendment (2026-10-30, scopes): an included file's scopes are the config's.** A config whose only scope sat in a
file it includes (`masks.yaml` over `_setups.yaml`'s `quick`) showed no `scopes of <config>` at all: the scopes
were read from the typed file only, like its focused keys. A scope activates for the whole document wherever it is
declared, so the user asked for every one: the file's own first, in file order, then each include's in the order
`confluid.load` reads them; a scope declared twice is one row, its help the file's comment, else the include's.
An included file's KEYS stay out of `options of <config>` — only scopes are gathered.

```python
read_config_help(Path("masks.yaml")).scopes
# [ConfigScope(activation='quick', help='A quick run: the first 5 folders of each dataset, 20 setups a folder.')]
```

**Amendment (2026-10-31, includes): `--help` lists what TAB lists.** On a config including another
(`render.yaml` over `pkg://other-project/config/render.yaml`), `--help` showed sixteen fewer settings than the TAB:
TAB offered every key of the document and filed the included file's under `options of <app> <command>`, while
`--help` printed the file's own keys and then only the objects the command's parameters reach — a top-level
`captures: !class:…` that a list item references (`formats: [!ref:captures]`, folded into one `--ops` row) had no
table, and the included keys none at all. The user chose to show them in both, under their own heading: an
included file's top-level keys the file itself does not write are `ConfigHelp.included`, a group per include
titled as the including file writes it (`confluid.locate.locate` reads the spelling and imports nothing; an include it
cannot name shows the file's path), placed after the scopes in both listings; a key two includes write is listed
with the first. A `!class:` block no table of the walk lists — the walk reaches neither it nor a parameter that
references it (`ConfigHelp.references`) — gets a `--help` table of its own after the walk's, from what the config
says of it (`ConfigHelp.types`, `values`, `docs`), as TAB lists its group. The user also chose to drop from TAB
the keys `--help` never showed: the object a script command's config binds (`runnable: Any`, the tree's
`object_params`, v13) and a marker parameter holding a block (`runnable.stream`) — a typed value would replace the
object; its parameters stay. Left as they were (user choice): `--recordings.formats` (help) beside `--formats`
(TAB), and the values shown being the file's, not the line's (`--version 1.3` still shows `latest`).

```python
read_config_help(Path("render.yaml"), exclude=["runnable"]).included[0].source
# 'pkg://other-project/config/render.yaml'
```

**Amendment (2026-10-31): `--scope <TAB>` completes those scopes.** The listing showed `-s quick` as a row that
completes nothing, while `recordstream run masks.yaml -s <TAB>` offered nothing: `--scope`'s `value_kind="scope"`
had no reader since `@command(config_files=...)` went (tree v12), so the engine's value-flag guard answered `[]`
before the walk had found the config. `grammar.SCOPE_VALUE_FLAGS` is derived from the table like the path and shell
sets; the engine answers it after the walk, from `read_config_scopes` — the scopes alone, the same list and order
`read_config_help` gives, without reading the keys or any class's docs — filtered by the typed prefix, the scopes an
earlier `--scope` names left out, the list's next item after a comma. No config, or one that cannot be read, offers
nothing. The document's `scope_aliases:` follow its scopes, in the order the raw document merges them (an include's
before the file's own: `include:` comes first), each helped `Alias of <its scopes>.` — confluid accepts an alias
wherever a scope name goes (§1 amendment 2026-10-30), so `--scope fast` is as typeable as `--scope quick`.

**Second step (same day): `--scope=NAME` activates the scope, and completes.** `parse_globals` read a value flag
only as the NEXT token, so `--scope=quick` fell through to the overrides as the key `scope` — the run went on with
no scope and no warning (`size = 1` where `--scope quick` gave `2`) — and `-s=quick` was an unrecognised token. The
user chose to accept the spelling rather than refuse it: `--scope=NAME` / `-s=NAME` is `--scope NAME`, comma lists
included, and `--scope=` with no name is refused like `--dump-config=`. Completion keeps the flag in front
(`--scope=quick`; bash, which splits at `=`, gets `quick`).

**Third step (same day): every value flag the parser reads takes `=`.** `--level=DEBUG` became the config key
`level`, `--config=run.yaml` the key `config`, the same silent miss. The user asked for the spelling on all of them:
`parse_globals` reads `--flag=VALUE` for every `takes_value` spec it consumes (`config_path`, `scopes`, the three
levels, `log_dir`, `save_config`), through the same `_store` as `--flag VALUE`; `--flag=` alone is refused, naming
the spec's metavar (`--level= gives no LEVEL`). The completion flags (`--install-completion`, `--show-completion`)
are read by their own short-circuit and keep the next-token spelling. Completion reads `--config=PATH` as the config
on the line and offers `--config=<files>` (`--log-dir=`, `--save-config=` too).

```python
flags = parse_globals(tokenize(["--level=DEBUG", "-c=a.yaml"]))
flags.log_overrides, flags.config_path
# ({'log_level': 'DEBUG'}, PosixPath('a.yaml'))
```

```python
complete_from_tree(tree, ["recordstream", "run", "masks.yaml", "-s", "q"], 4)
# ['quick']
complete_from_tree(tree, ["recordstream", "run", "masks.yaml", "--scope=q"], 3)
# ['--scope=quick']
parse_globals(tokenize(["--scope=quick", "-s=task=a"])).scopes
# ['quick', 'task=a']
```

**Fourth step (2026-11-03): a config that starts other runs lists their options, and its knobs in full.** A workflow
config (`steps: [RunConfig(config: a.yaml), …]`) showed only its own options: `--show_progress`, a parameter of the
processor each run builds, reached no run and appeared nowhere, because the runs are separate processes started
from steps inside a list that `_walk_keys` never walks. Two changes, both on the one reader:

* *The runs.* A package registers a class whose parameter names a config under the `liquifai.config_refs`
  entry-point group (`<module>.<Class>.<parameter>`, the `liquifai.values` shape; liquifai names no consumer).
  `config_refs.referenced_configs` walks the document's blocks (lists included) for such a class and resolves each
  file as `confluid.resolve_config_path` does (`pkg://…` or the run folder's path); `read_config_help` reads each in
  turn and unions their options as `ConfigHelp.runs`, bare as typed, each once, `[n of m runs]` when not every run
  has it. The keys the config lists itself (its keys, its command's options, a parameter a key feeds, a bare
  parameter name of its blocks) are its own and not repeated. A run that cannot be read lists nothing; the files
  being read are carried (`_reading`) so a run naming the workflow again stops there. Cost, measured on a four-run
  workflow: the installed distributions' entry points are scanned ONCE per process (`config_refs.reference_names`,
  `lru_cache`; the scan opens 2 900 metadata files, 43 ms) — scanned for each run it was 0.21 s of a 0.31 s read —
  and the runs then add 48 ms to a keys-only read and 159 ms to the listing's; a cold TAB went from 1.0–1.2 s to
  0.5–0.7 s. A cache of the runs' options by file stamp was weighed and not built: their values depend on the
  environment (`${env:DATA_ROOT}`), the scopes and the class sources as much as on the files, so a stamp of the
  files would serve a stale list. What the runs have in common is shared for ONE call only (`config_help._Shared`:
  a class's parameters and docs read from its source, a file's notes), so nothing outlives the TAB that read it and
  an edit between two TABs is seen; and naming the includes asks `confluid.locate` for the includes alone
  (`kinds=("include",)`), where it also found the source line of every `!class:` of every file (0.1 s of the
  listing). Measured: the runs add 25 ms to a keys-only read and 45 ms to the listing's; a cold TAB takes 0.4–0.7 s.
* *The knobs.* The top-level `standardize: {only: [], workers: auto}` beside `only: !ref:standardize.only` is a group
  of knobs, not one setting: `confluid.KeyNote.children` carries the keys under a plain mapping with their own
  comments and the parameters they feed, and the group is a knob group when some parameter reads it through `!ref:`.
  Each key is listed under its full name, and TAB no longer shortens `standardize.workers` to `--workers`, which
  bare is a key a class parameter takes (the old shortening offered a flag that did not do what its row said).
  A mapping nothing reads (`Class:` blocks, a scope's settings) stays one row.

What a typed key reaches is not liquifai's: the listing says what the runs accept, the command says what it does with
a key it does not use. `overrides.unused_overrides` splits the verdict `warn_unused_overrides` gave from the warning,
so `recordstream run` hands the unused keys of a workflow to its steps (`recordstream/docs/architecture.md` §32).

## 14. The resolved configuration is written by the run itself — `--dump-config`, `--save-config` (2026-10-30)

**Context.** A config sets a few keys; the run uses many more — every constructor default, the values its includes
and scopes supply, the top-level keys broadcast into classes, the command-line keys. Nothing showed that whole set
before a run, and `--dump-config` typed anyway became the config key `dump_config: true` while the command ran.

**Decision.** Two global flags (user choice 2026-10-30, of: dump and stop / dump and run / both as two flags).
`--dump-config` prints the resolved configuration and stops; `--dump-config=PATH` writes it to `PATH` instead (the
`=` form only, so the walk never takes a positional for its path). `--save-config PATH` writes it and runs the
command. Both write the text of `dump.resolved_config_text`, made after the overrides (phase 5b,
`LiquifyApp._write_resolved_config`): the document is built as DI builds a node (`confluid.load(document,
context=document)`), without `solidify()`, and dumped with `confluid.dump(..., qualified=True)` — each class by its
importable path, every declared parameter written or defaulted. The `platform:` block is dropped when it holds only
the detected host facts. The text is the same whatever the command's `flow_mode`: a manual command (a config runner)
builds its objects itself, so liquifai builds its own copy to dump.

Rejected: dumping the command's DI kwargs (a manual command's are unbuilt markers, and a reload loses the top-level
keys a run broadcasts); `--dump-config PATH` with a space (the path is indistinguishable from a positional or a
stray override); writing the file from the command (each app would repeat it).

**Consequences.**

- A config runner builds its objects twice under `--save-config` — once to dump, once to run. Constructors only
  store values (the lazy-initialization rule), so that is cheap; a class that breaks the rule pays it twice.
- A dump that stops warns about a command-line key that reached nothing, as the run would; `--save-config` leaves
  that to the run, so it is said once.
- A deferred slot (`_partial_: true`) is built later, by the run; it is dumped with its defaults too
  (`confluid.dump(..., defaults=True)`, amendment 2026-10-30), a parameter without a default left out.
- A parameter DI builds from its type annotation alone, with no key in the document, is not in the file.
- Without a config file both flags are refused (`ConfigNotFoundError`): there is nothing to resolve.

**Example.**

```console
$ my-app run.yaml --lr 0.05 --dump-config
epochs: 3
runnable:
  _target_: mypkg.Trainer
  optimizer:
    _target_: mypkg.Optimizer
    lr: 0.05
    momentum: 0.9
    nesterov: false
  epochs: 3
  seed: 0
lr: 0.05
```

**What you may change.** The flags' help wording; where the written-file line is logged. Do not make the text depend
on the command (it is the document's), do not solidify while dumping, and do not let either flag reach the config.

## 15. A command adds keys to its configuration — `config_keys=` (2026-10-30)

**Context.** `--dump-config` writes the configuration after the command line (§14), but a command may force a
setting in its body: a trainer's `evaluate` verb sets `runnable.task = "test"` on the built object, so the dump
showed the file's `task: fit`. Writing the key on the command line instead (`--runnable.task test`) is right only
where the runnable takes a `task`; on one that does not, it is an undeclared attribute, warned about on every run.

**Decision.** `script_command(config_keys=fn)` (user choice 2026-10-30, of: this / the consumer reading the config
itself first / leave it documented). `_apply_command_keys` runs after `_apply_overrides` and before
`_write_resolved_config`: it calls `fn` with the loaded document — the one the run builds, scopes resolved, so the
function sees the class `--framework` picks — and merges the returned keys through `overrides.apply_overrides`.
The function decides where a key belongs (`confluid.accepts_key`), so no key lands where nothing takes it.

Rejected: the consumer loading the config before liquifai (a second load, and a second scope resolution that can
drift from this one); appending the keys to the typed ones (they would be judged by the unused-override warning,
which is about what the user typed).

**Consequences.**

- An added key wins over the same key typed: it is merged after them.
- A `${…}` placeholder already resolved does not see an added key — the document is not resolved again.
- A consumer using it needs a liquifai that has it: its floor rises with the release.

**Example.**

```python
@app.script_command(name="evaluate", config_keys=lambda doc: {"runnable.task": "test"})
def evaluate(runnable: Any = None) -> None: ...
```

**What you may change.** The function's signature may grow a second, optional argument (the typed positionals) if a
command needs them. Do not merge the keys before the typed ones, and do not report them as typed keys.

## 16. A config key's value completes from a provider its class's package registers (2026-10-31)

**Context.** A config key that names a dataset (`dataset=<TAB>`) completed nothing: completion knew the keys a config
holds (§13) but no value of one. The values belong to the class the key feeds — only its package knows which datasets
exist — and TAB may not import that class (the fast path reads caches, §2).

**Decision.** A package registers `provider(settings) -> Iterable[str]` for one parameter of one of its classes under
the `liquifai.values` entry-point group, named by the parameter's dotted path (`mypkg.sources.Catalog.name`). With a
config on the line, `completion.config_values` finds the `!class:` blocks the key feeds — by name (broadcast), through
`!ref:`, or by dotted path — and reads the cache of each block's provider for its other settings (the line's, else
the file's, else the class's source defaults, all as text). A missing or old cache detaches the same
`--refresh-completion-value` a dependent positional uses; `tree.refresh_one` runs the provider (`config_values.provide`)
and writes a dependent cache keyed by the settings. bash replaces only what follows a word's last `=`
(`$COMP_WORDBREAKS`), so `_fast_complete` gives it that tail (`shells.bash_word_tail`); zsh and fish get the word.

Rejected: a class attribute naming the provider (TAB would have to import the class or parse its source for it); a
provider keyed by the config key (the same class read by two configs under two keys would need two registrations);
keying the cache on the settings the provider reads (TAB cannot know them without importing it, so every setting of
the block is the key).

**Consequences.**

- An entry point is found with the standard library alone, about 45 ms in a large environment, and only at a value
  slot with a config on the line.
- A cache is per combination of the block's settings: a changed setting the provider ignores still asks again once.
- `--refresh-completions` cannot fill these caches: it reads no config.
- The scopes typed on the line (`-s`, `--scope`, `=` spellings, comma lists) are applied to the document first: a
  key a scope gives another meaning (`folder`: a dataset's folder, or with `-s folder` the folder read) completes
  for the one typed. A scope the config does not declare completes nothing, as the run refuses it.
- bash now inserts only the value after `key=` for every candidate holding the word's `=` — `--scope KEY=VAL`'s too.

**Example.**

```toml
[project.entry-points."liquifai.values"]
"mypkg.sources.Catalog.name" = "mypkg.sources:catalog_names"
```

`my-app run run.yaml kind=huge name=<TAB>` → `name=huge-one name=huge-two`, `catalog_names` having been called with
`{"kind": "huge", ...}` in the background.

**What you may change.** The settings a provider gets may grow (a parameter the line names in another spelling); the
lookup may cache the entry points in a file if 45 ms shows. Do not run a provider on the TAB itself, and do not make a
key with no provider complete differently from before.

## 17. A config key holding text takes a typed value as text (2026-10-31)

**Context.** `run render.yaml --version "1.3"` failed: `MelodyDatasetFiles` takes `version: str`, but the shell drops
the quotes, and an override value is read as YAML, so `1.3` arrived as a float. `--version 1.10` arrived as `1.1` —
another version, which a class converting numbers back to text would have read silently. The verbatim rule (a command
parameter declared `str` keeps the typed text) did not apply: `version` is a key of the config, which carries no type.

**Decision.** A top-level key whose value in the loaded document is a string is declared text by that value:
`overrides.text_config_keys(config_data)` joins `str_param_names` in the verbatim set `_apply_overrides` passes to
`parse_override_args`. Only the top level counts, the keys a bare flag names; a dotted key keeps YAML typing.

Rejected: converting a number back to text in the class (`1.10` → `'1.1'`, lossy); stripping a pair of quotes typed
inside the shell's (`"'1.3'"`), a new value spelling the verbatim rule forbids; reading the type of the class
parameter the key feeds (the key may feed several classes, and the classes are built after the overrides).

**Consequences.**

- On a key the config holds as text, the command line cannot give a number, a list or `null`: `--version null` is
  `'null'`, `--exclude "[a, b]"` the text `'[a, b]'`.
- `--version "'1.3'"` is now `"'1.3'"`, quotes included.
- A key held as text only in a scope not activated keeps YAML typing.

**Example.**

```yaml
version: latest
source: !class:mypkg.Source {}
```

`my-app run cfg.yaml --version 1.10` → `Source(version='1.10')`; `--limit 30` on `limit: 20` stays the int `30`.

**What you may change.** The set may come from somewhere that knows more (a declared type of the key). Do not add a
second spelling for text, and do not reach into nested keys without a rule for which object a dotted key addresses.

## 18. A parameter's declared type decides how its flag is read (2026-10-30)

**Context.** `--key` alone meant `True` and `--key word` gave `key` the word, whatever the command declared. Three
things followed: `--dry-run name=x` set `dry_run='name=x'` although completion already offered no value slot after a
bool flag; `--name` alone (or `--name --dry-run`) set `name=True` on a `str` parameter and the command ran; and a
parameter typed `Literal["text", "json"]` took `xml` and failed somewhere inside the command.

**Decision.** Three checks, all read from the command's signature and all approved by the user on 2026-10-30.

- *A switch.* A bare key the command declares `bool` or `Optional[bool]` (`overrides.bool_param_names`) takes the
  next word only when that word reads as a yes/no value — `true`/`false`/`yes`/`no`/`on`/`off`, `0`/`1` — else it is
  `True` and the word is read on its own. The parser then agrees with completion's `signature_bool_flags`.
- *A valued option.* A bare key naming a parameter with any other declared type (`overrides.valued_param_names`)
  given without a value raises `MissingOptionValueError`, named by the command's path.
- *A closed set.* A parameter typed `Literal`, `Optional[Literal]` or a union of `Literal`s, inside `Annotated` too
  (`core.choice_params`), given a value outside the set raises `InvalidChoiceError` from `_check_choices`. It runs
  after DI, beside the missing-argument check, so a value from a config key of the parameter's name is judged like a
  typed one.

Rejected: validating every annotation (liquifai is not a type checker, and the config engine owns the types of what
it builds); coercing the word to the declared type (a per-type table the verbatim rule of record 17 already refuses).

**Consequences.**

- Dotted keys, config keys, and a parameter that is unannotated or `Any` keep `--key value` and the implicit `True`.
- The choice match is type-exact: `True` is not `1`. An Optional's `None` is accepted and never listed in the
  message — nobody types it. A positional is named `<name>`, an option `--name`.
- A union with an open member (`Union[int, Literal["auto"]]`) has no closed set and is not judged.

**Example.**

```python
@app.command()
def show(name: str = "", dry_run: bool = False, plan_format: Literal["text", "json"] = "text") -> None: ...
```

`my-app show --dry-run name=x` → `dry_run=True, name='x'`; `my-app show --name` → `Error: my-app show: --name needs a
value …`; `my-app show --plan_format xml` → `Error: my-app show: --plan_format must be one of text, json; got 'xml'`.

**What you may change.** The messages' wording; the yes/no words, in the one place that reads them
(`overrides._takes_the_word`). Do not grow the choice check into type validation, and do not let the parser and
completion disagree on which flags open a value slot.

## 19. The `Error:` line is the message escaped, on one line (2026-11-28)

**Context.** `run()` turns a `LiquifaiError` or a `ConfluidError` into one `Error: …` line and exit code 1. The
message is text liquifai did not write — a path, a pip hint, a config value — printed through Rich. Rich reads
`[...]` as a style tag, so `pip install 'myapp[extra]'` printed as `pip install 'myapp'`: a wrong instruction. And
off a terminal Rich wraps at 80 columns and cuts a word longer than the room left, so a long path broke inside its
name and could not be copied.

**Decision.** The message goes through `rich.markup.escape`, the `Error:` prefix keeps its style, and the line is
printed with `soft_wrap=True`: Rich never inserts a line break into it. The same escape applies to every text an
app's author wrote that help renders — the description, a docstring, each table cell, the command index — where
`[epochs=1]` otherwise vanished as a style tag.

**Consequences.**

- A terminal wraps a long line itself, at its own width; a pipe or a log file gets the line whole.
- An author cannot style their own help text with Rich markup: it is shown as written.

**Example.**

```python
console.print(f"[red]Error:[/red] {escape(str(exc))}", soft_wrap=True)
```

**What you may change.** The prefix's style. Do not print an exception's text or an author's text unescaped, and do
not hard-wrap the error line.

## 20. The MCP server base is here, behind an extra (`liquifai.mcp`, 2026-12-04)

**Context.** A server that offers tools over MCP needs the same two corrections whatever its tools do: advertised
schemas a strict function-calling client accepts, and no announced resources or prompts it does not have. The
class that makes them was kept as a copy in each package that runs such a server, and a change of the SDK had to be
made in every copy.

**Decision.** `LLMSafeMCPServer` lives in `liquifai/mcp.py`. It is the SDK's `MCPServer` with `list_tools` passing
each advertised schema through `confluid.sanitize_schema`, and with the request handlers of resources and prompts
removed — by the method name each request type declares, so the tuple of types is the one list. The SDK is the
extra `liquifai[mcp]` (`mcp>=2.0`), never a dependency: `import liquifai` does not reach the module.

**Consequences.** A package with tools to serve depends on `liquifai[mcp]` and holds no copy. The module touches a
private attribute of the SDK (`_lowlevel_server._request_handlers`), which has no public removal call; a new major
version of the SDK is checked here once. Not here: tools, a transport, or a choice of which running program a tool
talks to. Pins: `tests/test_mcp.py`.
