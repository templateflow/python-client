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
"""The cache of a TemplateFlow home folder.

:class:`CacheConfig` says where the home folder is and how it is filled;
:class:`TemplateFlowCache` installs, updates and wipes it, through :class:`S3Manager` or,
when DataLad is enabled, :class:`DataladManager`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cache, cached_property
from pathlib import Path
from warnings import warn

from templateflow.conf.env import env_to_bool, get_templateflow_home

TYPE_CHECKING = False
if TYPE_CHECKING:
    from bids.layout import BIDSLayout

    from .renames import RenameTable


# The first CacheConfig is initialized during import, so we need a higher
# level of indirection for warnings to point to the user code.
# After that, we will set the stack level to point to the CacheConfig() caller.
STACKLEVEL = 6

#: Paths the client's layout leaves unindexed (pybids matches each pattern against the
#: path from the home, with a leading slash): no query names these files
LAYOUT_IGNORE = (
    re.compile(r'scripts/'),
    re.compile(r'/\.'),
    re.compile(r'^\.'),
    # Archive metadata that is not queried through the layout
    re.compile(r'^/[^/]+\.tsv$'),
    re.compile(r'^/tpl-[^/]+/docs/'),
    re.compile(r'^/tpl-[^/]+/atlas-[^/]+_description\.json$'),
)


@cache
def _have_datalad() -> bool:
    import importlib.util

    return importlib.util.find_spec('datalad') is not None


@dataclass
class CacheConfig:
    root: Path = field(default_factory=get_templateflow_home)
    origin: str = field(default='https://github.com/templateflow/templateflow.git')
    s3_root: str = field(default='https://templateflow.s3.amazonaws.com')
    use_datalad: bool = field(default_factory=env_to_bool('TEMPLATEFLOW_USE_DATALAD', False))
    autoupdate: bool = field(default_factory=env_to_bool('TEMPLATEFLOW_AUTOUPDATE', True))
    timeout: int = field(default=10)

    def __post_init__(self) -> None:
        global STACKLEVEL
        if self.use_datalad and not _have_datalad():
            self.use_datalad = False
            warn('DataLad is not installed ➔ disabled.', stacklevel=STACKLEVEL)
        STACKLEVEL = 3


@dataclass
class S3Manager:
    s3_root: str

    def install(self, path: Path, overwrite: bool, timeout: int) -> None:
        from ._s3 import sync_v2

        # New homes start from the v2 skeleton bundled with the client
        sync_v2(path, local=True, silent=True, timeout=timeout)

    def update(
        self,
        path: Path,
        local: bool,
        overwrite: bool,
        silent: bool,
        timeout: int,
        migrate: bool = False,
    ) -> bool:
        from . import _s3

        if migrate or _s3.generation(path) == 2:
            return _s3.sync_v2(path, local=local, silent=silent, timeout=timeout)

        # Legacy homes keep the legacy skeleton (older clients may share them), and
        # the renames table of the v2 skeleton
        changed = _s3.update(
            path, local=local, overwrite=overwrite, silent=silent, timeout=timeout
        )
        if not local:
            changed = _s3.update_legacy_renames(path, timeout=timeout) or changed
        return changed

    def wipe(self, path: Path) -> None:
        from shutil import rmtree

        def _onerror(func, path, excinfo):
            from pathlib import Path

            if Path(path).exists():
                print(f'Warning: could not delete <{path}>, please clear the cache manually.')

        rmtree(path, onerror=_onerror)


@dataclass
class DataladManager:
    source: str

    def install(self, path: Path, overwrite: bool, timeout: int) -> None:
        from datalad.api import install

        install(path=path, source=self.source, recursive=True)

    def update(
        self,
        path: Path,
        local: bool,
        overwrite: bool,
        silent: bool,
        timeout: int,
        migrate: bool = False,
    ) -> bool:
        from datalad.api import update

        if migrate:
            warn(
                'DataLad homes follow the Archive with `datalad update`: migrate has no effect.',
                stacklevel=3,
            )
        print('Updating TEMPLATEFLOW_HOME using DataLad ...')
        try:
            # Fetch from origin only, which the update merges from: without a sibling,
            # DataLad also fetches from every other remote, such as GIN (gin-src),
            # and fails when one of them does
            update(dataset=path, sibling='origin', recursive=True, merge=True)
        except Exception as e:  # noqa: BLE001
            warn(
                f"Error updating TemplateFlow's home directory (using DataLad): {e}",
                stacklevel=2,
            )
            return False
        return True

    def wipe(self, path: Path) -> None:
        print('TemplateFlow is configured in DataLad mode, wipe() has no effect')


@dataclass
class TemplateFlowCache:
    config: CacheConfig
    precached: bool = field(init=False)
    manager: DataladManager | S3Manager = field(init=False)

    def __post_init__(self) -> None:
        self.manager = (
            DataladManager(self.config.origin)
            if self.config.use_datalad
            else S3Manager(self.config.s3_root)
        )
        # cache.cached checks live, precached stores state at init
        self.precached = self.cached

    @property
    def cached(self) -> bool:
        return self.config.root.is_dir() and any(self.config.root.iterdir())

    @property
    def generation(self) -> str:
        """The home's layout: ``'v2'``, ``'legacy'`` (not migrated yet) or ``'DataLad'``."""
        if self.config.use_datalad:
            return 'DataLad'
        from ._s3 import generation

        return 'v2' if generation(self.config.root) == 2 else 'legacy'

    @cached_property
    def renames(self) -> RenameTable:
        """The Archive's renamed and removed files (``renames.tsv``).

        The table bundled with the client, updated by the home's: ``renames.tsv`` in v2
        and DataLad homes, ``.templateflow/renames.tsv`` in legacy homes.
        """
        from ._s3 import LEGACY_RENAMES, RENAMES
        from .renames import RenameTable

        table = RenameTable.from_text(_bundled_v2_member(RENAMES))
        for path in (self.config.root / RENAMES, self.config.root / LEGACY_RENAMES):
            if path.is_file():
                table = table | RenameTable.from_text(path.read_text())
        return table

    @cached_property
    def v2_only(self) -> list[str]:
        """Tables of the v2 skeleton that the legacy skeleton leaves out.

        Legacy homes download them on demand.
        """
        from ._s3 import LEGACY_MANIFEST, MANIFEST

        path = self.config.root / LEGACY_MANIFEST
        text = path.read_text() if path.is_file() else _bundled_v2_member(MANIFEST)
        paths = (line.split('\t', 1)[0] for line in text.splitlines()[1:])
        return [p for p in paths if V2_ONLY_TABLES.search(p)]

    @cached_property
    def builtin_templates(self) -> frozenset[str]:
        """Template identifiers listed in the Archive's skeleton.

        Reads the home's stored v2 skeleton (``.templateflow/skeleton.zip``) when
        available, falling back to the v2 skeleton bundled with the client.
        """
        from zipfile import BadZipFile

        from ._s3 import STORED_SKEL, bundled_v2

        stored = self.config.root / STORED_SKEL
        if stored.is_file():
            try:
                return _skeleton_templates(stored)
            except (BadZipFile, OSError):
                pass
        return _skeleton_templates(bundled_v2()[1])

    @cached_property
    def layout(self) -> BIDSLayout:
        from bids.layout.index import BIDSLayoutIndexer

        from .bids import Layout

        self.ensure()
        return Layout(
            self.config.root,
            validate=False,
            config='templateflow',
            indexer=BIDSLayoutIndexer(
                validate=False,
                ignore=LAYOUT_IGNORE,
            ),
        )

    def ensure(self) -> None:
        if not self.cached:
            self.manager.install(
                self.config.root, overwrite=self.config.autoupdate, timeout=self.config.timeout
            )
            self._uncache()

    def update(
        self,
        local: bool = False,
        overwrite: bool = True,
        silent: bool = False,
        migrate: bool = False,
    ) -> bool:
        """Update the home with the Archive's current file names.

        Parameters
        ----------
        local : bool
            Use the skeleton bundled with the client instead of the published one.
        overwrite : bool
            Legacy homes only: extract every file of the skeleton that is missing,
            rather than only those under new folders.
        silent : bool
            Do not print progress.
        migrate : bool
            Move a legacy home to the v2 skeleton (current names only). Older clients
            that share the home lose the old names until they update it.
        """
        if self.manager.update(
            self.config.root,
            local=local,
            overwrite=overwrite,
            silent=silent,
            timeout=self.config.timeout,
            migrate=migrate,
        ):
            self._uncache()
            return True
        return False

    def wipe(self) -> None:
        self._uncache()
        self.manager.wipe(self.config.root)

    def _uncache(self) -> None:
        for name in ('layout', 'renames', 'v2_only', 'builtin_templates'):
            self.__dict__.pop(name, None)


# 2.0 tables the legacy skeleton leaves out (``tpl-X_atlases.tsv``, ``tpl-X_cohorts.tsv``)
V2_ONLY_TABLES = re.compile(r'^tpl-[^/]+/tpl-[^/]+_(atlases|cohorts)\.tsv$')


def _bundled_v2_member(name: str) -> str:
    """A text file of the v2 skeleton bundled with the client ('' if absent)."""
    from zipfile import ZipFile

    from ._s3 import bundled_v2

    with ZipFile(bundled_v2()[1]) as zf:
        return zf.read(name).decode() if name in zf.namelist() else ''


def _skeleton_templates(path: Path) -> frozenset[str]:
    """Template identifiers present in a skeleton archive."""
    from zipfile import ZipFile

    with ZipFile(path) as zf:
        return frozenset(
            top.removeprefix('tpl-')
            for name in zf.namelist()
            if (top := name.split('/', 1)[0]).startswith('tpl-') and len(top) > 4
        )
