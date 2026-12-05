"""Shared matplotlib styling.

The module has two profiles: 'screen' is roomy and readable in a notebook, and 'print' is sized to the
LaTeX document's text width or column width, with everything scaled down to match its body text.

Styling reads 'research_helpers.project.FigureSettings', so the per-paper measurements come
from '[tool.research-helpers]' and can be overridden per call.

A PNG is written so that its bytes depend only on its pixels and its resolution. Two machines that draw
the same pixels then write the same file, so a figure can be compared byte for byte with the committed one.

"""

from __future__ import annotations

import io
import struct
import warnings
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Any

try:
    import matplotlib as mpl
    import matplotlib.pyplot as plt
    import seaborn as sns
    from matplotlib.figure import Figure

except ModuleNotFoundError as error:  # pragma: no cover - exercised by installing without the extra
    msg = "research_helpers.figures needs matplotlib and seaborn: pip install 'research-helpers[figures]'"
    raise ModuleNotFoundError(msg) from error

from research_helpers.project import PROFILES, FigureSettings, current_project, resolve

if TYPE_CHECKING:
    from collections.abc import Generator

    from matplotlib.axes import Axes

__all__ = [
    'apply_style',
    'current_settings',
    'fit_x',
    'render',
    'reproducible_png',
    'save',
    'style',
    'subplots',
]

# screen profile
SCREEN_FIGSIZE = (12.0, 6.0)
SCREEN_FONT_SIZE = 11

# which document width the print profile uses to lay out the figure
WIDTHS = ('text', 'column')

# print profile
PRINT_FONT_SIZE = 8
PRINT_LINE_WIDTH = 1.2
PRINT_MARKER_SIZE = 3.0
PRINT_SECONDARY_SIZE = 'small'

DEFAULT_STYLE = 'bmh'
DEFAULT_TICK_DIRECTION = 'out'
DEFAULT_TITLE_SIZE = 'large'
DEFAULT_TITLE_PAD = 8.0
DEFAULT_LABEL_SIZE = 'medium'
DEFAULT_AXIS_MARGIN = 0.1
DEFAULT_GRID_COLOR = '#636363'
DEFAULT_GRID_ALPHA = 0.3
DEFAULT_LEGEND_FACE_COLOR = 'white'
DEFAULT_LABEL_PAD = 6.0
DEFAULT_EDGE_COLOR = '#999999'
DEFAULT_FACE_COLOR = '#eeeeee'
DEFAULT_LABEL_COLOR = 'black'
DEFAULT_LABEL_SPACING = 0.5
DEFAULT_CL_PAD = 0.04167
DEFAULT_CL_SPACE = 0.02

# display resolution
DISPLAY_DPI = 100

# the font shipped with matplotlib
SHIPPED_FONT = 'DejaVu Sans'
# fallback for when maths takes a symbol not in the figure's font
# STIX's sans-serif face, in place of matplotlib's default, 'cm'
MATHS_FALLBACK = 'stixsans'

# a reproducible PNG: the signature, then each row of eight-bit RGBA pixels
# behind filter byte 0, compressed at a pinned level
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
PNG_COMPRESS_LEVEL = 9
PNG_BIT_DEPTH = 8
PNG_COLOUR_RGBA = 6
PNG_UNIT_METRE = 1
METRES_PER_INCH = 0.0254


def current_settings(**overrides: Any) -> FigureSettings:
    """Return the current figure styling, with 'overrides' applied on top.

    Reads '[tool.research-helpers.figures]' from the enclosing project if there is one, and
    falls back to package defaults otherwise.

    Arguments:
        **overrides: any field of 'FigureSettings'. A None is treated as 'not specified'.

    Returns:
        The resolved styling.

    """
    return resolve(current_project().figures, **overrides)


def apply_style(  # noqa: PLR0913
    *,
    profile: str | None = None,
    palette: str | None = None,
    font: str | None = None,
    dpi: int | None = None,
    text_width_in: float | None = None,
    column_width_in: float | None = None,
    width: str = 'text',
    print_height_in: float | None = None,
    figsize: tuple[float, float] | None = None,
    font_size: float | None = None,
    style_sheet: str = DEFAULT_STYLE,
    grid: bool = True,
    maths_font: bool = True,
) -> FigureSettings:
    r"""Apply the project's figure style to the current matplotlib session.

    Every rcParam is reset first, so repeated calls are idempotent and no earlier
    style can leak through. Maths is set in the figure's own font.

    Arguments:
        profile: 'screen' or 'print'. Defaults to the project's setting.
        palette: seaborn palette name, e.g. 'husl', 'colorblind', or 'deep'.
        font: sans-serif family name.
        dpi: the resolution of saved figures.
        text_width_in: the document's '\\textwidth'.
        column_width_in: the document's '\\columnwidth'.
        width: 'text' or 'column', the document width used by the print profile to lay the figure out.
        print_height_in: the print profile's figure height. Defaults to the project's setting.
        figsize: explicit figure size in inches, overriding the profile's.
        font_size: explicit base font size in points, overriding the profile's.
        style_sheet: matplotlib style sheet supplying the base look.
        grid: whether axes carry a grid.
        maths_font: set maths, such as '$\\mu$' in a label, in 'font'. Pass 'False' to keep the
            style sheet's maths font, which is Computer Modern under 'bmh'.

    Returns:
        The settings that were applied.

    Raises:
        ValueError: if 'profile' is not one of 'PROFILES', or 'width' is not one of 'WIDTHS'.

    """
    project = current_project()
    settings = resolve(
        project.figures,
        profile=profile,
        palette=palette,
        font=font,
        dpi=dpi,
        print_height_in=print_height_in,
    )
    geometry = resolve(project.paper, text_width_in=text_width_in, column_width_in=column_width_in)
    if settings.profile not in PROFILES:
        msg = f'profile must be one of {PROFILES}, not {settings.profile!r}'
        raise ValueError(msg)
    if width not in WIDTHS:
        msg = f'width must be one of {WIDTHS}, not {width!r}'
        raise ValueError(msg)

    printing = settings.profile == 'print'
    if figsize is None:
        across = geometry.column_width_in if width == 'column' else geometry.text_width_in
        figsize = (across, settings.print_height_in) if printing else SCREEN_FIGSIZE
    if font_size is None:
        font_size = PRINT_FONT_SIZE if printing else SCREEN_FONT_SIZE

    # reset first so repeated calls are idempotent and a previous style cannot leak through,
    # then the style sheet, then the palette, then the explicit overrides below
    mpl.rcParams.update(mpl.rcParamsDefault)
    plt.style.use(style_sheet)
    sns.set_palette(settings.palette)

    plt.rcParams['axes.grid'] = grid
    plt.rcParams['figure.figsize'] = figsize
    plt.rcParams['font.size'] = font_size
    plt.rcParams['figure.dpi'] = DISPLAY_DPI
    plt.rcParams['savefig.dpi'] = settings.dpi
    plt.rcParams['font.family'] = 'sans-serif'
    plt.rcParams['font.sans-serif'] = [settings.font]
    if maths_font:
        _apply_maths_font(settings.font)
    _apply_house_style()
    if printing:
        _apply_print_overrides()

    return settings


def _apply_maths_font(font: str) -> None:
    """Set maths in 'font', the figure's own sans-serif, rather than in the style sheet's maths font."""
    if font == SHIPPED_FONT:
        plt.rcParams['mathtext.fontset'] = 'dejavusans'
        return
    plt.rcParams['mathtext.fontset'] = 'custom'
    plt.rcParams['mathtext.rm'] = font
    plt.rcParams['mathtext.sf'] = font
    plt.rcParams['mathtext.it'] = f'{font}:italic'
    plt.rcParams['mathtext.bf'] = f'{font}:bold'
    plt.rcParams['mathtext.bfit'] = f'{font}:italic:bold'
    plt.rcParams['mathtext.fallback'] = MATHS_FALLBACK


def _apply_house_style() -> None:
    """Set the house rcParams, two of which the print profile then overrides."""
    plt.rcParams['xtick.direction'] = DEFAULT_TICK_DIRECTION
    plt.rcParams['ytick.direction'] = DEFAULT_TICK_DIRECTION
    plt.rcParams['axes.titlesize'] = DEFAULT_TITLE_SIZE
    plt.rcParams['axes.titlepad'] = DEFAULT_TITLE_PAD
    plt.rcParams['axes.labelsize'] = DEFAULT_LABEL_SIZE
    plt.rcParams['axes.xmargin'] = DEFAULT_AXIS_MARGIN
    plt.rcParams['axes.ymargin'] = DEFAULT_AXIS_MARGIN
    plt.rcParams['grid.color'] = DEFAULT_GRID_COLOR
    plt.rcParams['grid.alpha'] = DEFAULT_GRID_ALPHA
    plt.rcParams['legend.facecolor'] = DEFAULT_LEGEND_FACE_COLOR
    plt.rcParams['axes.labelpad'] = DEFAULT_LABEL_PAD
    plt.rcParams['axes.edgecolor'] = DEFAULT_EDGE_COLOR
    plt.rcParams['axes.facecolor'] = DEFAULT_FACE_COLOR
    plt.rcParams['axes.labelcolor'] = DEFAULT_LABEL_COLOR
    plt.rcParams['xtick.color'] = DEFAULT_GRID_COLOR
    plt.rcParams['xtick.labelcolor'] = 'inherit'
    plt.rcParams['ytick.color'] = DEFAULT_GRID_COLOR
    plt.rcParams['ytick.labelcolor'] = 'inherit'
    plt.rcParams['legend.edgecolor'] = DEFAULT_EDGE_COLOR
    plt.rcParams['legend.labelcolor'] = None
    plt.rcParams['legend.labelspacing'] = DEFAULT_LABEL_SPACING
    plt.rcParams['figure.constrained_layout.h_pad'] = DEFAULT_CL_PAD
    plt.rcParams['figure.constrained_layout.hspace'] = DEFAULT_CL_SPACE
    plt.rcParams['figure.constrained_layout.use'] = False
    plt.rcParams['figure.constrained_layout.w_pad'] = DEFAULT_CL_PAD
    plt.rcParams['figure.constrained_layout.wspace'] = DEFAULT_CL_SPACE


def _apply_print_overrides() -> None:
    """Shrink the settings that do not follow 'font.size' on their own."""
    plt.rcParams['lines.linewidth'] = PRINT_LINE_WIDTH
    plt.rcParams['lines.markersize'] = PRINT_MARKER_SIZE
    plt.rcParams['legend.fontsize'] = PRINT_SECONDARY_SIZE
    plt.rcParams['xtick.labelsize'] = PRINT_SECONDARY_SIZE
    plt.rcParams['ytick.labelsize'] = PRINT_SECONDARY_SIZE
    plt.rcParams['axes.labelsize'] = PRINT_SECONDARY_SIZE
    plt.rcParams['axes.titlesize'] = 'medium'
    plt.rcParams['figure.titlesize'] = 'large'


@contextmanager
def style(**kwargs: Any) -> Generator[FigureSettings]:
    """Apply a style for the duration of the block, then restore the previous rcParams.

    Takes the same arguments as 'apply_style'. For use in notebooks, where an
    'apply_style(profile="print")' would otherwise shrink every figure afterwards.

    Yields:
        The settings that were applied.

    """
    with mpl.rc_context():
        yield apply_style(**kwargs)


def subplots(*args: Any, figsize: tuple[float, float] | None = None, **kwargs: Any) -> tuple[Figure, Any]:
    """Return a figure and its axes, like 'plt.subplots' but made without pyplot.

    A GUI backend resizes a figure to whole screen pixels when pyplot opens a canvas for it, so
    a figure made through pyplot can depend on the session that drew it.

    Arguments:
        *args: passed to 'Figure.subplots', e.g. 'nrows' and 'ncols'.
        figsize: the size in inches. Defaults to the rcParams, set to the profile's by 'apply_style'.
        **kwargs: passed to 'Figure.subplots', e.g. 'sharex' or 'gridspec_kw'.

    Returns:
        The figure, and an Axes or an array of them, like 'plt.subplots'.

    """
    figure = Figure(figsize=figsize)
    return figure, figure.subplots(*args, **kwargs)


def save(
    figure: Figure,
    path: Path | str,
    *,
    tight: bool = True,
    pad_inches: float = 0.02,
    reproducible: bool = True,
    **kwargs: Any,
) -> Path:
    """Write a figure to 'path', creating the parent directory, and return the path.

    Arguments:
        figure: the figure to write.
        path: destination, including the extension, which selects the format.
        tight: crop to the drawn content. Pass 'False' to match width to the print profile.
        pad_inches: padding left around the content when 'tight'.
        reproducible: write a PNG through 'reproducible_png'. Other formats follow
            matplotlib's default behaviour.
        **kwargs: passed to 'Figure.savefig', e.g. 'dpi' or 'transparent'.

    Returns:
        The path written.

    """
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fmt = kwargs.pop('format', None) or destination.suffix.removeprefix('.') or plt.rcParams['savefig.format']
    if reproducible and fmt.lower() == 'png':
        destination.write_bytes(render(figure, fmt='png', tight=tight, pad_inches=pad_inches, **kwargs))
        return destination
    cropping: dict[str, Any] = {'bbox_inches': 'tight', 'pad_inches': pad_inches} if tight else {}
    figure.savefig(destination, format=fmt, **cropping, **kwargs)
    return destination


def render(
    figure: Figure,
    *,
    fmt: str = 'png',
    tight: bool = True,
    pad_inches: float = 0.02,
    reproducible: bool = True,
    **kwargs: Any,
) -> bytes:
    """Return a figure as bytes, for an emitter registered with 'research_helpers.build'.

    Arguments:
        figure: the figure to render.
        fmt: the file format, e.g. 'png' or 'pdf'.
        tight: crop to the drawn content.
        pad_inches: padding left around the content when 'tight'.
        reproducible: re-encode a PNG with 'reproducible_png', so that its bytes depend only
            on its pixels and its resolution. Other formats follow
            matplotlib's default behaviour.
        **kwargs: passed to 'Figure.savefig', e.g. 'dpi'.

    Returns:
        The encoded figure.

    """
    buffer = io.BytesIO()
    cropping: dict[str, Any] = {'bbox_inches': 'tight', 'pad_inches': pad_inches} if tight else {}
    figure.savefig(buffer, format=fmt, **cropping, **kwargs)
    data = buffer.getvalue()
    return reproducible_png(data) if reproducible and fmt.lower() == 'png' else data


def reproducible_png(data: bytes) -> bytes:
    """Re-encode a PNG so that its bytes depend only on its pixels and its resolution.

    matplotlib writes a PNG through Pillow, which compresses with the zlib version bundled in its
    wheel: zlib-ng on some platforms and zlib on others, which write different bytes for the same
    pixels. matplotlib also records its own version in the file. This writes the pixels as
    unfiltered eight-bit RGBA rows, compressed by the standard library's zlib at a pinned level,
    in three or four chunks: the header, the resolution if the source records one, the data, and the end. Every text chunk,
    matplotlib's 'metadata' included, is left out.

    Arguments:
        data: a PNG.

    Returns:
        The same image. Re-encoding what this returns gives it back unchanged.

    Warns:
        UserWarning: if the standard library's zlib is itself zlib-ng, which writes other bytes.

    """
    import numpy as np  # noqa: PLC0415
    from PIL import Image  # noqa: PLC0415

    if 'ng' in zlib.ZLIB_RUNTIME_VERSION:
        warnings.warn(
            f'this Python uses zlib {zlib.ZLIB_RUNTIME_VERSION}, which compresses differently from zlib: '
            'its PNGs match those written elsewhere in pixels but not in bytes. Run a Python built against '
            'zlib to compare figures byte for byte',
            stacklevel=2,
        )
    image = Image.open(io.BytesIO(data))
    pixels = np.asarray(image.convert('RGBA'))
    height, width, _ = pixels.shape
    rows = np.hstack([np.zeros((height, 1), np.uint8), pixels.reshape(height, width * 4)])

    chunks = [
        _png_chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, PNG_BIT_DEPTH, PNG_COLOUR_RGBA, 0, 0, 0)),
    ]
    if 'dpi' in image.info:
        across, down = (round(value / METRES_PER_INCH) for value in image.info['dpi'])
        chunks.append(_png_chunk(b'pHYs', struct.pack('>IIB', across, down, PNG_UNIT_METRE)))
    chunks.append(_png_chunk(b'IDAT', zlib.compress(rows.tobytes(), PNG_COMPRESS_LEVEL)))
    chunks.append(_png_chunk(b'IEND', b''))
    return PNG_SIGNATURE + b''.join(chunks)


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    """Return one PNG chunk, with length, type, data, and the CRC of type and data."""
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))


def fit_x(figure: Figure, ax: Axes, pad: float = 0.1, passes: int = 2) -> None:
    """Narrow the x limits to the artists drawn by the axes, leaving 'pad' data units either side.

    matplotlib's own margins work in data coordinates, so they leave too much room beside wide
    artists such as bar labels.

    Arguments:
        figure: the figure holding 'ax'.
        ax: the axes to narrow.
        pad: data units to leave either side.
        passes: the number of times to redraw and re-measure.

    """
    for _ in range(passes):
        figure.canvas.draw()
        renderer = figure.canvas.get_renderer()  # ty: ignore[unresolved-attribute]
        inverse = ax.transData.inverted()
        boxes = [artist.get_window_extent(renderer) for artist in (*ax.patches, *ax.texts, *ax.lines)]
        if not boxes:
            return
        left = inverse.transform((min(box.x0 for box in boxes), 0))[0]
        right = inverse.transform((max(box.x1 for box in boxes), 0))[0]
        ax.set_xlim(left - pad, right + pad)
