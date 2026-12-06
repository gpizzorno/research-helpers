# Numbers in the Prose

The {py:mod}`research_helpers.prose` module is a registry for the numbers stated in a document's prose. Each is registered as the fragment of the sentence carrying it, with `{}` in place of the number, together with a function that computes the number from the data. The check reads the document and reports every fragment that no longer matches the data.

## Registering a Sentence

```python
"""Every number the documents state in prose."""

from research_helpers.prose import ProseRegistry

from report import sources

prose = ProseRegistry()


@prose.register('mean-k', 'OSLOM finds {} communities on average', section='abstract', source='runs/oslom.json')
def mean_k():
    return (f"{sources.oslom()['mean_k']:.1f}",)


@prose.register('debris', 'of which {} per cent are debris', section='abstract', source='runs/oslom.json')
def debris():
    return (f"{sources.oslom()['debris_pct']:.1f}",)


if __name__ == '__main__':
    raise SystemExit(prose.main())
```

The function returns the numbers *in their printed form*, formatted, one per `{}`. The template is the fragment in the `.tex` source, so LaTeX goes in unchanged, and a literal brace is doubled: `'\\(Q_{{ov}} = {}\\)'`. Whitespace does not matter: the template and the document are both compared with every run of whitespace collapsed to one space, so a sentence that wraps across lines in the source still matches.

`source` and `section` give the number's origin and the sentence's section.

:::{note}
The registry is best given one module for every file it reads, like `report.sources` in this example, rather than opening files itself. A missing result then fails with the name of its producer ([Result Files](results.md) maps each file to its command).
:::

## The Check

```bash
$ python -m report.prose
stale [abstract] mean-k:
    prints         OSLOM finds 143 communities on average
    data contains  OSLOM finds 148.6 communities on average
3 checked. To fix: correct the text, or list the entry as a known discrepancy
```

The `check` is the default action, and it exits with 1 when it finds anything, so it can gate CI alongside the table and figure checks. A stale entry shows the document's text beside the data's value. Other things it reports:

- **not found:** the sentence itself is no longer in the document: it was rewritten, moved, or cut. The fix is to update the template to the sentence's new wording, or to remove the entry.
- **could not compute:** the entry's function raised, usually because the result it reads has not been produced. The check continues with the other entries.

A sentence that has been commented out does not count as printed.

## Known Discrepancies

Sometimes the text is knowingly wrong for a while, *e.g.*, while a re-run is checked before the prose is revised. Those entries are listed with the data's values:

```python
prose.known_discrepancies['debris'] = 'the data contains 7.9; corrected in the next revision'
```

The check then requires two things of such an entry: the sentence must still be there, and it must still be wrong. Once the text is corrected, the check fails until the entry leaves the list, so that the list cannot outlive its discrepancies.

`untraced` is the companion list, for numbers that have no source to compute them from (a value quoted from the literature, a number from a catalogue). Each key is a fragment of the printed text, like a template without its `{}`, and each value the reason. The check does not read the list, and the audit classes the numbers inside each fragment as declared without a source:

```python
prose.untraced['1,970 to 3,149 communities'] = 'quoted from the literature'
```

## Finding Untraced Values

```bash
$ python -m report.prose --audit
# Prose-Number Audit: paper

4 numeric tokens in the prose: **1** untraced, **0** in a table not cited by the paragraph, **0** in a table cited by the paragraph, **0** declared without a source, **1** a parameter or a formula constant, **2** registered.

## Untraced

| Line | Token | Detail | Context |
|---|---|---|---|
| 8 | `20` |  | which 7.7 per cent are debris. \end{abstract} Covers were drawn over 20 seeds at \(\mu = 0.4\), see Table~\ref{tab:shape} |
```

The audit classifies every numeric token in the body of the document, from the abstract on, and lists untraced ones first. Each token falls in the first category that applies:

1. **Registered:** it sits inside a registered fragment.
2. **Declared Without a Source:** it sits inside a fragment listed in `untraced`, and the report gives the fragment's reason.
3. **A Parameter or a Formula Constant:** it is a constant of an inline formula (`\(6/7\)`), or the value of a declared parameter (`\(\mu = 0.4\)`). Not a result.
4. **In a Table Cited by the Paragraph:** a generated table cited by the same paragraph carries it.
5. **In a Table Not Cited by the Paragraph:** some generated table carries it, but this paragraph does not point there. Worth a look. Only a token of four characters or more is looked for.
6. **Untraced:** everything else. These are the numbers to register.

Numbers in the preamble, comments, display maths, citations, labels, and references are skipped. `--out audit.md` writes the report to a file instead of printing it.

An assignment in inline maths reads as a *result* unless its symbol is declared a parameter. The symbols that set up an experiment, rather than report on it, are declared as parameters:

```python
prose = ProseRegistry(parameter_symbols=[r'\mu', r'\tau'])
```

## In a Test Suite

`--check` is enough for CI. For one failure per sentence in `pytest` instead, a test parametrizes over the registry:

```python
import pytest

from report.prose import prose


@pytest.fixture(scope='module')
def found():
    return prose.check()


@pytest.mark.parametrize('entry', list(prose), ids=lambda entry: entry.key)
def test_the_prose_states_what_the_data_contains(entry, found):
    mismatched = {mismatch.key: mismatch for mismatch in found.stale + found.vanished}
    assert entry.key not in mismatched, mismatched.get(entry.key)
```

## More Than One Document

Each entry states the document printing it, `paper` by default. A sentence repeated by another document has to be registered once for each:

```python
@prose.register('mean-k-note', 'OSLOM finds {} communities on average', document='note')
def mean_k_note():
    return mean_k()
```

Documents other than the paper are configured under `[tool.research-helpers.documents]`, described in [Several Documents](documents.md).
