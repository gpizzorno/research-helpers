# `research_helpers.sweep`

This module provides tools for planning and running parameter sweeps as scheduler job arrays 
and collecting the results. Planning, running, and status checks need only the standard library. 
`collect` and `aggregate_runs` require the `sweep` extra. See [parameter sweeps](../guide/sweeps.md) and [cluster jobs](../guide/cluster.md).

```{eval-rst}
.. automodule:: research_helpers.sweep
   :imported-members:
```

## `research_helpers.sweep.stats`

```{eval-rst}
.. automodule:: research_helpers.sweep.stats
   :members:
```

## `research_helpers.sweep.queue`

See [many sweeps through few arrays](../guide/queues.md).

```{eval-rst}
.. automodule:: research_helpers.sweep.queue
   :no-members:
```

## `research_helpers.sweep.accounting`

See [accounting](../guide/cluster.md#accounting).

```{eval-rst}
.. automodule:: research_helpers.sweep.accounting
   :members:
```
