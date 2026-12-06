"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from research_helpers import arxiv as arxiv_module
from research_helpers import floats as floats_module
from research_helpers import latex, textmath, zenodo
from research_helpers.project import PAPER_DOCUMENT, UNITS_IN_INCHES, Project, ProjectRootNotFoundError, current_project
from research_helpers.sweep import accounting

# location for 'sacct pull' to write the accounting table
SACCT_TABLE = Path('logs/sacct_usage.tsv')

# the package's description in pyproject.toml
DESCRIPTION = 'Utilities for managing code-intensive research projects and their accompanying papers.'


def doctor(args: argparse.Namespace) -> int:
    """Print every resolved setting with its source, and any missing path."""
    try:
        project = Project.from_pyproject(args.directory)
    except ProjectRootNotFoundError as error:
        print(error, file=sys.stderr)
        return 1
    print(project.doctor(), end='')
    return 0


def arxiv(args: argparse.Namespace) -> int:
    """Assemble the arXiv submission, or report its contents."""
    try:
        document = current_project().document(args.document)
    except KeyError as error:
        print(error.args[0], file=sys.stderr)
        return 1
    if args.form:
        return _arxiv_form(args)
    files = arxiv_module.manifest(document=args.document)
    problems = arxiv_module.check(files, document=args.document)
    unused = arxiv_module.unused(files, document=args.document)
    found = arxiv_module.warnings(files)
    print(arxiv_module.report(files, problems, document=args.document, unused_files=unused, warnings=found), end='')

    if problems:
        return 1
    if args.dry_run:
        print('\n(dry run, nothing written)')
        return 0

    root = current_project().root
    submission = document.build_dir / 'arxiv'
    arxiv_module.build(files, submission)
    print(f'\nwrote {_relative(submission, root)}/')

    if args.tar:
        archive = arxiv_module.pack(submission)
        print(f'packed {_relative(archive, root)} ({archive.stat().st_size / 1024 / 1024:.2f} MB)')
    if args.preview:
        pdf = arxiv_module.preview(submission, submission.with_name('arxiv-preview'), document=args.document)
        print(f'preview at {_relative(pdf, root)}')
    return 0


def _arxiv_form(args: argparse.Namespace) -> int:
    """Print the fields of arXiv's form, failing if one cannot be converted or the abstract is too long."""
    try:
        fields = arxiv_module.form(args.document, abstract=args.abstract)
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    print(fields.report(), end='')
    return 1 if fields.over_limit else 0


def sty(args: argparse.Namespace) -> int:
    """Copy beside the manuscript the LaTeX packages it needs, or check the copies there."""
    project = current_project()
    try:
        document = project.document(args.document)
    except KeyError as error:
        print(error.args[0], file=sys.stderr)
        return 1
    if not document.manuscript:
        print(
            f'the {args.document} is configured without a manuscript, so there is nowhere to copy to. '
            f"Run this command in the repository holding the {args.document}'s source",
            file=sys.stderr,
        )
        return 1

    needed = latex.packages(args.document)
    if not needed:
        print(
            f'nothing to copy: the {args.document} loads none of the packages shipped with research-helpers, '
            'and latex.text-math is off',
        )
        return 0
    behind = 0
    for name, source in needed.items():
        path = document.main.parent / name
        state = 'current' if path.is_file() and path.read_text(encoding='utf-8') == source else None
        if state is None and args.check:
            state = 'stale' if path.exists() else 'missing'
            behind += 1
        elif state is None:
            path.write_text(source, encoding='utf-8')
            state = 'written'
        # flushed: Python buffers stdout in a pipe, and the hint on stderr would land above these lines
        print(f'{state:<8} {_relative(path, project.root)}', flush=True)
    if behind:
        print(f'\nto fix: research-helpers sty --document {args.document}', file=sys.stderr)
    return 1 if behind else 0


def floats(args: argparse.Namespace) -> int:
    """Build a copy of the manuscript, and report each float's page against the page of its first citation."""
    try:
        overfull = None if args.overfull is None else args.overfull * UNITS_IN_INCHES['pt']
        result = floats_module.audit(args.document, reach=args.reach, overfull_in=overfull)
    except KeyError as error:
        print(error.args[0], file=sys.stderr)
        return 1
    except (ValueError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    print(result.report(current_project().root), end='')
    return 1 if result.failures else 0


def textmath_command(args: argparse.Namespace) -> int:
    """Print maths rewritten as text, for a caption or a cell written by hand."""
    try:
        for expression in args.expressions:
            # flushed, as in sty
            print(textmath.to_text(expression), flush=True)
    except textmath.UnsupportedMathError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def sacct_pull(args: argparse.Namespace) -> int:
    """Write the scheduler's accounting table on the cluster, running sacct once for each day in a range of dates."""
    try:
        path = accounting.pull(args.start, args.end, out=args.table, user=args.user)
    except (ValueError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    print(f'wrote {path}')
    return 0


def sacct_report(args: argparse.Namespace) -> int:
    """Report the core-hours, the coverage of the job logs, and the memory per job name from an accounting table."""
    try:
        result = accounting.usage(
            args.table,
            logs_dir=args.logs_dir,
            logs=tuple(args.log or accounting.DEFAULT_LOGS),
            exclude=tuple(args.exclude or ()),
        )
    except (OSError, ValueError, re.error) as error:
        print(error, file=sys.stderr)
        return 1
    print(result.report(), end='')
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result.as_dict(), indent=1) + '\n', encoding='utf-8')
        print(f'wrote {args.json}')
    return 0 if result.coverage_complete else 1


def zenodo_fetch(args: argparse.Namespace) -> int:
    """Download a Zenodo record's files, each checked against the record before it is placed."""
    try:
        fetched = zenodo.fetch(args.doi, args.into, names=args.file, force=args.force)
    except (ValueError, RuntimeError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    if not fetched:
        print(f'nothing to fetch: every file is in {args.into} with the recorded bytes')
    for path in fetched:
        print(f'fetched {path}')
    return 0


def zenodo_list(args: argparse.Namespace) -> int:
    """List a Zenodo record's files and sizes, the latest version's for a concept DOI."""
    try:
        record = zenodo.fetch_record(args.doi)
    except (ValueError, RuntimeError) as error:
        print(error, file=sys.stderr)
        return 1
    files = zenodo.record_files(record)
    print(zenodo.describe(record))
    width = max(len(name) for name in files)
    for name in sorted(files):
        print(f'  {name:<{width}}  {files[name].size:>15,} bytes')
    return 0


def _relative(path: Path, root: Path) -> Path:
    """Return 'path' relative to 'root', or 'path' unchanged when outside 'root'."""
    return path.relative_to(root) if path.is_relative_to(root) else path


def main(argv: list[str] | None = None) -> int:
    """Dispatch to a subcommand."""
    parser = argparse.ArgumentParser(prog='research-helpers', description=DESCRIPTION)
    subcommands = parser.add_subparsers(dest='command', required=True)

    check = subcommands.add_parser('doctor', help=doctor.__doc__)
    check.add_argument(
        'directory',
        nargs='?',
        default=None,
        help='directory to search upward from (default: the working directory)',
    )
    check.set_defaults(handler=doctor)

    submission = subcommands.add_parser('arxiv', help=arxiv.__doc__)
    submission.add_argument(
        '--document',
        default=PAPER_DOCUMENT,
        metavar='NAME',
        help=f"the document to submit, either 'paper' or one under [tool.research-helpers.documents] (default: {PAPER_DOCUMENT})",
    )
    submission.add_argument('--dry-run', action='store_true', help='inventory and check without writing')
    submission.add_argument('--tar', action='store_true', help='also pack the submission as a tarball')
    submission.add_argument('--preview', action='store_true', help='also compile it with the engine used by arXiv')
    submission.add_argument(
        '--form',
        action='store_true',
        help="print the fields of arXiv's form: title, authors, abstract, and counts, in place of the upload",
    )
    submission.add_argument(
        '--abstract',
        type=Path,
        default=None,
        metavar='FILE',
        help='with --form: the abstract as plain text, in place of the one converted from the manuscript',
    )
    submission.set_defaults(handler=arxiv)

    packages = subcommands.add_parser('sty', help=sty.__doc__)
    packages.add_argument(
        '--document',
        default=PAPER_DOCUMENT,
        metavar='NAME',
        help=f'the document receiving the packages beside its manuscript (default: {PAPER_DOCUMENT})',
    )
    packages.add_argument('--check', action='store_true', help='report copies that are missing or stale, write nothing')
    packages.set_defaults(handler=sty)

    audit = subcommands.add_parser('floats', help=floats.__doc__)
    audit.add_argument(
        '--document',
        default=PAPER_DOCUMENT,
        metavar='NAME',
        help=f"the document to build, either 'paper' or one under [tool.research-helpers.documents] (default: {PAPER_DOCUMENT})",
    )
    audit.add_argument(
        '--reach',
        type=int,
        default=floats_module.DEFAULT_REACH,
        metavar='N',
        help=f'the number of pages that a float may be printed after its first citation (default: {floats_module.DEFAULT_REACH})',
    )
    audit.add_argument(
        '--overfull',
        type=float,
        metavar='PT',
        help='the largest overfull box tolerated, in TeX points (default: floats.overfull-pt, or zero)',
    )
    audit.set_defaults(handler=floats)

    maths = subcommands.add_parser('textmath', help=textmath_command.__doc__)
    maths.add_argument(
        'expressions',
        nargs='+',
        metavar='EXPRESSION',
        help="maths without its delimiters, e.g. 'Q_{ov}'",
    )
    maths.set_defaults(handler=textmath_command)

    _add_sacct(subcommands)
    _add_zenodo(subcommands)

    args = parser.parse_args(argv)
    return int(args.handler(args))


def _add_sacct(subcommands: argparse._SubParsersAction) -> None:
    """Register 'sacct pull' and 'sacct report'."""
    accounts = subcommands.add_parser('sacct', help="Pull the scheduler's accounting, or report from it.")
    actions = accounts.add_subparsers(dest='action', required=True)

    pull = actions.add_parser('pull', help=sacct_pull.__doc__)
    pull.add_argument('--start', required=True, type=date.fromisoformat, metavar='YYYY-MM-DD', help='the first day')
    pull.add_argument(
        '--end',
        type=date.fromisoformat,
        default=None,
        metavar='YYYY-MM-DD',
        help='the last day, included (default: today)',
    )
    pull.add_argument('--user', default=None, help='the user owning the jobs (default: the current user)')
    pull.add_argument('--table', type=Path, default=SACCT_TABLE, help=f'the table to write (default: {SACCT_TABLE})')
    pull.set_defaults(handler=sacct_pull)

    report = actions.add_parser('report', help=sacct_report.__doc__)
    report.add_argument('--table', type=Path, default=SACCT_TABLE, help=f'the table to read (default: {SACCT_TABLE})')
    report.add_argument('--logs-dir', type=Path, default=SACCT_TABLE.parent, help='the job logs (default: logs)')
    report.add_argument(
        '--log',
        action='append',
        default=None,
        metavar='NAME',
        help="a log name written like an --output line, with %%A, %%a, and %%j, repeatable for several (default: the templates')",
    )
    report.add_argument(
        '--exclude',
        action='append',
        default=None,
        metavar='EXPRESSION',
        help='leave out the jobs with a whole name matching EXPRESSION, repeatable for several',
    )
    report.add_argument('--json', type=Path, default=None, metavar='PATH', help='also write the report as JSON')
    report.set_defaults(handler=sacct_report)


def _add_zenodo(subcommands: argparse._SubParsersAction) -> None:
    """Register 'zenodo fetch' and 'zenodo list'."""
    records = subcommands.add_parser('zenodo', help='Fetch or list the files of a Zenodo record.')
    actions = records.add_subparsers(dest='action', required=True)

    fetch = actions.add_parser('fetch', help=zenodo_fetch.__doc__)
    fetch.add_argument('doi', help='a DOI, a record URL, or a record id (a concept DOI gives the latest version)')
    fetch.add_argument(
        '--into',
        type=Path,
        default=Path(),
        help='the directory for the files (default: the current directory)',
    )
    fetch.add_argument(
        '--file',
        action='append',
        default=None,
        metavar='NAME',
        help='a file to fetch, by its name in the record, repeatable for several (default: every file)',
    )
    fetch.add_argument('--force', action='store_true', help='download a file again even if it is present')
    fetch.set_defaults(handler=zenodo_fetch)

    listing = actions.add_parser('list', help=zenodo_list.__doc__)
    listing.add_argument('doi', help='a DOI, a record URL, or a record id')
    listing.set_defaults(handler=zenodo_list)


if __name__ == '__main__':
    raise SystemExit(main())
