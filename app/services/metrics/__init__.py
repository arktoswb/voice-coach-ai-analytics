"""Metrics: the table, logs and time series behind the dashboard views.

Each entity has a loader (loaders/) that turns the analytics DB's rows into
entries: one flat record each, with metadata (values to filter, slice and
group by) and metrics (numbers to aggregate). The core turns a list of entries
into a table (table.py), a list of logs (logs.py) or time series
(timeseries.py), with filters and slices from conditions.py. The core is
rewritten from Near AI's metrics_core under the MIT license: see LICENSE in
this folder.

Built for small data. Each entity's entries are loaded whole into memory and
every request works on all of them in Python, with no index and no SQL
aggregation. store.py keeps the entries and the answers in memory until the
next ingest, so a dashboard that asks again answers at once, but the first
request after an ingest reads everything again. Expect views to slow down
once an entity holds thousands of entries.
"""
