# Architecture Decisions

Why liquifai is shaped the way it is. Each record answers one "why does this exist?" question in the form
**Context → Decision → Consequences → Example → What you may change**, and states the decision as it stands.
Number 7 is unused.

This file is design *rationale*. How to USE a mechanism belongs in the topic guides
([commands & DI](commands-and-di.md), [CLI overrides](cli-overrides.md), [global flags](global-flags.md),
[host facts](host-facts.md), [error handling](error-handling.md), [shell completion](shell-completion.md),
[MCP server](mcp-server.md)); the pages about the CLI each have a runnable twin in `examples/`. The records here
carry short inline examples instead, because they illustrate a decision rather than a workflow.

---

## 1. A hand-rolled parser instead of Click or Typer

**Context.** Click and Typer parse arguments, generate `--help` and ship shell completion; adopting one would
delete a large amount of code here. Three requirements do not fit a conventional parser's model:

1. **Config promotion** — the token after a `script_command` is a YAML path, resolved through a config-file search
   (`./`, `./config/`, XDG dirs), and it is *optional*: the same command runs from CLI overrides and defaults alone.
2. **An open-ended override vocabulary** — `--trainer.lr 0.1`, `key=value`, `+key`, `~key` are not declared
   parameters. They address arbitrary nodes of a config tree the parser has never seen, so there is no fixed option
   set to validate against. Click's `ignore_unknown_options` allows unknown tokens but gives no help or completion
   for them; liquifai derives both from the loaded YAML plus the command's own signature.
3. **Signature-driven DI** — a command's parameters are typed with `@configurable` classes that the framework
   constructs. The signature is a dependency contract, not a list of CLI options; the two overlap only partly.

**Decision.** Own the parsing. Depend on nothing but `rich`, `loggair` and `confluid`.

**Consequences.**

- Everything a conventional parser gives free is ours to build: the global-flag table
  ([`grammar.py`](../liquifai/grammar.py)), the walk ([`walk.py`](../liquifai/walk.py)), help rendering
  ([`report.py`](../liquifai/report.py)) and shell completion (`completion/`, the largest part of the library).
- Conveniences a parser would have supplied are absent unless deliberately added: there is no arity (`nargs`), no
  `--flag` / `--no-flag` pair (the polarity forms `--flag+` / `--flag-` cover it) and no per-type coercion table
  (records 17 and 18 say what a declared type does decide).
- Every token rule is ours to keep consistent, which is why `grammar.py` is the single source of the global flags
  and why records 3 and 4 exist.

**Example.** The shape no declarative parser expresses — an optional promoted config, then arbitrary
tree-addressing overrides against it:

```bash
myapp train experiment.yaml --trainer.lr 0.05 ~callbacks.early_stop +tag=v2
myapp train --trainer.lr 0.05          # same command, no config file at all
```

**What you may change.** The decision is reversible in principle: the three requirements compose as a
`click.Command` subclass with `ignore_unknown_options=True`. Revisit it if the maintenance cost of the parser plus
completion outgrows the cost of adapting to a dependency's opinions. Do not revisit it piecemeal — a half-migrated
parser is worse than either end state.

---

## 2. Shell completion runs out of process, off a JSON cache

**Context.** A liquifai app can be expensive to import — an ML CLI pulls in torch and a plugin stack, often
seconds. Completion must feel instant. The conventional approach (the shell re-invokes the app with a magic
environment variable) pays the app's full import cost on every TAB.

**Decision.** Split completion into two processes with a file between them.

- The **app process** snapshots its static command tree to `~/.cache/liquifai/<app>.json` on every `--help`, after
  every successful run and on `--refresh-completions` ([`completion/tree.py`](../liquifai/completion/tree.py)).
- The **`liquifai-complete` binary** is what the shell calls. It reads that JSON and computes candidates
  ([`completion/engine.py`](../liquifai/completion/engine.py)). It never imports the app.
- A value that needs user code (a dataset name list) is never computed on the TAB: a provider runs only in a
  refresh, its result is a value cache, and a missing or stale cache makes the fast path detach a refresh
  (`cache._spawn_throttled`) and answer from what it has.

**Consequences.**

- Every module under `liquifai/completion/` stays **stdlib-only at import time**. Anything importing confluid,
  loggair or rich on that path re-imposes the cost the split removed. That is why the Rich-using flag interception
  lives in the top-level `completion_cli.py`, outside the package.
- Completion can be **stale**: a command added after the last run is invisible; the next `--help` or run rewrites
  the cache. Accepted.
- Completion sees a *snapshot*, not the app, so anything it needs is serialized into the tree at snapshot time
  (collapsed flags, bool-typed flags, declared positionals, provider specs). A completion feature usually means a
  new tree field and a bump of `completion.tree.CACHE_VERSION`.
- A TAB can start a background process. User ruling: accepted as long as `LIQUIFAI_NO_LAZY_COMPLETE=1` disables it.

**Example.** The two halves and the file between them:

```python
# app process (on --help / after a successful run)
from liquifai.completion import write_cache
write_cache(app)                    # -> ~/.cache/liquifai/myapp.json

# liquifai-complete (what the shell calls; stdlib only)
from liquifai.completion import complete_from_tree, read_cache
complete_from_tree(read_cache("myapp"), words, cword)
```

**What you may change.** The cache format is versioned: bump `CACHE_VERSION` and a stale cache is rewritten rather
than misread. What you may NOT change is the stdlib-only rule for the fast path (`_fast_complete.py`,
`completion/**`, `walk.py`, `grammar.py`, `exceptions.py`). `tests/test_fast_path_imports.py` runs
`liquifai-complete`'s entry point in a clean interpreter, for a command, a flag, a cached positional value and a
missing cache, and fails naming any module outside the standard library it loaded — one `import rich` in
`completion/engine.py` fails it with `assert ['rich'] == []`.

---

## 3. One argv walk, two data shapes

**Context.** Dispatch and completion must agree on what a command line means: which sub-app it descended into,
which command it matched, whether the next token was that command's promoted config, and which tokens are
positionals. Dispatch reads live `LiquifyApp` objects; completion reads the serialized tree (record 2) and cannot
touch the app. Two independent descents drifted: dispatch resolved a promoted config through confluid's search
tiers and completion tested `Path("demo.yaml").exists()` in the CWD, so with a `./config/demo.yaml` layout
`myapp run demo` loaded the file while TAB never offered that YAML's override keys.

**Decision.**

- One walk, [`walk.walk_invocation`](../liquifai/walk.py), over a `Nav` protocol. Each side supplies a small
  adapter: `router._AppNav` reads a live app, `engine._TreeNav` reads a tree dict. Where the two genuinely differ —
  resolving the promoted config — the difference is an injected callback, not a forked loop.
- The promoted config is resolved once, by `confluid.resolve_config_path`. A token that resolves to no file is left
  to the positional and override parsers (it may be a positional or a `key=value`), unless it plainly NAMES a
  config file (`walk.names_a_config`: a `.yaml` / `.yml` suffix, or a `pkg://` reference): then `_prepare` refuses
  it with `Configuration file not found: <token>` before anything runs (user ruling). Left to the parsers,
  `my-app run missing.yaml` warned about an unrecognised token and ran the command on no config at all.

**Consequences.**

- A routing rule is written once. Adding one (sub-app aliases, a new stop condition) applies to both sides.
- The one legitimate difference is explicit and narrow: dispatch resolves the config eagerly through confluid;
  completion defers, because resolving means importing confluid on the hot path. Completion resolves later, in the
  branch that parses the YAML anyway.
- `Invocation.remaining_tokens` carries `Token`s rather than strings, so later phases can still tell an option from
  a post-`--` literal.
- The default command is one more `Nav` question (`default_command()`), so `app w.yaml` binds the positional for
  dispatch AND hints it for TAB from the same branch. No token equals the command's name in that case, so the walk
  reports where the arguments start (`Walk.args_index`) instead of letting completion search the line for the name.
- A bare word (`demo`, which gains `.yaml` only when that file exists) keeps falling through: nothing says it was
  meant as a file. A `pkg://` reference goes to confluid as text and never through `Path`, which would collapse
  its `//`.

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

```console
$ my-app run missing.yaml
Error: Configuration file not found: missing.yaml
```

**What you may change.** Add `Nav` implementations freely (a dry-run explainer, a docs generator). Do NOT
re-implement the descent inline "just for this one case" — that is how the drift started; `tests/test_walk.py` pins
that both adapters answer identically. A new place to look for a config is added to confluid's resolver, never as a
second `.exists()` chain here (`tests/test_missing_config.py`, `tests/test_config_search_paths.py`).

---

## 4. Settability is confluid's question, never re-derived here

**Context.** Applying `--lr 0.1` means answering "may this key set this attribute on this class?". confluid
answers it for YAML: the accept list covers constructor parameters, settable properties, `__init__`-body slots and
`**kwargs` targets, with two opt-outs on top (`@configurable(broadcast=False)` for a class, `NoBroadcast[T]` for a
parameter). A local accept list in liquifai was close, and each divergence was a silent bug:

| Case | confluid | a local copy |
|---|---|---|
| `**kwargs` constructor | accepts everything | accepted only the literal name `kw` |
| `__init__`-body slot (`self.optimizer = …`) | reachable | invisible |
| `@configurable(broadcast=False)` | bare keys blocked | **ignored** |
| `NoBroadcast[T]` parameter | that slot blocked | **ignored** |

So a class that declared "no bare key may land on me" still took CLI overrides: `lr: 0.9` in YAML was refused while
`--lr 0.9` went straight through.

**Decision.** liquifai asks confluid whether a key may land, hands the key over the channel confluid would use, and
leaves which value wins to confluid's one precedence rule: document order, last spec wins, no specificity tiers.

1. **Asking.** No local accept list. The two CLI forms map onto confluid's predicates
   (`overrides.merge_overrides_into_fluids`):

   | CLI form | Addressing | Predicate |
   |---|---|---|
   | `--<name>.<key> v` | addressed at the instance named `<name>` | `accepts_key` |
   | `--<key> v` | bare, broadcasts to every matching node | `accepts_any_key`, then `accepts_broadcast` |

2. **Delivering.** A target with no accept list (`**kwargs`) answers `accepts_any_key` and is SKIPPED: the key is
   already merged into the document, so confluid's own broadcast delivers it, as a post-init attribute — what a
   top-level YAML key gets. A class that *declares* the key receives it in `Fluid.kwargs`, as a constructor
   argument. Written into `Fluid.kwargs` unconditionally, every bare override reached somebody else's constructor,
   because for such a target `accepts_broadcast` says yes to every key of the document: `--run_name x` reached a
   metric's constructor, which raised `Unexpected keyword arguments` far from the config, and a dataset loader,
   where nothing raised and it silently became part of a cache key.
3. **Winning: flags behave as keys appended to the end of the document, in the order typed.**
   `overrides._move_cli_keys_last` re-seats every override key's top-level head — bare and dotted-expanded alike —
   at the end of the mapping, in typed order; a head mentioned twice seats at its last mention. The merge alone
   does not give that: `deep_merge` replaces a key the document already declares *in place*, so `--run_name
   from_cli` on a file whose line 1 is `run_name:` lost to a `run_name:` addressed later at a node, with no
   warning; and `expand_dotted_keys` folds `--Trainer.lr 0.1` into an existing `Trainer:` block at the block's
   position, where a later bare `lr: 0.9` beat it.
4. **A class-name block is not hoisted by DI.** DI resolves a `@configurable` parameter from a block of the
   document: the class-name key, then the parameter-name key, then the whole document; an empty or null block means
   "defaults" (`di.py`, `hoist_block`). `Trainer: {lr: 0.5}` is confluid's own addressed-block spelling, read out
   of the context document at its position; copied into the synthesized marker's kwargs it has no position, and a
   value with no position cannot lose. Measured on `{lr: 0.1, Trainer: {lr: 0.5}}` with `--lr 0.9`: hoisted `0.5`,
   left in place `0.9`. The other two selections are copied, because neither has a spelling confluid recognises: a
   parameter-name block matches by class name or instance `name:`, and a synthesized marker has neither.
5. **A flag reaches the document's `${…}` placeholders.** With flags given, the raw document read at load time
   (`LiquifyContext.raw_document`, the host facts merged in) is resolved AGAIN with the bound positionals and then
   the flags appended as its last lines, in the order typed (`LiquifyApp._resolved_with_lines`); `apply_overrides`
   then runs on the result. Merged only into the already-resolved document, a flag reached a `!ref:` (resolved
   later) but no `${…}` inside a string. Measured on a config whose folder is `output_dir: …/${run.name}`:
   `--scope smoke run.name=zz` logged the run as `zz` and wrote it into `…/smoke/`.

Rejected: catching the constructor's `ValueError`, parsing the offending keys out of its message and retrying
without them (it only catches libraries that validate, it couples liquifai to every library's error wording, and it
re-runs a constructor that may have had side effects); a CLI *tier* that outranks document order (the specificity
ladder confluid deliberately does not have; "why did my knob not take?" would stop being answerable from the
document alone); moving only the BARE keys last (every bare flag then sat after every dotted one, so `--lr 0.2
--Trainer.lr 0.1` gave `Trainer.lr = 0.2` in both flag orders).

**Consequences.**

- A broadcast opt-out declared in code holds whichever front-end delivers the key. An addressed override still
  reaches an opted-out class: the opt-out gates cascades, not settability.
- A Fluid whose target class cannot be resolved (a `!class:` naming a module not importable yet) has no accept list
  to consult, so it falls back to "the key is already in the YAML": a deferred marker stays overridable.
- Flag order arbitrates where flags overlap: last typed wins, the shell convention.
- Re-seating a block the document already holds drags its unrelated keys' precedence with it: `--Trainer.lr 0.1`
  moves the whole `Trainer:` block last, so its `layers: 8` beats a bare `layers: 4` written after it. Accepted:
  leaving such a block in place keeps the silent loss. Both directions are pinned in the seating tests of
  `tests/test_override_broadcast.py`.
- A dotted override that edits a plain mapping (`--run.name pilot`) has no position contest; the edit happens before
  the re-seat.
- A bare key written *after* a class-name block reaches the injected instance; one written *above* it loses to the
  block. Both are pinned (`tests/test_di_block_resolution.py`): a fix that made the bare key always win would be a
  specificity tier by another name.
- The config is resolved twice when flags are given (milliseconds). A document not read from a file, or not a
  mapping, is left as it is.
- Order-*independence* (the longest pattern wins whatever the flag order) is not expressible by seating. If it is
  ever wanted, it is a confluid-side override channel, not a cleverer seat order.

**Example.**

```python
@configurable(broadcast=False)
class Pinned:
    def __init__(self, lr: float = 0.1) -> None: ...

confluid.accepts_key(Pinned, "lr")        # True  -> `--pinned.lr 0.9` applies
confluid.accepts_broadcast(Pinned, "lr")  # False -> `--lr 0.9` skips it
```

```yaml
Trainer:            # line 1
  layers: 8
t: {_target_: Trainer}
lr: 0.9             # last line
run: {name: base}
output_dir: /runs/${run.name}
```

```bash
myapp run c.yaml --Trainer.lr 0.1                 # Trainer.lr = 0.1: the block is re-seated after `lr: 0.9`
myapp run c.yaml --lr 0.2 --Trainer.lr 0.1        # 0.1; with the two flags swapped, 0.2
myapp run c.yaml run.name=pilot                   # output_dir = /runs/pilot
```

**What you may change.** Add override *forms* (a spelling, an addressing mode), each classified as addressed or
bare and routed to the matching predicate; how the second resolve is done. Never a local accept list, never a read
of a `__confluid_*__` marker (a new gate belongs in confluid, next to the ones it joins), never a change to the
relative order of the CLI keys, never a merge that keeps a flag from the placeholders. Two narrowings are open work
(`TASKS.md`): dropping the bare-key `Fluid.kwargs` write entirely, which makes the re-seat the only thing that lets
a CLI key win (its pin `test_flat_override_beats_a_key_the_document_already_declares` is load-bearing), and giving
the synthesized marker a `name:` so the two remaining hoists go. Pins: `tests/test_override_broadcast.py`,
`tests/test_override_interpolation.py`, `examples/overrides_app.py`.

---

## 5. Positionals bind as top-level config keys

**Context.** `myapp download foo 1.0` must reach a handler declared as
`def download(name: str = "", version: str = "")`. The handler's parameters are resolved by DI from the config
tree, not by a parser binding argv to a signature — so a positional has to become config before DI runs.

**Decision.** Write each consumed positional into the top level of the config under its declared name, before the
overrides are applied.

**Consequences.**

- Binding is verbatim strings. `1.0` stays `"1.0"`, never the float `1.0` — a version, a run id or a zero-padded
  index survives intact. A handler that wants another type coerces in its body.
- A positional lands in the namespace a bare YAML key would, so it **broadcasts** by confluid's rules:
  `positionals=["threshold"]` reaches every configurable in the graph that accepts `threshold`, not only the
  handler parameter. Usually what a single-purpose command wants; surprising if the name is generic. Prefer
  specific names (`dataset_name` over `name`).
- The bind happens *before* the overrides, so an explicit `--name foo` wins over the positional slot, and the three
  spellings interoperate: `download foo`, `download name=foo`, `download --name foo`.
- The declared positional is not advertised as a `--flag` by help or completion (the spelling still parses): a
  required argument should read as required.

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

**What you may change.** Binding into a *nested* namespace (per command rather than top-level) would remove the
broadcast side effect, at the cost of the flat-config ergonomics existing configs rely on. It is a breaking change
to every app with positionals, not a refinement.

---

## 6. `liquifai.bridge` sits outside the version contract

**Context.** [`liquifai/bridge/`](../liquifai/bridge/) turns a Python SDK client's methods into liquifai
operations declaratively. Its spec vocabulary (`P`, `expose`, policies, adapters) was designed against one
consumer's SDK; a second consumer is likely to reshape it. Shipping it as ordinary public API would freeze a design
validated once.

**Decision.** Keep the code in this repository (user ruling: the bridge stays), exclude it from the version
contract, and make that exclusion explicit in three places: the module warning, the `__provisional__` /
`__extra__` markers, and a `liquifai[bridge]` extra a consumer declares.

**Consequences.**

- The subpackage is absent from the top-level exports, so `import liquifai` never reaches it and no one depends on
  it by accident (`tests/test_bridge_group.py::test_bridge_is_not_reachable_from_the_top_level_package`).
- The extra carries no requirements — the subpackage needs nothing beyond liquifai's own core. It is a *contract
  marker*: a consumer writing `liquifai[bridge]` records in its own metadata that it depends on an unstable
  surface, and a future real dependency lands there invisibly.
- A pip extra cannot make a dependency-free subpackage absent from the wheel. This is a declared boundary, not an
  enforced one; the enforcement that exists is the top-level export exclusion.
- Breaking changes here need no deprecation cycle in the 0.x line.
- An SDK's own dialect (pagination, wire shapes, result envelopes) stays out of it: it goes in a policy or an
  adapter the consumer registers on its `SdkBridge` (record 11).

**Example.**

```toml
# a consumer's pyproject.toml
dependencies = ["liquifai[bridge]>=0.1.0"]
```

```python
import liquifai.bridge as bridge
assert bridge.__provisional__ is True    # machine-readable form of the warning
```

**What you may change.** When a second consumer arrives, revisit: either stabilise the vocabulary against both and
fold it into the main contract, or move it to its own distribution. Do not re-export it from the top level — that
is the one step that would quietly make it public.

---

## 8. Host facts reach a config as a scope AND as an injected key

**Context.** Configs need the machine they run on. Two positions want that fact and neither substitutes for the
other: a *block* that applies only on one OS (`!scope:os=darwin`, overriding whole keys), and a *value* read inline
(`logdir: /runs/${platform.os}`). Scope activation is a load input; interpolation reads the document. There is no
single place to put a fact that serves both.

**Decision.** Detect `os` and `device` once per run ([`host.py`](../liquifai/host.py)) and publish each one twice:

- **as scope activations**, PREPENDED to the activation list, so anything the user typed is later and wins
  confluid's last-write-wins map;
- **as one injected document key**, `platform: {os, device}`, merged UNDER the raw document before the
  interpolation pass, so `${platform.os}` resolves through confluid's ordinary config-key path and the author's own
  keys win per key.

Both come from the same effective value, so `--scope device=cpu` moves the block that fires *and* what
`${platform.device}` reads.

The activation is ADVISORY. confluid raises for a value a declared dimension does not carry (`No scope block
matches os='darwin'`), which is the typo guard a typed `--scope` must keep — but a detected fact is not a typo, and
a Mac must not fail on a document whose only `os` block names linux. So the detected copy is filtered against the
document's declared values (`host.auto_scopes`); a value the user typed is not.

Rejected: environment variables for the value half. confluid resolves a bare `${NAME}` through `os.getenv`, so
exporting `os=darwin` would make `${os}` work, but the variables leak into every child process, and on Windows
Python upper-cases environment keys, so setting `os` clobbers the system `%OS%`. Rejected too: `--os` / `--device`
as implicit dimension flags. Measured: adding one `!scope:device=…` block to a document changed `--device cpu` from
reaching `Trainer(device=...)` to reaching nothing. They stay ordinary config overrides.

**Consequences.**

- Every loaded document gains one top-level key, visible in a logged config. An app must not use `platform` as a
  top-level key for something else (a non-mapping one is left alone, with a warning).
- The dotted spelling is mandatory: `${platform.os}` works and a bare `${os}` cannot, because confluid dispatches a
  placeholder on its name shape.
- Torch is consulted only when installed, and not at all for a dimension the caller forced: `--scope device=cpu`
  skips the import.
- Known limit: the filter reads positive declarations only, so a dimension with both a positive block and a
  `!notscope:` twin drops the detected value and leaves the negation active. The alternative was a second dimension
  walker here, and two walkers over the same node kinds drift.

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

**What you may change.** The detectors, and the value set `device` may answer. What must NOT change: the detected
activations stay PREPENDED (appended, a detected fact would beat a typed one), the injected namespace stays merged
UNDER the document, the filter applies to the detected copy ONLY (filtering a typed value deletes confluid's typo
guard), and no environment variable is set or read. Pins: `tests/test_host.py`.

---

## 9. A log flag the user did not type is forwarded UNSET

**Context.** liquifai owns four log flags — `--level`, `--console-level`, `--file-level`, `--log-dir` — and
configures the logging engine once, in `_bootstrap`, before the config file is read. The engine resolves every
setting through its own four layers (`argument > LOGGAIR_* environment variable > loggair.yaml / pyproject / XDG >
built-in default`) and returns on the first layer that holds a value. An argument is layer one, so ANY value
liquifai passes ends the search — including one liquifai invented because the user typed nothing. Passing the
literals `"INFO"` and `"DEBUG"`, copies of the engine's own defaults, left a bare run correct while
`LOGGAIR_CONSOLE_LEVEL` and every `console_level:` config key were dead on arrival.

**Decision.** Forward `None` for every log setting no CLI flag named. liquifai contributes the flag layer and
nothing else; the engine resolves the rest. The defaults are never spelled out here: a default restated in a second
place is a default that drifts.

**Consequences.**

- The observable order is `flag > environment variable > config file > default`.
- liquifai does not rank the environment against the config file, and must not: deferring means taking the engine's
  order whole. Re-ranking those two layers is a change to the engine, for every setting at once.
- `--debug` raises the console to `DEBUG`, because it IS a typed flag. It yields to `--console-level`, which is
  more specific.
- A new layer in the engine needs no change here.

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

**What you may change.** Which flags exist, and how they fold into one another — `--console-level` beating
`--level` is liquifai's call, made inside the flag layer. What must NOT change: an unset flag stays `None`. Never
read a `LOGGAIR_*` variable here to forward its value as an argument: it type-checks, it passes every end-to-end
test, and it re-creates the bug when the engine grows a layer liquifai does not mirror.
`tests/test_log_levels.py::test_no_level_literal_reaches_loggair_when_no_flag_is_given` pins the mechanism directly
for that reason.

---

## 10. An operation is registered once and wrapped for each front-end

**Context.** The same function often needs two callers: a person at a shell and an LLM calling a tool. A CLI
handler prints; a tool must return data. Writing each surface by hand means two parameter lists, two sets of
defaults and two docstrings for one behaviour, and they drift: a parameter added to the CLI never reaches the tool
schema, or the reverse.

**Decision.** A pure operation is a function that returns a JSON-serializable dict, registered once with
`@app.operation()`. Each front-end gets a thin wrapper around that one function:

- `build_commands()` wraps it as a CLI command. The wrapper asks the CLI context factory for the injected argument
  (`conn`), calls the operation, and hands the dict to the presenter.
- `make_mcp_tools()` wraps it as an MCP tool. The MCP context factory's own parameters are prepended to the tool's
  parameters, and a failure is returned in-band as `{"error": …}`, so one tool cannot break a session.

Both wrappers get their signature from the same two helpers in `introspection.py`: `split_context_param` removes
the injected `conn` parameter, and `graft_signature` stamps the wrapper's `__signature__` and `__annotations__`.
`@app.command()` stays the decorator for hand-written CLI handlers only; it takes no `presentation`, so an
operation has exactly one registration path.

**Consequences.**

- A parameter added to an operation appears everywhere at once: as a CLI flag, in `--help` and completion, and in
  the MCP JSON schema. A parameter without a default becomes a CLI positional.
- The injected connection is never a caller-visible parameter. A CLI call configures it through the CLI context
  factory, which typically reads `liquifai.get_context()` (so a `--dry_run` override reaches it); an MCP call
  configures it through the MCP factory's parameters.
- The connection is passed BY NAME (`introspection.CONTEXT_PARAM`, `conn`), and only to an operation that declares
  it. Passed positionally it went to whatever the first parameter was: `def pkg_version(name: str)` came back
  `{'error': "pkg_version() got multiple values for argument 'name'"}`. An operation without `conn` gets no factory
  call, and its tool advertises none of the factory's parameters.
- An MCP tool's advertised parameters are all keyword-only, factory parameters first. A tool is only called by
  keyword, and with positional-or-keyword parameters a factory's defaulted `server="PROD"` ahead of an operation's
  required `name` is an invalid signature, which failed `make_mcp_tools` for the whole app. A name both sides
  declare is refused with a `CommandDefinitionError`: a tool can take each name only once.
- The factory runs inside the tool's `try`: a connection that cannot be built is a tool failure like any other.
- The schemas are generated from live annotation objects, so `tools.py` and `bridge/` do not use
  `from __future__ import annotations`: string annotations would reach the schema generator unevaluated.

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

**What you may change.** You may add a front-end (another wrapper over `_operations`), a presentation, or
operation metadata. Build any new wrapper's signature with `split_context_param` and `graft_signature`, never by
hand — a third copy of that surgery reopens the drift this record prevents — and do not give `@app.command()` a
second way to register an operation. Pins: `tests/test_operation_command.py`.

---

## 11. A bridge policy names the `@expose` settings it reads

**Context.** `@expose(**options)` takes any keyword, so a consumer policy can define settings the generic bridge
knows nothing about (a list policy's `client_filter=`). The same openness swallowed mistakes:
`@expose(verb="info", colums=…, presentaton="fields")` produced a working operation that printed a bare status line
instead of a table, and `client_filter=` on an operation routed to the `call` policy did nothing. No layer could
tell a policy's setting from a typo, because nothing said which settings exist.

**Decision.** The reader declares them. A policy carries `options: FrozenSet[str]`, the extra settings it reads
from `ExposeSpec.options`; the built-in `call` and `items` policies read none, and a policy without the attribute
reads none. When a group is decorated, any extra setting the routed policy does not name raises
`CommandDefinitionError`, naming the `@expose`'s file and line, the unknown key with the closest core or declared
setting, and what the policy reads. A wrapping policy declares its own settings plus its inner policy's.

**Consequences.**

- A typo fails when the consumer's module is imported, not as a wrong-looking result in use.
- The engine still never learns what a setting means; it only checks the name against the policy's own
  declaration, so an SDK's dialect stays out of the bridge (record 6).
- Adding a setting to a policy is two edits: read it in `build`, name it in `options`.

**Example.**

```python
class MyListPolicy:
    options = frozenset({"client_filter", "extras"})

    def build(self, spec, ctx):
        client_filter = spec.options.get("client_filter", "")
        ...
```

**What you may change.** Any policy's `options` set, and the wording of the refusal. Do not make an undeclared
policy accept every setting again, and do not move the check to call time: a declaration mistake is an author's
startup error. Pins: `tests/test_bridge_group.py::test_a_misspelled_expose_setting_is_refused_at_decoration` and
the tests after it.

---

## 12. Withdrawn: a command naming the config files whose scopes it takes (`config_files=`)

**Context.** `--scope` activates a scope of the config on the command line. A command that handed a YAML of its own
choosing to another tool had no such config: its `--scope onnx` activated nothing, printed nothing, and the run went
on without it. `@app.command(config_files=provider)` let such a command name the files it runs, and liquifai read
their scopes for the check, the help and `--scope <TAB>`.

**Decision.** The mechanism is withdrawn (user choice): no `config_files=`, no check of a typed scope in liquifai, no
scope error class of liquifai's. Two reasons:

- Its one user became a config run by a config runner, so every `--scope` is a scope of the config on the line.
- Its reader was wrong in two cases: reading the file raw, it refused a `scope_aliases:` name and a scope declared
  in a scope block's own include, both of which confluid loads.

What holds instead: a typed bare `--scope NAME` no block declares is refused by confluid's `load()` (`ScopeError`),
which `run()` prints as one `Error:` line — never by a check of liquifai's (user ruling). `--scope <TAB>` reads the
scopes of the config on the line (record 13).

**Consequences.**

- A keyed `--scope KEY=VAL` of a dimension no block declares stays inert.
- A bare scope (`!scope:NAME`) gets no implicit `--NAME` flag, for record 8's reason; an unused bare `--NAME` that
  names one warns with `--scope NAME` (`overrides._bare_scopes`, the file read raw only on that path;
  `tests/test_unused_override_scope_hint.py`).

**Example.**

```console
$ my-app run masks.yaml --scope quik
Error: No scope block declares 'quik' (the scopes of masks.yaml: deep, quick, quick2, task=a)
```

**What you may change.** Nothing here decides the wording: it is confluid's. Do not add a scope check to
liquifai; a config that cannot be checked by confluid's load is the case to bring to confluid.
Pins: `tests/test_undeclared_scope.py`.

---

## 13. The second TAB lists the candidates grouped, drawn by the wrapper

**Context.** `liquifai-complete` sent its candidates in a meaningful order, but bash's readline sorts what it
lists: `my-app serve --<TAB><TAB>` printed one alphabetical grid, `--auto_port` beside `--config`, and nothing said
which options were the command's, which the config's and which global. Readline has no groups, no headers and no
descriptions; `compopt -o nosort` keeps the order but lays it out down columns, so a second group starts
mid-column. How the listing is used is [shell completion](shell-completion.md).

**Decision.**

1. **The wrapper draws.** On the listing TAB (`COMP_TYPE` 63) with more than one candidate, the bash wrapper prints
   liquifai's listing itself, redraws `${PS1@P}` and the line, and leaves `COMPREPLY` empty with `compopt +o
   default`, so readline lists nothing and the line stays readline's. zsh gets the same groups through its own
   listing (`compadd -V <group> -X <header> -l -d <rows>`; short spellings `-n`: completable, unlisted).
2. **The wire.** The listing reaches only a wrapper that sets `LIQUIFAI_COMPLETE_WIRE=2`: a `\x1f<header>` line,
   then `candidate<TAB>row` lines; a tab is read only after a header, so a value is never split. A line that is no
   candidate (an argument already typed, a scope) is `("", row)` in the listing and `\x1e<row>` on the wire; zsh
   folds such lines into its group's header. `LIQUIFAI_COMPLETION_LIST=plain` (read on every TAB) keeps the plain
   output byte for byte. `engine.complete_with_listing` returns the candidates `complete_from_tree` returns plus
   the listing, which exists wherever more than one candidate is offered, except at an option's value.
3. **The groups, in the order the user chose:** `commands of <app> <sub-app…>` (each command's first docstring
   line), `arguments of <app> <command>`, the config's groups (point 5), `options of <app> <command>`, a group per
   `!class:` block, and `global options` LAST. The arguments group lists EVERY positional — a typed one with its
   value, one given as its flag said so, a missing one as `<name>` with its `Args:` help, the next one marked, with
   its values or a script command's config files under it — and stays above the options, so the missing ones show
   after `--` too (user request).
4. **Rows.** A row is built from pieces, each with a role (`engine.Role`); `_paint` wraps a piece in its SGR code
   from `engine.COLOURS` only when the listing is in colour, so the padding stays plain, the width and the cut at
   `width - 1` are counted on the visible text, and the coloured listing with its codes removed equals the plain
   one. The palette is `--help`'s with the commands set apart in blue (user choice, seen on a dark and a light
   background). Colour is decided per TAB by `shells.completion_colour`: `LIQUIFAI_COMPLETION_COLOR=always|never`,
   else no `NO_COLOR` and a `TERM` that is set and not `dumb`. A value option shows its default; a flag shows no
   `(False)` and an empty default nothing: they add noise, not information.
5. **A config's part has ONE reader, `completion.config_help.read_config_help`, for TAB and `--help`** (user
   ruling: `--help` lists what TAB lists). With a config on the line it gives:
   - `options of <config>`: the top-level keys written in that file, in file order, the command's own parameters
     left out. A key's help is its comment in the YAML (`confluid.document_notes`), else the docstring of the
     parameter it feeds, read from source (`confluid.source_param_docs`). A class is never imported on the TAB
     path: measured on one config, importing the class took 2.7 s, the whole TAB reading sources 0.3 s.
   - `scopes of <config>`: every scope of the document — the file's own in file order, then each include's in the
     order `confluid.load` reads them, one row for a scope declared twice. A scope activates for the whole document
     wherever it is declared. The rows complete nothing; `--scope <TAB>` does (point 6).
   - `options of <include>`: an included file's top-level keys the file itself does not write
     (`ConfigHelp.included`), a group per include titled as the including file writes it (`confluid.locate.locate`,
     which imports nothing); a key two includes write is listed with the first.
   - a group per `!class:` block, titled `<path> (<Class>)`, the shallowest first, then in document order, holding
     every constructor parameter of the block's class read from source (`confluid.source_params`), with the written
     value or the literal default (user choice among: a group per block, one indented group, a depth-sorted flat
     list). Shortened flags (`runnable.workers` → `--workers`) hid which block a flag belongs to, and a parameter
     the config never writes was not offered at all.
   - **each setting once** (user ruling: the listing, not the YAML, removes the second): a block parameter a
     top-level key feeds — written as `!ref:<key>`, or not written by the block and named like a top-level key,
     which is broadcast into it — is that key's row only (`ConfigHelp.fed`). A key holding an object is no
     candidate, only its parameters are: a typed value would replace the object. That covers the object a script
     command's config binds (`runnable: Any`, the tree's `object_params`) and a marker parameter holding a block.
   - **knobs in full:** a top-level mapping some parameter reads through `!ref:` (`standardize: {only: [],
     workers: auto}` beside `only: !ref:standardize.only`) is a group of knobs (`confluid.KeyNote.children`), each
     typed under its full name. Shortened, `--workers` is a key a class parameter takes: a flag that did not do
     what its row said. A mapping nothing reads stays one row.
   - **the runs a config starts:** a package registers a class parameter that names a config under the
     `liquifai.config_refs` entry-point group (`<module>.<Class>.<parameter>`). `config_refs.referenced_configs`
     walks the document's blocks, lists included, resolves each file as `confluid.resolve_config_path` does, and
     `read_config_help` unions the runs' options as `ConfigHelp.runs`: bare as typed, each once, `[n of m runs]`
     when not every run has it. A key the config lists itself is not repeated; a run that cannot be read lists
     nothing; a run naming the config again stops there (`_reading`). Without this, a parameter of the object each
     run builds appeared nowhere, the runs being separate processes started from steps inside a list.
6. **`--scope <TAB>`** (`grammar.SCOPE_VALUE_FLAGS`, derived from the flag table) is answered after the walk has
   found the config, from `config_help.read_config_scopes`: the scopes point 5 lists, then the document's
   `scope_aliases:` (each helped `Alias of <its scopes>.`), filtered by the typed prefix, one an earlier `--scope`
   names left out, the list's next item after a comma. No config, or one that cannot be read, offers nothing.
7. **Every value flag `parse_globals` consumes takes `--flag=VALUE`** (user request), through the same
   `flags._store` as `--flag VALUE`; `--flag=` alone is refused, naming the spec's metavar (`--level= gives no
   LEVEL`). Read only as the next token, `--scope=quick` fell through to the overrides as the key `scope`: the run
   went on with no scope and no warning. The completion flags (`--install-completion`, `--show-completion`) are
   read by their own short-circuit and keep the next-token spelling. Completion reads `--config=PATH` as the config
   on the line and keeps the flag in front of a candidate (`--scope=quick`; bash, which splits at `=`, gets
   `quick`).

Rejected: header entries inside readline's grid (a display-only candidate, with `nosort`) — the second group still
starts mid-column and there is no room for help; `print-completions-horizontally` — a setting of the user's
readline, not liquifai's; a cache of the runs' options by file stamp — their values depend on the environment
(`${env:…}`), the scopes and the class sources as much as on the files, so a stamp of the files would serve a stale
list.

**Consequences.**

- bash hands the list back to readline whenever its own drawing could be wrong: the cursor inside the line, a line
  wider than `COLUMNS`, a list taller than `LINES`, bash older than 4.4 (no `${PS1@P}`), `/dev/tty` not writable.
  Each is driven in a real terminal by `tests/test_completion_shells.py`.
- The redraw is the prompt's text: a prompt whose `PROMPT_COMMAND` changes it per line shows its last value.
- Only the listing TAB is drawn: the first TAB (`COMP_TYPE` 9), `show-all-if-ambiguous` (33) and `menu-complete`
  (37) stay readline's.
- zsh counts a row's colour codes as characters: a coloured row near the edge made it garble the line. Its wrapper
  sets `LIQUIFAI_COMPLETE_SHELL=zsh` and the cut counts the codes (`codes_count`), so a long row ends in `…` about
  twenty characters earlier in zsh; bash measures the visible text and keeps the full width.
- The tree carries what the listing shows without the app: the node's `description`, `command_docs`,
  `positional_docs`, `option_docs` (path, flag, help, default), `option_shorts`, `object_params`. A new field bumps
  `CACHE_VERSION` (record 2).
- An installed wrapper script keeps its behaviour; `--install-completion` run again replaces it.
- The TAB imports confluid only once a config is on the line. The installed distributions' entry points are scanned
  ONCE per process (`config_refs.reference_names`, `lru_cache`): measured on a four-run config, the scan opened
  2 900 metadata files in 43 ms, and scanned per run it was 0.21 s of a 0.31 s read. What the runs have in common
  (a class's parameters and docs, a file's notes) is shared for ONE call only (`config_help._Shared`), so an edit
  between two TABs is seen. Measured with both: the runs add 25 ms to a keys-only read and 45 ms to the listing's;
  a cold TAB takes 0.4–0.7 s.
- `--help` renders the same blocks before its tables, a table per object titled by the keys that reach it and its
  class. A `!class:` block the instance walk does not reach gets a table of its own from what the config says of
  it (`ConfigHelp.references`, `types`, `values`, `docs`).
- Left as they are (user choice): `--help` spells a nested key in full where TAB offers the short flag, and the
  values shown are the file's, not the line's (`--version 1.3` still shows `latest`).
- What a typed key reaches is not liquifai's to decide: the listing says what the runs accept, the command says
  what it does with a key it does not use. `overrides.unused_overrides` gives the verdict apart from the warning
  (`warn_unused_overrides`), so a command can hand the unused keys to the runs it starts.

**Example.**

```console
$ my-app fetch alpha --<TAB><TAB>
arguments of my-app fetch
  name                          alpha
▸ <version>                     its version
options of my-app fetch
  …
global options
  …
```

```python
candidates, listing = complete_with_listing(tree, ["my-app", "serve", "--b"], cword=2, width=100)
print("\n".join(wire_lines(candidates, listing)))  # what liquifai-complete prints for a v2 wrapper

found = read_config_help(Path("catalog.yaml"), exclude=["runnable"])
found.focused[0]   # FocusedKey(path='folders', help='The folders searched (below them too) …', value='[]')
found.scopes       # [ConfigScope(activation='quick', help='A quick run: the first 5 folders.')]
found.blocks       # [('render', 'RenderViews'), ('runnable', 'BuildCatalog')]
found.fed          # {('BuildCatalog', 'folders'), …}: listed once, as the key `folders`

parse_globals(tokenize(["--scope=quick", "-s=task=a", "--level=DEBUG"])).scopes   # ['quick', 'task=a']
complete_from_tree(tree, ["my-app", "run", "masks.yaml", "--scope=q"], 3)         # ['--scope=quick']
```

**What you may change.** The headers' wording (`engine.GLOBAL_HEADER`, the `… of` lines), the row layout, the
palette's codes, the limits that hand the list back to readline. Do not let readline list after liquifai has drawn
(a stray `--` line and a second prompt), do not draw at an option's value, do not add a second reader of a config
for `--help`, do not import a class or run a provider on the TAB, and do not move the global options above the
command's. Pins: `tests/test_completion_listing.py`, `tests/test_completion_shells.py`,
`tests/test_config_help.py`, `tests/test_config_help_runs.py`, `tests/test_scope_completion.py`,
`tests/test_value_flag_equals.py`.

---

## 14. The resolved configuration is written by the run itself — `--dump-config`, `--save-config`

**Context.** A config sets a few keys; the run uses many more — every constructor default, the values its includes
and scopes supply, the top-level keys broadcast into classes, the command-line keys. Nothing showed that whole set
before a run, and a `--dump-config` typed anyway became the config key `dump_config: true` while the command ran.

**Decision.** Two global flags (user choice, of: dump and stop / dump and run / both as two flags).
`--dump-config` prints the resolved configuration and stops; `--dump-config=PATH` writes it to `PATH` instead (the
`=` form only, so the walk never takes a positional for its path). `--save-config PATH` writes it and runs the
command. Both write the text of `dump.resolved_config_text`, made after the overrides and the command's own keys
(`LiquifyApp._write_resolved_config`; record 15): the document is built as DI builds a node
(`confluid.load(document, context=document, solidify=False)`) and dumped with `confluid.dump(..., qualified=True,
defaults=True)` — each class by its importable path, every declared parameter written or defaulted. The
`platform:` block (record 8) is dropped when it holds only the detected host facts: a file carrying it would pin
this machine's facts wherever it runs. The text is the same whatever the command's `flow_mode`: a manual command (a
config runner) builds its objects itself, so liquifai builds its own copy to dump.

Rejected: dumping the command's DI kwargs (a manual command's are unbuilt markers, and a reload loses the top-level
keys a run broadcasts); `--dump-config PATH` with a space (the path is indistinguishable from a positional or a
stray override); writing the file from the command (each app would repeat it).

**Consequences.**

- A config runner builds its objects twice under `--save-config` — once to dump, once to run. Constructors only
  store values (the lazy-initialization rule), so that is cheap; a class that breaks the rule pays it twice.
- A dump that stops warns about a command-line key that reached nothing, as the run would; `--save-config` leaves
  that to the run, so it is said once.
- A deferred slot (`_partial_: true`) is built later, by the run; it is dumped with its defaults too, a parameter
  without a default left out.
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
Pins: `tests/test_dump_config.py`.

---

## 15. A command adds keys to its configuration — `config_keys=`

**Context.** `--dump-config` writes the configuration after the command line (record 14), but a command may force a
setting in its body: a trainer's `evaluate` verb sets `runnable.task = "test"` on the built object, so the dump
showed the file's `task: fit`. Writing the key on the command line instead (`--runnable.task test`) is right only
where the runnable takes a `task`; on one that does not, it is an undeclared attribute, warned about on every run.

**Decision.** `script_command(config_keys=fn)` (user choice, of: this / the consumer reading the config itself
first / leave it documented). `_apply_command_keys` runs after `_apply_overrides` and before
`_write_resolved_config`: it calls `fn` with the loaded document — the one the run builds, scopes resolved, so the
function sees the class a scope picks — and merges the returned keys through `overrides.apply_overrides`. The
function decides where a key belongs (`confluid.accepts_key`), so no key lands where nothing takes it.

Rejected: the consumer loading the config before liquifai (a second load, and a second scope resolution that can
drift from this one); appending the keys to the typed ones (they would be judged by the unused-override warning,
which is about what the user typed).

**Consequences.**

- An added key wins over the same key typed: it is merged after them.
- A `${…}` placeholder already resolved does not see an added key — the document is not resolved again (unlike a
  typed key, record 4).
- Without a config file the function is not called. A non-callable is refused at decoration, a result that is no
  mapping at run time (`CommandDefinitionError`).

**Example.**

```python
@app.script_command(name="evaluate", config_keys=lambda doc: {"runnable.task": "test"})
def evaluate(runnable: Any = None) -> None: ...
```

**What you may change.** The function's signature may grow a second, optional argument (the typed positionals) if a
command needs them. Do not merge the keys before the typed ones, and do not report them as typed keys. Pins:
`tests/test_command_config_keys.py`, `examples/config_keys_app.py`.

---

## 16. A config key's value completes from a provider its class's package registers

**Context.** A config key that names a dataset (`dataset=<TAB>`) completed nothing: completion knew the keys a
config holds (record 13) but no value of one. The values belong to the class the key feeds — only its package knows
which datasets exist — and TAB may not import that class (the fast path reads caches, record 2).

**Decision.** A package registers `provider(settings) -> Iterable[str]` for one parameter of one of its classes
under the `liquifai.values` entry-point group, named by the parameter's dotted path (`mypkg.sources.Catalog.name`).
With a config on the line, `completion.config_values` finds the `!class:` blocks the key feeds — by name
(broadcast), through `!ref:`, or by dotted path — and reads the cache of each block's provider for its other
settings (the line's, else the file's, else the class's source defaults, all as text). A missing or old cache
detaches the same `--refresh-completion-value` a dependent positional uses; `tree.refresh_one` runs the provider
(`config_values.provide`) and writes a dependent cache keyed by the settings. bash replaces only what follows a
word's last `=` (`$COMP_WORDBREAKS`), so `_fast_complete` gives it that tail (`shells.bash_word_tail`); zsh and
fish get the word.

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
- bash inserts only the value after `key=` for every candidate holding the word's `=` — `--scope KEY=VAL`'s too.

**Example.**

```toml
[project.entry-points."liquifai.values"]
"mypkg.sources.Catalog.name" = "mypkg.sources:catalog_names"
```

`my-app run run.yaml kind=huge name=<TAB>` → `name=huge-one name=huge-two`, `catalog_names` having been called with
`{"kind": "huge", ...}` in the background.

**What you may change.** The settings a provider gets may grow (a parameter the line names in another spelling); the
lookup may cache the entry points in a file if 45 ms shows. Do not run a provider on the TAB itself, and do not make
a key with no provider complete differently from one without the mechanism. Pins:
`tests/test_config_value_completion.py`.

---

## 17. A config key holding text takes a typed value as text

**Context.** `run render.yaml --version "1.3"` failed: the class the key feeds takes `version: str`, but the shell
drops the quotes, and an override value is read as YAML, so `1.3` arrived as a float. `--version 1.10` arrived as
`1.1` — another version, which a class converting numbers back to text would have read silently. The verbatim rule
(a command parameter declared `str` keeps the typed text) did not apply: `version` is a key of the config, which
carries no type.

**Decision.** A top-level key whose value in the loaded document is a string is declared text by that value:
`overrides.text_config_keys(config_data)` joins `str_param_names` in the verbatim set `_apply_overrides` passes to
`parse_override_args`. Only the top level counts, the keys a bare flag names; a dotted key keeps YAML typing
(`confluid.parse_value`).

Rejected: converting a number back to text in the class (`1.10` → `'1.1'`, lossy); stripping a pair of quotes typed
inside the shell's (`"'1.3'"`), a new value spelling the verbatim rule forbids (user ruling: no quote stripping);
reading the type of the class parameter the key feeds (the key may feed several classes, and the classes are built
after the overrides).

**Consequences.**

- On a key the config holds as text, the command line cannot give a number, a list or `null`: `--version null` is
  `'null'`, `--exclude "[a, b]"` the text `'[a, b]'`.
- `--version "'1.3'"` is `"'1.3'"`, quotes included.
- A key held as text only in a scope not activated keeps YAML typing.

**Example.**

```yaml
version: latest
source: !class:mypkg.Source {}
```

`my-app run cfg.yaml --version 1.10` → `Source(version='1.10')`; `--limit 30` on `limit: 20` stays the int `30`.

**What you may change.** The set may come from somewhere that knows more (a declared type of the key). Do not add a
second spelling for text, and do not reach into nested keys without a rule for which object a dotted key addresses.
Pins: `tests/test_override_str_verbatim.py`.

---

## 18. A parameter's declared type decides how its flag is read

**Context.** `--key` alone meant `True` and `--key word` gave `key` the word, whatever the command declared. Three
things followed: `--dry-run name=x` set `dry_run='name=x'` although completion offered no value slot after a bool
flag; `--name` alone (or `--name --dry-run`) set `name=True` on a `str` parameter and the command ran; and a
parameter typed `Literal["text", "json"]` took `xml` and failed somewhere inside the command.

**Decision.** Three checks, all read from the command's signature (user ruling).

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
it builds); coercing the word to the declared type (a per-type table, which record 17's verbatim rule refuses).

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
completion disagree on which flags open a value slot. Pins: `tests/test_bool_flag_values.py`,
`tests/test_option_values.py`, `tests/test_choice_values.py`.

---

## 19. The `Error:` line is the message escaped, on one line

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
not hard-wrap the error line. Pins: `tests/test_failure_contract.py`,
`tests/test_command_scopes.py::test_help_text_keeps_square_brackets`.

---

## 20. The MCP server base is here, behind an extra (`liquifai.mcp`)

**Context.** A server that offers tools over MCP needs the same two corrections whatever its tools do: advertised
schemas a strict function-calling client accepts, and no announced resources or prompts it does not have. Kept as a
copy in each package that runs such a server, the class needs every change of the SDK made in every copy.

**Decision.** `LLMSafeMCPServer` lives in [`liquifai/mcp.py`](../liquifai/mcp.py). It is the SDK's `MCPServer` with
`list_tools` passing each advertised schema through `confluid.sanitize_schema`, and with the request handlers of
resources and prompts removed — by the method name each request type declares, so the tuple of types
(`_UNIMPLEMENTED_REQUESTS`) is the one list. The SDK is the extra `liquifai[mcp]` (`mcp>=2.0`), never a dependency:
`import liquifai` does not reach the module. Usage is [MCP server](mcp-server.md).

**Consequences.**

- A package with tools to serve depends on `liquifai[mcp]` and holds no copy.
- Only the ADVERTISED schema is rewritten: a call is still validated against the original argument model.
- The module touches a private attribute of the SDK (`_lowlevel_server._request_handlers`), which has no public
  removal call; a new major version of the SDK is checked here once.

**Example.**

```python
from liquifai.mcp import LLMSafeMCPServer

server = LLMSafeMCPServer("demo", instructions="What the client tells its model about this server.")

@server.tool()
def tune(settings: Settings) -> Dict[str, Any]:     # a pydantic model: advertised without `$ref` / `anyOf`
    return {"level": settings.level}
```

**What you may change.** The request types removed, when the SDK adds one a tools-only server does not implement.
Not here: tools, a transport, or a choice of which running program a tool talks to; and never an import of the
module from `liquifai/__init__.py`. Pins: `tests/test_mcp.py`.
