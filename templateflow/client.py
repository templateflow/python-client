# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:
#
# Copyright 2025 The NiPreps Developers <nipreps@gmail.com>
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
"""TemplateFlow's Python Client.

:class:`TemplateFlowClient` is the object-oriented interface to the TemplateFlow archive.
Each client has its own cache configuration (home folder, S3 or DataLad), while
:mod:`templateflow.api` shares one client set up from environment variables. Code written
for the module-level functions can move to a client without changing its queries.
"""

from __future__ import annotations

import os
import sys
from contextlib import suppress
from json import loads
from pathlib import Path

from templateflow.conf.cache import CacheConfig, TemplateFlowCache
from templateflow.conf.renames import (
    Rename,
    TemplateFlowAliasWarning,
    format_query,
    match_entities,
    path_entities,
    replacement_query,
)


class TemplateFlowClient:
    """TemplateFlow client for querying and retrieving template files.

    If instantiated without arguments, uses the default cache, which is
    located at a platform-dependent location (e.g., ``$HOME/.cache/templateflow`` on
    most Unix-like systems), or at the location specified by the ``TEMPLATEFLOW_HOME``
    environment variable:

    >>> client = TemplateFlowClient()
    >>> client
    <TemplateFlowClient[...] cache=".../templateflow">

    To select a custom cache location, provide the ``root`` argument:

    >>> client = TemplateFlowClient(root='/path/to/templateflow_cache')

    Additional configuration options can be provided as keyword arguments.

    Parameters
    ----------
    root: :class:`os.PathLike` or :class:`str`, optional
        Path to the root of the TemplateFlow cache (will be created if it does not exist).

    Keyword Arguments
    -----------------
    use_datalad: :class:`bool`, optional
        Whether to use DataLad for managing the cache. Defaults to ``False`` or
        the value of the ``TEMPLATEFLOW_USE_DATALAD`` environment variable
        (1/True/on/yes to enable, 0/False/off/no to disable).
    autoupdate: :class:`bool`, optional
        Currently has no effect: a new home is set up from the skeleton bundled with
        the client, and homes are only updated by ``update()``. Defaults to ``True``
        or the value of the ``TEMPLATEFLOW_AUTOUPDATE`` environment variable
        (1/True/on/yes to enable, 0/False/off/no to disable).
    timeout: :class:`float`, optional
        Timeout in seconds for network operations. Default is ``10.0`` seconds.
    origin: :class:`str`, optional
        Git repository URL for DataLad installations. Default is
        <https://github.com/templateflow/templateflow.git>.
    s3_root: :class:`str`, optional
        Base URL for S3 downloads. Default is <https://templateflow.s3.amazonaws.com>.
    cache: :class:`TemplateFlowCache`, optional
        A pre-configured TemplateFlowCache instance. If provided, `root` and other
        configuration keyword arguments cannot be used.
    """

    def __init__(
        self,
        root: os.PathLike[str] | str | None = None,
        *,
        cache: TemplateFlowCache | None = None,
        **config_kwargs,
    ):
        if cache is None:
            if root:
                config_kwargs['root'] = Path(root)
            cache = TemplateFlowCache(CacheConfig(**config_kwargs))
        elif root or config_kwargs:
            raise ValueError(
                'If `cache` is provided, `root` and other config kwargs cannot be used.'
            )
        self.cache = cache

    def __repr__(self) -> str:
        cache_type = 'DataLad' if self.cache.config.use_datalad else 'S3'
        return f'<{self.__class__.__name__}[{cache_type}] cache="{self.cache.config.root}">'

    def __getattr__(self, name: str):
        name = name.replace('ls_', 'get_')
        try:
            if name.startswith('get_') and name not in dir(self.cache.layout):
                return getattr(self.cache.layout, name)
        except AttributeError:
            pass
        msg = f"'{self.__class__.__name__}' object has no attribute '{name}'"
        raise AttributeError(msg) from None

    def ls(self, template, **kwargs) -> list[Path]:
        """
        List files pertaining to one or more templates.

        Parameters
        ----------
        template : str
            A template identifier (e.g., ``MNI152NLin2009cAsym``).

        Keyword Arguments
        -----------------
        resolution: int or None
            Index to an specific spatial resolution of the template.
        suffix : str or None
            BIDS suffix
        atlas : str or None
            Name of a particular atlas
        hemi : str or None
            Hemisphere
        space : str or None
            Space template is mapped to
        density : str or None
            Surface density
        desc : str or None
            Description field

        Examples
        --------

        .. testsetup::

            >>> client = TemplateFlowClient()

        >>> client.ls('MNI152Lin', resolution=1, suffix='T1w', desc=None)
        [PosixPath('.../tpl-MNI152Lin/tpl-MNI152Lin_res-1_T1w.nii.gz')]

        >>> client.ls('MNI152Lin', resolution=2, suffix='T1w', desc=None)
        [PosixPath('.../tpl-MNI152Lin/tpl-MNI152Lin_res-2_T1w.nii.gz')]

        >>> client.ls('MNI152Lin', suffix='T1w', desc=None)
        [PosixPath('.../tpl-MNI152Lin/tpl-MNI152Lin_res-1_T1w.nii.gz'),
         PosixPath('.../tpl-MNI152Lin/tpl-MNI152Lin_res-2_T1w.nii.gz')]

        >>> client.ls('fsLR', space=None, hemi='L', density='32k', suffix='sphere')
        [PosixPath('.../tpl-fsLR_hemi-L_den-32k_sphere.surf.gii')]

        >>> client.ls('fsLR', space='madeup')
        []

        Queries are read by the names of TemplateFlow 2.0, whatever the home holds: in
        homes that have not migrated yet, they find the files under their old names.
        A query that matches no current name finds files by their old names, with a
        :class:`~templateflow.conf.renames.TemplateFlowAliasWarning` that gives the
        query to use instead (old names stop working in templateflow 27.0). A query
        that matches current names returns only those files; when old names of other
        files match it too (files it found before TemplateFlow 2.0), the same warning
        lists them, with the query that finds each one now.

        """
        paths, notes, current = self._ls(template, kwargs)
        _warn_aliases(notes, current=current)
        return paths

    def _ls(self, template, kwargs, call: str = 'ls') -> tuple[list[Path], list[str], bool]:
        """Files matching a query, notes on the old names it matched, and whether the
        query is current.

        The 2.0 names decide. A query that matches the 2.0 name of any file returns
        those files only, wherever the home keeps them (under their old names, in homes
        that have not migrated); its notes list the files that only an old name matches,
        which the query found before TemplateFlow 2.0. A query that matches no 2.0 name
        is an old one: it finds the files its old names match, and its notes give the
        query to use instead.
        """
        from bids.layout import Query
        from bids.utils import natural_sort

        # Normalize extensions to always have leading dot
        if 'extension' in kwargs:
            kwargs['extension'] = _normalize_ext(kwargs['extension'])

        query = {'template': Query.ANY if template is None else template, **kwargs}
        found = [Path(p) for p in self.cache.layout.get(return_type='file', **query)]
        renames = self.cache.renames
        root = Path(self.cache.layout.root)
        if not renames and (found or self.cache.generation != 'legacy'):
            return natural_sort(found), [], True

        # Files whose 2.0 name matches, by that name; and the rows of those that only an
        # old name matches (renamed, removed, or purged with a copy downloaded earlier)
        current: dict[str, Path] = {}
        old: dict[str, Rename] = {}
        for path in found:
            row = renames.get(path.relative_to(root).as_posix()) if renames else None
            if row is None:
                current.setdefault(path.relative_to(root).as_posix(), path)
            elif row.renamed and match_entities(path_entities(row.new), query):
                if not _present(root / row.new):
                    current.setdefault(row.new, path)  # served under its old name
            elif row.renamed or row.removed:
                old[row.old] = row
            elif path.is_file() and path.stat().st_size > 0:
                old[row.old] = row  # purged: a copy downloaded earlier is all there is
        if renames:
            # 2.0 names the home holds under old names only: one file per 2.0 name, since
            # the Archive may merge byte copies into one file (the first row's, unless the
            # query found one of them already)
            for row in renames.matching_new(query):
                if (
                    row.new not in current
                    and not _present(root / row.new)
                    and _present(root / row.old)
                ):
                    current[row.new] = root / row.old
            # Old names the home does not hold
            for row in renames.matching_old(query):
                if row.old in old or (
                    row.renamed and match_entities(path_entities(row.new), query)
                ):
                    continue
                if row.removed or _present(root / row.new):
                    old[row.old] = row
        # 2.0 tables, downloaded on demand by homes that have not migrated
        for name in self.cache.v2_only:
            if not _present(root / name) and match_entities(path_entities(name), query):
                current.setdefault(name, root / name)

        rows = sorted(old.values(), key=lambda row: row.old)
        if current:
            notes = [_also_note(row, call) for row in rows]
            return natural_sort(set(current.values())), notes, True

        paths: list[Path] = []
        notes = []
        for row in rows:
            if row.renamed:
                paths.append(root / row.new if _present(root / row.new) else root / row.old)
                notes.append(_renamed_note(template, query, row, call))
            else:
                paths.append(root / row.old)
                notes.append(_removed_note(row))
        return natural_sort(set(paths)), notes, False

    def get(self, template, raise_empty=False, **kwargs) -> list[Path]:
        """
        Pull files pertaining to one or more templates down.

        Parameters
        ----------
        template : str
            A template identifier (e.g., ``MNI152NLin2009cAsym``).
        raise_empty : bool, optional
            Raise exception if no files were matched

        Keyword Arguments
        -----------------
        resolution: int or None
            Index to an specific spatial resolution of the template.
        suffix : str or None
            BIDS suffix
        atlas : str or None
            Name of a particular atlas
        hemi : str or None
            Hemisphere
        space : str or None
            Space template is mapped to
        density : str or None
            Surface density
        desc : str or None
            Description field

        Examples
        --------

        .. testsetup::

            >>> client = TemplateFlowClient()

        >>> str(client.get('MNI152Lin', resolution=1, suffix='T1w', desc=None))
        '.../tpl-MNI152Lin/tpl-MNI152Lin_res-1_T1w.nii.gz'

        >>> str(client.get('MNI152Lin', resolution=2, suffix='T1w', desc=None))
        '.../tpl-MNI152Lin/tpl-MNI152Lin_res-2_T1w.nii.gz'

        >>> [str(p) for p in client.get('MNI152Lin', suffix='T1w', desc=None)]
        ['.../tpl-MNI152Lin/tpl-MNI152Lin_res-1_T1w.nii.gz',
         '.../tpl-MNI152Lin/tpl-MNI152Lin_res-2_T1w.nii.gz']

        >>> str(client.get('fsLR', space=None, hemi='L', density='32k', suffix='sphere'))
        '.../tpl-fsLR_hemi-L_den-32k_sphere.surf.gii'

        >>> client.get('fsLR', space='madeup')
        []

        >>> client.get('fsLR', raise_empty=True, space='madeup')
        Traceback (most recent call last):
        Exception:
        ...

        """
        # List files available
        out_file, notes, current = self._ls(template, kwargs, call='get')
        _warn_aliases(notes, current=current)

        if raise_empty and not out_file:
            raise Exception('No results found')

        # Truncate possible S3 error files from previous attempts
        _truncate_s3_errors(out_file)

        # Try DataLad first
        dl_missing = [p for p in out_file if not p.is_file()]
        if self.cache.config.use_datalad and dl_missing:
            for filepath in dl_missing:
                with suppress(Exception):  # S3 is the fallback
                    _datalad_get(self.cache.config, filepath)
            dl_missing = [p for p in dl_missing if not p.is_file()]

        # Fall-back to S3 if some files are still missing
        s3_missing = [p for p in out_file if p.is_file() and p.stat().st_size == 0]
        for filepath in s3_missing + dl_missing:
            _s3_get(self.cache.config, filepath)

        not_fetched = [str(p) for p in out_file if not p.is_file() or p.stat().st_size == 0]

        if not_fetched:
            msg = 'Could not fetch template files: {}.'.format(', '.join(not_fetched))
            if any(p.is_symlink() for p in dl_missing) and not self.cache.config.use_datalad:
                msg += f"""\
    The $TEMPLATEFLOW_HOME folder {self.cache.config.root} seems to contain an initiated DataLad \
    dataset, but the environment variable $TEMPLATEFLOW_USE_DATALAD is not \
    set or set to one of (false, off, 0). Please set $TEMPLATEFLOW_USE_DATALAD \
    on (possible values: true, on, 1)."""

            if s3_missing and self.cache.config.use_datalad:
                msg += f"""\
    The $TEMPLATEFLOW_HOME folder {self.cache.layout.root} seems to contain an plain \
    dataset, but the environment variable $TEMPLATEFLOW_USE_DATALAD is \
    set to one of (true, on, 1). Please set $TEMPLATEFLOW_USE_DATALAD \
    off (possible values: false, off, 0)."""

            raise RuntimeError(msg)

        if len(out_file) == 1:
            return out_file[0]
        return out_file

    def templates(self, **kwargs) -> list[str]:
        """
        Return a list of available templates.

        Keyword Arguments
        -----------------
        resolution: int or None
            Index to an specific spatial resolution of the template.
        suffix : str or None
            BIDS suffix
        atlas : str
            Name of a particular atlas
        desc : str
            Description field

        Examples
        --------

        .. testsetup::

            >>> client = TemplateFlowClient()

        >>> base = ['MNI152Lin', 'MNI152NLin2009cAsym', 'NKI', 'OASIS30ANTs']
        >>> tpls = client.templates()
        >>> all([t in tpls for t in base])
        True

        >>> sorted(set(base).intersection(client.templates(suffix='PD')))
        ['MNI152Lin', 'MNI152NLin2009cAsym']
        """
        return sorted(self.get_templates(**kwargs))

    def get_builtin_templates(self) -> list[str]:
        """Return a sorted list of built-in TemplateFlow Archive template identifiers.

        Built-in templates are those listed in the TemplateFlow Archive skeleton,
        allowing callers to distinguish official Archive templates from custom
        templates added locally under ``TEMPLATEFLOW_HOME``.

        Examples
        --------

        .. testsetup::

            >>> client = TemplateFlowClient()

        >>> base = ['MNI152Lin', 'MNI152NLin2009cAsym', 'NKI', 'OASIS30ANTs']
        >>> builtins = client.get_builtin_templates()
        >>> all(t in builtins for t in base)
        True

        """
        return sorted(self.cache.builtin_templates)

    def get_metadata(self, template) -> dict[str, str]:
        """
        Fetch one file from one template.

        Parameters
        ----------
        template : str
            A template identifier (e.g., ``MNI152NLin2009cAsym``).

        Examples
        --------

        .. testsetup::

            >>> client = TemplateFlowClient()

        >>> client.get_metadata('MNI152Lin')['Name']
        'Linear ICBM Average Brain (ICBM152) Stereotaxic Registration Model'

        """
        tf_home = Path(self.cache.layout.root)
        filepath = tf_home / (f'tpl-{template}') / 'template_description.json'

        # Ensure that template is installed and file is available
        if not filepath.is_file():
            self._fetch(filepath)
        return loads(filepath.read_text())

    def get_atlas_metadata(self, template, atlas) -> dict:
        """
        Fetch the description of one atlas of a template.

        TemplateFlow 2.0 describes each atlas of a template in
        ``tpl-<template>/atlas-<atlas>_description.json``. Homes that have not migrated
        to the 2.0 names download it on first use.

        Parameters
        ----------
        template : str
            A template identifier (e.g., ``MNI152NLin2009cAsym``).
        atlas : str
            An atlas label (e.g., ``Schaefer2018``).

        """
        self.cache.ensure()
        filepath = self.cache.config.root / f'tpl-{template}' / f'atlas-{atlas}_description.json'
        if not filepath.is_file() or filepath.stat().st_size == 0:
            try:
                self._fetch(filepath)
            except RuntimeError as exc:
                raise ValueError(
                    f'No description of atlas <{atlas}> for template <{template}>.'
                ) from exc
        return loads(filepath.read_text())

    def _fetch(self, filepath: Path) -> None:
        """Download one file of the Archive into the home."""
        if self.cache.config.use_datalad:
            with suppress(Exception):  # S3 is the fallback
                _datalad_get(self.cache.config, filepath)
            if filepath.is_file():
                return
        _s3_get(self.cache.config, filepath)

    def get_citations(self, template, bibtex=False) -> list[str]:
        """
        Fetch template citations

        Parameters
        ----------
        template : :obj:`str`
            A template identifier (e.g., ``MNI152NLin2009cAsym``).
        bibtex : :obj:`bool`, optional
            Generate citations in BibTeX format.

        """
        data = self.get_metadata(template)
        refs = data.get('ReferencesAndLinks', [])
        if isinstance(refs, dict):
            refs = list(refs.values())

        if not bibtex:
            return refs

        return [_to_bibtex(ref, template, self.cache.config.timeout).rstrip() for ref in refs]


def _datalad_get(config: CacheConfig, filepath: Path) -> None:
    if not filepath:
        return

    from datalad import api
    from datalad.support.exceptions import IncompleteResultsError

    try:
        api.get(filepath, dataset=config.root)
    except IncompleteResultsError as exc:
        if exc.failed[0]['message'] == 'path not associated with any dataset':
            api.install(path=config.root, source=config.origin, recursive=True)
            api.get(filepath, dataset=config.root)
        else:
            raise


def _s3_get(config: CacheConfig, filepath: Path) -> None:
    from sys import stderr
    from urllib.parse import quote

    import requests
    from tqdm import tqdm

    path = quote(filepath.relative_to(config.root).as_posix())
    url = f'{config.s3_root}/{path}'

    print(f'Downloading {url}', file=stderr)
    # Streaming, so we can iterate over the response.
    r = requests.get(url, stream=True, timeout=config.timeout)
    if r.status_code != 200:
        raise RuntimeError(f'Failed to download {url} with status code {r.status_code}')

    # Total size in bytes.
    total_size = int(r.headers.get('content-length', 0))
    block_size = 1024
    wrote = 0
    if filepath.is_symlink():  # e.g., an annexed file of a DataLad home
        filepath.unlink()
    # Removed files and 2.0 tables may not have a stub in the home
    filepath.parent.mkdir(parents=True, exist_ok=True)

    with filepath.open('wb') as f:
        with tqdm(total=total_size, unit='B', unit_scale=True) as t:
            for data in r.iter_content(block_size):
                wrote = wrote + len(data)
                f.write(data)
                t.update(len(data))

    if total_size != 0 and wrote != total_size:
        raise RuntimeError('ERROR, something went wrong')


def _present(path: Path) -> bool:
    """Whether the home holds a name (annexed files of DataLad homes may be broken links)."""
    return os.path.lexists(path)


def _renamed_note(template, query: dict, row, call: str = 'ls') -> str:
    replacement = replacement_query(query, path_entities(row.old), path_entities(row.new))
    return (
        f'{row.old} is now {row.new}. Query it with {format_query(template, replacement, call)}.'
    )


def _also_note(row, call: str = 'ls') -> str:
    """A file only an old name of matches, for a query that found current files."""
    if row.removed:
        return (
            f'{row.old}, removed from the Archive: S3 serves it until templateflow 27.0 '
            'to queries that match no current name.'
        )
    if row.purged:
        return f'{row.old}, removed from the Archive (S3 no longer serves it).'
    entities = path_entities(row.new)
    query = {k: v for k, v in entities.items() if k != 'template'}
    return (
        f'{row.old}, now {row.new}. '
        f'Query it with {format_query(entities["template"], query, call)}.'
    )


def _removed_note(row) -> str:
    if row.purged:
        return f'{row.old} was removed from the Archive and S3 no longer serves it.'
    return f'{row.old} was removed from the Archive; S3 serves it until templateflow 27.0.'


def _warn_aliases(notes: list[str], current: bool = False, limit: int = 3) -> None:
    """One warning per query, pointing at the caller of ``ls()`` or ``get()``.

    ``current``: the query matched current names, and the notes list what only old
    names match (files it found before TemplateFlow 2.0, not returned now).
    """
    if not notes:
        return
    from warnings import warn

    lines = notes[:limit]
    if len(notes) > limit:
        lines.append(f'... and {len(notes) - limit} more.')
    header = (
        'This query matches current names and returns only those files. '
        'Before TemplateFlow 2.0 it also found:'
        if current
        else 'This query found files by names TemplateFlow no longer uses, which stop '
        'working in templateflow 27.0:'
    )
    warn(header + '\n  ' + '\n  '.join(lines), TemplateFlowAliasWarning, stacklevel=3)


def _to_bibtex(doi: str, template: str, timeout: float) -> str:
    if 'doi.org' not in doi:
        return doi

    # Is a DOI URL
    import requests

    response = requests.post(
        doi,
        headers={'Accept': 'application/x-bibtex; charset=utf-8'},
        timeout=timeout,
    )
    if not response.ok:
        print(
            f'Failed to convert DOI <{doi}> to bibtex, returning URL.',
            file=sys.stderr,
        )
        return doi

    # doi.org may not honor requested charset, to safeguard force a bytestream with
    # response.content, then decode into UTF-8.
    bibtex = response.content.decode()

    # doi.org / crossref may still point to the no longer preferred proxy service
    return bibtex.replace('http://dx.doi.org/', 'https://doi.org/')


def _normalize_ext(value):
    """
    Normalize extensions to have a leading dot.

    Examples
    --------
    >>> _normalize_ext(".nii.gz")
    '.nii.gz'
    >>> _normalize_ext("nii.gz")
    '.nii.gz'
    >>> _normalize_ext(("nii", ".nii.gz"))
    ['.nii', '.nii.gz']
    >>> _normalize_ext(("", ".nii.gz"))
    ['', '.nii.gz']
    >>> _normalize_ext((None, ".nii.gz"))
    [None, '.nii.gz']
    >>> _normalize_ext([])
    []

    """

    if not value:
        return value

    if isinstance(value, str):
        return f'{"" if value.startswith(".") else "."}{value}'
    return [_normalize_ext(v) for v in value]


def _truncate_s3_errors(filepaths):
    """
    Truncate XML error bodies saved by previous versions of TemplateFlow.

    Parameters
    ----------
    filepaths : list of Path
        List of file paths to check and truncate if necessary.
    """
    for filepath in filepaths:
        if filepath.is_file() and 0 < filepath.stat().st_size < 1024:
            with open(filepath, 'rb') as f:
                content = f.read(100)
            if content.startswith(b'<?xml') and b'<Error><Code>' in content:
                filepath.write_bytes(b'')  # Truncate file to zero bytes
