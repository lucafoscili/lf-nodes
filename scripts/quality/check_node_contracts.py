#!/usr/bin/env python3
"""Statically validate the public contracts of LF Nodes modules.

This checker deliberately uses only the Python standard library and parses node
sources without importing them.  That keeps it usable in a lightweight CI job
where ComfyUI and the node runtime dependencies are unavailable.
"""

from __future__ import annotations

import argparse
import ast
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Sequence


CLASS_MAPPINGS = "NODE_CLASS_MAPPINGS"
DISPLAY_MAPPINGS = "NODE_DISPLAY_NAME_MAPPINGS"
# Historical public socket names that contain ``_list`` but intentionally
# serialize one scalar collection.  Keep this allowlist exact and small: new
# list-named sockets must use Comfy's real list transport.
LEGACY_SCALAR_LIST_OUTPUTS = {
    ("LF_SetValueInJSON", "json_list"),
}


@dataclass(frozen=True)
class Finding:
    """One deterministic, source-addressable contract defect."""

    path: str
    line: int
    column: int
    code: str
    message: str

    def render(self) -> str:
        return (
            f"{self.path}:{self.line}:{self.column}: "
            f"{self.code}: {self.message}"
        )


@dataclass(frozen=True)
class MappingEntry:
    key: str
    value: ast.expr
    path: str
    line: int
    column: int


@dataclass(frozen=True)
class CheckResult:
    findings: tuple[Finding, ...]
    python_files: int
    public_mappings: int


def _source_position(node: ast.AST) -> tuple[int, int]:
    return getattr(node, "lineno", 1), getattr(node, "col_offset", 0) + 1


def _assignment_values(
    statements: Iterable[ast.stmt], names: set[str]
) -> Iterator[tuple[str, ast.expr, ast.AST]]:
    """Yield direct assignments to selected names in their source order."""

    for statement in statements:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name) and target.id in names:
                    yield target.id, statement.value, target
        elif isinstance(statement, ast.AnnAssign):
            target = statement.target
            if (
                statement.value is not None
                and isinstance(target, ast.Name)
                and target.id in names
            ):
                yield target.id, statement.value, target


def _literal_string(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _parse_mapping(
    *,
    path: str,
    mapping_name: str,
    value: ast.expr,
    assignment_node: ast.AST,
    findings: list[Finding],
) -> list[MappingEntry]:
    if not isinstance(value, ast.Dict):
        line, column = _source_position(assignment_node)
        findings.append(
            Finding(
                path,
                line,
                column,
                "MAPPING_NOT_LITERAL",
                f"{mapping_name} must be a dictionary literal",
            )
        )
        return []

    entries: list[MappingEntry] = []
    for key_node, value_node in zip(value.keys, value.values):
        if key_node is None:
            line, column = _source_position(value_node)
            findings.append(
                Finding(
                    path,
                    line,
                    column,
                    "MAPPING_UNPACK",
                    f"{mapping_name} cannot contain a ** mapping expansion",
                )
            )
            continue

        key = _literal_string(key_node)
        if key is None:
            line, column = _source_position(key_node)
            findings.append(
                Finding(
                    path,
                    line,
                    column,
                    "MAPPING_KEY_NOT_LITERAL",
                    f"{mapping_name} keys must be string literals",
                )
            )
            continue

        line, column = _source_position(key_node)
        entries.append(MappingEntry(key, value_node, path, line, column))

        if mapping_name == DISPLAY_MAPPINGS and _literal_string(value_node) is None:
            value_line, value_column = _source_position(value_node)
            findings.append(
                Finding(
                    path,
                    value_line,
                    value_column,
                    "DISPLAY_NAME_NOT_LITERAL",
                    f"display name for {key!r} must be a string literal",
                )
            )

    return entries


def _is_direct_prompt_server_send(call: ast.Call) -> bool:
    function = call.func
    return (
        isinstance(function, ast.Attribute)
        and function.attr == "send_sync"
        and isinstance(function.value, ast.Attribute)
        and function.value.attr == "instance"
        and isinstance(function.value.value, ast.Name)
        and function.value.value.id == "PromptServer"
    )


def _check_event_suffixes(
    *,
    class_node: ast.ClassDef,
    public_name: str,
    path: str,
    findings: list[Finding],
) -> None:
    """Require literal node UI events to match the frontend's node event name."""

    expected_event = public_name.lower().replace("_", "-", 1)
    for node in ast.walk(class_node):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id != "safe_send_sync" or not node.args:
            continue
        suffix = _literal_string(node.args[0])
        if suffix is None:
            continue
        actual_event = f"lf-{suffix}"
        if actual_event == expected_event:
            continue
        line, column = _source_position(node.args[0])
        findings.append(
            Finding(
                path,
                line,
                column,
                "EVENT_SUFFIX_MISMATCH",
                (
                    f"{public_name} must emit {expected_event!r}, not "
                    f"{actual_event!r}"
                ),
            )
        )


def _check_schema(*, owner: ast.stmt, path: str, findings: list[Finding]) -> None:
    """Hold a node to the rules ComfyUI's own node API does not know."""

    owner_name = getattr(owner, "name", "")
    speaks = any(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Name)
        and call.func.id in ("show", "tell", "safe_send_sync")
        for call in ast.walk(owner)
    )
    for call in ast.walk(owner):
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
            continue
        line, column = _source_position(call.func)
        if call.func.attr == "Schema" and speaks:
            findings.append(
                Finding(
                    path,
                    line,
                    column,
                    "SCHEMA_WITHOUT_ITS_ID",
                    (
                        f"{owner_name} speaks to its widget, so lf_schema (modules/utils/node.py) makes "
                        "its schema: it asks for the id the widget is reached by, and a run in each place"
                    ),
                )
            )
        if call.func.attr != "Output":
            continue
        said = {word.arg: word.value for word in call.keywords}
        if missing := [word for word in ("display_name", "tooltip") if word not in said]:
            findings.append(
                Finding(
                    path,
                    line,
                    column,
                    "OUTPUT_WITHOUT_ITS_WORDS",
                    f"{owner_name} has an output that gives no {' and no '.join(missing)}",
                )
            )
        name = _literal_string(said.get("display_name"))
        listed = said.get("is_output_list")
        if (
            name is None
            or not name.endswith("_list")
            or (owner_name, name) in LEGACY_SCALAR_LIST_OUTPUTS
            or (isinstance(listed, ast.Constant) and listed.value is True)
        ):
            continue
        findings.append(
            Finding(
                path,
                line,
                column,
                "LIST_OUTPUT_NOT_DECLARED",
                f"{owner_name}.{name} must have literal is_output_list=True",
            )
        )


def check_repository(root: Path) -> CheckResult:
    root = root.resolve()
    nodes_directory = root / "modules" / "nodes"
    paths = sorted(nodes_directory.rglob("*.py"), key=lambda item: item.as_posix())
    findings: list[Finding] = []
    all_class_entries: list[MappingEntry] = []

    for source_path in paths:
        relative_path = source_path.relative_to(root).as_posix()
        try:
            source = source_path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=relative_path)
        except (OSError, UnicodeError) as error:
            findings.append(
                Finding(
                    relative_path,
                    1,
                    1,
                    "SOURCE_READ_ERROR",
                    str(error),
                )
            )
            continue
        except SyntaxError as error:
            findings.append(
                Finding(
                    relative_path,
                    error.lineno or 1,
                    error.offset or 1,
                    "SYNTAX_ERROR",
                    error.msg,
                )
            )
            continue

        classes = {
            statement.name: statement
            for statement in tree.body
            if isinstance(statement, ast.ClassDef)
        }
        class_entries: list[MappingEntry] = []
        display_entries: list[MappingEntry] = []

        for mapping_name, value, assignment_node in _assignment_values(
            tree.body, {CLASS_MAPPINGS, DISPLAY_MAPPINGS}
        ):
            entries = _parse_mapping(
                path=relative_path,
                mapping_name=mapping_name,
                value=value,
                assignment_node=assignment_node,
                findings=findings,
            )
            if mapping_name == CLASS_MAPPINGS:
                class_entries.extend(entries)
            else:
                display_entries.extend(entries)

        all_class_entries.extend(class_entries)

        display_by_key: dict[str, list[MappingEntry]] = {}
        for entry in display_entries:
            display_by_key.setdefault(entry.key, []).append(entry)
        for key in sorted(display_by_key):
            occurrences = display_by_key[key]
            first = occurrences[0]
            for duplicate in occurrences[1:]:
                findings.append(
                    Finding(
                        duplicate.path,
                        duplicate.line,
                        duplicate.column,
                        "DUPLICATE_DISPLAY_KEY",
                        (
                            f"display mapping key {key!r} duplicates "
                            f"{first.path}:{first.line}:{first.column}"
                        ),
                    )
                )

        class_by_key: dict[str, list[MappingEntry]] = {}
        for entry in class_entries:
            class_by_key.setdefault(entry.key, []).append(entry)

        for key in sorted(set(class_by_key) - set(display_by_key)):
            entry = class_by_key[key][0]
            findings.append(
                Finding(
                    entry.path,
                    entry.line,
                    entry.column,
                    "DISPLAY_KEY_MISSING",
                    f"public node key {key!r} has no matching display mapping",
                )
            )

        for key in sorted(set(display_by_key) - set(class_by_key)):
            entry = display_by_key[key][0]
            findings.append(
                Finding(
                    entry.path,
                    entry.line,
                    entry.column,
                    "DISPLAY_KEY_EXTRA",
                    f"display mapping key {key!r} has no local class mapping",
                )
            )

        mapped_class_names: set[str] = set()
        public_name_by_class: dict[str, str] = {}
        for entry in class_entries:
            if not isinstance(entry.value, ast.Name):
                line, column = _source_position(entry.value)
                findings.append(
                    Finding(
                        entry.path,
                        line,
                        column,
                        "MAPPED_CLASS_NOT_NAME",
                        (
                            f"public node key {entry.key!r} must map directly "
                            "to a local class name"
                        ),
                    )
                )
                continue

            class_name = entry.value.id
            if class_name not in classes:
                line, column = _source_position(entry.value)
                findings.append(
                    Finding(
                        entry.path,
                        line,
                        column,
                        "MAPPED_CLASS_NOT_LOCAL",
                        (
                            f"public node key {entry.key!r} maps to {class_name!r}, "
                            "which is not a top-level class in this module"
                        ),
                    )
                )
                continue
            mapped_class_names.add(class_name)
            public_name_by_class[class_name] = entry.key

        for class_name in sorted(mapped_class_names):
            class_node = classes[class_name]
            if "io.ComfyNode" not in [ast.unparse(base) for base in class_node.bases]:
                line, column = _source_position(class_node)
                findings.append(
                    Finding(
                        relative_path,
                        line,
                        column,
                        "OLDER_API",
                        (
                            f"{class_name} is published and is no io.ComfyNode: nodes are "
                            "written for ComfyUI's node API (docs/NODE_TEMPLATE.md)"
                        ),
                    )
                )
            _check_event_suffixes(
                class_node=class_node,
                public_name=public_name_by_class[class_name],
                path=relative_path,
                findings=findings,
            )

        for statement in tree.body:
            _check_schema(owner=statement, path=relative_path, findings=findings)

        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and _is_direct_prompt_server_send(node):
                line, column = _source_position(node.func)
                findings.append(
                    Finding(
                        relative_path,
                        line,
                        column,
                        "DIRECT_SEND_SYNC",
                        (
                            "published node sources must not call "
                            "PromptServer.instance.send_sync directly"
                        ),
                    )
                )

    entries_by_key: dict[str, list[MappingEntry]] = {}
    for entry in all_class_entries:
        entries_by_key.setdefault(entry.key, []).append(entry)
    for key in sorted(entries_by_key):
        occurrences = entries_by_key[key]
        first = occurrences[0]
        for duplicate in occurrences[1:]:
            findings.append(
                Finding(
                    duplicate.path,
                    duplicate.line,
                    duplicate.column,
                    "DUPLICATE_PUBLIC_KEY",
                    (
                        f"public node key {key!r} duplicates "
                        f"{first.path}:{first.line}:{first.column}"
                    ),
                )
            )

    findings.sort(
        key=lambda finding: (
            finding.path,
            finding.line,
            finding.column,
            finding.code,
            finding.message,
        )
    )
    return CheckResult(tuple(findings), len(paths), len(all_class_entries))


def _build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Check modules/nodes Python sources without importing LF Nodes or "
            "its runtime dependencies."
        )
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="repository root containing modules/nodes (default: inferred)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = _build_argument_parser().parse_args(argv)
    root = arguments.root.resolve()
    nodes_directory = root / "modules" / "nodes"
    if not nodes_directory.is_dir():
        print(
            f"ERROR: node source directory does not exist: {nodes_directory}",
            file=sys.stderr,
        )
        return 2

    result = check_repository(root)
    for finding in result.findings:
        print(finding.render())

    if result.findings:
        print(
            "FAIL: "
            f"{len(result.findings)} contract defect(s); scanned "
            f"{result.python_files} Python file(s) and "
            f"{result.public_mappings} public mapping(s)."
        )
        return 1

    print(
        "PASS: "
        f"{result.public_mappings} public mapping(s) checked across "
        f"{result.python_files} Python file(s)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
