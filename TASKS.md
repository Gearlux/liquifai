# liquifai — backlog

Open work for this project. Cross-project work lives in the workspace root `TASKS.md`. A finished entry is deleted;
git history is the record.

## Completion

- [ ] **The completion engine re-counts positionals instead of using the walk's.** `completion/engine.py`
  (`_typed_positionals`, the positional-hint block of `complete_from_tree`) counts from `parsed[args_index:]`, so a
  promoted config token is counted as a positional (`app train demo.yaml <TAB>` hints `<beta>` while `<alpha>` is
  unfilled) and a prior positional given as its flag breaks the dependent lookup (`--name ds1` yields a `<version>`
  placeholder where `ds1` yields values). Done: both cases complete as the positional spelling does, from
  `walk.positional_values`, with tests for a script command that has positionals.
- [ ] **The engine restates grammar it could derive.** `used_keys` in `completion/engine.py` re-implements the
  override-key grammar of `overrides.py` (`~key` already differs); `--config` / `-c` is a literal tuple there
  instead of a set derived from `grammar.GLOBAL_FLAG_SPECS`; the "bare name gains `.yaml`" rule is written in both
  `engine.py` and `router.py`. Done: one stdlib-only helper in `grammar.py` or `walk.py` serves each pair.
- [ ] **A cache file whose JSON is not an object crashes the TAB.** Every reader in `completion/cache.py` and
  `completion/tree.py::read_cache` calls `.get` on whatever `json.load` returns (`null` or a list raises
  `AttributeError`), and `_fast_complete.main()` has no top-level guard: only the wrappers' `2>/dev/null` hides it.
  The three age / `changed_at` readers also skip the version check the value readers make, so after a version bump
  a fresh-looking age suppresses the refresh. Done: one guarded read and one write helper used by all of them, the
  version checked everywhere, writes atomic, with tests feeding `null` and a list.
- [ ] **Completion caches are never cleaned.** `.pending` throttle markers are never unlinked and per-input value
  caches never evicted (`completion/cache.py`). Done: a refresh removes its marker and prunes entries past an age.
- [ ] **`--refresh-completions` reports "No positional completion providers registered" when every provider
  crashed** (`completion/tree.py` skips a raising provider, `completion_cli.py` prints the message for an empty
  result). Done: the message names the providers that failed.
- [ ] **Remove the subprocess probe once every app declares `liquifai.apps`.** Missing declarations: the private
  SDK app (not checked out on every machine) and matrainer (`[project.scripts]` only). Then delete
  `_probe_is_liquifai_app`, `discover_liquifai_apps`' probe branch and `_NON_APP_BIN_PREFIXES` in
  `completion/discover.py`, and the cache side effect of `--show-completion` in `completion_cli.py` that the probe
  forces.
- [ ] **Dead names in `completion/`:** the `_HELPERS_MARKER` / `_HELPERS_END_MARKER` pair in
  `completion/shells.py` duplicates the live pair in `completion/install.py`; `_introspect_function_keys`
  (`completion/tree.py`) is called only by `tests/test_completion.py`; `completion/__init__.py` re-exports private
  names nothing outside the package imports. Done: each is deleted, with its test.

## Overrides and DI

- [ ] **Drop the bare-key `Fluid.kwargs` write.** The flat branch of `overrides.merge_overrides_into_fluids`
  (`elif accepts_broadcast(cls, k): data.kwargs[k] = v`) is redundant: `apply_overrides` merges a bare `--key` into
  the document and confluid's broadcast delivers it. `tests/test_override_delivery_matrix.py` passes with and
  without the write; the tests in `tests/test_override_broadcast.py` that assert `fluid.kwargs` directly must be
  rewritten against delivered outcomes. It changes which keys reach which objects, so it needs a minor release. A
  re-verification must keep `config_after_cli`'s ordering (`core.py` loads with `flow=False` and applies overrides
  after) or it passes falsely. Done: the write is gone, `AGENTS.md` and `docs/architecture.md` §4 say only the
  addressed form asks confluid, and the matrix is re-run against `_move_cli_keys_last`, which then carries every
  bare override's precedence.
- [ ] **The parameter-name and whole-document DI blocks are still hoisted into the marker's kwargs** (`di.py`,
  `hoist_block`), so they have no document position (`docs/architecture.md` §4). A synthesized marker has no
  `name:`, so leaving the block in the document would make it unreachable. Done, together with the entry above:
  the marker gets a `name:` and neither block is hoisted.
- [ ] **DI ignores a wrapped annotation without a word.** `model: Optional[Model] = None` resolves to `None`:
  `di.resolve_kwargs` matches only a bare `@configurable` class. Done: `Optional` / `Union` of a configurable is
  injected, or a warning names the parameter.
- [ ] **A positional binds text where its flag spelling binds a parsed value:** `app download 7` gives `"7"`,
  `--count 7` gives `7` (`core.py` binds positionals verbatim; `di.resolve_kwargs` has the annotation). Decide with
  the user whether a positional is coerced to its annotation; done when both spellings give the same value or
  `docs/commands-and-di.md` states the difference.
- [ ] **`expand_strings` has no escape for a literal `$`** (`overrides.py`: `os.path.expandvars` on every string),
  and it is config-engine work in the CLI layer — a confluid user without liquifai gets no `$VAR` substitution.
  Done: an escape exists, or the expansion moves into confluid.
- [ ] **Consider dotted `--head.key` walking ATTRIBUTE paths.** `--head.key` addresses an instance by its YAML
  `name:`; `--optimizer.lr` aimed at an `__init__`-body slot addresses nothing and warns with the working spelling.
  confluid resolves `optimizer.lr:` inside a marker's block, so the work is mapping the CLI form onto that.
- [ ] **Turn the dropped-token warning into an error by default** (`overrides.parse_override_args`; an
  `UnknownFlagError` only under `strict_flags`). Needs the user's sign-off.
- [ ] **`flags.parse_globals`, `flags.bind_dimension_flags` and `overrides.parse_override_args` each split option
  tokens themselves.** The two flag passes are ordered (the second needs the config the first located). Done: one
  shared splitter.

## The app object

- [ ] **Per-run state lives on the app object.** `LiquifyApp.context` and `_active_func` are set per run on the
  long-lived app (`core.py`), so two runs on one app in one process share them although `context.py` keeps the
  context in a ContextVar. Done: `run()` creates a per-run object (context, `Invocation`, active command) passed
  through the phases, and `LiquifyApp` is a registry that does not change after it is built.
- [ ] **`run()` takes no argv** (`core.py`; tests monkeypatch `sys.argv`). Done: `run(argv=None)`, which the
  per-run object above makes straightforward.
- [ ] **No public read-only accessor for the registered commands:** consumers' tests read `app._commands`,
  `_script_cmds` and `__liquifai_flow_mode__`. Done: one documented accessor.
- [ ] **`strict_flags` refuses the flags an operations app forwards to its injected client.** With
  `strict_flags=True` on a copy of `examples/pypeek`, `pypeek info rich --timeout 3` fails with `unknown option
  'timeout'`: `_check_strict_flags` knows the command's signature and the document's keys, never the context
  factory's parameters. Done: the factory's parameters count as declared, so such an app can opt in.
- [ ] **A `strict_flags` refusal names the Python function, not the command.** `core._check_strict_flags` builds
  its message from `func.__name__` (`'pypeek_info_cmd' command`). Done: it uses `LiquifyApp._command_path`.
- [ ] **`HelpLayout` is declared twice,** in `core.py` and `report.py`. Done: one imports the other.
- [ ] **`LiquifyContext.logger` is `Any`** (`context.py`). Done: it is loggair's logger type.
- [ ] **`flags.bind_dimension_flags`' docstring names the `!scope:KEY(VAL)` form,** which confluid does not read.

## Host facts

- [ ] **The host-facts filter is exact only for positively declared dimensions.** `host.auto_scopes` reads
  `confluid.discover_dimension_values`, which reports positive declarations only: a document with `!scope:os=linux`
  beside `!notscope:os=darwin` drops the detected value on a Mac and leaves the negation active
  (`docs/host-facts.md` states the limit). Done: confluid exposes which dimensions carry a negation (its dimension
  walker computes it), the floor here rises, and `auto_scopes` keeps the value.

## Bridge

- [ ] **The bridge is developed against hand-written fakes only.** The policy tests build `PolicyContext` by hand
  instead of going through `SdkBridge._context` (`tests/bridge_fakes.py`, `tests/test_bridge_policies.py`), so a
  change can break the one consumer unseen. Done: the fakes go through `SdkBridge._context`, or the consumer's CI
  installs liquifai from `main`.
- [ ] **Revisit `liquifai.bridge` when a SECOND consumer appears:** stabilise the spec vocabulary against both and
  fold it into the version contract, or split it into its own distribution (`docs/architecture.md` §6).

## Docs

- [ ] **The README promises "progress reporting via Rich"** ("Key Features"); `liquifai/` has no progress API.
  Done: a progress helper exists with its page and example, or the line is removed.
- [ ] **`RATIONALE.md` overlaps `docs/architecture.md`.** It calls the project "Liquify", describes a four-step
  lifecycle and nothing links to it. Done: deleted, after checking §1 holds everything it says.
- [ ] **`CHANGELOG.md` `[0.2.0]` names a private consumer** in the `liquifai.bridge` entry. Decide with the user
  whether released history may be edited; if so, write "a consuming project".
- [ ] **User docs name dependent projects:** `docs/architecture.md` §13 names two workspace apps in its command
  lines and cites another project's architecture record, §13 and §17 name classes of a consuming project, and
  `docs/shell-completion.md` ("A config that starts other runs") names one. Done: each is `my-app` / "a consuming
  project".

## Other projects (found while reviewing liquifai)

- [ ] A signal project's `pyproject.toml` declares a liquifai dependency and imports nothing of it.
- [ ] sonair and raidar-ultralytics declare the `liquifai.apps` entry point while depending on liquifai only
  transitively: declare the dependency.
- [ ] chainwind and traidwind list `liquifai.*` (and `confluid.*`, `loggair.*`) in a mypy `ignore_missing_imports`
  override although the packages ship `py.typed`: remove them.
