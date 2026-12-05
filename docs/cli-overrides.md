# CLI Overrides

Any token left after the command, positionals, and global flags is parsed as a
config override. All forms interoperate in one invocation:

| Form | Example | Effect |
|---|---|---|
| `--key value` | `--max_epochs 10` | set `max_epochs` (broadcast into matching nested configs) |
| `--key=value` | `--trainer.lr=0.001` | equals form; dotted keys target nested blocks |
| `key=value` | `model.dropout=0.2` | bare form, no dashes |
| `--key+` / `--key-` | `--debug+` | polarity: explicit `True` / `False` |
| `--key` | `--verbose` | implicit `True` — a switch or a config key; an option of another declared type needs a value |
| `+key=value` | `+new_feature=true` | add a new key |
| `~key` | `~trainer.stale` | delete the dotted key from the config |

A token that matches **none** of these forms is not applied and liquifai logs a
**warning** naming it (`Ignoring unrecognized CLI token 'lr' — expected one of:
…`).

**Hyphens and underscores are the same key.** `--custom-node URL` and `--custom_node URL`
both address the parameter `custom_node`, and a dotted key normalises per segment
(`--my-opt.learning-rate` → `my_opt.learning_rate`). This is safe rather than a guess: a
hyphen cannot appear in a Python identifier, so a hyphenated key could not have addressed
a parameter under any spelling. Only **keys** are normalised — a URL or a negative number
keeps its hyphens, and the polarity suffix is read first, so `--default-nodes-` still means
*false* rather than a key ending in a separator.

**A `bool` parameter is a switch.** A parameter the command declares `bool` (or `Optional[bool]`) takes the word
after it only when that word is a yes/no value — `true`, `false`, `yes`, `no`, `on`, `off`, `0` or `1`; any other
word is read on its own, so a switch can stand anywhere on the line:

```text
my-app run c.yaml --dry-run name=x      ->  dry_run=True, and name=x applied
my-app run c.yaml --dry-run false       ->  dry_run=False
my-app run c.yaml --dry-run x           ->  dry_run=True, and the warning: Ignoring unrecognized CLI token 'x'
```

Every other key keeps the `--key value` form: `--count 3`, and a config key, which has no declared type
(`--trainer.fast x` sets `trainer.fast` to `x`).

**An option of another declared type needs a value.** `--name` alone — or `--name --dry-run`, another option right
after it — would put `True` where the command declared text, a number or a list, so the command stops before it
runs:

```text
Error: my-app show: --name needs a value — pass it as `--name <value>` or `name=<value>`
```

A switch, a config key and a parameter without a type annotation keep the implicit `True` (`--verbose`).

**A choice takes only its values.** A parameter typed as a closed set — `plan_format: Literal["text", "json"]`,
`Optional[Literal[...]]`, a union of `Literal`s — refuses any other value before the command runs, whether it was
typed or written as a config key of that name:

```text
Error: my-app show: --plan_format must be one of text, json; got 'xml'
```

The comparison is exact: `JSON` is not `json`. A type mixing a choice with an open type (`Union[int, Literal["auto"]]`)
is not judged.

## How a value is typed

An override value is read as YAML, so it arrives as the type it looks like:
`--max_epochs 10` is an int, `--trainer.lr 0.001` a float, `--tags "[a, b]"` a
list. That is what makes a CLI override and a config key mean the same thing.

**Except when the command already declared the parameter as `str`.** Then the
value is taken exactly as you typed it, because YAML typing can only corrupt
text that was never meant to be parsed:

| You type | `str` parameter | untyped config key |
|---|---|---|
| `--note $'a\nb'` | `'a\nb'` | `'a b'` — YAML folds a multi-line plain scalar |
| `--note "#1 priority"` | `'#1 priority'` | `None` — read as a comment |
| `--note 3:30` | `'3:30'` | `210` — YAML 1.1 sexagesimal |
| `--note 012` | `'012'` | `10` — octal |
| `--note yes` | `'yes'` | `True` |
| `--note "  padded  "` | `'  padded  '` | `'padded'` — stripped |

`Optional[str]` counts as `str`.

**The same holds for a top-level key the config holds as text.** With
`version: latest` in the config, `--version 1.3` arrives as `'1.3'` and
`--version 1.10` as `'1.10'` — read as YAML they would be the floats `1.3` and
`1.1`. Quoting cannot help: the shell removes the quotes of `--version "1.3"`
before the command sees them. The value is then exactly the text typed, so
`--version null` is `'null'` and `--exclude "[a, b]"` the text `'[a, b]'`, not a
list.

Everything else keeps YAML typing: a parameter annotated `int`/`bool`/`list`, a
key the config holds as a number, a list or `null`, a key it does not hold, and
every **dotted** key — `--opt.note` addresses a nested config object, not the
command signature, so the signature cannot vouch for it.

If you need a multi-line value for a key that is *not* a declared `str`
parameter, YAML's block scalar still works:

```bash
mycli run --note $'|-\n  first line\n  second line'
```

## `--` ends option parsing

Everything after a bare `--` is a **literal value**: never an option, never an
override, and it never stops positional consumption. This is how you pass a
value that starts with a dash.

```bash
myapp seek -- -5 /tmp/x     # both bind as positionals
myapp seek -5 /tmp/x        # `-5` reads as an option token; nothing binds
```

A literal that no positional slot claims is reported with its own warning, so
nothing after `--` disappears silently either.

## Short options

A command may declare single-letter aliases. They are **declared**, never derived from the
parameter's first letter — deriving would silently shadow the global shorts (`-c`, `-s`, `-d`,
`-h` are already config / scope / debug / help):

```python
@app.command(short={"p": "port", "b": "background"})
def restart(port: int = 8188, background: bool = False):
    ...
```

```
$ myapp restart -b                 # == --background
$ myapp restart -p 9000            # == --port 9000   (-p=9000 also works)

$ myapp restart --help
                      Options of restart
 Option            Type  Current Value  Description
 -b, --background  bool  False          Start detached.
 -p, --port        int   8188           Port to use.
```

A letter that is reserved by a global, declared twice, longer than one character, or names no
parameter of the command raises `CommandDefinitionError` at **decoration** time — an author's
startup error rather than a user's wrong action. A short is pure sugar: it is expanded to the long
spelling before parsing, so everything downstream sees only `--parameter`, and an **undeclared**
`-x` still reaches the unrecognised-token path.

## Strict flags

By default an override that reaches nothing falls through to the config document, which is
a legitimate pattern for a config-driven app. An app whose commands take **plain values**
has no such fall-through — there, a flag that reaches nothing is indistinguishable from one
that worked. Such an app opts in:

```python
app = LiquifyApp(name="myapp", description="…", strict_flags=True)
```

```
$ myapp launch --custom-nod URL
Error: myapp: unknown option 'custom_nod' — it names no parameter of the 'launch' command
and no key in the configuration. Did you mean 'custom_node'? Declared parameters: …
```

The check is narrow on purpose: only a **bare** key is judged, against the command's own
parameters plus the top-level config keys. A **dotted** key (`--opt.lr`) addresses a nested
object, and whether it was delivered is something only confluid's materialization report
knows — that path keeps its existing post-materialization warning, which sees delivery this
check cannot.

## Which nodes an override reaches

Whether a key may set an attribute is answered by **confluid**, not by
liquifai — the same answer a YAML key gets, so a CLI override and a config key
behave identically:

| Form | Addressing | Reaches |
|---|---|---|
| `--<name>.<key> v` | addressed at the instance whose YAML `name:` is `<name>` | anything that instance can set — constructor params, settable properties, `__init__`-body slots, `**kwargs` targets |
| `--<key> v` | bare: broadcasts across the tree | the same, **minus** nodes that opted out of broadcasting |

The two broadcast opt-outs are declared in code, on the receiving class:

```python
@configurable(broadcast=False)          # no bare key ever lands here
class Pinned:
    def __init__(self, lr: float = 0.1, tag: NoBroadcast[str] = "") -> None: ...
    #                                        ^ this one slot is excluded
```

`--lr 0.9` skips `Pinned` entirely; `--pinned.lr 0.9` still reaches it, because
an addressed write is not a cascade ([Architecture Decisions §4](architecture.md)).

The dotted form is not limited to a single hop — it is confluid's own path
grammar, so the wildcard and multi-segment spellings work from the CLI too:

```bash
myapp run c.yaml --trainer.opt.lr 0.001   # a direct child named `opt`
myapp run c.yaml --trainer.**.lr 0.001    # trainer and every descendant
myapp run c.yaml --**.lr 0.001            # every accepting node in the tree
```

### Overrides are appended to the file, in the order typed

Precedence is **position**: config values are applied in document order and the
last one wins, with no "CLI beats YAML" tier. The CLI contract is therefore one
sentence: **flags behave exactly as if their keys were appended to the end of
the document, in the order typed.** Every override key — bare or dotted — is
re-seated at the end before anything is built; you typed it after the whole
file, so it is applied after the whole file, whether or not the file already
declares the key:

```yaml
run_name: from_yaml       # `--run_name from_cli` wins over this ...
runnable:
  metric: !class:Accuracy
    run_name: at_the_node # ... and over this
```

That includes a value written in a **class-name block** for a dependency-injected
parameter — even a block the file already declares is re-seated when a dotted
flag targets it, so the flag cannot be silently outranked by a bare key written
lower in the file:

```yaml
Trainer:
  layers: 8               # `--Trainer.lr 0.1` re-seats this whole block last,
lr: 0.9                   # so it now beats this — and 0.1 is what trains
```

The file's `${…}` placeholders read a flag as they would a line written at the end of the file — a dotted
`${a.b}` reads the document, a bare `${NAME}` an environment variable:

```yaml
run:
  name: base
output_dir: /runs/${run.name}
```

```bash
myapp where c.yaml                   # output_dir = /runs/base
myapp where c.yaml run.name=pilot    # output_dir = /runs/pilot
```

Because flags are appended *in the order typed*, their relative order matters
exactly like lines in a file — the last flag wins where they overlap:

```bash
myapp run c.yaml --lr 0.2 --Trainer.lr 0.1   # all lr 0.2, except Trainer: 0.1
myapp run c.yaml --Trainer.lr 0.1 --lr 0.2   # the bare flag came last: all 0.2
```

Two consequences worth knowing:

* a head mentioned twice seats at its **last** mention — `--Trainer.lr 0.1
  --lr 0.2 --Trainer.layers 4` puts the whole `Trainer:` block after the bare
  key, so `0.1` wins on Trainer;
* re-seating a block the file already declares moves **all** its keys — in the
  example above, the block's `layers: 8` now also sits after any bare
  `layers:` key the file declares later, and wins where it used to lose.

### When an override reaches nothing

Whether an override actually landed is judged by the configuration engine's own
delivery report — not guessed from the document's shape. One report covers the
typed keys from the moment the document is resolved with them (where a
`${paths.root}` placeholder reads one) through dependency-injection
materialization (where an object takes one, or a `!ref:` reads one). Every
override the report says matched nothing is warned about, before the command
body runs, and `--dump-config` judges them the same way. A dotted key whose head
names no configured instance:

```
Override 'optimizer.lr' matched nothing and was ignored: no configured object is
named 'optimizer' … for a slot declared in code, use the bare form ('--lr 0.001')
or set it inside that object's config block.
```

A bare key that *no* object accepts — most often a typo — is caught the same
way:

```
Override 'max_pcaks' matched nothing and was ignored: no configured object
accepts 'max_pcaks'. Check the spelling against the declared parameters
(`--help` lists them).
```

A bare key that names a bare scope of the configuration (`--quick` beside a
`quick: !scope:quick` block) is a scope meant to be switched on. Only a keyed
scope binds to a flag (`--task seg` is `--scope task=seg`); a bare one is
activated by `--scope` alone, and the warning says so:

```
Override 'quick' matched nothing and was ignored: no configured object accepts
'quick'. The configuration declares a scope 'quick': to activate it, use
`--scope quick` (`-s quick`).
```

A bare key that lands on *some* nodes and not others stays silent — that is
what a document-wide cascade means, not a mistake. So does a key the
configuration reads itself: `--data_dir /z` beside `root: !ref:data_dir`, or
`--paths.root /z` beside `root: ${paths.root}/data`, reached the object through
the document. A top-level key nothing reads — no object takes it, no reference
or placeholder reads it — still warns.

The single source of truth for the global-flag vocabulary and token
classification is `liquifai/grammar.py` (stdlib-only); the parser, `--help`,
and shell completion all derive from it, so they cannot drift apart.
Tokenization (including `--`) and the argv walk shared with completion live in
`liquifai/walk.py`, override parsing/application in `liquifai/overrides.py`,
and annotation-driven dependency injection in `liquifai/di.py`.

## Runnable examples

- [`examples/overrides_app.py`](../examples/overrides_app.py) — drives one app
  through each override form (flag, equals, bare, polarity, add, delete) and a
  deliberately unrecognized token.
- [`examples/broadcast_demo.py`](../examples/broadcast_demo.py) — a bare
  `--batch_size 64` broadcasting into two sibling loaders, plus dotted
  per-loader overrides.
