"""Command line tests."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from research_helpers import arxiv as arxiv_module
from research_helpers.cli import main
from research_helpers.latex import packages
from research_helpers.project import _load

PAPER = r"""
\documentclass{article}
\usepackage[expansion=false]{microtype}
\begin{document}
\input{tables/scores}
\includegraphics{figures/curve}
\end{document}
"""

# expansion=true is a hard error under xelatex
PAPER_WITH_A_PROBLEM = PAPER.replace('expansion=false', 'expansion=true')

BBL = '% $ biblatex bbl format version 3.3 $\n\\begin{thebibliography}\n\\end{thebibliography}\n'

USAGE_ERROR = 2


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Wiring is cached per root and overridable by environment. Neither may leak between tests."""
    monkeypatch.delenv('RESEARCH_HELPERS_ROOT', raising=False)
    _load.cache_clear()
    yield
    _load.cache_clear()


@pytest.fixture
def project(tmp_path, monkeypatch):
    """Return a laid-out project the 'arxiv' subcommand can work on, as the working directory."""
    root = tmp_path / 'project'
    for directory in ('tex/tables', 'tex/figures', 'tex/out_dir'):
        (root / directory).mkdir(parents=True)

    (root / 'pyproject.toml').write_text('[tool.research-helpers.arxiv]\nengine = "xelatex"\n', encoding='utf-8')
    (root / 'tex' / 'paper.tex').write_text(PAPER, encoding='utf-8')
    (root / 'tex' / 'tables' / 'scores.tex').write_text('a table\n', encoding='utf-8')
    (root / 'tex' / 'figures' / 'curve.png').write_bytes(b'\x89PNG image')

    bbl = root / 'tex' / 'out_dir' / 'paper.bbl'
    bbl.write_text(BBL, encoding='utf-8')
    bbl.touch()  # a real build leaves the .bbl newer than the manuscript

    monkeypatch.chdir(root)
    return root


@pytest.fixture
def unmarked(tmp_path, monkeypatch):
    """Return a directory with no project-root marker on it or above it."""
    nowhere = tmp_path / 'nothing' / 'here'
    nowhere.mkdir(parents=True)
    monkeypatch.chdir(nowhere)
    return nowhere


def _break_the_paper(root):
    """Give 'check' exactly one thing to find."""
    (root / 'tex' / 'paper.tex').write_text(PAPER_WITH_A_PROBLEM, encoding='utf-8')
    # rewriting the manuscript leaves the .bbl older than it, which check reports as stale
    (root / 'tex' / 'out_dir' / 'paper.bbl').touch()


# --- parsing and dispatch ---------------------------------------------------------------------


def test_a_missing_subcommand_is_a_usage_error():
    # the subparser is required, so bare 'research-helpers' must not fall through to a handler
    with pytest.raises(SystemExit) as exit_:
        main([])

    assert exit_.value.code == USAGE_ERROR


def test_an_unknown_subcommand_is_a_usage_error():
    with pytest.raises(SystemExit) as exit_:
        main(['publish'])

    assert exit_.value.code == USAGE_ERROR


def test_help_exits_cleanly():
    with pytest.raises(SystemExit) as exit_:
        main(['--help'])

    assert exit_.value.code == 0


def test_every_command_is_described_by_a_sentence(monkeypatch, capsys):
    """Five commands take their help from a docstring, and the two groups of subcommands are written in the same style."""
    monkeypatch.setenv('COLUMNS', '300')  # one line per command
    with pytest.raises(SystemExit):
        main(['--help'])

    commands = dict(re.findall(r'^ {4}([a-z]+) {2,}(.+)$', capsys.readouterr().out, flags=re.MULTILINE))
    assert set(commands) == {'doctor', 'arxiv', 'sty', 'floats', 'textmath', 'sacct', 'zenodo'}
    for name, text in commands.items():
        assert text[0].isupper(), name
        assert text.endswith('.'), name


def test_the_help_opens_with_the_package_description(capsys):
    """The description in pyproject.toml, as a sentence, so that PyPI and the help describe the package alike."""
    pyproject = tomllib.loads((Path(__file__).parent.parent / 'pyproject.toml').read_text(encoding='utf-8'))
    with pytest.raises(SystemExit):
        main(['--help'])

    assert f'{pyproject["project"]["description"]}.' in ' '.join(capsys.readouterr().out.split())


def test_each_subcommand_has_its_own_help():
    with pytest.raises(SystemExit) as exit_:
        main(['arxiv', '--help'])

    assert exit_.value.code == 0


def test_the_status_is_an_integer_so_it_can_be_a_process_exit_code(project):
    # main() is used as `raise SystemExit(main())`, where a non-int would be printed and exit 1
    assert type(main(['arxiv', '--dry-run'])) is int
    assert project.exists()


def test_the_installed_console_script_runs():
    """Check that 'research-helpers' in [project.scripts] resolves."""
    # next to the interpreter, not on PATH: pytest is run from the venv without activating it
    script = shutil.which('research-helpers', path=str(Path(sys.executable).parent))
    assert script, 'the research-helpers entry point is not installed in this environment'

    result = subprocess.run([script, 'doctor', '--help'], capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr
    assert 'directory to search upward from' in result.stdout


def test_the_parser_builds_with_docstrings_stripped():
    """'python -OO' sets every __doc__ to None, and the parser reads __doc__ for five commands' help.

    Run in a subprocess because -OO is an interpreter flag: it cannot be simulated in-process,
    and monkeypatching the constant afterwards would only test the assignment, not the guard.
    """
    result = subprocess.run(
        [sys.executable, '-OO', '-c', 'from research_helpers.cli import main; main(["--help"])'],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert 'doctor' in result.stdout


# --- doctor -----------------------------------------------------------------------------------


def test_doctor_prints_every_setting_with_the_layer_it_came_from(project, capsys):
    status = main(['doctor'])

    printed = capsys.readouterr().out
    assert status == 0
    assert f'root       {project}' in printed
    assert 'arxiv.engine' in printed
    assert '[pyproject]' in printed  # the engine was configured
    assert '[default]' in printed  # and most other things were not


def test_doctor_searches_upward_from_a_given_directory(project, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)  # somewhere with no project of its own

    status = main(['doctor', str(project / 'tex' / 'tables')])

    assert status == 0
    assert f'root       {project}' in capsys.readouterr().out


@pytest.mark.usefixtures('unmarked')
def test_doctor_without_a_project_root_explains_and_fails(capsys):
    status = main(['doctor'])

    printed = capsys.readouterr()
    assert status == 1
    assert printed.out == '', 'a failure must not also print a settings table'
    assert 'No project root above' in printed.err
    assert 'RESEARCH_HELPERS_ROOT' in printed.err, 'the message should say how to override the search'


# --- arxiv ------------------------------------------------------------------------------------


def test_arxiv_dry_run_reports_the_upload_set(project, capsys):
    status = main(['arxiv', '--dry-run'])

    printed = capsys.readouterr().out
    assert status == 0
    assert 'paper.tex' in printed
    assert 'tables/scores.tex' in printed
    assert 'figures/curve.png' in printed
    assert 'select xelatex' in printed
    assert '(dry run, nothing written)' in printed
    assert not (project / 'build').exists()


def test_arxiv_builds_the_submission(project, capsys):
    status = main(['arxiv'])

    submission = project / 'build' / 'arxiv'
    assert status == 0
    assert 'wrote' in capsys.readouterr().out
    assert (submission / 'paper.tex').exists()
    assert (submission / 'paper.bbl').exists()
    # the layout must match what \input{tables/scores} resolves to on arXiv, not the source tree
    assert (submission / 'tables' / 'scores.tex').exists()
    assert (submission / 'figures' / 'curve.png').exists()


def test_arxiv_tar_packs_the_built_submission(project):
    status = main(['arxiv', '--tar'])

    assert status == 0
    assert (project / 'build' / 'arxiv.tar.gz').exists()


def test_arxiv_preview_compiles_with_the_engine_arxiv_will_use(project, monkeypatch, capsys):
    compiled = {}

    def fake_preview(source, destination, *, document):
        compiled['source'] = source
        compiled['destination'] = destination
        compiled['document'] = document
        return destination / 'paper.pdf'

    # the real preview shells out to xelatex, which a test machine need not have
    monkeypatch.setattr(arxiv_module, 'preview', fake_preview)

    status = main(['arxiv', '--preview'])

    assert status == 0
    assert compiled['source'] == project / 'build' / 'arxiv'
    assert compiled['destination'] == project / 'build' / 'arxiv-preview'
    assert compiled['document'] == 'paper'
    assert 'preview at' in capsys.readouterr().out


def _add_a_note(root):
    """Give the project a second document, with one table of its own."""
    note = root / 'tex' / 'note'
    for directory in ('tables', 'out_dir'):
        (note / directory).mkdir(parents=True)
    (note / 'note.tex').write_text('\\begin{document}\n\\input{tables/rates}\n\\end{document}\n', encoding='utf-8')
    (note / 'tables' / 'rates.tex').write_text('a table\n', encoding='utf-8')
    (note / 'out_dir' / 'note.bbl').write_text(BBL, encoding='utf-8')
    pyproject = root / 'pyproject.toml'
    pyproject.write_text(
        pyproject.read_text(encoding='utf-8') + '[tool.research-helpers.documents.note]\nmain = "tex/note/note.tex"\n',
        encoding='utf-8',
    )
    _load.cache_clear()


def test_arxiv_builds_a_second_document_into_its_own_directory(project, capsys):
    _add_a_note(project)

    status = main(['arxiv', '--document', 'note', '--tar'])

    submission = project / 'build' / 'note' / 'arxiv'
    printed = capsys.readouterr().out
    assert status == 0, printed
    assert 'wrote build/note/arxiv/' in printed, 'named relative to the project, as the build commands do'
    assert 'packed build/note/arxiv.tar.gz' in printed
    assert sorted(path.relative_to(submission).as_posix() for path in submission.rglob('*.*')) == [
        'note.bbl',
        'note.tex',
        'tables/rates.tex',
    ]
    assert (project / 'build' / 'note' / 'arxiv.tar.gz').exists()
    assert not (project / 'build' / 'arxiv').exists(), "the paper's submission is not touched"


def test_arxiv_names_an_unconfigured_document_without_a_traceback(project, capsys):
    status = main(['arxiv', '--document', 'supplement'])

    printed = capsys.readouterr()
    assert status == 1
    assert printed.out == ''
    assert '[tool.research-helpers.documents.supplement]' in printed.err
    assert project.exists()


def test_arxiv_says_what_it_left_out(project, capsys):
    (project / 'tex' / 'tables' / 'retired.tex').write_text('a table nothing inputs\n', encoding='utf-8')

    assert main(['arxiv', '--dry-run']) == 0
    left_out = 'not uploaded, since no \\input or \\includegraphics in paper.tex reads them: tables/retired.tex'
    assert left_out in capsys.readouterr().out


def test_arxiv_reports_what_would_be_rejected_and_fails(project, capsys):
    _break_the_paper(project)

    status = main(['arxiv'])

    printed = capsys.readouterr().out
    assert status == 1
    assert 'expansion=true' in printed
    assert '1 problem(s)' in printed


def test_arxiv_writes_nothing_when_the_check_failed(project):
    _break_the_paper(project)

    main(['arxiv', '--tar'])

    # the check runs before anything is written, so a rejected submission leaves no half-built
    # directory and no tarball to upload by mistake
    assert not (project / 'build').exists()


def test_a_failed_check_fails_under_dry_run_too(project, capsys):
    _break_the_paper(project)

    status = main(['arxiv', '--dry-run'])

    assert status == 1
    assert '(dry run' not in capsys.readouterr().out, 'the problems are the result, not an aside'


# --- sty and textmath ------------------------------------------------------------------------------


def _loading(root, *names):
    """Make the paper load the named packages."""
    lines = ''.join(f'\\usepackage{{{name}}}\n' for name in names)
    paper = root / 'tex' / 'paper.tex'
    paper.write_text(PAPER.replace('\\begin{document}', lines + '\\begin{document}'), encoding='utf-8')


def test_sty_copies_the_packages_beside_the_manuscript(project, capsys):
    _loading(project, 'rhtextmath')

    assert main(['sty']) == 0

    installed = project / 'tex' / 'rhtextmath.sty'
    assert installed.read_text(encoding='utf-8') == packages()['rhtextmath.sty']
    assert 'written  tex/rhtextmath.sty' in capsys.readouterr().out


def test_sty_check_reports_a_copy_that_is_missing_or_stale(project, capsys):
    _loading(project, 'rhtextmath')

    assert main(['sty', '--check']) == 1
    assert 'missing  tex/rhtextmath.sty' in capsys.readouterr().out

    main(['sty'])
    assert main(['sty', '--check']) == 0
    assert 'current  tex/rhtextmath.sty' in capsys.readouterr().out

    (project / 'tex' / 'rhtextmath.sty').write_text('% from an older research-helpers\n', encoding='utf-8')
    assert main(['sty', '--check']) == 1
    output = capsys.readouterr()
    assert 'stale    tex/rhtextmath.sty' in output.out
    assert 'research-helpers sty --document paper' in output.err


def test_sty_copies_only_the_packages_the_manuscript_loads(project, capsys):
    _loading(project, 'graphicx, rhwrapfig')

    assert main(['sty']) == 0

    assert capsys.readouterr().out == 'written  tex/rhwrapfig.sty\n'
    assert not (project / 'tex' / 'rhtextmath.sty').exists()


def test_sty_ignores_a_package_loaded_in_a_comment(project, capsys):
    _loading(project, 'rhtextmath')
    paper = project / 'tex' / 'paper.tex'
    paper.write_text(
        paper.read_text(encoding='utf-8').replace('\\usepackage{rhtextmath}', '% \\usepackage{rhtextmath}'),
        encoding='utf-8',
    )

    assert main(['sty']) == 0
    assert 'nothing to copy' in capsys.readouterr().out


def test_sty_copies_rhtextmath_wherever_text_math_is_set(project, capsys):
    (project / 'pyproject.toml').write_text('[tool.research-helpers.latex]\ntext-math = true\n', encoding='utf-8')
    _load.cache_clear()

    assert main(['sty']) == 0
    assert capsys.readouterr().out == 'written  tex/rhtextmath.sty\n'


def test_sty_with_nothing_to_copy_says_so_and_writes_nothing(project, capsys):
    assert main(['sty']) == 0
    assert main(['sty', '--check']) == 0

    assert capsys.readouterr().out.count('nothing to copy: the paper loads none of the packages') == 2
    assert not list((project / 'tex').glob('*.sty'))


def test_sty_needs_a_manuscript_to_copy_beside(project, capsys):
    (project / 'pyproject.toml').write_text('[tool.research-helpers.paper]\nmanuscript = false\n', encoding='utf-8')
    _load.cache_clear()

    assert main(['sty']) == 1
    assert 'without a manuscript' in capsys.readouterr().err


@pytest.mark.usefixtures('project')
def test_sty_names_a_document_that_is_not_configured(capsys):
    assert main(['sty', '--document', 'note']) == 1
    assert "no document named 'note'" in capsys.readouterr().err


def test_textmath_prints_the_maths_as_text(capsys):
    assert main(['textmath', 'Q_{ov}', r'\mu = 0.5']) == 0
    assert capsys.readouterr().out == '\\textit{Q}\\tmsubx{\\textit{ov}}\n\\textit{\u03bc}\\tmthick{}=\\tmthick{}0.5\n'


def test_textmath_refuses_maths_it_cannot_set(capsys):
    assert main(['textmath', r'\frac{a}{b}']) == 1
    assert 'is not supported' in capsys.readouterr().err


def _one_log(*args, cwd=None):
    """Run the command line with stdout and stderr in one pipe, as a CI log or `2>&1` collects them.

    Run in a subprocess because buffering is the interpreter's: in a pipe, stdout is block-buffered and
    stderr is not, so a line printed to stdout without a flush reaches the pipe only at exit, after
    whatever stderr took in the meantime. PYTHONUNBUFFERED would hide exactly that, so it is removed.
    """
    environment = {name: value for name, value in os.environ.items() if name != 'PYTHONUNBUFFERED'}
    result = subprocess.run(
        [sys.executable, '-m', 'research_helpers.cli', *args],
        cwd=cwd,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    return result.stdout


def test_sty_check_prints_its_hint_after_the_copies_it_names(project):
    _loading(project, 'rhtextmath')

    log = _one_log('sty', '--check', cwd=project)

    assert log.index('missing  tex/rhtextmath.sty') < log.index('to fix:'), log


def test_textmath_prints_a_refusal_after_the_maths_it_has_set():
    log = _one_log('textmath', 'Q_{ov}', r'\frac{a}{b}')

    assert log.index(r'\textit{Q}') < log.index('is not supported'), log
