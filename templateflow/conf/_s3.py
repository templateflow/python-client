# emacs: -*- mode: python; py-indent-offset: 4; indent-tabs-mode: nil -*-
# vi: set ft=python sts=4 ts=4 sw=4 et:
#
# Copyright 2024 The NiPreps Developers <nipreps@gmail.com>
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
"""Tooling to handle S3 downloads.

An S3 home holds the Archive's file names: text files with their content, and empty
stubs for the data files, which :func:`templateflow.client._s3_get` downloads on
demand. The names come from a skeleton, a zip file that the Archive's CI publishes
in this repository, in two generations:

``templateflow-skel.zip`` (legacy)
    Read by every client up to 25.x. Renamed files keep the names older skeletons
    listed. Updates only add files.
``templateflow-skel-v2.zip``
    Current names, plus ``renames.tsv`` and ``.templateflow/manifest.tsv`` (size and
    md5 of every file). Updates make the home match the skeleton: they add files,
    refresh text files, prune stubs of names the Archive no longer uses, and move
    downloaded files to their new names.

New homes start from the v2 skeleton. Existing homes keep the legacy skeleton until
they migrate (``templateflow update --migrate``), so that older clients sharing them
find the names they expect. ``.templateflow/state.json`` records the generation.
"""

from __future__ import annotations

import os
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import md5
from io import BytesIO
from json import dumps, loads
from pathlib import Path
from tempfile import mkstemp
from zipfile import ZipFile

from acres import Loader

load_data = Loader(__spec__.parent)

SKEL_BASE_URL = (
    'https://raw.githubusercontent.com/templateflow/python-client/{release}/templateflow/conf'
)
LEGACY_SKEL = 'templateflow-skel'
V2_SKEL = 'templateflow-skel-v2'
STATE_FILE = Path('.templateflow') / 'state.json'
LEGACY_RENAMES = Path('.templateflow') / 'renames.tsv'
LEGACY_MANIFEST = Path('.templateflow') / 'manifest.tsv'
STORED_SKEL = Path('.templateflow') / 'skeleton.zip'
MANIFEST = '.templateflow/manifest.tsv'
RENAMES = 'renames.tsv'


def _skel_url(name: str, release: str = 'master') -> str:
    """URL of a skeleton file. ``TEMPLATEFLOW_SKEL_URL`` replaces the base URL."""
    base = os.getenv('TEMPLATEFLOW_SKEL_URL') or SKEL_BASE_URL.format(release=release)
    return f'{base.rstrip("/")}/{name}'


def TF_SKEL_URL(release: str = 'master', ext: str = 'zip') -> str:
    """URL of the legacy skeleton (``ext='zip'``) or its checksum (``ext='md5'``)."""
    return _skel_url(f'{LEGACY_SKEL}.{ext}', release)


def TF_SKEL_V2_URL(release: str = 'master', ext: str = 'zip') -> str:
    """URL of the v2 skeleton (``ext='zip'``) or its checksum (``ext='md5'``)."""
    return _skel_url(f'{V2_SKEL}.{ext}', release)


def _get(url: str, timeout: float):
    """GET ``url``; None when offline or on an error status."""
    import requests

    try:
        r = requests.get(url, allow_redirects=True, timeout=timeout)
    except requests.RequestException:
        return None
    return r if r.ok else None


def _checksum(data: bytes) -> str:
    return md5(data, usedforsecurity=False).hexdigest()


# Legacy skeleton ######################################################################


def update(dest, local=True, overwrite=True, silent=False, *, timeout: int):
    """Update an S3-backed TEMPLATEFLOW_HOME repository with the legacy skeleton."""
    skel_zip = load_data('templateflow-skel.zip')
    skel_file = Path((_get_skeleton_file(timeout) if not local else None) or skel_zip)

    retval = _update_skeleton(skel_file, dest, overwrite=overwrite, silent=silent)
    if skel_file != skel_zip:
        skel_file.unlink()
    return retval


def _get_skeleton_file(timeout: int):
    r = _get(TF_SKEL_URL(release='master', ext='md5'), timeout)
    if r is None:
        return

    md5sum = load_data.readable('templateflow-skel.md5').read_bytes()
    if r.content != md5sum:
        r = _get(TF_SKEL_URL(release='master', ext='zip'), timeout)
        if r is not None:
            from os import close

            fh, skel_file = mkstemp(suffix='.zip')
            Path(skel_file).write_bytes(r.content)
            close(fh)
            return skel_file


def _update_skeleton(skel_file, dest, overwrite=True, silent=False):
    dest = Path(dest)
    dest.mkdir(exist_ok=True, parents=True)
    with ZipFile(skel_file, 'r') as zipref:
        allfiles = sorted(zipref.namelist())

        if overwrite:
            newfiles = allfiles
        else:
            current_files = [s.relative_to(dest) for s in dest.glob('**/*')]
            existing = sorted({f'{s.parent}/' for s in current_files}) + [
                str(s) for s in current_files
            ]
            newfiles = sorted(set(allfiles) - set(existing))

        if newfiles:
            if not silent:
                print('Updating TEMPLATEFLOW_HOME using S3. Adding:')

            for fl in newfiles:
                if not silent:
                    print(fl)
                localpath = dest / fl
                if localpath.exists():
                    continue
                try:
                    zipref.extract(fl, path=dest)
                except FileExistsError:
                    # If there is a conflict, do not clobber
                    pass
            return True
    if not silent:
        print('TEMPLATEFLOW_HOME directory (S3 type) was up-to-date.')
    return False


def update_legacy_renames(dest, *, timeout: float) -> bool:
    """Keep the renames table of a legacy home current (``.templateflow/renames.tsv``).

    The legacy skeleton does not carry ``renames.tsv``: the client takes it from the
    published v2 skeleton, so that queries with current names find the old names a
    legacy home holds. The v2 manifest comes along: it lists the 2.0 tables that
    legacy homes download on demand.
    """
    dest = Path(dest)
    state = read_state(dest)
    remote = _remote_v2(timeout, known=state.get('Renames'))
    if remote is None:
        return False
    checksum, data = remote
    (dest / LEGACY_RENAMES).parent.mkdir(exist_ok=True)
    with ZipFile(BytesIO(data)) as zf:
        for member, target in ((RENAMES, LEGACY_RENAMES), (MANIFEST, LEGACY_MANIFEST)):
            text = zf.read(member) if member in zf.namelist() else b''
            (dest / target).write_bytes(text)
    write_state(dest, {**state, 'Generation': 1, 'Renames': checksum})
    return True


# v2 skeleton ##########################################################################


def read_state(dest) -> dict:
    try:
        state = loads((Path(dest) / STATE_FILE).read_text())
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def write_state(dest, state: dict) -> None:
    from templateflow import __version__

    path = Path(dest) / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    state = {
        **state,
        'Updated': datetime.now(tz=timezone.utc).isoformat(timespec='seconds'),
        'Client': __version__,
    }
    path.write_text(dumps(state, indent=2) + '\n')


def generation(dest) -> int:
    """The skeleton generation of a home: 2 once migrated (or created by 26.0), else 1.

    An empty home counts as 2, because it will be created from the v2 skeleton.
    """
    dest = Path(dest)
    if read_state(dest).get('Generation') == 2:
        return 2
    if not dest.is_dir() or not any(dest.iterdir()):
        return 2
    return 1


def bundled_v2() -> tuple[str, Path]:
    """Checksum and path of the v2 skeleton bundled with this client."""
    checksum = load_data.readable(f'{V2_SKEL}.md5').read_text().split()[0]
    return checksum, Path(load_data(f'{V2_SKEL}.zip'))


def _remote_v2(timeout: float, known: str | None = None) -> tuple[str, bytes] | None:
    """Checksum and bytes of the published v2 skeleton, unless its checksum is ``known``.

    Returns None when offline, when unchanged, and when the download does not match
    its checksum.
    """
    r = _get(TF_SKEL_V2_URL(ext='md5'), timeout)
    if r is None or not r.text.split():
        return None
    checksum = r.text.split()[0]
    if checksum == known:
        return None
    r = _get(TF_SKEL_V2_URL(ext='zip'), timeout)
    if r is None or _checksum(r.content) != checksum:
        return None
    return checksum, r.content


@dataclass
class SyncReport:
    """What :func:`apply_v2` changed in a home."""

    added: list[str] = field(default_factory=list)
    refreshed: list[str] = field(default_factory=list)
    reset: list[str] = field(default_factory=list)
    pruned: list[str] = field(default_factory=list)
    moved: list[tuple[str, str]] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return any(map(len, vars(self).values()))

    def summary(self) -> str:
        return ', '.join(f'{len(v)} {k}' for k, v in vars(self).items() if v) or 'no changes'


def sync_v2(dest, *, local: bool = False, silent: bool = False, timeout: float = 10) -> bool:
    """Make an S3 home match the v2 skeleton; this migrates legacy homes.

    A v2 home keeps the skeleton it follows (``.templateflow/skeleton.zip``), and every
    update applies it again, so that deleted folders come back, offline too. Unless
    ``local=True``, the published skeleton replaces it when it changed. Legacy and new
    homes start from the published skeleton, or from the one bundled with the client
    when offline or with ``local=True``.

    Returns whether the home changed.
    """
    dest = Path(dest)
    if (dest / '.datalad').exists() or (dest / '.git').exists():
        raise RuntimeError(
            f'{dest} is a DataLad dataset: DataLad homes follow the Archive with '
            '`datalad update`, and cannot use the v2 skeleton.'
        )
    state = read_state(dest)
    current = state.get('Skeleton') if state.get('Generation') == 2 else None
    stored = dest / STORED_SKEL
    checksum, source = bundled_v2()
    if current is not None and stored.is_file():
        checksum, source = current, stored
    remote = None if local else _remote_v2(timeout, known=current)
    if remote is not None:
        checksum, source = remote[0], BytesIO(remote[1])

    with ZipFile(source) as zf:
        report = apply_v2(dest, zf)
    changed = bool(report) or checksum != current
    if checksum != current or not stored.is_file():
        stored.parent.mkdir(parents=True, exist_ok=True)
        data = source.getvalue() if isinstance(source, BytesIO) else source.read_bytes()
        stored.write_bytes(data)
        write_state(dest, {'Generation': 2, 'Skeleton': checksum})
        (dest / LEGACY_RENAMES).unlink(missing_ok=True)
        (dest / LEGACY_MANIFEST).unlink(missing_ok=True)
    if not silent:
        print(
            f'Updating TEMPLATEFLOW_HOME using S3. Changes: {report.summary()}.'
            if changed
            else 'TEMPLATEFLOW_HOME directory (S3 type) was up-to-date.'
        )
    return changed


def _md5(path: Path) -> str:
    digest = md5(usedforsecurity=False)
    with path.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _template_dirs(dest: Path) -> list[Path]:
    return sorted(p for p in dest.glob('tpl-*') if p.is_dir() and not p.is_symlink())


def _home_files(dest: Path):
    """Files under the ``tpl-*`` folders of a home, without hidden ones."""
    for top in _template_dirs(dest):
        for root, dirs, files in os.walk(top):
            dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
            for name in sorted(files):
                if not name.startswith('.'):
                    yield (Path(root) / name).relative_to(dest).as_posix()


def apply_v2(dest, zf: ZipFile) -> SyncReport:
    """Make the ``tpl-*`` folders of ``dest`` match the v2 skeleton in ``zf``.

    1. Text files are written when missing or different. Stubs of data files are
       created when missing; a downloaded file whose size differs from the manifest is
       reset to a stub (the Archive changed it) and downloaded again on demand.
    2. Files the skeleton does not list:

       - old names of renamed files: moved to the new name when their md5 matches the
         manifest and the new name holds no content yet, deleted otherwise;
       - old names of purged files: deleted;
       - anything else, removed files (``n/a``) included: stubs are pruned,
         downloaded files are kept.
    """
    from templateflow.conf.renames import RenameTable

    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    report = SyncReport()
    names = {i.filename: i for i in zf.infolist() if not i.is_dir()}
    manifest = {}
    for line in zf.read(MANIFEST).decode().splitlines()[1:]:
        path, size, checksum = line.split('\t')
        manifest[path] = (int(size), checksum)
    renames = RenameTable.from_text(zf.read(RENAMES).decode()) if RENAMES in names else {}

    for name, info in sorted(names.items()):
        if name.startswith('.'):
            continue
        target = dest / name
        entry = manifest.get(name)
        if info.file_size == 0 and (entry is None or entry[0] > 0):  # A stub of a data file
            if not target.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                target.touch()
                report.added.append(name)
            elif entry is not None and target.is_file() and 0 < target.stat().st_size != entry[0]:
                target.write_bytes(b'')
                report.reset.append(name)
            continue
        content = zf.read(info)
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            report.added.append(name)
        elif target.read_bytes() != content:
            target.write_bytes(content)
            report.refreshed.append(name)

    for name in list(_home_files(dest)):
        if name in names:
            continue
        path = dest / name
        try:
            downloaded = path.stat().st_size > 0
        except FileNotFoundError:  # Another process got here first
            continue
        row = renames.get(name)
        if row is not None and row.renamed and downloaded:
            new = dest / row.new
            expected = manifest.get(row.new, (None, None))[1]
            if new.is_file() and new.stat().st_size == 0 and _md5(path) == expected:
                os.replace(path, new)
                report.moved.append((name, row.new))
            else:
                path.unlink(missing_ok=True)
                report.deleted.append(name)
        elif row is not None and row.purged:
            path.unlink(missing_ok=True)
            report.deleted.append(name)
        elif not downloaded:
            path.unlink(missing_ok=True)
            report.pruned.append(name)

    for top in _template_dirs(dest):
        for root, dirs, _ in os.walk(top, topdown=False):
            for d in dirs:
                directory = Path(root) / d
                if not d.startswith('.') and not any(directory.iterdir()):
                    with suppress(OSError):  # Not empty anymore
                        directory.rmdir()
    return report
