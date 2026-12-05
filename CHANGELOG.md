# Changelog

All notable changes to liquifai are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/); versions follow
[semver](https://semver.org/) — pre-1.0, minor bumps may break.

## [Unreleased]

### Added
- **`liquifai.mcp.LLMSafeMCPServer`** (extra `liquifai[mcp]`, [docs/mcp-server.md](docs/mcp-server.md)): the MCP
  SDK's `MCPServer` advertising every tool schema in the subset LLM function-calling APIs accept (no `$ref`, no
  nullable `anyOf`), and announcing tools only — no resources or prompts it does not have. A call is still validated
  against the tool's real argument model. `import liquifai` does not import the SDK.

### Fixed
- **A typed key the configuration reads itself is no longer called unused.** `--data_dir /z` beside
  `root: !ref:data_dir`, or `--paths.root /z` beside `root: ${paths.root}/data`, reached the object but warned
  `Override 'data_dir' matched nothing and was ignored`, on a run and on `--dump-config`. One confluid report now
  judges the typed keys, from where the document is resolved with them through the objects' build, so a reference or a
  placeholder that reads a key counts; a key nothing reads still warns. Needs confluid's `collect_report(report)`.
- **An error line keeps a long path whole.** The `Error: …` line a failed command prints is no longer wrapped by the
  console: off a terminal it was cut at 80 columns, inside a word as long as a file path, so the path could not be
  copied. It is now one line; a terminal wraps it on screen.

## [0.4.0] - 2026-11-26

### Breaking

- **An option of a declared type other than `bool` needs a value** — `my-app show --name --dry-run` ran with
  `name=True`, a text option holding `True` (an `int` or a list option the same); it now stops with
  `Error: my-app show: --name needs a value — pass it as `--name <value>` or `name=<value>``, exit 1
  (`MissingOptionValueError`). A switch, a config key and an unannotated parameter keep the implicit `True`.
- **A `bool` parameter takes the word after it only when it is a yes/no value** (`true`/`false`/`yes`/`no`/`on`/
  `off`/`0`/`1`). `my-app run c.yaml --dry-run name=x` used to bind `dry_run='name=x'` and lose the `name` override
  without a warning; it now gives `dry_run=True` and applies `name=x`. Any other word after a switch is read on its
  own (an unrecognised one warns, or is refused under `strict_flags`). Every other key, and every config key, keeps
  the `--key value` form (`docs/cli-overrides.md`).
- **A `completions=` key that names no parameter of the command is refused when it is decorated**
  (`CommandDefinitionError: review: completions key 'libary' names no parameter — did you mean 'library'?`). It used
  to be kept and complete nothing.

### Changed

- **liquifai requires confluid 0.5.0** (`confluid>=0.5.0`, was `>=0.3.0`): `overrides.py` imports
  `discover_boolean_scopes`, and `--dump-config` / `--save-config` pass `dump(defaults=True)`; both are new in
  confluid 0.5.0. Against an older confluid liquifai does not import.
- **The licence is now the PolyForm Noncommercial License 1.0.0** (`LICENSE`, `pyproject.toml`): free for personal, academic and other noncommercial use; commercial use needs a separate licence from the author. It was MIT; the versions released under MIT keep that licence.

### Added

- **A config that starts other runs lists their options** — in the second TAB's listing, in `--help` and as TAB
  candidates, after the options it lists itself: `options of the runs` (their top-level keys) and `options of the
  runs' runnable (DatasetProcessor)` (the parameters of their top-level blocks), bare as typed (`--show_progress`,
  `--workers`), with the help of the run's own file, `[2 of 4 runs]` when not every run has the key. A package
  registers the class whose parameter names a config under the `liquifai.config_refs` entry-point group
  (`"mypkg.workflow.RunConfig.config" = "mypkg.workflow:RunConfig"`); liquifai names no consumer. A run that cannot
  be read lists nothing. Reading the runs adds 25 ms to a TAB and 45 ms to the listing: the installed packages are
  scanned once per process, the runs of one call share the classes and files they have in common (nothing outlives
  the call), and an include is named without finding the source of every class.
- **A group of knobs is listed key by key, typed in full** — a top-level mapping some class parameter reads through
  `!ref:` (`standardize: {workers: auto}` beside `only: !ref:standardize.only`) lists `--standardize.workers` with its
  own comment instead of one `--standardize` row, and TAB no longer shortens it to `--workers`, which is another key.
- **`liquifai.overrides.unused_overrides(overrides, report)`** — the keys the configuration report says matched
  nothing, in the order typed: the question `warn_unused_overrides` asks, for a command that does something else with
  them (`recordstream run` hands them to the runs of a workflow).

- **`--scope <TAB>` completes the config's scopes** — `my-app run run.yaml -s <TAB>` (or `--scope <TAB>`,
  `--scope=<TAB>`, or with `--config run.yaml`) offers the scopes the config and its includes declare, a keyed one as
  `KEY=VAL`, then its `scope_aliases:` (in the second TAB's `scopes of` listing too, `Alias of quick.`), leaving out
  one already typed; after a comma, the list's next scope. It used to offer nothing.

- **A config key's value completes on TAB** — `my-app run run.yaml name=<TAB>` (or `--name <TAB>`, `--name=<TAB>`)
  offers what the provider of the class parameter the key feeds lists, given the block's other settings. A package
  registers the provider under the `liquifai.values` entry-point group, named by the parameter's dotted path
  (`"mypkg.sources.Catalog.name" = "mypkg.sources:catalog_names"`). The provider runs in the background refresh, never
  on the TAB. The scopes typed on the line (`-s folder`) are applied first, so a key a scope gives another meaning
  completes for the one typed. In bash, a candidate after `key=` is now inserted without repeating the `key=`.

- **`script_command(config_keys=fn)`: keys a command adds to its configuration** — `fn` gets the loaded document
  (command-line keys applied) and returns `{key: value}`, merged in after the typed keys, before `--dump-config` /
  `--save-config` and before the objects are built. A command that forces a setting shows it in the dumped file.
- **A choice parameter refuses a value outside its choices** — a command parameter typed `Literal["text", "json"]`
  (or `Optional[...]` of one, or a union of `Literal`s) given `xml`, from the command line or a config key, stops the
  command with `Error: my-app show: --plan_format must be one of text, json; got 'xml'` (`InvalidChoiceError`, exit
  1) before it runs. It used to reach the command as typed. A type mixing a choice with an open type is not judged.
- **`--dump-config` and `--save-config`: the configuration a run resolves to** — every setting of every class, the
  defaults the file leaves out included. `my-app run.yaml --dump-config` prints it and runs nothing;
  `--dump-config=PATH` writes it to `PATH` instead; `--save-config PATH` writes it and then runs. Includes, scopes,
  positionals and command-line keys are applied, a slot the run builds later (`_partial_: true`) shows its defaults
  too, classes are named by their importable path, and the file runs again as written. `--dump-config` used to become the config key `dump_config: true` while the command ran.
- **A config's own settings come first, with their help** — in the second TAB's listing and in `--help`. With
  `my-app run catalog.yaml`, `options of catalog.yaml` lists the top-level keys written in that file and `scopes of
  catalog.yaml` its scope blocks (`-s quick`), before the command's own options. A key's help is the comment above
  it (or ending its line), else the help of the class parameter it feeds; a marker's keys show their class's
  `Args:` help, which the listing used to leave blank. `--help` lists a list of objects as one row (`--datasets`)
  instead of a row per field of each item.
- **A group per `!class:` block, with every parameter of its class** — the listing's `runnable (BuildCatalog)`
  group offers `--overwrite` even when the config never writes `overwrite:`, each parameter with its help and its
  value or default, but a parameter a top-level key already feeds (`datasets: !ref:setup_datasets`) — listed once,
  as that key. `--help` shows a table per object, titled by its path and class, instead of one table with an
  "Applies to" column.
- **The second TAB lists the candidates grouped, with their help** (bash, zsh): `my-app <TAB><TAB>` shows
  `commands of my-app`, `arguments of my-app open` (each argument typed with its value, each missing one with its
  help, the next one's values under it), `options of my-app open`, then `global options`, a row each, instead of one
  alphabetical list — in colour (titles cyan, commands blue, a typed argument green, a missing one yellow, the next
  one marked `▸`), an option's default after its help. `LIQUIFAI_COMPLETION_LIST=plain` brings back the shell's own
  sorted list, `LIQUIFAI_COMPLETION_COLOR=never` (or `NO_COLOR`) the listing without colour. Run
  `my-app --install-completion` again to get it. Completion-tree cache v11.
- **The wheel ships the example configs** (`examples/*.yaml`) under `share/liquifai/examples/`, where
  `pkg://liquifai/examples/<file>.yaml` names them from any install.
- **An option's value completes** when `completions=` names the option: `review a --library <TAB>` →
  `unofficial complete`. The provider takes nothing, or the positionals typed so far. Completion-tree cache v8.
- **A list's next word completes after a comma** — positionals and option values: `pictures all a,<TAB>`
  → `a,b a,c`, the words already listed left out.
- **`--help` shows the values TAB offers** in a "Values" block, read from the completion cache (no provider runs);
  a dependent slot answers for the words typed before `--help`.

### Fixed

- **`--help` lists every option the TAB offers** — on a config that includes another
  (`include: pkg://my-app/config/base.yaml`), `--help` left out the included file's settings and every `!class:` block
  only a list item references; TAB listed the included settings under the command's own options. Both now show
  them under `options of pkg://my-app/config/base.yaml` (the include as the config writes it), after the scopes, and
  `--help` adds a table for such a block, titled as TAB titles its group (`captures (FileFormat)`). TAB no longer
  offers the object the config binds (`--runnable`) or a parameter holding one (`--stream`), which `--help` never
  listed: a typed value would replace the object.
- **A value for a config key holding text stays text** — with `version: latest` in the config, `--version 1.3` reached
  the class as the float `1.3` (`Input should be a valid string`) and `--version 1.10` as `1.1`; the shell drops the
  quotes of `--version "1.3"`, so there was no way to say text. Both now arrive as typed (`'1.3'`, `'1.10'`). On such
  a key the command line no longer gives a number, a list or `null`: `--version null` is the text `'null'`.

- **A global option's value may follow an `=`** — `--scope=quick`, `--level=DEBUG`, `--config=run.yaml`,
  `--log-dir=logs`, `--save-config=out.yaml` (and `-s=`, `-c=`) work as `--scope quick` and the rest. `--scope=quick`
  ran with no scope and said nothing (it became the config key `scope`, `--level=DEBUG` the key `level`), and
  `-s=quick` warned that it was an unrecognised token. A `--level=` with nothing after it is refused
  (`Error: --level= gives no LEVEL — write `--level LEVEL` or `--level=LEVEL`.`). `--config=<TAB>`,
  `--log-dir=<TAB>` and `--save-config=<TAB>` complete files.
- **A config's scopes include those of the files it includes** — `my-app run masks.yaml --<TAB><TAB>` and `--help`
  showed no scopes when the only one (`quick`) was declared in an included file; `scopes of masks.yaml` now lists
  `-s quick` with its comment. The file's own scopes come first; a scope declared twice is listed once.
- **A section rule above a key is not its help** — under `# -- Knobs -----…`, `--fft_size` showed the rule as its
  help; it now shows the comment ending its own line (confluid's `document_notes`).
- **A bare `--scope NAME` the config does not declare is refused** — `my-app run cfg.yaml --scope vla` printed
  nothing and ran as if no scope were typed (the default split); it now stops with `Error: No scope block declares
  'vla' (the scopes of /path/to/cfg.yaml: quick, val)` before anything runs — confluid's refusal, so an alias and a
  scope declared in a scope block's own include still activate. A `--scope KEY=VAL` of a dimension the config never
  declares still changes nothing. Needs the confluid release that refuses it.
- **`--quick` beside a `!scope:quick` block names `--scope quick`** — a bare scope has no flag of its own, so
  `my-app run catalog.yaml --quick` ran the whole catalog with only the generic "Check the spelling" warning.
  The warning now ends "The configuration declares a scope 'quick': to activate it, use `--scope quick`
  (`-s quick`)."
- **`--help` with a config lists the command's own options** — `my-app run job.yaml --help` shows `Options of run`
  (`--dry_run  bool  False  …`) between the config's options and the objects' tables, in the same columns. They
  were in no table: only the raw `Args:` text under the description named them. That `Args:` block is no longer
  printed (the tables carry each parameter's help), a type reads `text | json` instead of `Literal` (confluid's
  `type_label`), and a script command's `Any` parameter — the object its config binds, `runnable` — is not listed
  as a `--runnable` flag, with or without a config.
- **`--help` without a config titles and heads its table as with one** — `Options of <command>` with the columns
  `Option`, `Type`, `Current Value`, `Description`, a text value quoted (`'text'`). It said `Command Configuration
  Options` over `Option (Shortest Unique)`, `Current/Default Value` and `Documentation`.

- **An app typed alone prints its help when its default command has nothing to run** — a default command whose
  argument only the command line can give (a config runner's `runnable`) used to end a bare `my-app` in
  `Error: my-app run: missing required argument 'runnable' — pass it as `--runnable <value>``. Anything typed
  (`my-app run`, a flag) still gets that error; a default command whose arguments have defaults still runs alone.
- **A script command handed a config file that does not exist stops with one line** — `my-app train missing.yaml`
  prints `Error: Configuration file not found: missing.yaml` and exits 1. It used to warn `Ignoring unrecognized CLI
  token 'missing.yaml'` and run the command with no config. A `pkg://<distribution>/<path>` argument now names a
  config an installed distribution ships (confluid's spelling).
- **A command-line key reaches the config's `${…}` placeholders**, as a line written at the end of the file would:
  with `output_dir: /runs/${run.name}`, `myapp run c.yaml run.name=pilot` now gives `/runs/pilot` (it gave the
  file's own name: the placeholder was filled in before the key was read).
- **Help text keeps its square brackets.** A docstring, description or default like `a list ("[epochs=1]")` printed as
  `a list ("")`: help is rendered through Rich markup, which read the brackets as a style tag. Every text an app's
  author wrote — the app's description, a command's docstring, the argument and option tables, the command index —
  is now printed as written.

## [0.3.1] - 2026-10-14

### Breaking

- **`liquifai.core` re-exports no helpers.** The override, grammar and dependency-injection
  helpers are imported from the module that owns them: `liquifai.overrides`,
  `liquifai.grammar` and `liquifai.di`.

### Added

- **`liquifai.bridge` (provisional): `P(..., type=int)` declares a parameter's type** — `str`,
  `int`, `float` or `bool`. The MCP schema shows it (before, every required parameter was a
  string), and a CLI word is read as a flag value is (`widget versions w1 7` sends `7`) or
  refused (`count: expected int, got 'abc'`). A type outside that set, a type beside an adapter,
  or a default of another type is a `CommandDefinitionError` when the group is decorated.

### Fixed

- **TAB on an app whose command-tree cache is missing or from an older liquifai no longer stays
  dead.** `liquifai-complete` now detaches `<app> --refresh-completions` (throttled, opt out with
  `LIQUIFAI_NO_LAZY_COMPLETE=1`), so the first TAB after an upgrade completes nothing and the next
  one works; before, only running the app by hand rebuilt the cache.
- **An MCP tool reports a context it cannot build in-band.** A raising MCP context factory now
  returns `{"error": "<message>"}`, as every other tool failure does; before, the exception left
  the tool.
- **`make_mcp_tools` builds a tool for an operation with a required parameter that is not
  keyword-only** (`def dataset_get(conn, name: str)`). Every tool parameter is now advertised
  keyword-only; before, a factory with defaulted parameters made the whole call fail with
  `ValueError: non-default argument follows default argument`.
- **An operation without a `conn` parameter works from the CLI and as an MCP tool.** The context
  is passed by name, only to an operation that declares `conn`; such an operation's tool no
  longer advertises the factory's parameters. Before, the context was passed as the first
  argument: `def pkg_version(name: str)` failed with `got multiple values for argument 'name'`.
- **An operation parameter named like an MCP factory parameter is a `CommandDefinitionError`**
  naming the operation and the parameter; before, `make_mcp_tools` failed with
  `ValueError: duplicate parameter name`.
- **`LiquifyApp.liquify()` loads the config it is given.** A second call naming another file
  returned the first file's values. The active context is reused only for the same file (or no
  file), and a call naming another file no longer replaces it.

### Changed

- **`liquifai.bridge` (provisional): an `@expose` setting the routed policy does not read is a
  `CommandDefinitionError`** at class decoration, naming the `@expose`'s file and line and the
  closest setting (`unknown setting 'colums' (did you mean 'columns'?)`). A policy names the
  settings it reads in an `options` attribute (`frozenset({"client_filter"})`); the built-in
  `call` and `items` policies, and a policy without the attribute, read none. Before, a misspelled
  setting was accepted and ignored. `Group` no longer carries `sub`, and `BridgeConnection` is no
  longer `runtime_checkable`; a synthesized operation's annotations now include `return`.
- **`liquifai.bridge` (provisional): `0` and `False` are values, not "missing".** A required
  `P("count")` given `0` is sent (before: `Missing required argument(s): count`), and an
  optional `--limit 0` against a default of 10 is sent (before: dropped, so the SDK applied its
  own default). An optional left at an empty default (`""`, `0`, `False`) is still left out, and
  `shaping.require` counts only `None` and `""` as missing; `shaping.is_missing` states the rule.

## [0.3.0] - 2026-09-26

### Added

- **`liquifai.__version__`** reports the installed version, read from the package metadata
  (`importlib.metadata.version("liquifai")`), so it always matches `pyproject.toml`; an uninstalled
  source tree reports `0.0.0.dev0`. It is read on first access, so
  `import liquifai` (which every shell TAB runs) does not pay for the metadata read.
- **`short=` on a command declares single-letter options** — `@app.command(short={"b":
  "background"})` makes `-b` mean `--background`, and `--help` renders it as `-b, --background`.
  Declared rather than derived: the first letter of `config` / `scope` / `debug` would shadow the
  globals that already own `-c` / `-s` / `-d`. A reserved, repeated, multi-character or
  unknown-parameter letter raises `CommandDefinitionError` at decoration time.
- **`strict_flags=True`** makes an app refuse a bare CLI flag that names no parameter of the
  command it was given to, instead of letting it fall through to the config. The existing
  report-based warning only speaks when something was materialized, so a CLI of plain-value
  commands had no check at all. It also refuses an unrecognised token (`-x`), which the
  permissive path only warns about. Off by default — pass-through stays legitimate.

### Fixed

- **A missing required argument is one `Error:` line and exit 1, not a traceback.** A command
  parameter without a default that neither the command line, the config nor dependency injection
  supplied reached the function call and crashed with a bare `TypeError` — `pypeek versions`
  printed `pypeek_versions() missing 1 required keyword-only argument: 'package'` under a full
  traceback. It now raises `MissingArgumentError` (a `LiquifaiError` and a `TypeError`), which
  prints one line naming the command and both ways to pass the value:
  ``Error: pypeek versions: missing required argument 'package' — pass it as `pypeek versions <package>` or `--package <value>`.``
  Under `--debug` it propagates as usual.
  A config key of the same name or an injected `@configurable` still counts as supplied.
- **`--help` names a command the way it is typed.** Its `Command:` line was built from the handler's
  function name, so `pypeek versions --help` printed `Command: pypeek-versions-cmd <package>`, and
  `@app.command("token-info")` on `def auth_token_info_cmd` printed `Command: auth-token-info-cmd`.
  It now prints the registered name: `Command: versions <package>`, `Command: token-info`.
- **A value bound to a `str` parameter reaches the command exactly as typed.** Every override
  value is read as YAML, which is right for an untyped config key (`--trainer.lr 0.001` is a
  float) and destructive for declared text: a multi-line value was folded onto one line,
  `#1 priority` read as a comment and became `None`, `3:30` became `210` (YAML 1.1
  sexagesimal), `012` became `10`, `yes` became `True`, and surrounding whitespace was
  stripped. When the command annotates the parameter `str` (or `Optional[str]`), the text is
  now passed through untouched. Everything else keeps YAML typing — a parameter annotated
  `int`/`bool`/`list`, any key the command does not declare, and every dotted key (which
  addresses a nested config object, not the signature). Reported as a multi-line
  `--description` silently losing its newline.
- **`-h` shows help instead of RUNNING the command.** Only `--help` was declared, and a
  single-dash token matches no override form, so `-h` fell through as an unrecognised token and
  execution continued — `<app> restart -h` restarted the server. The help short-circuit now
  derives its spellings from `GLOBAL_FLAG_SPECS` rather than hard-coding one.

- **`--kebab-case` reaches the `snake_case` parameter it means.** `--custom-node URL` parsed
  to a key `custom-node`, matched the parameter `custom_node` never, and did nothing — with
  no error, because a well-formed `--key value` token is not "dropped". Keys now normalise
  hyphens to underscores (per dotted segment); values are untouched, and the `--key-` / `--key+`
  polarity suffix is read before normalising.

- **`app --help` lists the commands even when a default command answers it.** An app with
  a `default=True` command routed bare `--help` to that command and rendered only its
  options, so every sibling command was undiscoverable — the only way to learn one existed
  was to already know its name. The command index now renders first, followed by the
  default command's own block. Apps without a default command are unaffected, and
  `app <cmd> --help` still shows just that command.

## [0.2.0] - 2026-08-24

### Added

- **Host facts on every run — the `os` / `device` scopes and the `platform` namespace.**
  `liquifai.host` detects the machine's OS (`darwin` / `linux` / `windows`) and compute
  device (`cuda` / `mps` / `cpu`, from torch when it is installed) once per invocation, and
  offers each one in both positions a config can use: a scope activation, so a document can
  carry `!scope:os=darwin` blocks, and a `platform: {os, device}` key merged under the
  document, so `logdir: /runs/${platform.os}` resolves. No environment variable is set or
  read — a bare `${os}` is an env-var read in confluid and stays unresolved by design.
  The author's own keys win per key (`platform: {device: gpu}` re-spells one fact for a
  framework that needs another word), `--scope device=cpu` overrides detection and moves
  both surfaces at once, and a detected value a document cannot use is dropped rather than
  raised — while a value typed by hand keeps confluid's typo guard. `--os` / `--device`
  remain ordinary config overrides. See `docs/host-facts.md` and `docs/architecture.md` §8.

- **The default command's arguments bind without its name.** A leading token that
  names no sub-app or command is the default command's first positional
  (`app w.yaml` ≡ `app workspace w.yaml`) or — for the new
  `@script_command(default=True)` — its promoted config (`app experiment` loads
  `./config/experiment.yaml` through the usual search tiers). Only leading tokens
  bind, a config token that resolves to no file is not swallowed, and a default
  command with neither positionals nor promotion behaves as before. `Nav` gains
  `default_command()`, the serialized completion tree a `"default"` key, and
  `Walk.args_index` marks where a command's arguments start; TAB at a bare prompt
  hints the default command's positional / config files / flags beside the command
  names.

- **`--help` with a config renders a Scope Dimensions block** — one implicit `--KEY <v1|v2>`
  flag per dimension the document's `!scope:KEY=VAL` blocks declare, plus `(default: X)` for a
  dimension the document's `default_scopes:` names (`liquifai.report.show_scope_dimensions`,
  read from the RAW document via `confluid.discover_dimension_values` / `confluid.default_scopes`
  — the same walk `flags.bind_dimension_flags` binds the flags from). No dimensions, no block.

### Fixed

- **Log-level environment variables and config files are honoured again.** The bootstrap
  passed a concrete `"INFO"` / `"DEBUG"` to the logging engine even when no flag named a
  level, which short-circuited the engine's own resolution on its first layer and silently
  shadowed `LOGGAIR_CONSOLE_LEVEL` / `LOGGAIR_FILE_LEVEL` and every `loggair.yaml` /
  `pyproject.toml` / XDG `console_level:` key. `--log-dir` was already forwarded unset,
  which is why `LOGGAIR_DIR` worked while the levels did not. A flag the user did not type
  is now left unset, giving `flag > env > config file > default`. A run with no flag and no
  env is unchanged: the literals removed here were the engine's own defaults. See
  `docs/global-flags.md` and `docs/architecture.md` §9.

- **A bare key written after a class-name block now reaches a
  dependency-injected parameter.** Config precedence is document order, last spec
  wins — but DI copied a selected class-name block into the synthesized marker's
  kwargs, which took it out of the document, and a value with no position cannot
  lose that contest. `Trainer: {lr: 0.5}` therefore beat a later `lr: 0.9` — and
  every `--lr` override — unconditionally. The class-name branch no longer
  hoists: the block is confluid's own addressed-block spelling and is read from
  the context document where it was written. Param-name blocks
  (`widget: {size: 7}`) and the flat-config fallback still hoist, neither having
  a spelling confluid can match on its own. A bare key written *above* the block
  still loses to it, and `Trainer: {}` / YAML-null `Trainer:` still mean
  "construct with defaults". Note for existing configs: one that relied on the
  block outranking a *later* top-level key resolves differently now — move that
  key above the block to keep the old value.

- **A CLI override now outranks a key the document already declares.** Confluid
  has one precedence rule — document order, last spec wins — so a bare override
  left to cascade (see the `**kwargs` fix below) beats a value addressed at a
  node only by sitting later. `deep_merge` appends a *new* key, but replaces an
  existing one **in place**, which handed the CLI value that key's original
  position: with a top-level `run_name: from_yaml` on line 1 and a marker
  further down setting its own `run_name`, `--run_name from_cli` lost the
  contest and was discarded. Nothing warned — the key *was* used, just with the
  file's value; only confluid's DEBUG `override:` line showed it. Every bare
  override key is now moved to the end of the document after the merge
  (`_move_cli_keys_last`), which is where the user typed it. Dotted overrides
  are unaffected: they are written straight into the target's kwargs, where
  order does not arbitrate.

- **A dotted `--head.key` override that addresses nothing now warns instead of
  vanishing.** The dotted form targets an instance by its YAML `name:`; aimed at
  anything else — most often a slot declared in code, `--optimizer.lr 0.001` —
  the value expanded into a top-level block that matched no node, so it was
  silently discarded and the run proceeded on the default looking configured.
  That is the failure the dropped-token warning already guards against, one step
  further in. The warning names the offending key and the spelling that does
  work. A head that a marker claims by `name:`, that the document already has as
  a key, or that names a registered class stays silent — so nothing that
  previously applied now warns. `merge_overrides_into_fluids` returns the set of
  dotted keys it claimed (it previously returned `None`); the extra `_matched`
  parameter is internal recursion state.

- **…and that warning no longer fires on two spellings that DO reach a node.**
  Confluid's dotted grammar has more legal heads than an instance `name:`: the
  glob segments (`--**.lr` reaches every accepting descendant, `--*.lr` the
  direct children) route by shape rather than by naming anything, and a
  multi-hop path (`--runner.opt.lr`) floats its first segment and then takes
  strict one-level hops. Both were reported as *"matched nothing and was
  ignored"* while the value landed — for `--**.lr`, confluid's own report says
  `applied=[('lr', "… 'opt'", "glob '**'")]`. Glob heads are now skipped, and a
  head that names a marker counts as addressed even when its tail is not
  something liquifai can write there (routing a multi-hop tail is confluid's
  job; a tail the target refuses is a wrong-*key* failure, which confluid
  reports itself). The motivating `--optimizer.lr` case still warns.

### Changed

- **CLI overrides are appended in the order typed.** `_move_cli_keys_last`
  now re-seats EVERY override key's top-level head (bare keys and
  dotted-expanded heads alike) at the end of the document, iterating in typed
  CLI order — a head mentioned twice seats at its last mention. Previously
  only BARE keys moved, which forced every bare flag after every dotted flag
  regardless of what was typed (`--lr 0.2 --Trainer.lr 0.1` produced 0.2 on
  Trainer in BOTH flag orders) and left a dotted override folded into a
  pre-existing document block at the BLOCK's early position, where a later
  bare document key silently beat it (`--Trainer.lr 0.1` against
  `Trainer: {layers: 8}` + trailing `lr: 0.9` trained at 0.9). Both now
  answer 0.1. Flag order carries meaning: the CLI behaves exactly as if its
  keys were appended to the end of the config, in the order typed — last
  typed wins where flags overlap. Known accepted trade: re-seating a
  pre-existing block moves its unrelated keys' precedence with it (pinned as
  documented behaviour in the seating group of
  `tests/test_override_broadcast.py`). Rationale: `docs/architecture.md` §4
  → *Amendment: the CLI keys are appended in the order typed*.

- **"Did this override reach anything?" is now answered by confluid's report,
  not guessed.** When CLI overrides were applied, `run_command` wraps DI
  materialization in `confluid.collect_report()` and warns — before the
  command body runs — for every override the report says matched nothing.
  The pre-materialization heuristic (`_warn_unmatched_dotted_overrides`) is
  deleted: it re-derived confluid's addressing model and had been wrong twice
  (glob heads and multi-hop paths were reported "ignored" while the value
  landed). Two visible changes: a BARE override no object accepts now warns
  too (`--max_pcaks 3` used to run the job on defaults, silently — the old
  rule structurally could not see bare keys), and the warning now fires at
  execution time (phase 6) rather than during override application (phase 5).
  `merge_overrides_into_fluids` no longer returns the matched-head set
  (returns `None`); `LiquifyContext` gains a `cli_overrides` field. Requires
  confluid > 0.3.0's report fix (a cascade-delivered leaf satisfies its
  glob-registered candidate). A run without CLI overrides does not engage the
  report machinery at all.

- **`liquifai.bridge`: `columns` is typed `Any`** on `ExposeSpec` / `CustomSpec`
  and the `@expose` / `@custom` decorators (was `Tuple[Tuple[str, str], ...]`),
  so a consumer's presenter can accept a richer column shape than a plain
  pairs-tuple — the same "opaque to the engine" treatment `options` already had.
  Inside the provisional `liquifai[bridge]` extra, which sits outside the
  version contract.

- **A bare `--key value` override no longer becomes a constructor argument of a
  `**kwargs` class.** Writing a key into a marker's own kwargs is confluid's
  ADDRESSED channel, so what lands there is passed to the **constructor** while a
  bare cascading key becomes a post-init attribute. `merge_overrides_into_fluids`
  wrote every accepted key there, which erased that distinction — and for a target
  with a `**kwargs` constructor the accept-list is "everything", so *any* bare CLI
  override was delivered as though the user had addressed it at that node. The
  visible failures were a run-identity flag reaching a metric
  (`ValueError: Unexpected keyword arguments: run_name`, raised by the metric
  library from a call site nowhere near the config) and the same flag reaching a
  dataset loader, where nothing raised at all — it silently became part of a cache
  key. Note the asymmetry that made this a CLI-only bug: a top-level *YAML* key
  stays bare and has always landed as an attribute, so a working config broke the
  moment `--run_name` was added. Such a key is now left in the document for
  confluid's own broadcasting to deliver with the right provenance (new predicate
  `confluid.accepts_any_key`, hence the dependency floor). A class that
  **declares** the key is unaffected and still receives it as a constructor
  argument, so `--num_workers 8` and friends are unchanged.

- **A flat config's top-level keys now reach a command parameter annotated `Any`.**
  DI has always built a parameter annotated with a *configurable class* against the
  loaded document, which is what makes broadcasting work (a top-level YAML key
  injecting into the same-named constructor parameter). A parameter annotated `Any`
  took a different route — the raw `Fluid` was deep-flowed in isolation — so every
  top-level key was dropped, and dropped **silently**: a `dataset:` became `None`, a
  `max_epochs: 3` quietly reverted to the parameter default and the run looked
  configured. This is not an edge case: a generic runner (one command that executes
  a trainer, an evaluator or a converter, whichever the YAML names) cannot annotate a
  single class, so `Any` is the only honest annotation. `di.deep_flow` now takes an
  explicit `context=` — the loaded document — and builds document-shaped `Fluid`s with
  `confluid.materialize` against it. An already-built instance's `Fluid` attributes are
  deliberately *not* broadcast into; `!lazy:` still stays deferred.

- **Error messages no longer lose bracketed text to Rich markup.** The failure
  renderer interpolated untrusted exception text into a markup string, so any
  bracketed run Rich read as a style vanished — an install hint reading
  `pip install 'myapp[extra]'` printed as `pip install 'myapp'`, a wrong command
  handed to the user with no sign anything was lost. The message is now escaped;
  the `Error:` prefix keeps its styling.

## [0.1.0] — 2026-07-27

_First public release, published to PyPI as `liquifai` (tag `v0.1.0`)._

### Architecture review follow-ups (2026-07-26)

- **`core.py` no longer parses global flags.** `_parse_globals` and
  `_bind_dimension_flags` moved to a new `liquifai/flags.py` as
  `parse_globals(tokens) -> GlobalFlags` and `bind_dimension_flags(...)`; the
  historical 5-tuple return became the named `GlobalFlags` record, so `_prepare`
  no longer positionally unpacks five values. Both now take and return
  `Token`s and skip post-`--` literals, so a protected value can never be read
  as a flag (`app run -- --debug` keeps `--debug` as a value).
- **Config promotion records its provenance** *(new)*. Promotion is eager — a
  bare token becomes the config the moment a matching YAML exists in any search
  tier, so a stale `~/.config/<app>/report.yaml` silently swallows
  `app run report` that meant `report` as a positional. Every promotion is now
  logged at TRACE, and one resolved from OUTSIDE the working directory
  additionally at DEBUG, naming the token and the file. The log fires from
  `_prepare`, not from the router: routing is phase 1 and loggair is only
  configured in phase 4, so a `debug`/`trace` call at the decision site is
  dropped. `Invocation` gained `config_token` to carry the raw token that far.
  New `examples/promotion_app.py` exercises all four outcomes (CWD,
  `./config/`, an XDG file that swallows a positional, and no match) against
  a sandboxed temp workspace.
- **Removed**: the `CliRouter` class (routing is the stateless
  `router.route(app, argv)`; `router.py` keeps the real content — the `_AppNav`
  adapter and the promoted-config resolver) and `liquifai/pipeline.py` entirely
  (`ConfigPipeline` was a chainable class with three methods and two call
  sites; the override step is the pure `overrides.apply_overrides`, the load
  step is two lines inline in `_bootstrap`). Generalised into a rule in
  `AGENTS.md`: **no stateless wrapper classes** — a type with one field and one
  method is a function.
- **Breaking (internal)**: `core.LiquifyApp._parse_globals` /
  `._bind_dimension_flags` are gone (use `liquifai.flags`);
  `_apply_overrides` takes `Token`s; `Invocation` gained a required
  `config_token` field.

- **Broadcast opt-outs are no longer bypassed by CLI overrides** *(bug fix)*.
  liquifai computed its own accept-list to decide which config nodes an
  override reached, and it diverged from confluid's on four counts: a
  `**kwargs` constructor (confluid accepts everything, liquifai accepted only
  the literal parameter name), `__init__`-body slots (reachable in YAML,
  invisible to the CLI), and — the actual bug — BOTH broadcast opt-outs. A
  class marked `@configurable(broadcast=False)` or a parameter typed
  `NoBroadcast[T]` correctly refused a bare YAML key while `--lr 0.9` went
  straight through. The local accept-list is deleted; `merge_overrides_into_fluids`
  now asks confluid, mapping the two CLI forms onto the two predicates it
  exports: dotted `--<name>.<key>` (addressed) → `accepts_key`, flat
  `--<key>` (bare broadcast) → `accepts_broadcast`. Requires
  `confluid>=0.1.0` with those predicates. The Fluid walker is also cycle-safe
  now, matching its `expand_strings`/`deep_flow` siblings.
- **`--` ends option parsing** *(new)*. Everything after a bare `--` is a
  literal value — never an option, never an override, and it never stops
  positional consumption. A positional whose value starts with a dash
  (`seek -- -5 /tmp/x`) was previously unrepresentable: both tokens fell
  through to the override parser as "unrecognized" and the command ran on
  defaults. An unclaimed literal gets its own warning, so nothing after `--`
  vanishes silently either.
- **Completion resolves a promoted config through confluid's search tiers**
  *(bug fix)*. TAB tested the typed path as-is, so with a `./config/foo.yaml`
  layout — which dispatch resolves and loads for real — the entire
  config-present branch was dead: TAB offered the command's signature flags
  and never the YAML's own override keys. It now resolves the same four tiers
  dispatch does (`./`, `./config/`, XDG), lazily, so the hot path stays
  stdlib-only until a config is actually on the line.
- **One argv walk instead of two** *(internal)*. The dispatcher and the
  completion engine each implemented the descent to
  (sub-app, command, promoted config, positionals); the copies drifted into
  the bug above. Both now run `walk.walk_invocation` over a `Nav` protocol
  (`router._AppNav` for live app objects, `engine._TreeNav` for the serialized
  tree). Side effect: a value-taking global flag now owns the next token in
  dispatch too, so `app --level run` is a flag/value pair rather than the
  `run` command.
- **Library code raises; only `run()` exits** *(behaviour change)*. The
  missing-config and unknown-command paths used to `console.print` +
  `sys.exit(1)` from inside a `LiquifyApp` method, hard-exiting any process
  that embedded an app. They now raise the new `ConfigNotFoundError` (a
  `FileNotFoundError`) and `UnknownCommandError` (a `ValueError`), which
  `run()`'s existing failure handler renders identically — same message, same
  exit code, same `--debug` propagation.
- **`liquifai[bridge]` extra** *(new)*. The provisional `liquifai.bridge`
  subpackage is now explicitly outside the version contract: an opt-in extra
  to declare in consumer metadata, plus `__provisional__` / `__extra__`
  markers and a rationale record. It carries no requirements today.
- **`HelpLayout` is a closed `Literal`**. `layout: str` in `_show_help` /
  `report.show_configuration` became `Literal["table", "lines"]` — a typo
  used to fall through silently to the table branch.
- **Removed**: `liquifai/discovery.py` (`get_configurable_paths` duplicated
  `confluid.get_hierarchy_from_instance`, which `report.py` actually uses),
  `CompletionController` (a five-method pass-through to five module
  functions), `Invocation.cmd_name` (write-only), and
  `overrides.accepted_override_keys` with its `core._accepted_override_keys`
  alias.
- **Breaking (internal)**: `Invocation.remaining_argv` (`List[str]`) is now
  `Invocation.remaining_tokens` (`List[Token]`), so later phases can tell an
  option from a post-`--` literal.
- **New**: `docs/architecture.md` — six decision records covering the
  hand-rolled parser, out-of-process completion, the shared walk, who owns
  settability, how positionals bind, and the bridge's stability boundary.

- **Double-TAB forces a completion value-cache refresh (bash)**: the lazy
  self-heal only fires when a positional's value cache is missing or older than
  5 min, so a cache that is fresh-by-age but wrong (an item deleted upstream)
  would keep showing the stale value. Pressing TAB a second time now forces the
  refresh regardless of age — bash forwards `$COMP_TYPE` (the readline
  completion type) to `liquifai-complete`, which reads a repeated/list TAB as
  "refresh now" and bypasses the age gate. Only the age gate is bypassed — the
  spawn throttle still applies, so a burst of double-TABs triggers at most one
  refresh per completion session. Still detached: the double-TAB shows the
  current cache, the next TAB shows the corrected list.
  bash-only (zsh/fish have no equivalent signal); needs a `--install-completion`
  re-run to pick up the updated wrapper.
- **`core.py` slimmed**: all Rich help rendering now lives in `report.py`
  (`show_command_index`/`show_global_options` join `show_configuration`), and
  the shell-completion flag interception moved to a `completion_cli.py` module,
  leaving `core._show_help` as pure orchestration.
- **Completion/help treat positionals and boolean flags correctly**
  (2026-07-16): a declared positional is advertised only by its
  `<placeholder>`/cached-value hint — its `--flag` spelling no longer appears
  in TAB candidates or the `--help` options table (which now renders a
  dedicated "Positional Arguments" block); the spelling still parses. The
  completion tree (cache v6) records `bool`-typed flags, so a store-true flag
  (`--append`) no longer opens a value slot (which silenced completion and
  made the shell fall back to filenames) — same for global non-value flags
  and the self-contained `--key=value` / `--key+` / `--key-` forms. Options
  already typed on the line drop out of the suggestions, and a positional
  supplied via its flag spelling counts as filled for the hint.
- **`examples/linefit/` training-style showcase app**: an installable CLI in
  the Lightning-CLI shape — `fit`/`validate`/`test`/`predict` script commands
  with config promotion and signature DI, YAML `!class:`/`!lazy:` wiring of
  model/data/optimizer (the optimizer deferred until the run supplies the live
  model), dotted CLI overrides, an app-side `print-config` verb dumping the
  merged config as a reloadable recipe, and the failure contract. Runs fully
  offline; CI drives every verb via its `run.py` self-test (the
  `examples/*/run.py` glob).
- **`examples/pypeek/` showcase app**: a small, installable PyPI query CLI
  demonstrating the whole surface end to end — operations → CLI (+ MCP), a
  `@configurable` client with CLI override broadcast, static (installed
  distributions, offline) + dependent (live PyPI versions) positional
  completion with the lazy self-heal cache, the failure contract, dry-run,
  and the `liquifai.apps` entry-point declaration.
- **XDG config search paths**: relative config paths (promoted script-command
  tokens and `--config` values) resolve through confluid's search tiers —
  `./` → `./config/` → `~/.config/<app-name>/` → `~/.config/confluid/` →
  `$XDG_CONFIG_DIRS` — with the confluid app name set to the running app's
  name at startup. Note this makes config promotion more eager: a positional
  token is consumed as a config path when a matching YAML exists in any tier.
- **Core framework**: `LiquifyApp` with the strict 5-phase bootstrap
  lifecycle, `@command` / `@script_command` (config promotion, `flow_mode`),
  confluid-driven dependency injection, CLI overrides with broadcast,
  sub-apps with aliases, positional arguments, `--docs`, the typed
  exception hierarchy, and shell completion (fast stdlib-only path, dynamic
  + dependent positional value providers).
- **Operations model**: pure operations register once via `@app.operation`
  and surface as auto-generated CLI commands (`build_commands()` + the
  context-factory/presenter hooks) and as MCP tools (`make_mcp_tools`).
  This is the ONE ops-registration path — a transitional
  `@command(presentation=...)` dual-mode existed pre-release and was
  removed before the first tag.
- **`liquifai.bridge` — declarative SDK-to-operations bridge (PROVISIONAL).**
  Turn a Python SDK client's methods into liquifai operations (and therefore
  CLI commands + MCP tools) by decorating a subclass of the real SDK class:

  - `SdkBridge(conn_cls, configure=, adapters=, policies=, target=,
    shape_status=)` + the `@bridge.group(...)` class decorator; group
    registration is **per-instance** state, so two bridged apps in one
    process cannot collide.
  - `@expose` (declarative — the method name is the SDK method; a spec of
    `P` params maps CLI args onto SDK kwargs) and `@custom` (the conn-first
    custom-body escape hatch).
  - Built-in `call` / `items` policies; SDK-dialect surfaces (e.g. a
    platform's paginated `list` vocabulary) are consumer-registered
    `OpPolicy` plugins — consumer-dialect code never lands in liquifai.
  - `liquifai.bridge.shaping`: stdlib-only result/parsing helpers
    (`record_to_dict` reflection ladder, `jsonify`, `dry_descriptor`
    contract, `format_call`, `records_of` / `items_result` /
    `filter_records` / `require`, `parse_csv` / `parse_kv` / `parse_tags`,
    `DEFAULT_ADAPTERS`).
  - Unknown policy / adapter keys raise `CommandDefinitionError` at
    decoration time, not at first call.

  Provisional: single production consumer so far (sairen); the API may
  change in 0.x minor releases without deprecation, and the subpackage is
  deliberately not re-exported from the top-level `liquifai` package.
  Extracted from sairen's decorator bridge; sairen keeps only its MAF
  dialect (list policy + `resources` adapter) as plugins.
