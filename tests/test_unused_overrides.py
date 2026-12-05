"""``overrides.unused_overrides``: the keys the configuration report says matched nothing, in the order typed.

It is the question ``warn_unused_overrides`` asks, answered as a list, so a command that does something else with such
a key than warn (``recordstream run`` hands it to the runs of a workflow) asks the same one: the report's spelling of a
key is its head when dotted (``--opt.lr`` registers ``opt``), the key itself when bare or glob-headed.
"""

import sys
from pathlib import Path
from typing import Any, List, Tuple

import pytest
from confluid import configurable
from confluid.report import ConfigurationReport

from liquifai import LiquifyApp
from liquifai import overrides as overrides_module
from liquifai.context import set_context
from liquifai.overrides import unused_overrides, warn_unused_overrides


def _report(candidates: List[str], used: List[str]) -> ConfigurationReport:
    report = ConfigurationReport()
    report.add_config_keys(candidates)
    for key in used:
        report.mark_used(key)
    return report


def test_the_unused_keys_come_back_in_the_order_typed() -> None:
    report = _report(["zzz", "lr", "aaa"], used=["lr"])
    assert unused_overrides({"zzz": 1, "lr": 0.1, "aaa": 2}, report) == ["zzz", "aaa"]


def test_a_dotted_key_is_judged_by_its_head_and_a_glob_by_its_whole_key() -> None:
    report = _report(["opt", "**.lr", "model"], used=["model"])
    typed = {"opt.lr": 0.1, "**.lr": 0.2, "model.depth": 3}
    assert unused_overrides(typed, report) == ["opt.lr", "**.lr"]


def test_a_key_the_report_never_saw_is_not_called_unused() -> None:
    """A command that materializes nothing registers no candidates: the answer is empty, never a guess."""
    assert unused_overrides({"lr": 0.1}, ConfigurationReport()) == []


def test_the_warning_names_exactly_those_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    said: List[str] = []
    monkeypatch.setattr(overrides_module.logger, "warning", lambda msg, *a, **k: said.append(str(msg)))
    report = _report(["zzz", "lr"], used=["lr"])
    warn_unused_overrides({"zzz": 1, "lr": 0.1}, report)
    assert len(said) == 1 and said[0].startswith("Override 'zzz' matched nothing")


# -- a typed key the document reads, through a real run ---------------------------------------------------------------


@configurable
class _UnusedOverrideSource:
    """End-to-end fixture: an object that reads its folder from a top-level key of the document."""

    def __init__(self, root: str = "") -> None:
        self.root = root


def _run_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, document: str, *typed: str
) -> Tuple[List[Any], List[str]]:
    """Run a command on ``document`` with the ``typed`` keys: the objects it got, and the keys warned as unused."""
    said: List[str] = []
    monkeypatch.setattr(overrides_module.logger, "warning", lambda msg, *a, **k: said.append(str(msg)))
    seen: List[Any] = []
    app = LiquifyApp(name="unused-app")

    @app.script_command(flow_mode="auto")
    def go(src: Any) -> None:
        seen.append(src)

    config = tmp_path / "cfg.yaml"
    config.write_text(document)
    monkeypatch.setattr(sys, "argv", ["unused-app", "go", str(config), *typed])
    set_context(None)
    app.run()
    return seen, [warning.split("'")[1] for warning in said if "matched nothing" in warning]


READS = [
    ("data_dir: /a\nsrc: !class:_UnusedOverrideSource\n  root: !ref:data_dir\n", "--data_dir"),
    ("paths:\n  root: /a\nsrc: !class:_UnusedOverrideSource\n  root: !ref:paths.root\n", "--paths.root"),
    ("paths:\n  root: /a\nsrc: !class:_UnusedOverrideSource\n  root: ${paths.root}\n", "--paths.root"),
]
READ_IDS = ["reference", "reference-path", "placeholder"]


@pytest.mark.parametrize("document, typed", READS, ids=READ_IDS)
def test_a_typed_key_the_document_reads_is_not_called_unused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, document: str, typed: str
) -> None:
    seen, warned = _run_app(tmp_path, monkeypatch, document, typed, "/z", "--nope", "1")
    assert seen[0].root == "/z"
    assert warned == ["nope"]


@pytest.mark.parametrize("document, typed", READS, ids=READ_IDS)
def test_a_dump_judges_a_typed_key_the_document_reads_as_a_run_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, document: str, typed: str
) -> None:
    dumped = tmp_path / "dump.yaml"
    seen, warned = _run_app(tmp_path, monkeypatch, document, typed, "/z", "--nope", "1", f"--dump-config={dumped}")
    assert seen == []  # a dump runs nothing
    assert "root: /z" in dumped.read_text()
    assert warned == ["nope"]


def test_a_typed_key_nothing_reads_still_warns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    document = "data_dir: /a\nsrc: !class:_UnusedOverrideSource\n  root: /b\n"
    seen, warned = _run_app(tmp_path, monkeypatch, document, "--data_dir", "/z")
    assert seen[0].root == "/b"
    assert warned == ["data_dir"]
