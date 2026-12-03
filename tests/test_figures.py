"""Figure styling: profile behaviour, settings layers, and rcParam scoping."""

from __future__ import annotations

import io
import struct
import warnings
import zlib

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.figure import Figure
from PIL import Image

mpl.use('Agg')  # no display in the test environment

from research_helpers.figures import (
    PRINT_FONT_SIZE,
    SCREEN_FIGSIZE,
    SCREEN_FONT_SIZE,
    apply_style,
    current_settings,
    fit_x,
    render,
    reproducible_png,
    save,
    style,
    subplots,
)
from research_helpers.project import FigureSettings, _load

SETTINGS = """
[tool.research-helpers.paper]
text-width-in = 5.5
column-width-in = 2.6

[tool.research-helpers.figures]
profile = "print"
palette = "colorblind"
font = "Helvetica"
dpi = 300
print-height-in = 2.4
"""


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    """Style is global and a project is discovered from the working directory. Isolate both."""
    monkeypatch.delenv('RESEARCH_HELPERS_ROOT', raising=False)
    _load.cache_clear()
    # an unmarked directory, so tests see package defaults unless they make a project themselves
    workdir = tmp_path / 'nowhere'
    workdir.mkdir()
    monkeypatch.chdir(workdir)
    with mpl.rc_context():
        yield
    plt.close('all')
    _load.cache_clear()


@pytest.fixture
def configured(tmp_path, monkeypatch):
    """Return a project root whose pyproject.toml configures figures, and chdir into it."""
    root = tmp_path / 'project'
    root.mkdir()
    (root / 'pyproject.toml').write_text(SETTINGS, encoding='utf-8')
    monkeypatch.chdir(root)
    _load.cache_clear()
    return root


# --- settings resolution ----------------------------------------------------------------------


def test_defaults_apply_when_there_is_no_project():
    assert current_settings() == FigureSettings()


@pytest.mark.usefixtures('configured')
def test_the_project_supplies_settings():
    settings = current_settings()

    assert settings.profile == 'print'
    assert settings.palette == 'colorblind'
    assert settings.dpi == 300


@pytest.mark.usefixtures('configured')
def test_explicit_arguments_beat_the_project():
    settings = current_settings(palette='deep', dpi=72)

    assert settings.palette == 'deep'
    assert settings.dpi == 72
    assert settings.font == 'Helvetica', 'unspecified settings still come from the project'


@pytest.mark.usefixtures('configured')
def test_none_means_unspecified_rather_than_a_value():
    assert current_settings(palette=None).palette == 'colorblind'


def test_an_unknown_setting_is_a_programming_error():
    with pytest.raises(TypeError, match='unknown setting'):
        current_settings(colour_scheme='dark')


# --- profiles ---------------------------------------------------------------------------------


def test_the_screen_profile_sizes_for_a_notebook():
    apply_style(profile='screen')

    assert tuple(plt.rcParams['figure.figsize']) == SCREEN_FIGSIZE
    assert plt.rcParams['font.size'] == SCREEN_FONT_SIZE


@pytest.mark.usefixtures('configured')
def test_the_print_profile_takes_its_width_from_the_document():
    applied = apply_style()

    assert applied.profile == 'print'
    assert tuple(plt.rcParams['figure.figsize']) == (5.5, 2.4)
    assert plt.rcParams['font.size'] == PRINT_FONT_SIZE


@pytest.mark.usefixtures('configured')
def test_the_print_height_comes_from_the_project():
    # the document dictates the width but has no opinion on height, so it is a setting
    assert apply_style().print_height_in == 2.4
    assert plt.rcParams['figure.figsize'][1] == 2.4


@pytest.mark.usefixtures('configured')
def test_the_print_height_is_overridable_per_call():
    apply_style(print_height_in=1.5)

    assert tuple(plt.rcParams['figure.figsize']) == (5.5, 1.5)


def test_the_print_height_falls_back_to_the_package_default():
    apply_style(profile='print')

    assert plt.rcParams['figure.figsize'][1] == FigureSettings().print_height_in


@pytest.mark.usefixtures('configured')
def test_a_column_figure_is_laid_out_against_columnwidth():
    # a figure set in one column of a two-column document is \columnwidth across, not \textwidth
    apply_style(width='column')

    assert tuple(plt.rcParams['figure.figsize']) == (2.6, 2.4)


@pytest.mark.usefixtures('configured')
def test_the_text_width_is_what_a_figure_gets_by_default():
    apply_style()

    assert plt.rcParams['figure.figsize'][0] == 5.5


def test_an_unknown_width_is_rejected():
    with pytest.raises(ValueError, match='width must be one of'):
        apply_style(width='page')


@pytest.mark.usefixtures('configured')
def test_column_width_is_overridable_per_call():
    apply_style(width='column', column_width_in=1.9)

    assert plt.rcParams['figure.figsize'][0] == 1.9


def test_the_print_profile_shrinks_what_font_size_does_not_reach():
    apply_style(profile='print')

    assert plt.rcParams['xtick.labelsize'] == 'small'
    assert plt.rcParams['lines.markersize'] == 3.0


def test_an_unknown_profile_is_rejected():
    with pytest.raises(ValueError, match='profile must be one of'):
        apply_style(profile='poster')


@pytest.mark.usefixtures('configured')
def test_settings_reach_the_rcparams():
    apply_style()

    assert plt.rcParams['savefig.dpi'] == 300
    assert plt.rcParams['font.sans-serif'][0] == 'Helvetica'


def test_an_explicit_figsize_overrides_the_profile():
    apply_style(profile='print', figsize=(4.0, 2.0))

    assert tuple(plt.rcParams['figure.figsize']) == (4.0, 2.0)


# --- idempotency and scoping ------------------------------------------------------------------


def test_applying_twice_gives_the_same_result():
    apply_style(profile='print')
    once = dict(plt.rcParams)

    apply_style(profile='print')

    assert dict(plt.rcParams) == once


def test_switching_profiles_does_not_leak_the_previous_one():
    apply_style(profile='print')
    apply_style(profile='screen')
    after_switch = dict(plt.rcParams)

    apply_style(profile='screen')

    assert dict(plt.rcParams) == after_switch
    assert plt.rcParams['lines.markersize'] != 3.0, "the print profile's marker size survived"


def test_the_context_manager_restores_the_previous_style():
    apply_style(profile='screen')
    before = dict(plt.rcParams)

    with style(profile='print') as applied:
        assert applied.profile == 'print'
        assert plt.rcParams['font.size'] == PRINT_FONT_SIZE

    assert dict(plt.rcParams) == before


def test_the_context_manager_restores_even_when_the_block_raises():
    apply_style(profile='screen')
    before = dict(plt.rcParams)

    with pytest.raises(RuntimeError), style(profile='print'):
        raise RuntimeError

    assert dict(plt.rcParams) == before


# --- saving and fitting -----------------------------------------------------------------------


def test_save_creates_the_parent_directory_and_returns_the_path(tmp_path):
    figure, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    destination = tmp_path / 'build' / 'figures' / 'curve.png'

    written = save(figure, destination)

    assert written == destination
    assert destination.stat().st_size > 0


def test_save_passes_keywords_through(tmp_path):
    figure, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])

    small = save(figure, tmp_path / 'small.png', dpi=30)
    large = save(figure, tmp_path / 'large.png', dpi=200)

    assert large.stat().st_size > small.stat().st_size


def test_fit_x_narrows_the_limits_to_the_drawn_artists():
    apply_style(profile='screen')
    figure, ax = plt.subplots()
    ax.plot([2, 3], [0, 1])
    ax.set_xlim(-50, 50)

    fit_x(figure, ax, pad=0.1)

    left, right = ax.get_xlim()
    assert -1 < left < 2
    assert 3 < right < 6


def test_fit_x_leaves_empty_axes_alone():
    figure, ax = plt.subplots()
    ax.set_xlim(0, 1)

    fit_x(figure, ax)

    assert ax.get_xlim() == (0, 1)


def test_save_can_keep_the_full_figure_width(tmp_path):
    """A print figure must be able to come out at exactly the width it was laid out for."""
    from PIL import Image

    apply_style(profile='print', text_width_in=5.0, dpi=100)
    figure, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])

    cropped = save(figure, tmp_path / 'cropped.png')
    full = save(figure, tmp_path / 'full.png', tight=False)

    assert Image.open(full).size[0] == 500, 'width should be text_width_in * dpi'
    assert Image.open(cropped).size[0] < 500


def test_render_returns_the_same_bytes_save_would_write(tmp_path):
    """Build registries compare emitter output, so render() must agree with save()."""
    from research_helpers.figures import render

    apply_style(profile='print', dpi=100)
    figure, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])

    written = save(figure, tmp_path / 'f.png', dpi=100)

    assert render(figure, dpi=100) == written.read_bytes()


# --- figures pyplot does not hold -------------------------------------------------------------


def test_subplots_makes_a_figure_pyplot_does_not_hold():
    before = plt.get_fignums()

    figure, ax = subplots()

    assert plt.get_fignums() == before
    assert isinstance(figure, Figure)
    assert ax.figure is figure


def test_subplots_takes_the_profile_size():
    apply_style(profile='print', text_width_in=5.0, print_height_in=2.0)

    figure, _ = subplots()

    assert tuple(figure.get_size_inches()) == pytest.approx((5.0, 2.0))


def test_subplots_passes_the_grid_and_the_size_through():
    figure, axes = subplots(2, 3, sharex=True, figsize=(4, 3))

    assert axes.shape == (2, 3)
    assert tuple(figure.get_size_inches()) == pytest.approx((4, 3))


# --- reproducible PNGs ------------------------------------------------------------------------


def _drawn() -> Figure:
    figure, ax = subplots(figsize=(2, 1.5))
    ax.plot([0, 1, 2], [0, 1, 0])
    ax.set_xlabel('x')
    return figure


def _chunks(data: bytes) -> list[bytes]:
    """Return the types of a PNG's chunks, in order."""
    kinds, offset = [], len(b'\x89PNG\r\n\x1a\n')
    while offset < len(data):
        (length,) = struct.unpack('>I', data[offset : offset + 4])
        kinds.append(data[offset + 4 : offset + 8])
        offset += 12 + length
    return kinds


def _pixels(data: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(data)).convert('RGBA'))


def test_a_rendered_png_holds_four_chunks_and_no_text():
    data = render(_drawn(), dpi=50)

    assert _chunks(data) == [b'IHDR', b'pHYs', b'IDAT', b'IEND']
    assert b'Matplotlib' not in data


def test_the_bytes_depend_on_the_pixels_not_on_how_they_were_compressed():
    """Pillow's zlib differs between platforms; three compressions stand in for three machines."""
    original = render(_drawn(), dpi=50, reproducible=False)
    image = Image.open(io.BytesIO(original))
    variants = []
    for level in (0, 1, 9):
        buffer = io.BytesIO()
        image.save(buffer, format='PNG', compress_level=level, dpi=image.info['dpi'])
        variants.append(buffer.getvalue())

    assert len(set(variants)) == len(variants), 'the inputs should differ in bytes'
    assert {reproducible_png(variant) for variant in variants} == {reproducible_png(original)}


def test_re_encoding_keeps_the_pixels_and_the_resolution():
    original = render(_drawn(), dpi=72, reproducible=False)

    encoded = reproducible_png(original)

    before, after = Image.open(io.BytesIO(original)), Image.open(io.BytesIO(encoded))
    assert after.size == before.size
    assert after.info['dpi'] == pytest.approx(before.info['dpi'])
    assert np.array_equal(_pixels(encoded), _pixels(original))


def test_re_encoding_a_reproducible_png_gives_it_back_unchanged():
    once = render(_drawn(), dpi=50)

    assert reproducible_png(once) == once


def test_a_png_without_a_resolution_is_written_without_one():
    buffer = io.BytesIO()
    Image.new('RGB', (3, 2), 'red').save(buffer, format='PNG')

    assert _chunks(reproducible_png(buffer.getvalue())) == [b'IHDR', b'IDAT', b'IEND']


def test_render_can_return_what_matplotlib_writes():
    assert b'Matplotlib' in render(_drawn(), dpi=50, reproducible=False)


def test_other_formats_are_not_re_encoded():
    assert render(_drawn(), fmt='svg').startswith(b'<?xml')


def test_save_writes_the_reproducible_png_render_returns(tmp_path):
    figure = _drawn()

    written = save(figure, tmp_path / 'f.png', dpi=50)

    assert written.read_bytes() == render(figure, dpi=50)
    assert b'Matplotlib' not in written.read_bytes()


def test_save_can_write_what_matplotlib_writes(tmp_path):
    written = save(_drawn(), tmp_path / 'f.png', dpi=50, reproducible=False)

    assert b'Matplotlib' in written.read_bytes()


def test_save_writes_the_path_it_returns(tmp_path):
    """Given no extension, savefig alone would append '.png' to the name and leave the path returned absent."""
    written = save(_drawn(), tmp_path / 'curve', dpi=50)

    assert written.exists()
    assert not (tmp_path / 'curve.png').exists()


def test_a_zlib_ng_standard_library_is_warned_about(monkeypatch):
    original = render(_drawn(), dpi=50, reproducible=False)
    monkeypatch.setattr(zlib, 'ZLIB_RUNTIME_VERSION', '1.3.1.zlib-ng')

    with pytest.warns(UserWarning, match='zlib-ng'):
        reproducible_png(original)


@pytest.mark.skipif('ng' in zlib.ZLIB_RUNTIME_VERSION, reason="this Python's zlib is zlib-ng")
def test_zlib_itself_is_not_warned_about():
    original = render(_drawn(), dpi=50, reproducible=False)

    with warnings.catch_warnings():
        warnings.simplefilter('error')
        reproducible_png(original)


# --- maths in the figure's font ---------------------------------------------------------------


def test_maths_is_set_in_the_figure_font_by_default():
    apply_style()

    assert plt.rcParams['mathtext.fontset'] == 'dejavusans'


def test_maths_in_another_font_takes_that_font():
    apply_style(font='Helvetica')

    assert plt.rcParams['mathtext.fontset'] == 'custom'
    assert plt.rcParams['mathtext.rm'] == 'Helvetica'
    assert plt.rcParams['mathtext.it'] == 'Helvetica:italic'
    assert plt.rcParams['mathtext.bf'] == 'Helvetica:bold'
    assert plt.rcParams['mathtext.fallback'] == 'stixsans'


def test_the_style_sheet_maths_font_can_be_kept():
    apply_style(maths_font=False)

    assert plt.rcParams['mathtext.fontset'] == 'cm'


def test_the_maths_font_changes_how_maths_is_drawn():
    def drawn(**kwargs) -> bytes:
        apply_style(**kwargs)
        figure, ax = subplots(figsize=(2, 1))
        ax.set_xlabel(r'Mixing parameter $\mu$')
        return render(figure, dpi=50)

    assert drawn() != drawn(maths_font=False)
