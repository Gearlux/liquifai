# Liquifai Mandates

Rules only. The reasons, measurements and mechanism detail are the records of
[`docs/architecture.md`](docs/architecture.md) (cited as §N); usage is the [README](README.md) and the `docs/*.md`
pages; open work is [`TASKS.md`](TASKS.md). Workspace rules are not repeated here.

## What it is

An application / CLI framework, package `liquifai`, published on PyPI. `LiquifyApp` sets up loggair and confluid and
injects config-built objects into command signatures by type annotation, so an app declares commands and nothing else.
Entry points: `liquifai-complete` (`liquifai._fast_complete:main`, the TAB fast path) and
`liquifai-install-completions` (`liquifai.completion:_cli_install_completions`). Depends on `rich`, `loggair` and
`confluid` (floors in `pyproject.toml`); the `bridge` extra installs nothing and only marks the provisional surface.

## Structure

| area | modules (`liquifai/`) |
| --- | --- |
| The app | `core.py` (`LiquifyApp`, the phases of `run()`, `liquify()`), `context.py` (`LiquifyContext`, a ContextVar), `exceptions.py` |
| Reading the command line | `walk.py` (tokenizer, the one argv walk), `router.py` (the walk's live-app adapter), `grammar.py` (the global-flag table, token rules), `flags.py` (global flags, dimension flags), `overrides.py` (override parsing, merging, the unused-override verdict) |
| Building what a command gets | `di.py` (block selection, `deep_flow`), `host.py` (the `os` / `device` facts), `dump.py` (the resolved configuration) |
| Help | `report.py` (every Rich rendering) |
| Operations | `introspection.py` (signature surgery for the CLI and MCP wrappers), `tools.py` (`make_mcp_tools`) |
| Completion | `completion/` (stdlib-only at import: `tree` the serialized command tree and refresh, `engine` candidates and the grouped listing, `cache` value caches and the throttled spawn, `shells` wrapper scripts and wire format, `install`, `discover` the installed apps, `config_help` a config's keys / scopes / blocks, `config_values` and `config_refs` the entry-point readers), `completion_cli.py` (Rich glue for the completion flags), `_fast_complete.py` |
| MCP server base | `mcp.py` (`LLMSafeMCPServer`) — needs the `mcp` extra, never imported by `import liquifai` (`tests/test_mcp.py`) |
| SDK bridge | `bridge/` (`spec`, `group`, `policies`, `shaping`) — provisional, §6 |

Three ways to register a command: `@app.command()` (a hand-written handler), `@app.script_command()` (a handler whose
first argument is a promoted config file) and `@app.operation()` (a dict-returning function that `build_commands()`
turns into a CLI command and `make_mcp_tools()` into an MCP tool).

Docs pages: `commands-and-di`, `cli-overrides`, `global-flags`, `host-facts`, `error-handling`, `shell-completion`,
`mcp-server`, `architecture`. `examples/` holds each page's runnable twin and two installable apps, `pypeek/` and `linefit/`.

## Architecture decisions

Each is a record of `docs/architecture.md`, by number (number 7 is unused).

- Parsing and routing: §1 a hand-rolled parser instead of Click or Typer · §3 one argv walk for dispatch and
  completion, and a token naming a config file must find one · §5 positionals bind as top-level config keys · §18 a
  parameter's declared type decides how its flag is read.
- Configuration: §4 settability is confluid's question; flags are appended in the order typed and reach the
  placeholders · §8 host facts reach a config as a scope and as an injected key · §14 `--dump-config` /
  `--save-config` · §15 `config_keys=` · §17 a config key holding text takes a typed value as text.
- Logging and errors: §9 a log flag the user did not type is forwarded unset · §19 the `Error:` line is escaped and
  never wrapped.
- Operations and the bridge: §10 an operation is registered once and wrapped per front-end · §6 `liquifai.bridge`
  sits outside the version contract · §11 a bridge policy names the `@expose` settings it reads · §20 the MCP server
  base is here, behind an extra (`liquifai.mcp`).
- Completion: §2 completion runs out of process, off a JSON cache · §13 the second TAB's grouped listing (a config's
  keys, scopes, includes, blocks, the runs it starts, `--scope <TAB>`, `--flag=VALUE`) · §16 a config key's value
  completes from a registered provider.
- §12 records a withdrawn mechanism (`config_files=`) and why confluid refuses an undeclared scope instead.

## Rules

### Lifecycle and routing

- **No app writes bootstrap code:** `run()` configures loggair and loads the config.
- **`run()`'s phases keep their order; none is skipped:** completion flags short-circuit → route (the walk) →
  help → parse globals → bind dimension flags → host facts → context + `_bootstrap` (logging, then config) → bind
  positionals → apply overrides → the command's own keys (`config_keys=`) → write the resolved configuration
  (`--dump-config` stops here) → execute. Logging is live only after `_bootstrap`: a routing diagnostic is logged
  from `_prepare` (`_log_promotion_source`), never from the router.
- **`walk.walk_invocation` is the ONE descent (§3):** dispatch (`router._AppNav`) and completion (`engine._TreeNav`)
  differ only through the injected `resolve_config` callback. After `--` every token is literal; split tokens only
  with `walk.option_texts` / `walk.literal_texts` (`tests/test_walk.py`).
- **Config promotion resolves once, through `confluid.resolve_config_path`:** the first non-flag token after a
  script command is its config when it resolves to a file (a bare name gains `.yaml`); a leading token naming no
  command goes to the default command — its config if a script command, else its first positional. A token that
  resolves to nothing is left to the positional and override parsers, unless it names a config file
  (`walk.names_a_config`): then `_prepare` refuses it. A `pkg://` token goes to confluid as text, never through
  `Path`. Never add a second `.exists()` chain; extend confluid's resolver (`tests/test_config_search_paths.py`,
  `tests/test_walk.py`, `tests/test_missing_config.py`).
- **Positionals bind only as leading tokens, as verbatim strings, into the TOP level of the config, before the
  overrides (§5)** — so `--name` wins its slot (`tests/test_positionals.py`).
- **Host facts (§8):** the detected scope activations are PREPENDED, the `platform:` key is merged UNDER the
  document, and only the detected copy is filtered against the document's declared values (`host.auto_scopes`), so a
  typed `--scope` keeps confluid's typo error. `--os` / `--device` stay ordinary overrides, never implicit dimension
  flags. No environment variable is set or read (`tests/test_host.py`).
- **A typed bare `--scope NAME` no block declares is refused by confluid's `load()` (`ScopeError` → one `Error:`
  line), never by a check of liquifai's (§12).** A keyed `--scope KEY=VAL` of an undeclared dimension stays inert
  (`tests/test_undeclared_scope.py`).
- **`script_command(config_keys=fn)` (§15):** `_apply_command_keys` calls `fn` with the document after the typed
  keys and merges the result through `overrides.apply_overrides` — never into `cli_overrides`, never re-resolving
  placeholders, never without a config file. A non-callable is refused at decoration, a non-mapping result at run
  time (`CommandDefinitionError`) (`tests/test_command_config_keys.py`).
- **A log flag the user did not type is forwarded as `None` (§9):** never restate loggair's defaults, never read a
  `LOGGAIR_*` variable here
  (`tests/test_log_levels.py::test_no_level_literal_reaches_loggair_when_no_flag_is_given`).

### Grammar and flags

- **`grammar.GLOBAL_FLAG_SPECS` is the only global-flag list:** the parser (`flags.parse_globals`), help
  (`report.show_global_options`), completion, `HELP_FLAGS`, `RESERVED_SHORTS` and `SCOPE_VALUE_FLAGS` derive from
  it. Add a flag or a help spelling to the table only; plumbing is `hidden=True`. `grammar.py`, `walk.py` and
  `exceptions.py` stay stdlib-only (`tests/test_grammar.py`).
- **Every value flag `parse_globals` consumes takes `--flag=VALUE` as `--flag VALUE`, through the one
  `flags._store`;** `--flag=` alone is a `MissingOptionValueError` naming the metavar, never the config key
  `scope` / `level`. Completion reads `--config=PATH` as the config (§13; `tests/test_value_flag_equals.py`).
- **Command shorts are DECLARED (`@app.command(short={"b": "background"})`), never derived from a first letter:** a
  reserved, repeated, multi-letter or unknown-parameter letter raises `CommandDefinitionError` at decoration;
  `expand_shorts` rewrites them before override parsing (`tests/test_short_options.py`, `tests/test_help_flag.py`).
- **Flag KEYS are normalised `-` → `_` per dotted segment, after polarity is read** (`--default-nodes-` is False);
  flag VALUES are never normalised (`tests/test_flag_spelling.py`).
- **A parameter's declared type decides how its bare flag is read (§18):** `bool` / `Optional[bool]` is a switch
  that takes the next word only when it is a yes/no value (`overrides.bool_param_names`); any other declared type
  given without a value raises `MissingOptionValueError` (`overrides.valued_param_names`); dotted keys, config keys
  and unannotated or `Any` parameters keep `--key value` and the implicit `True`
  (`tests/test_bool_flag_values.py`, `tests/test_option_values.py`).
- **A value stays text for a bare key the command declares `str` / `Optional[str]` or the loaded document holds as
  text (`overrides.text_config_keys`, §17);** everything else keeps YAML typing (`confluid.parse_value`). No
  per-type coercion table, no new value spelling, no quote stripping (`tests/test_override_str_verbatim.py`).
- **`--dump-config[=PATH]` writes the resolved configuration and runs NOTHING; `--save-config PATH` writes it and
  runs (§14).** Both write `dump.resolved_config_text`: the document after overrides, built as DI builds it, never
  solidified, dumped `qualified=True, defaults=True`. `--dump-config`'s path is taken only after `=`; neither flag
  reaches the config; a missing config, an empty `=` or `--save-config` without a file is refused
  (`tests/test_dump_config.py`).
- **`strict_flags` stays OFF by default.** On, it judges only BARE keys, against the command's parameters plus the
  config's top-level keys minus the override keys themselves; dotted keys are left to `warn_unused_overrides`
  (`tests/test_strict_flags.py`).

### Overrides and DI

- **Flags behave as keys appended to the document in the order typed (§4):** `_move_cli_keys_last` re-seats every
  override head, bare and dotted, at the end. Never reorder flags relative to each other, never ask confluid for a
  "CLI beats YAML" tier (`tests/test_override_broadcast.py`, e.g.
  `::test_a_specific_flag_typed_after_a_bare_flag_wins_on_its_class`).
- **A flag reaches the document's `${…}` placeholders as an appended line would (§4):** with flags given, the raw
  document (`LiquifyContext.raw_document`) is resolved again with the positionals, then the flags, appended
  (`_resolved_with_lines`) before `apply_overrides` — never a merge into the already-resolved document alone
  (`tests/test_override_interpolation.py`).
- **Settability is confluid's question (§4):** dotted `--<name>.<key>` asks `accepts_key`; bare `--<key>` asks
  `accepts_any_key` first and SKIPS such a `**kwargs` target, then `accepts_broadcast`. Never a local accept list,
  never a `__confluid_*__` marker read, never a parse of a library's error text
  (`tests/test_override_broadcast.py::test_flat_override_is_not_written_into_a_kwargs_targets_own_kwargs`; confluid's
  `tests/test_no_broadcast.py`).
- **An override that reached nothing is a WARNING,** judged by ONE `confluid.collect_report(context.override_report)`
  — opened where phase 5 resolves the document with the typed keys (`_resolved_with_lines`: a `${a.b}` reads one) and
  continued around DI and the `--dump-config` build (an object takes one, a `!ref:` reads one) — with
  `overrides.unused_overrides` the verdict and `warn_unused_overrides` the warning, emitted before the command body
  runs — never a local heuristic, never debug or trace
  (`tests/test_override_broadcast.py::test_end_to_end_a_doomed_override_warns_from_the_real_run`,
  `tests/test_unused_overrides.py`).
- **A bare scope (`!scope:NAME`) gets NO implicit `--NAME` flag;** only keyed dimensions bind (`--KEY VAL`), for
  §8's reason. An unused bare `--NAME` naming one warns with `--scope NAME`, the file read raw only on that path
  (`tests/test_unused_override_scope_hint.py`).
- **A token matching no override form gets one warning per token** (an `UnknownFlagError` under `strict_flags`)
  (`tests/test_override_grammar.py`).
- **DI picks a block by membership (§4):** the class-name key, then the parameter-name key, then the whole document
  only when neither exists; an empty or null block means "defaults". The class-name block is never hoisted into the
  marker's kwargs (`hoist_block=False`); the other two are (`tests/test_di_block_resolution.py`).
- **`di.deep_flow` takes the document explicitly (`context=`);** `run_command` and `_resolve_kwargs` pass it.
  `confluid.active_context` does not broadcast; never rely on it (`tests/test_flat_config_broadcast.py`).
- **`LiquifyContext` lives in a ContextVar, never a module global**
  (`tests/test_failure_contract.py::test_context_is_contextvar_isolated`).
- **`liquify()` answers from the active context only when the call names no `scopes` and no other file;** otherwise
  it loads the named file and installs that context only if none was active
  (`tests/test_help_with_config.py::test_liquify_loads_the_config_it_is_given_not_the_one_a_previous_call_loaded`).

### Errors

- **Raise only classes from `exceptions.py`;** each also inherits its builtin, and `LiquifaiError` does not subclass
  `confluid.ConfluidError`. Library code raises; only `run()` exits: a `LiquifaiError` or `ConfluidError` becomes
  one `Error: …` line — escaped, `soft_wrap=True` (§19) — and exit 1; under `--debug` it propagates; any other
  exception always propagates (`tests/test_exceptions.py`, `tests/test_failure_contract.py`).
- **A parameter without a default that nothing supplied raises `MissingArgumentError` after DI,** naming the CLI
  path and both spellings (`tests/test_missing_argument.py`, `examples/pypeek/run.py`).
- **A parameter typed as a closed set given a value outside it raises `InvalidChoiceError` after DI (§18)**
  (`core.choice_params`, `_check_choices`); a union with an open member is not judged. Never grow this into type
  validation (`tests/test_choice_values.py`).
- **A displayed command name comes from `LiquifyApp._command_path`, never the function's `__name__`**
  (`tests/test_core_extended.py::test_help_names_*`).

### Help

- **`report.py` renders all help; `core._show_help` only orchestrates.** `--docs` is `--help` with
  `layout="lines"`, the same data. Help for an app's default command lists the other commands first
  (`tests/test_core_extended.py::test_bare_help_lists_the_commands_even_when_a_default_command_answers_it`,
  `tests/test_completion.py::test_run_docs_flag_renders_lines`).
- **The app typed ALONE shows the help instead of running a default command that has a parameter with no default
  that is not `@configurable`** (`core.needs_typed_argument`, read on the signature before bootstrap: nothing is
  built, no log folder made). Anything typed keeps the `MissingArgumentError`
  (`tests/test_missing_argument.py::TestABareDefaultCommand`).
- **Every text an app's author wrote reaches Rich ESCAPED (§19):** description, docstring, table cell, command index
  (`tests/test_command_scopes.py::test_help_text_keeps_square_brackets`).
- **A positional is never advertised as a `--flag` in help or completion,** though that spelling still parses
  (`tests/test_help_with_config.py`, the `_version_create_app` cases in `tests/test_completion.py`).
- **A command's own plain parameters are an options table in EVERY help view,** titled `Options of <command>`, with
  the flowed tables' columns; with a config it sits between the config's options and the objects' tables
  (`report._command_option_rows`). The description is `report.command_description` (the docstring without its
  `Args:` block). A script command's `Any` parameter is the object its config binds
  (`report.config_object_params`), never a flag row. A type is spelled by `confluid.type_label`, never `Literal`
  (`tests/test_help_command_options.py`).
- **`--help` lists every option TAB offers, from the one reader `completion.config_help.read_config_help` (§13)**
  (`tests/test_config_help.py`).

### Code shape

- **No stateless wrapper classes:** one field plus one method is a function (`router.route`, the `completion_cli`
  functions). `core.py`'s `_maybe_handle_*` methods are thin call-throughs.
- **`core.py` re-exports nothing from `di`, `overrides` or `grammar`:** a helper is imported from the module that
  owns it; no alias on `liquifai.core`.
- **CLI handlers and MCP tools are both built with `introspection.split_context_param` + `graft_signature` (§10);**
  never re-inline that. Provider specs come only from `completion.tree._provider_spec`; instance walks use
  `confluid.get_hierarchy_from_instance`.
- **`@app.operation` is the only operations path;** `command()` takes no `presentation`
  (`tests/test_operation_command.py`).
- **Both operation wrappers pass the context BY NAME as `introspection.CONTEXT_PARAM`, only to an operation that
  declares it (§10).** An MCP tool advertises keyword-only parameters, the factory's only for an operation that
  takes the context, refuses an operation parameter named like a factory parameter (`CommandDefinitionError`), and
  builds the context inside its `try`
  (`tests/test_operation_command.py::test_a_failing_mcp_context_factory_is_reported_in_band` and the tests after it).
- **No `from __future__ import annotations` in `tools.py` or `bridge/`:** DI, confluid and MCP schema generation
  read live annotation objects.

### Bridge (`liquifai/bridge/`, §6)

- **It stays out of the top-level exports;** its API may change in 0.x minors
  (`tests/test_bridge_group.py::test_bridge_is_not_reachable_from_the_top_level_package`).
- **An SDK's own dialect (pagination, wire shapes, result envelopes) never lands here:** it goes in a
  consumer-registered policy (`SdkBridge(policies=…)`) or adapter (`adapters=`). Registration is per `SdkBridge`
  instance, never module-global; an unknown policy or adapter key raises `CommandDefinitionError` at decoration.
- **A policy names the extra `@expose` settings it reads in `options: FrozenSet[str]` (§11);** any other extra
  setting raises `CommandDefinitionError` at decoration, naming the `@expose`'s file:line and the closest setting
  (`tests/test_bridge_group.py::test_a_misspelled_expose_setting_is_refused_at_decoration` and the tests after it).
- **A synthesized op's annotations come from `introspection.annotations_for`; both built-in policies build their op
  with `policies._single_call_op`**
  (`tests/test_bridge_group.py::test_a_synthesized_op_annotates_its_parameters_and_return_but_not_conn`).
- **A `P` may declare `type=` from the closed `spec.P_TYPES` (`str`, `int`, `float`, `bool`):** it is the
  annotation; `policies.read_typed` reads a text value with `confluid.parse_value` and refuses one of another type.
  An unlisted type, `type=` with `adapt=`, or a default of another type is refused at decoration. A structured type
  is an adapter's (`tests/test_bridge_policies.py::test_a_declared_type_reads_the_value`,
  `tests/test_bridge_group.py::test_a_parameter_type_that_cannot_hold_is_refused_at_decoration`).
- **"Missing" is `shaping.is_missing`: `None` or `""`, never `0` or `False`** — for `require` and for `omit_empty`.
  Never test a value with `not value` in a call path
  (`tests/test_bridge_policies.py::test_a_required_zero_or_false_is_given_not_missing`,
  `tests/test_bridge_shaping.py::test_require_counts_only_none_and_empty_text_as_missing`).
- **Test fakes are hand-written (`tests/bridge_fakes.py`), never `MagicMock`.**

### Completion: the fast path and its caches (§2)

- **`liquifai-complete` reads JSON caches and imports only stdlib:** every `liquifai/completion/` module is
  stdlib-only at import (confluid only lazily inside functions). It never imports the app or runs a provider in
  process; its one side effect is detaching a refresh (`tests/test_fast_path_imports.py`).
- **`liquifai.__version__` is read lazily in `__init__.__getattr__`** — every TAB imports the package
  (`tests/test_version.py::test_importing_liquifai_does_not_read_the_metadata`).
- **Providers run only at refresh time.** A raising provider is skipped. A provider's arity decides its kind (0
  arguments static, 1 dependent). Value caches key on the canonical command path, so an alias shares them. The full
  refresh after a command stays OFF unless `LIQUIFAI_BG_REFRESH` is set.
- **Every spawn the fast path makes goes through `cache._spawn_throttled`,** which honours
  `LIQUIFAI_NO_LAZY_COMPLETE` and `LAZY_REFRESH_THROTTLE`: a missing or stale value cache detaches `<app>
  --refresh-completion-value`, a missing or outdated tree `<app> --refresh-completions` (which runs every provider).
  The bash double-TAB bypasses the age check only, never the throttle; `changed_at` is stamped only when the values
  changed (`tests/test_completion.py::test_force_refresh_bypasses_ttl_on_fresh_cache`,
  `::test_force_refresh_spawns_once_per_session`, `::test_wants_forced_refresh`,
  `::test_tree_refresh_is_throttled_and_can_be_opted_out`).
- **A new field in the serialized tree bumps `completion.tree.CACHE_VERSION`.**
- **Every app declares the `liquifai.apps` entry point (name = binary = `LiquifyApp.name`);** the subprocess probe
  in `completion/discover.py` stays while an app lacks it (the `declared_liquifai_apps` tests in
  `tests/test_completion.py`).

### Completion: candidates and the listing (§13, §16)

- **Completion agrees with the parser:** a bool flag opens no value slot; after a value-taking `--key` a word
  starting with `--`, `+` or `~` completes as an option (`grammar.looks_like_arg`), a one-dash word stays the value;
  option keys already typed drop out; global flags never do (`--scope` repeats)
  (`tests/test_completion.py::test_a_word_the_parser_reads_as_an_option_completes_after_a_config_key`).
- **A value with spaces stays one token:** bash forwards `$COMP_LINE` / `$COMP_POINT` (`words_from_comp_line`), zsh
  and fish newline-join `$COMP_WORDS` (`split_comp_words`), candidates go through `escape_candidate`. Never
  `COMP_WORDS.split()`, never `${COMP_WORDS[*]}`. A wrapper change needs `--install-completion` re-run.
- **The second TAB's groups come from `engine.complete_with_listing`, in this order:** `commands of …`, `arguments
  of …` (EVERY positional with its state), with a config `options of <config>`, `scopes of <config>`, `options of
  <include>` and the runs' options, then `options of <app> <command>`, a group per `!class:` block, and `global
  options` LAST. A line that is no candidate is `("", row)` in the listing and `\x1e<row>` on the wire. The listing
  reaches only a wrapper that sets `LIQUIFAI_COMPLETE_WIRE=2`; `LIQUIFAI_COMPLETION_LIST=plain` keeps the plain
  output byte for byte (`tests/test_completion_listing.py`).
- **bash hands the list back to readline whenever its own drawing could be wrong;** never let readline list after
  liquifai drew. Widths and the cut are measured on the visible text, and the coloured listing with its codes
  removed equals the plain one (`engine.COLOURS`, `shells.completion_colour`); zsh's wrapper sets
  `LIQUIFAI_COMPLETE_SHELL=zsh` and the cut counts the codes (`codes_count`). Pin wrapper behaviour in a real
  terminal, never by reading the script text (`tests/test_completion_shells.py`).
- **A config's part of the listing has ONE reader, `completion.config_help.read_config_help`, for TAB and
  `--help`:** the file's own top-level keys in file order; every scope of the document; an include's keys under the
  include as written; per block every constructor parameter of its class, read from source — a class is never
  imported on the TAB path. A block parameter a top-level key feeds is that key's row only; a key holding an object
  is no candidate, only its parameters; a top-level mapping some parameter reads through `!ref:` is a group of
  knobs, each typed in FULL (`--standardize.workers`) (`tests/test_config_help.py`).
- **A config that starts other runs lists their options:** the class parameter naming such a config is registered
  under the `liquifai.config_refs` entry-point group, read with `importlib.metadata` (`completion.config_refs`). A
  key the config lists itself is not repeated; a run that cannot be read lists nothing; a run naming the config
  again stops there. Which typed keys the runs receive is the command's to decide, from
  `overrides.unused_overrides` (`tests/test_config_help_runs.py`).
- **`--scope <TAB>` (`grammar.SCOPE_VALUE_FLAGS`) offers the scopes of the config on the line** from
  `config_help.read_config_scopes` — scopes, then `scope_aliases:`; one already named is left out; no or an
  unreadable config offers nothing (`tests/test_scope_completion.py`).
- **A `completions=` key names a parameter or is refused at decoration.** A key naming an OPTION completes its
  value (kind `static`, or `prefix`: cached per prefix of typed positionals); after a comma a list slot completes
  the next word (`engine._list_candidates`). `--help`'s "Values" block reads the same cache through
  `cache.read_slot_values`, never a provider (`tests/test_value_completion.py`).
- **A config key's value completes from the provider registered under the `liquifai.values` entry-point group
  (§16)** for the `!class:` blocks the key feeds (`completion.config_values`). The provider gets the block's other
  settings as text, the line's scopes applied first, and runs only in `--refresh-completion-value`
  (`tree.refresh_one`); a key no provider answers for completes as without one. bash gets the part after the word's
  last `=` (`shells.bash_word_tail`) (`tests/test_config_value_completion.py`).

### Docs, examples, packaging

- **Each topic is a `docs/<topic>.md` with a runnable twin in `examples/`;** CI runs `examples/*.py` and
  `examples/*/run.py`. README links are absolute repository URLs, links between `docs/` pages relative
  (`tests/test_docs_links.py`).
- **Installable example apps (`examples/pypeek/`, `examples/linefit/`) stay subdirectory projects** and reach CI
  through an offline `run.py` self-test. pypeek carries `__init__.py` so mypy does not see two modules named `run`.
- **An example or test that asserts on captured log text passes `env={**os.environ, "NO_COLOR": "1"}` to its
  subprocess:** loguru colorizes under CI variables.
- **Public docs name no project that depends on liquifai and no company** (aisland rules → "Docs Never Name
  Dependent Projects"; `tests/test_no_private_names.py`).
- **The sdist carries `CHANGELOG.md` and every `docs/` page the README links,** named in `MANIFEST.in`; the wheel
  ships the example YAML configs (`tests/test_packaging.py`, `tests/test_wheel_ships_configs.py`).

## Standing user rulings

- The bridge stays.
- A background refresh started by a TAB is accepted as long as `LIQUIFAI_NO_LAZY_COMPLETE=1` disables it.
- A token that names a config file and finds none is refused, never read as an override.
- The listing's order is commands, arguments, the command's options, global options last; the arguments group
  stays above the options; the palette is `--help`'s with commands in blue.
- A bool parameter is a switch, a typed option needs its value, a closed set refuses other values — and the choice
  check never becomes type validation.
- `--dump-config` stops and `--save-config` runs: two flags.
- An undeclared bare scope is refused by confluid's load, not by a liquifai check; a bare scope gets no implicit
  flag, only the `--scope NAME` hint.
- A block parameter fed by a top-level key is listed once, as that key; `--help` lists what TAB lists,
  and neither offers a key that holds an object.
- Every value flag takes `--flag=VALUE`.
- A config key holding text takes a typed value as text; no quote stripping.
- Turning the dropped-token warning into an error by default needs the user's sign-off (`TASKS.md`).

## Working on it

- **Run Python from inside `liquifai/` or a neutral directory.** From the workspace root `from liquifai import
  LiquifyApp` fails with `ImportError … (unknown location)`: the project folder shadows the package.
- **Gates:** the workspace's (formatters, flake8 and pytest from inside this folder; mypy from the workspace root).
  This repository's CI also runs `mypy .` here, which sees optional imports the root run hides.
- **Reproduce a colour-dependent CI failure** with `CI=true GITHUB_ACTIONS=true python examples/<name>.py`.
- **Release:** bump `pyproject.toml`, add a dated `CHANGELOG.md` section (pre-1.0 breaks under **Breaking**), tag
  `v<version>`; `.github/workflows/release.yml` builds, smoke-tests from a neutral directory and publishes. Order:
  loggair → confluid → liquifai. A confluid or loggair API used here is released first and its floor raised in the
  same change. Before tagging, install the wheels into a fresh venv from a neutral directory and `import liquifai`.
- **After a change to a wrapper script** (`completion/shells.py`), re-run `--install-completion` in the shell under
  test; an installed script keeps the old behaviour until then.
