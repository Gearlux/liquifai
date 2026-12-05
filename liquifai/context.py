from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional

if TYPE_CHECKING:
    from confluid import ConfigurationReport


@dataclass
class LiquifyContext:
    """Stores the runtime state of a Liquify application."""

    name: str
    config_path: Optional[Path] = None
    scopes: List[str] = field(default_factory=list)
    debug: bool = False
    log_level: Optional[str] = None
    console_level: Optional[str] = None
    file_level: Optional[str] = None
    log_dir: Optional[Path] = None
    config_data: Dict[str, Any] = field(default_factory=dict)
    # CLI overrides parsed in phase 5 (``--lr 0.1`` -> ``{"lr": 0.1}``), kept
    # for the post-materialization unused-override check: ``run_command`` wraps
    # DI materialization in ``confluid.collect_report()`` and warns for every
    # key here the report says matched nothing (``overrides.warn_unused_overrides``).
    cli_overrides: Dict[str, Any] = field(default_factory=dict)
    # The report that judges ``cli_overrides``, ONE across phases: opened when phase 5 resolves the document again
    # with them (a ``${a.b}`` placeholder that reads a typed key counts it as used), continued around DI and the
    # ``--dump-config`` build (an object that takes a key, or a ``!ref:`` that reads one, counts it too).
    override_report: Optional["ConfigurationReport"] = None
    # The host facts this run resolved (:mod:`liquifai.host`) — ``{"os": "darwin",
    # "device": "mps"}``. They reach a config TWICE: as scope activations (already
    # merged into ``scopes`` above) and as the ``platform:`` key injected into the
    # document, which is what makes ``${platform.os}`` resolvable.
    host_facts: Dict[str, str] = field(default_factory=dict)
    # Resolved YAML tree: ``config_path`` plus every transitively
    # ``include:``-d file in load order. Populated by the CLI bootstrap when
    # confluid resolves the include graph; consumers (e.g. matrainer's
    # trainer) read this to log the full configuration as a run artifact.
    included_paths: List[Path] = field(default_factory=list)
    # The config as read (``until="raw"``, the host facts merged in), before confluid resolved it, and the
    # positionals bound into it (phase 4b). Phase 5 resolves the raw document again with the positionals and the
    # command-line keys appended as its last lines, so a ``${run.name}`` placeholder sees ``run.name=zz`` as it
    # would a line written at the end of the file (``core.LiquifyApp._resolved_with_lines``).
    raw_document: Any = None
    bound_positionals: Dict[str, Any] = field(default_factory=dict)
    # ``--dump-config[=PATH]`` / ``--save-config PATH`` (:mod:`liquifai.dump`): write the resolved configuration —
    # printed when ``dump_config`` names no path — and, for ``--dump-config``, run nothing.
    dump_config: bool = False
    dump_config_path: Optional[Path] = None
    save_config: Optional[Path] = None

    # The loaded logger instance
    logger: Any = None


# The active context, held in a ContextVar (not a bare module global) so
# concurrent in-process embeddings — threads, asyncio tasks (e.g. an MCP
# server running commands) — each see their own context. Mirrors confluid's
# own ContextVar migration. For the ordinary single-threaded CLI process the
# behavior is identical to the old global.
_active_context: ContextVar[Optional[LiquifyContext]] = ContextVar("liquifai_active_context", default=None)


def get_context() -> Optional[LiquifyContext]:
    """Get the currently active Liquify context."""
    return _active_context.get()


def set_context(ctx: Optional[LiquifyContext]) -> None:
    """Set the active Liquify context (``None`` clears it, e.g. between tests)."""
    _active_context.set(ctx)
