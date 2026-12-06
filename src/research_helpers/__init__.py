"""Utilities for managing code-intensive research projects and their accompanying papers.

This '__init__' deliberately imports no submodule. Three of the 15 use optional dependencies: 'figures'
imports matplotlib and seaborn when loaded; 'log' imports structlog, colorama, and tqdm when loaded;
and 'sweep' imports pandas only in the functions needing it. Importing this package must stay free
of those dependencies.
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version('research-helpers')
except PackageNotFoundError:  # not installed, e.g. running from a source checkout
    __version__ = '0.0.0.dev0'

__all__ = ['__version__']
