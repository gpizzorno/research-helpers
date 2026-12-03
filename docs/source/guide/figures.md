# Figures

The module aims to solve two main problems: figures that look different from each other because 
each notebook set its own `rcParams`, and figures that look pasted into the paper because they were 
authored at screen size and scaled down.

## Profiles

{py:func}`~research_helpers.figures.apply_style` applies a coherent look throughout. The specific
look is chosen via a `profile`:

`screen`
: Large (12×6 inches), default font sizes, 100 dpi on display. Intended for notebooks, where a 
  figure is looked at on its own.

`print`
: Sized to the document, with width taken from `paper.text-width-in`, and height from
  `figures.print-height-in`, 8pt fonts. A figure authored under this profile goes into the paper
  at 1:1 and its text comes out the same size as the surrounding body text.

```python
from research_helpers.figures import apply_style

apply_style()                    # the project's profile, defaults to 'screen'
apply_style(profile='print')     # paper geometry, paper font sizes
```

### Width and height

The width value is dictated by the document, the `width` setting is used to indicate
*which* of the document's two widths applies:

```python
apply_style(profile='print')                   # \textwidth, the default
apply_style(profile='print', width='column')   # \columnwidth, for one column of a two-column paper
```

The height is unconstrained, so it is a setting:

```toml
[tool.research-helpers.figures]
print-height-in = 3.2     # the default; -mm, -cm and -pt work too
```

Height can be overridden per call:

```python
apply_style(profile='print', print_height_in=4.5)
```

## Scoped styling

{py:func}`~research_helpers.figures.style` works as a context manager over
`matplotlib.rc_context`. It can be used in cases where one figure needs to differ 
without the details leaking into the rest of the notebook:

```python
from research_helpers.figures import style

with style(profile='print', palette='colorblind') as settings:
    fig, ax = plt.subplots()      # the profile's size is already in rcParams
    ...
```

The object returned is the resolved {py:class}`~research_helpers.project.FigureSettings`, which
carries `profile`, `palette`, `font` and `dpi`. The geometry is not on the profile—it
goes into `rcParams`, so `plt.subplots()` picks it up with no argument:

```python
>>> apply_style(profile='print')
FigureSettings(profile='print', palette='husl', font='DejaVu Sans', dpi=150, print_height_in=3.2)
>>> plt.rcParams['figure.figsize'], plt.rcParams['font.size']
([6.45, 3.2], 8.0)
```

## Maths in the Figure's Font

A label often carries maths, as in `Mixing parameter $\mu$`. The `bmh` style sheet under every profile sets maths in Computer Modern, a serif, which stands out beside a sans-serif label. {py:func}`~research_helpers.figures.apply_style` therefore sets maths in the figure's own font, `figures.font`. DejaVu Sans, the default, has a maths set of its own in matplotlib. Any other font lends its regular, italic, and bold faces. If the font lacks a symbol, it is instead taken from STIX Sans. The tick labels of a logarithmic axis are set as maths too, so they follow the same font.

The style sheet's maths font can be kept with:

```python
apply_style(maths_font=False)
```

This is the counterpart of [maths in the table's typeface](tables.md#maths-in-the-tables-typeface) for figures.

## Figures Outside pyplot

{py:func}`~research_helpers.figures.subplots` takes the arguments of `plt.subplots` and returns a figure that pyplot does not hold. Under a GUI backend, pyplot opens a canvas for each figure it makes, and the backend can resize the figure to whole screen pixels, so the same code can draw a figure of a slightly different size in another session. A figure outside pyplot is drawn at the size it was given, and needs no `plt.close`:

```python
from research_helpers.figures import apply_style, render, subplots

apply_style(profile='print')
figure, ax = subplots()          # the profile's size, from rcParams
ax.plot(x, y)
data = render(figure)
```

## Saving versus rendering

{py:func}`~research_helpers.figures.save` writes to a file. {py:func}`~research_helpers.figures.render`
returns the identical bytes without touching the disk:

```python
save(fig, 'build/figures/learning-curve.png')
data = render(fig)                   # the same bytes, in memory
```

`render` exists for the build pipeline: an emitter registered with
{py:class}`~research_helpers.build.Registry` returns its artefact's content, and drift detection
compares that against the installed file byte for byte. A test asserts the two functions agree,
so the comparison is meaningful.

Both default to `tight=True`, which crops whitespace from the saved figure.

:::{note}
`tight=True` means that the saved image will be *narrower*, so a figure authored
at exactly `\textwidth` is not saved at exactly `\textwidth`. This is to prevent 
unnecessary white space, and `\includegraphics[width=\textwidth]`
will scale it correctly. This behaviour might be undesirable in certain situations, 
for example if trying to match a figure's width to a table's, in which case passing
`tight=False` will prevent the cropping altogether.
:::

A figure laid out under the `print` profile keeps its text at the size of the body text's only if the figure is included at its natural width. `tight=False` keeps that width, and `figure.tight_layout()` before rendering keeps long axis labels inside the canvas:

```python
figure.tight_layout(pad=0.4)
data = render(figure, tight=False)
```

### Reproducible PNGs

PNGs are written so that their bytes depend only on their pixels and resolution. matplotlib writes PNGs through Pillow, whose wheel compresses with zlib on some platforms and with zlib-ng on others, and the two write different bytes for the same pixels. matplotlib also records its own version in the file. Either difference would fail a byte-for-byte check on another machine, even though the differences are not visible. {py:func}`~research_helpers.figures.save` and {py:func}`~research_helpers.figures.render` therefore re-encode each PNG with {py:func}`~research_helpers.figures.reproducible_png`, as eight-bit RGBA rows compressed by the standard library's zlib, with the resolution and no other metadata. Other formats follow matplotlib's default behaviour.

Set `reproducible=False` to get matplotlib's own PNGs, with their `metadata`:

```python
data = render(figure, reproducible=False)
```

A Python environment whose own zlib is zlib-ng compresses differently again, so `reproducible_png` warns when it finds one.

## Fitting the Horizontal Axis

{py:func}`~research_helpers.figures.fit_x` narrows the x limits to the bars, lines, and texts drawn by the axes, leaving `pad` data units on either side. matplotlib's own margins are a fraction of the data's range, so they leave too much room beside a wide artist such as a bar's label:

```python
fit_x(fig, ax)              # pad=0.1 data units either side
fit_x(fig, ax, pad=0.5)
```

The function draws the figure, measures the contents, and sets the limits (twice by default, since a limits change moves the measurements).

## Checking current settings

{py:func}`~research_helpers.figures.current_settings` resolves the project's figure settings
without applying anything (useful for troubleshooting):

```python
>>> current_settings().dpi
300
>>> current_settings(dpi=72).dpi     # an override, resolved the same way
72
```
