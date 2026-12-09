# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:
#
# Copyright 2026 The NiPreps Developers <nipreps@gmail.com>
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# We support and encourage derived works from this project, please read
# about our expectations at
#
#     https://www.nipreps.org/community/licensing/
#
"""Old file names of the Archive, and the queries that still find them.

The Archive records every renamed or removed file in ``renames.tsv``, with two
columns: ``old_path`` and ``new_path``. ``new_path`` is the current path, ``n/a``
(removed from the Archive, still served) or ``purge`` (removed from S3 as well).

>>> table = RenameTable.from_text(
...     'old_path\\tnew_path\\n'
...     'tpl-A/tpl-A_desc-CSF_probseg.nii.gz\\ttpl-A/tpl-A_label-CSF_probseg.nii.gz\\n'
...     'tpl-A/tpl-A_desc-old_mask.nii.gz\\tn/a\\n'
... )
>>> len(table)
2
>>> table['tpl-A/tpl-A_desc-CSF_probseg.nii.gz'].new
'tpl-A/tpl-A_label-CSF_probseg.nii.gz'
>>> table['tpl-A/tpl-A_desc-old_mask.nii.gz'].removed
True

"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import cache, cached_property
from json import loads

REMOVED = 'n/a'
PURGED = 'purge'
HEADER = ('old_path', 'new_path')

# Keyword arguments of BIDSLayout.get() that are not entities
GET_OPTIONS = frozenset(
    {'return_type', 'target', 'scope', 'regex_search', 'absolute_paths', 'invalid_filters'}
)


class TemplateFlowAliasWarning(FutureWarning):
    """A query found a file through a name the Archive no longer uses.

    TemplateFlow 2.0 renamed files to follow BIDS 1.11. Queries written for the old
    names keep working until templateflow 27.0, and warn with the query to use instead.
    """


@dataclass(frozen=True)
class Rename:
    """One row of ``renames.tsv``."""

    old: str
    new: str

    @property
    def removed(self) -> bool:
        """The file was removed from the Archive, but S3 still serves it."""
        return self.new == REMOVED

    @property
    def purged(self) -> bool:
        """The file was removed from the Archive and from S3."""
        return self.new == PURGED

    @property
    def renamed(self) -> bool:
        return not (self.removed or self.purged)


class RenameTable(Mapping[str, Rename]):
    """The rows of ``renames.tsv``, by old path."""

    def __init__(self, rows: Mapping[str, str] | None = None):
        self._rows = {old: Rename(old, new) for old, new in (rows or {}).items()}

    @classmethod
    def from_text(cls, text: str) -> RenameTable:
        """Parse ``renames.tsv``. Malformed rows are skipped."""
        lines = text.splitlines()
        if not lines or tuple(lines[0].rstrip('\r').split('\t')) != HEADER:
            return cls()
        rows = {}
        for line in lines[1:]:
            cells = line.rstrip('\r').split('\t')
            if len(cells) == 2 and all(cells):
                rows[cells[0]] = cells[1]
        return cls(rows)

    def __getitem__(self, old: str) -> Rename:
        return self._rows[old]

    def __iter__(self) -> Iterator[str]:
        return iter(self._rows)

    def __len__(self) -> int:
        return len(self._rows)

    def __or__(self, other: RenameTable) -> RenameTable:
        """Merge two tables: rows of ``other`` win."""
        merged = RenameTable()
        merged._rows = {**self._rows, **other._rows}
        return merged

    def __repr__(self) -> str:
        return f'<{self.__class__.__name__} ({len(self)} rows)>'

    @cached_property
    def _by_template(self) -> dict[str, dict[str, list[Rename]]]:
        """Rows by the template of their ``old`` and of their ``new`` path."""
        out: dict[str, dict[str, list[Rename]]] = {'old': {}, 'new': {}}
        for row in self._rows.values():
            for side, index in out.items():
                top = getattr(row, side).split('/', 1)[0]
                if top.startswith('tpl-'):
                    index.setdefault(top[4:], []).append(row)
        return out

    def _candidates(self, query: Mapping, side: str) -> Iterable[Rename]:
        """Rows whose ``side`` path may match ``query``: those of the templates it names."""
        names = _listify(query.get('template'))
        if query.get('regex_search') or not names or not all(isinstance(n, str) for n in names):
            return self._rows.values()
        index = self._by_template[side]
        return [row for name in dict.fromkeys(names) for row in index.get(name, ())]

    @cached_property
    def by_new(self) -> dict[str, list[Rename]]:
        """Rows of renamed files, by new path."""
        out: dict[str, list[Rename]] = {}
        for row in self._rows.values():
            if row.renamed:
                out.setdefault(row.new, []).append(row)
        return out

    def matching_old(self, query: Mapping) -> list[Rename]:
        """Rows (not purged) whose old path matches ``query``."""
        return [
            row
            for row in self._candidates(query, 'old')
            if not row.purged and match_entities(path_entities(row.old), query)
        ]

    def matching_new(self, query: Mapping) -> list[Rename]:
        """Rows of renamed files whose new path matches ``query``."""
        return [
            row
            for row in self._candidates(query, 'new')
            if row.renamed and match_entities(path_entities(row.new), query)
        ]


@cache
def _entity_dtypes() -> dict[str, type]:
    from acres import Loader

    config = loads(Loader(__spec__.parent)('config.json').read_text())
    return {e['name']: int if e.get('dtype') == 'int' else str for e in config['entities']}


@cache
def _layout_entities() -> tuple:
    """The entities of the client's layout configuration."""
    from bids.layout.models import Config

    from templateflow.conf import bids  # noqa: F401  (registers the configuration)

    return tuple(Config.load('templateflow').entities.values())


@cache
def path_entities(path: str) -> dict:
    """Entities of a path relative to the home, as the client's layout parses them.

    >>> path_entities('tpl-A/cohort-1/tpl-A_cohort-1_res-01_T1w.nii.gz')
    {'template': 'A', 'cohort': 1, 'resolution': 1, 'suffix': 'T1w', 'extension': '.nii.gz'}
    >>> path_entities('tpl-A/tpl-A_atlas-B_res-1_stat-confidence_statmap.nii.gz')['stat']
    'confidence'

    """
    from bids.layout import parse_file_entities

    # Loading the configuration once makes parsing eight times faster
    return parse_file_entities(f'/{path}', entities=_layout_entities())


def _listify(value) -> list:
    return list(value) if isinstance(value, list | tuple) else [value]


def _sanitize(name: str, value):
    """Cast query values like ``BIDSLayout._sanitize_query_dtypes``."""
    from bids.layout import Query

    dtype = _entity_dtypes().get(name)
    if dtype is None or value is None or isinstance(value, Query):
        return value
    try:
        if isinstance(value, list | tuple):
            return [v if v is None or isinstance(v, Query) else dtype(v) for v in value]
        return dtype(value)
    except (TypeError, ValueError):
        # pybids keeps the value as given when any cast fails
        return value


def match_entities(entities: Mapping, query: Mapping) -> bool:
    """Whether a file with ``entities`` matches a ``BIDSLayout.get()`` query.

    Mirrors pybids' query semantics: ``None`` and ``Query.NONE`` require the entity to
    be absent, ``Query.ANY`` to be present, ``Query.OPTIONAL`` and ``[]`` impose
    nothing, lists match any of their values, values are cast to the entity's type,
    and ``regex_search=True`` matches values as regular expressions.

    >>> from bids.layout import Query
    >>> ents = path_entities('tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz')
    >>> match_entities(ents, {'template': 'A', 'resolution': '01', 'suffix': 'probseg'})
    True
    >>> match_entities(ents, {'template': 'A', 'desc': None, 'label': Query.ANY})
    True
    >>> match_entities(ents, {'template': 'A', 'desc': 'CSF'})
    False
    >>> match_entities(ents, {'label': 'C.F', 'regex_search': True})
    True

    """
    return next(_mismatches(entities, query), None) is None


def named_by_value(query: Mapping, entities: Mapping, other: Mapping) -> bool:
    """Whether ``query`` names a file by a value that its ``other`` name lacks.

    ``entities`` match ``query``, and ``other`` (the file's name in the other
    generation) fails it on an entity whose value ``query`` states, such as
    ``desc='CSF'``. Failing only where ``query`` requires an entity to be absent
    (``None``) or present (``Query.ANY``) does not count: ``other`` may be the name
    such a query means.

    >>> from bids.layout import Query
    >>> old = path_entities('tpl-A/tpl-A_res-01_desc-CSF_probseg.nii.gz')
    >>> new = path_entities('tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz')
    >>> named_by_value({'desc': ['CSF', 'brain'], 'suffix': 'probseg'}, old, new)
    True
    >>> named_by_value({'label': None, 'suffix': 'probseg'}, old, new)
    False
    >>> named_by_value({'desc': Query.ANY, 'suffix': 'probseg'}, old, new)
    False

    """
    return any(
        stated and entities.get(name) is not None for name, stated in _mismatches(other, query)
    )


def _mismatches(entities: Mapping, query: Mapping) -> Iterator[tuple[str, bool]]:
    """Entities on which a file fails a query, and whether the query states their value."""
    from bids.layout import Query

    regex = bool(query.get('regex_search', False))
    for name, value in query.items():
        if name in GET_OPTIONS:
            continue
        value = _sanitize(name, value)
        values = _listify(value) if value is not None else [None]
        if not values or Query.OPTIONAL in values:
            continue
        none = None in values or Query.NONE in values
        required = Query.REQUIRED in values  # Query.ANY is an alias of Query.REQUIRED
        values = [v for v in values if v is not None and not isinstance(v, Query)]
        if none and required:
            continue

        found = entities.get(name)
        if found is None:
            if not none:
                yield name, bool(values) and not required
        elif not required and not _matches(found, values, regex):
            yield name, bool(values)


def _matches(found, values: list, regex: bool) -> bool:
    """Whether an entity's value is one of the values of a query."""
    if regex:
        stored = str(found)
        return any(re.search(str(v), stored) for v in values)
    if values and isinstance(values[0], int):
        try:
            return int(found) in values
        except ValueError:
            return False
    return str(found) in values


def replacement_query(query: Mapping, old: Mapping, new: Mapping) -> dict:
    """The query that finds the renamed file, from one that found its old name.

    Entities the rename changed are updated (or dropped, when the new name lacks them),
    and entities the new name gained are added.

    >>> old = path_entities('tpl-A/tpl-A_res-1_desc-CSF_probseg.nii.gz')
    >>> new = path_entities('tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz')
    >>> replacement_query({'template': 'A', 'desc': 'CSF', 'suffix': 'probseg'}, old, new)
    {'template': 'A', 'suffix': 'probseg', 'label': 'CSF'}

    """
    changed = {k for k in {*old, *new} if old.get(k) != new.get(k)}
    out = {}
    for name, value in query.items():
        if name not in changed:
            out[name] = value
        elif name in new:
            out[name] = new[name]
    for name in sorted(changed - set(query)):
        if name in new and name not in old:
            out[name] = new[name]
    return out


def format_query(template, query: Mapping) -> str:
    """A query as the call that makes it.

    >>> format_query('A', {'label': 'CSF', 'resolution': 1})
    "ls('A', label='CSF', resolution=1)"
    >>> format_query('A', {'from': 'B', 'suffix': 'xfm'})
    "ls('A', suffix='xfm', **{'from': 'B'})"

    """
    from keyword import iskeyword

    args = [repr(template)]
    args += [f'{k}={v!r}' for k, v in query.items() if k != 'template' and not iskeyword(k)]
    reserved = {k: v for k, v in query.items() if iskeyword(k)}
    if reserved:
        args.append(f'**{reserved!r}')
    return f'ls({", ".join(args)})'
