"""Docstrings that the documentation renders as written."""

from __future__ import annotations

import ast
from pathlib import Path

import research_helpers

PACKAGE = Path(research_helpers.__file__).parent

# the decorators that make the API reference render a method as a property
PROPERTY_DECORATORS = frozenset({'property', 'cached_property', 'functools.cached_property'})


def _properties(tree: ast.Module):
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and {ast.unparse(decorator) for decorator in node.decorator_list} & PROPERTY_DECORATORS
        ):
            yield node


def test_no_property_summary_holds_a_colon():
    """Napoleon reads a property's summary line 'X: Y' as type X and description Y, so the page shows X as a type."""
    offending = []
    for path in sorted(PACKAGE.rglob('*.py')):
        for node in _properties(ast.parse(path.read_text(encoding='utf-8'))):
            summary = (ast.get_docstring(node) or '').partition('\n')[0]
            if ':' in summary:
                offending.append(f'{path.relative_to(PACKAGE)}:{node.lineno} {node.name}: {summary}')

    assert not offending, 'reword these summaries without a colon:\n' + '\n'.join(offending)


def test_the_scan_finds_properties():
    """The test above passes vacuously if it finds no property at all."""
    found = [
        node.name for path in PACKAGE.rglob('*.py') for node in _properties(ast.parse(path.read_text(encoding='utf-8')))
    ]

    assert 'first_id' in found
