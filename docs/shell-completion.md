# Shell Completion

Every LiquifyApp ships with bash, zsh, and fish tab completion. Candidates
include sub-commands, sub-app names, global flags, each command's own
`--<option>` flags (derived from its function signature — so a plain
`@command` like `run list` completes `--experiment`, `--status`, …, and a
`@script_command` whose argument is a `@configurable` completes its nested
overrides), YAML files for `@script_command` configuration arguments, and
`--<key>` override suggestions derived from the loaded config. A bare
`<cmd> <TAB>` reveals the command's options directly — for a `@script_command`
they appear *alongside* the config-file candidates (so
`train <TAB>` shows both the YAML files to pick and the trainer overrides),
and narrowing with `--<TAB>` drops the files.

**Option flags use the same shortest-unique paths as `--help`.** Completion
runs the command's override paths through the *exact same* confluid functions
(`get_hierarchy` + `shortest_unique_paths`) that build the `--help` options
table, so the two never disagree: a uniquely-named leaf shows as `--class_name`
(not the noisy `--converter.class_name`), and a leaf shared by two sub-objects
keeps just enough prefix to disambiguate (`--model.lr` vs `--optim.lr`). Both
the short flat form and the fully-dotted form work as overrides at runtime;
completion only *suggests* the short one.

**Positionals are advertised as `<placeholders>`, never as flags.** A declared
positional (`create <name> <source_version>`) is hinted with `<name>` /
`<source_version>` (or real cached values — see below) at its slot; its
`--flag` spelling is *excluded* from both the completion candidates and the
`--help` options table, which instead renders a dedicated "Positional
Arguments" block. The flag and `key=value` spellings still **parse** at
runtime (positional, `key=value`, and `--flag` forms interoperate) — they just
aren't advertised. A positional supplied via its flag spelling counts as
filled: the `<placeholder>` hint moves past it.
The default command's positional is hinted at a *bare* prompt too — `my-app
<TAB>` lists `<workspace>` (or a script default's config files) beside the
command names, because a leading token binds to the default command without
its name (see [Default command redirection](commands-and-di.md#default-command-redirection)).

**Completion is type- and state-aware at flag positions.**

- A **boolean** flag (`append: bool = False` → `--append`, store-true) does
  not open a value slot: `… --append <TAB>` keeps offering the remaining
  flags. Only a *value-taking* flag (`--target_version <TAB>`) stays silent so
  the shell's default filename completion can fill the value. Global boolean
  flags (`--debug`) and the self-contained `--key=value` / `--key+` /
  `--key-` forms behave the same way.
- Flags **already typed** on the line drop out of the suggestions — in any of
  the override grammar's spellings (`--key value`, `--key=value`,
  `--key+`/`--key-`, `+key`, bare `key=value`). A repeated flag still parses
  (last write wins); it just isn't offered again.

**A `@script_command`'s config contributes its own override keys.** Once a
config file is on the line, TAB offers that YAML's keys alongside the command's
signature flags:

```console
$ my-app train experiment <TAB>
--learning_rate  --hidden_units  --threshold  --config  --level  …
```

The config token resolves through the same search tiers dispatch uses (`./`,
`./config/`, then the XDG dirs), so a `config/experiment.yaml` layout completes
exactly like one in the working directory. (Completion used to test the typed
path as-is, which silently limited this to the CWD — see
[Architecture Decisions §3](architecture.md).)

> **Note:** the option flags are baked into a per-app cache
> (`~/.cache/liquifai/<app>.json`) that is refreshed automatically every time
> the app runs (including on `--help` and `--install-completion`). After
> upgrading liquifai, run the app once (e.g. `my-app --help`) so newly
> surfaced completions appear.

```bash
my-app --install-completion          # auto-detects $SHELL, appends to your rc file
my-app --install-completion zsh      # explicit shell
my-app --show-completion bash        # print the script to stdout (manual install)
```

After installing, restart your shell (or `source ~/.zshrc` / `~/.bashrc`).
For fish the script is written to `~/.config/fish/completions/<app>.fish`
and auto-loads in the next session.

## The second TAB lists the candidates grouped, with their help

In bash and zsh, the second TAB groups what can be typed next, each with its help, like `--help` does: the
commands, the command's arguments, the command's own options, then the global options:

```console
$ my-app <TAB><TAB>
commands of my-app
  open                          Serve a workspace.
  stop                          Stop the server.
arguments of my-app open
▸ <workspace>                   the workspace file to serve
options of my-app open
  -b, --background              run detached
  --port PORT                   the port to serve on (8787)
global options
  -c, --config PATH             Configuration file.
  -d, --debug                   Enable debug mode.
  …
$ my-app
```

The arguments group says each argument's state: one you typed shows its value, one still missing shows as
`<name>` with its help, and the next one's values — or a script command's config files — are listed under it. It
stays above the options, so after `--` you still see what is missing:

```console
$ my-app fetch alpha --<TAB><TAB>
arguments of my-app fetch
  name                          alpha
▸ <version>                     its version
global options
  …
$ my-app fetch alpha --
```

With a config on the line, the settings its author wrote first come before the command's options: the top-level
keys of that file, in the file's order, then the scopes it and the files it includes declare (its own first; a scope
declared in both is one row), then the keys each included file writes that the config does not, under the include
as the config writes it. The object the config binds (`runnable`) is never offered — its parameters are:

```console
$ my-app run catalog.yaml --<TAB><TAB>
arguments of my-app run
  config                        catalog.yaml
options of catalog.yaml
  --setup_folders               The folders searched. ([])
  --setups_per_folder           0 = every setup (0)
scopes of catalog.yaml
  -s quick                      A quick run: 20 setups a folder.
options of pkg://my-app/config/base.yaml
  --workers_per_run             Runs at once. (1)
options of my-app run
  --dry_run                     Run nothing.
runnable (BuildCatalog)
  --overwrite                   Catalog every setup again instead of resuming.
  --workers                     Processes reading setups at once. (4)
global options
  …
```

for a config written as

```yaml
setup_folders: []
setups_per_folder: 0    # 0 = every setup

# A quick run: 20 setups a folder.
quick: !scope:quick
  setups_per_folder: 20

runnable: !class:my_package.catalog.BuildCatalog
  source_dirs: !ref:setup_folders
  max_cases_per_dir: !ref:setups_per_folder
```

Each `!class:` block gets a group of its own, titled by its path and class — the shallowest first, then in the
order the document writes them — listing every parameter of that class, written in the config or not
(`--overwrite` above), each with its `Args:` help and the value the config writes, else its default; a yes/no
parameter shows none. A parameter a top-level key already feeds — written `!ref:<key>` (`source_dirs:
!ref:setup_folders` above), or not written by its block and named like a top-level key, which is broadcast into it
— is listed once, as that key, never again with its block. A key's help is the comment lines directly above it (a section rule such as `# -- Knobs -----` is no key's help), else the comment at the end of its line — carried on through the comment lines below it whose `#` stands in the same column — else the `Args:` help
of the class parameter it feeds — through `!ref:`, or by its name when a parameter is named like it. A key inside a
`!class:` marker shows that class's `Args:` help, read from the class's source file (the class is not imported, so
the TAB stays fast). `my-app run catalog.yaml --help` shows the same blocks, in the same order, and a table per object the config builds
— a `!class:` block the command's objects never reach (one only a list item references) included, titled as its TAB
group.

A config that starts other runs lists their options too, after its own. A class whose parameter names a config another
run reads (a workflow step that runs `other.yaml`) is registered by its package, and no class is imported:

```toml
[project.entry-points."liquifai.config_refs"]
"mypkg.workflow.RunConfig.config" = "mypkg.workflow:RunConfig"
```

For `my-app run flow.yaml`, whose `steps:` hold `RunConfig` blocks, the listing adds `options of the runs` (the runs'
top-level keys) and `options of the runs' runnable (BuildCatalog)` (the parameters of their top-level blocks), each key
bare as it is typed (`--overwrite`, `--workers`), helped by the run's own file, and marked `[2 of 4 runs]` when not
every run has it. A key the flow lists itself is not repeated, and a run that cannot be read lists nothing. What a
typed key reaches is the command's to say (liquifai only lists): a command that runs workflows may hand a key the
workflow does not use to every run.

A top-level mapping some class parameter reads through `!ref:` is a group of knobs — `flow: {only: [], workers: 2}`
beside `only: !ref:flow.only` lists `--flow.only` and `--flow.workers`, each with its own comment, and TAB offers them
in full: `--workers` alone is another key (the one a class parameter takes). A mapping nothing reads stays one row.

The line stays as you typed it; keep typing or TAB again. Only the candidates the typed word matches are listed
(`--b<TAB><TAB>` shows `options of my-app serve` alone), and an option you already typed drops out. A command's
help is the first line of its docstring, an argument's or option's its `Args:` line. The first TAB is unchanged: it still fills in the part the matches share. An option's values
(`--port <TAB>`) are listed as before.

bash shows its own list instead (sorted alphabetically) whenever liquifai cannot draw its own reliably: the cursor
is inside the line, the line is wider than the terminal, the list is taller than it, or bash is older than 4.4
(macOS's `/bin/bash`). zsh shows the same groups through its own completion listing, so no such limits apply there.
fish lists the candidates as before.

In zsh, which measures a row's colour codes as characters, a long coloured row is cut a little earlier so it never
runs past the terminal's edge.

In a colour terminal the listing is coloured: the group titles bold cyan, command names blue, options bold with
their value's placeholder (`PATH`) dim cyan, a typed argument green, a missing one yellow, help dim. An option that
takes a value shows its default after its help (`the port to serve on (8787)`), and the argument to type next is
marked `▸`:

```console
$ my-app fetch alpha --<TAB><TAB>
arguments of my-app fetch
  name                          alpha
▸ <version>                     its version
```

The colour follows `LIQUIFAI_COMPLETION_COLOR`, read on every TAB:

```bash
export LIQUIFAI_COMPLETION_COLOR=never   # auto (the default), always or never
```

`auto` colours it unless `NO_COLOR` is set or the terminal is `dumb`.

To go back to the shell's own sorted list everywhere, set:

```bash
export LIQUIFAI_COMPLETION_LIST=plain   # grouped (the default) or plain; read on every TAB
```

An installed completion script predating this listing keeps the old list: run `my-app --install-completion`
again to get it.

## Aliases

Shell aliases don't inherit completion automatically (bash and zsh bind
completion to specific command names, not to alias expansions). Use
`liquifai-bind-alias` to wire any alias up:

```bash
alias mt='my-app train'
liquifai-bind-alias mt my-app train
```

The first argument is the alias name; the rest is what the alias expands
to. `mt cfg.yaml<TAB>` then completes with the same `--key` suggestions
you'd get from `my-app train cfg.yaml<TAB>`.

## Workspace-local installation (avoid touching `~/.bashrc`)

`<app> --install-completion` writes into the user's global rc file. For
multi-project workspaces it's often nicer to keep completion confined to
a project-local rc that your `project.bashrc` sources, so a fresh checkout
gets working completion without polluting `~/.bashrc`. Use the bundled
`liquifai-install-completions` console script:

```bash
# Discover every Liquifai app in the active venv and install completion
# blocks for all of them into a single project-local rc fragment.
liquifai-install-completions --target-rc ./.project.bashrc.completion

# Or pin to a specific list of apps.
liquifai-install-completions --target-rc ./.project.bashrc.completion my-app other-app

# Then in your project.bashrc:
#   [ -f ./.project.bashrc.completion ] && source ./.project.bashrc.completion
```

Auto-discovery has two tiers:

1. **Entry-point group (preferred — instant).** An app declares itself in the
   `liquifai.apps` entry-point group; discovery then reads it straight from
   installed dist metadata (milliseconds, deterministic, immune to probe
   timeouts):

   ```toml
   # pyproject.toml — name = the app/binary name, value = the LiquifyApp instance
   [project.entry-points."liquifai.apps"]
   my-app = "my_app.cli:app"
   ```

   Entry-point changes need an (editable) reinstall to become visible — the
   same rule as `confluid.configurables`.

2. **Probe fallback (slow — for apps that haven't opted in).** Remaining
   executables in `sys.prefix/bin` are probed with `--show-completion bash`,
   keeping the ones that emit Liquifai's completion marker. A Liquifai app
   handles that flag early, but a heavy app still imports its full stack
   (torch, Lightning, …) at module load *before* the handler runs, so an
   individual probe is **not** cheap. The probes run concurrently (a small
   bounded thread pool) so a populated ML venv resolves in tens of seconds
   instead of minutes.

## Dynamic positional values (complete `<name>` from a live source)

By default the `<name>` placeholder is just a hint. A command can instead make
a positional complete with **real values** from a provider — e.g. complete
`my-app dataset download <name>` from `dataset list`:

```python
def dataset_names() -> list[str]:           # any Callable[[], list[str]]
    return [d["name"] for d in fetch_datasets()]   # may import the SDK / hit the network

@sub.command("download", positionals=["name"], completions={"name": dataset_names})
def download(name: str = "", path: str = "."): ...

# or, wired separately from the decorator (e.g. to dodge an import cycle):
sub.set_completions("download", {"name": dataset_names})   # before build_commands()
```

How it stays fast and offline-safe:

- The provider runs **only at refresh time** (`my-app --refresh-completions`),
  never on the TAB hot path. Its result is cached under
  `~/.cache/liquifai/<app>.values/`.
- `liquifai-complete` reads that JSON cache and offers the values for the
  `<name>` slot (prefix-filtered like any candidate). No cache yet → it falls
  back to the `<name>` placeholder. A provider that raises (offline / no auth)
  is skipped — completion silently degrades to the placeholder.
- **Self-heals on first use.** A static positional whose value cache is missing
  or stale (`> DEPENDENT_REFRESH_TTL`, 5 min) is filled the same way dependent
  ones are (see below): the first TAB returns the placeholder instantly **and**
  kicks off a *detached, throttled* background refresh, so a freshly-added
  positional (e.g. a new `run list <experiment>`) populates itself on the **next**
  TAB — no manual `--refresh-completions` required.
- **A missing or outdated command-tree cache self-heals too.** No
  `~/.cache/liquifai/<app>.json`, or one written by an older liquifai, completes
  nothing on that TAB (bash then lists files) and detaches
  `my-app --refresh-completions` in the background, so the **next** TAB works. That
  refresh also runs every value provider, so a provider that queries a server does so
  then. Same throttle and `LIQUIFAI_NO_LAZY_COMPLETE=1` opt-out as the value caches;
  the throttle marker is `~/.cache/liquifai/<app>.pending`.
- **Refresh-everything is explicit by default**: run `my-app --refresh-completions`
  to (re)populate ALL value caches at once. Opt into automatic background refresh by
  setting `LIQUIFAI_BG_REFRESH=1` — then a successful run refreshes stale caches
  (>10 min) in a detached daemon thread, never blocking the command. It is OFF
  by default. A sub-app alias (`ds` for `dataset`) shares the canonical
  command's value cache.
- **Prefix matching is case-insensitive**: `cifar<TAB>` finds `CIFAR_…`.
- **Values with spaces work.** A candidate like `My Dataset V2` is transported
  as one token and emitted backslash-escaped so the shell inserts it as a single
  argument. The bash wrapper forwards `$COMP_LINE` / `$COMP_POINT` so
  `liquifai-complete` re-tokenizes the raw line quote-aware (bash's own
  `$COMP_WORDS` splits on spaces); the zsh and fish wrappers newline-join their
  word arrays. **Re-run `--install-completion`** after upgrading liquifai so the
  installed wrapper matches: an older bash wrapper has no `$COMP_LINE`, and
  shatters a value with spaces.

### Dependent positionals (a later `<version>` that depends on an earlier `<name>`)

A provider that takes **one argument** receives the already-typed earlier
positionals, so a second positional can complete from the first — e.g.
`download <name> <version>` where versions depend on the chosen dataset:

```python
def dataset_names() -> list[str]:                      # static (0-arg)
    return [d["name"] for d in fetch_datasets()]

def dataset_versions(inputs: dict[str, str]) -> list[str]:   # dependent (1-arg)
    return versions_of(inputs["name"])                 # inputs = the typed earlier positionals

sub.set_completions("download", {"name": dataset_names, "version": dataset_versions})
```

At refresh, liquifai **pre-enumerates** the dependent values: for each value of
the prior positional(s) it calls the dependent provider and caches the result
per input combination (capped at `max_combos`, default 200). On TAB,
`download "My Dataset V2" <TAB>` reads the cache keyed by that exact name and
offers its versions — still no provider call on the hot path.

**Self-healing (new / changed / beyond-the-cap values).** Pre-enumeration alone
would freeze a name's versions at the last refresh. So on TAB, if a dependent
slot's per-input cache is **missing or stale** (`> DEPENDENT_REFRESH_TTL`, 5 min),
the fast path returns whatever's cached now (instant — stale values or the
placeholder) **and** kicks off a *detached, throttled* background refresh for that
exact input (`<app> --refresh-completion-value …`). So a brand-new dataset, a new
version, or a name beyond the cap becomes current on the **next** TAB without ever
blocking — no manual `--refresh-completions` needed. Throttled per input so rapid
TABbing can't fork a storm; opt out entirely with `LIQUIFAI_NO_LAZY_COMPLETE=1`.

When a self-heal **actually changes** the values, the next TAB shows a transient
`<<positional>-updated>` hint (e.g. `<version-updated>`) alongside them for a short
window, so you know the background refresh took effect — change-only (an unchanged
refresh shows nothing), and it disappears the moment you type a real value.

### Force a refresh with a double-TAB (bash)

Self-heal only fires when a cache is missing or **older than 5 min**. A cache that
is fresh-by-age but **wrong** — you deleted an item upstream, but it was cached a
minute ago — would otherwise keep showing the stale value until the TTL lapses.

To force it: press **TAB a second time**. bash reports the repeated TAB via
`$COMP_TYPE`, which the wrapper forwards to `liquifai-complete`; liquifai reads it
as "refresh this now" and kicks off the background refresh **regardless of age**.
As always the refresh is detached — the double-TAB itself still shows the current
cache, and the **next** TAB shows the corrected list (a removed item gone, an
added one present; a changed dependent value also gets the `<…-updated>` hint). So
the flow is: `⇥⇥` to trigger, `⇥` again to see it.

Only the *age* check is bypassed — the normal spawn throttle still applies, so
hammering TAB triggers **at most one refresh per completion session**, not one per
keystroke. The throttle gates only the *refresh*, never the *display*: every TAB
still reads the cache fresh, so once the background refresh lands, the third,
fourth, fifth… TAB all show the corrected list without kicking off more refreshes.
(Wait out the throttle window, or edit the line, for another forced refresh.)

This uses bash's `COMP_TYPE`, so it is **bash-only** — zsh/fish have no equivalent
double-TAB signal and keep the age-gated behaviour. It needs the up-to-date
wrapper: **re-run `my-app --install-completion`** (or `liquifai-install-completions`)
once and re-source, otherwise the double-TAB is treated as an ordinary TAB.

### An option's value (`--library <TAB>`)

A `completions=` key that names an OPTION rather than a positional completes that option's value:

```python
@app.command(positionals=["option"], completions={"option": options, "library": lambda: ["unofficial", "complete"]})
def review(option: str = "", library: str = "") -> None: ...
```

`review a --library <TAB>` → `unofficial complete`. Its provider takes nothing, or the positionals
typed so far (`{name: word}`, `{}` when none is) — cached per prefix of them, like a command's
config scopes. A key that names no parameter of the command is refused when it is decorated
(`CommandDefinitionError`, with the closest parameter): a misspelt key would complete nothing.

### A scope (`-s <TAB>`)

With a config on the line — the command's config, or `--config PATH` — `--scope <TAB>` and `-s <TAB>` offer the
scopes that config declares, the ones `scopes of <config>` lists: its own first, then its includes', a keyed one as
`KEY=VAL`, then its `scope_aliases:`. `--scope=<TAB>` completes the same scopes, the flag kept in front
(`--scope=quick`). A scope an earlier `--scope` names is left out:

```console
$ my-app run catalog.yaml -s <TAB>
quick
$ my-app run catalog.yaml -s quick -s <TAB>
$ my-app run -s <TAB>
```

The last two offer nothing: `catalog.yaml` has no other scope, and without a config there is none to offer.

A global option's value completes in its `=` spelling too, the option kept in front: `--config=<TAB>`,
`--log-dir=<TAB>` and `--save-config=<TAB>` offer files, `--scope=<TAB>` the scopes.

### A list's next word (`a,<TAB>`)

After a comma, a positional, an option's value and `--scope` complete the list's next item:
`pictures all a,<TAB>` → `a,b a,c …`, the words already in the list left out. Shells keep a comma
inside the word, so the candidate is the whole list.

### A config key's value (`name=<TAB>`)

With a config on the line, `key=<TAB>`, `--key <TAB>` and `--key=<TAB>` complete the value of a key
that feeds a parameter of a `!class:` block — by its name (a bare key is broadcast to every block
whose class takes it), through `!ref:<key>`, or by its dotted path (`runnable.source.name=`) — when
the class's package registers a provider for that parameter under the `liquifai.values`
entry-point group. The name is the parameter's dotted path, the class as a `!class:` tag spells it:

```toml
[project.entry-points."liquifai.values"]
"mypkg.sources.Catalog.name" = "mypkg.sources:catalog_names"
```

```python
def catalog_names(settings: Mapping[str, str]) -> List[str]:
    """The catalogs a Catalog with these settings can read."""
    return list_catalogs(kind=settings["kind"])
```

```console
$ my-app run run.yaml name=<TAB>
name=small-one  name=small-two
$ my-app run run.yaml kind=huge --name <TAB>
huge-one  huge-two
```

The provider gets the block's other parameters as text: the command line's, else the file's (the
block's own, the key a `!ref:` names, a broadcast top-level key), else the class's defaults as its
source writes them, a yes/no parameter as `true` / `false`. The scopes typed on the line (`-s
folder`) are applied first, so a key a scope gives another meaning completes for the one typed — or,
when the scope leaves no block with a provider, as before. It runs only when its cache is
refreshed, in the app's process: the first TAB for a combination of settings offers nothing and
starts that refresh in the background, the next TAB offers what it listed, and a double-TAB asks
again. A provider that raises caches nothing. A key no installed package registers a provider for
completes as before. bash is given the part after the `=` (it replaces only that part of the word);
zsh and fish get the whole word. `--refresh-completions` does not run these providers: it reads no
config.

### The same values in `--help`

`<command> --help` ends with a "Values" block: each slot with a provider and the values TAB would
offer it, read from the same cache — never by running a provider, which may query a server. A slot
that depends on a positional not typed shows nothing (`download --help` vs `download cifar10
--help`); an empty cache says to run `<app> --refresh-completions`. Long lists show 20 values and a
count.

## Runnable example

[`examples/completion_providers.py`](../examples/completion_providers.py) wires
a static and a dependent provider onto a command's positionals and prints the
candidates each would contribute. Shell interaction itself (TAB, wrappers,
caches) can't run in CI — install the app and try `download <TAB>` live. It also
prints the grouped listing the second TAB shows for `download rfuav v1 --`.
