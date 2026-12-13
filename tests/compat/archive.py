"""A fixture Archive, before and after a renames table, built by the real skeleton builder.

The Archive's names come from a v2 skeleton (the one bundled with the client under
test, which the Archive's CI keeps current). Templates become git repositories whose
annexed files are symbolic links named by MD5E keys, as git-annex commits them, so that
``build-skeletons.py`` from templateflow/templateflow reads them as it reads the real
Archive. Annexed content is made up (:func:`content`); the keys, the manifest and the
local S3 agree on it.

States (what the local S3 and the skeleton URLs serve):

``before``
    The Archive as it is; S3 holds every file and the old names of ``renames.tsv``.
    A file that ``renames.tsv`` freezes (``n/a``) is in an earlier commit of its
    template, with the bytes the bundled legacy skeleton lists under its old name.
``after``
    The table applied as the template action does: ``git mv`` in the template, its rows
    in ``renames.tsv`` (a template's table replaces that template's rows; the sample table
    adds its rows), every old S3 key kept (removed files too), purged keys deleted, both
    skeletons rebuilt.
``no-copies`` (negative control)
    ``after``, but S3 lost the old names of the table, as a plain ``git annex export``
    leaves it.
``v2-as-legacy`` (negative control)
    ``after``, but the legacy skeleton URL serves the v2 skeleton, so released clients
    get both names of every renamed file.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from hashlib import md5
from pathlib import Path
from zipfile import ZipFile

#: Git identity for fixture commits; added to the environment, never a copy of it
GIT_ENV = {
    'GIT_AUTHOR_NAME': 'compat',
    'GIT_AUTHOR_EMAIL': 'compat@example.org',
    'GIT_COMMITTER_NAME': 'compat',
    'GIT_COMMITTER_EMAIL': 'compat@example.org',
    'GIT_CONFIG_GLOBAL': os.devnull,
}
KEYWORDS = ('n/a', 'purge')
GIT = shutil.which('git') or 'git'


def content(path: str) -> bytes:
    """The made-up content of an annexed file, by the name it had in ``before``."""
    return f'compat {path}\n'.encode()


def checksum(data: bytes) -> str:
    return md5(data, usedforsecurity=False).hexdigest()


def annex_target(depth: int, data: bytes, ext: str) -> str:
    key = f'MD5E-s{len(data)}--{checksum(data)}{ext}'
    return '../' * depth + f'.git/annex/objects/Xx/Yy/{key}/{key}'


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        [GIT, *args],
        cwd=cwd,
        env={**os.environ, **GIT_ENV},
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def read_rows(text: str, template: str | None = None) -> list[tuple[str, str]]:
    """Rows of a renames table: the root ``renames.tsv``, or with ``template``, a
    template's ``.renames.tsv`` (paths relative to the template)."""
    lines = text.splitlines()
    if not lines or lines[0].split('\t') != ['old_path', 'new_path']:
        raise ValueError('a renames table starts with old_path<TAB>new_path')
    rows = [tuple(line.split('\t')) for line in lines[1:] if line.strip()]
    if any(len(row) != 2 for row in rows):
        raise ValueError('every row of a renames table has two columns')
    if template is None:
        return rows
    prefix = f'{template.removesuffix("/")}/'
    return [(prefix + o, n if n in KEYWORDS else prefix + n) for o, n in rows]


@dataclass
class State:
    """What the local server serves: S3 keys, and skeleton files by name."""

    s3: dict[str, bytes] = field(default_factory=dict)
    raw: dict[str, bytes] = field(default_factory=dict)


@dataclass
class Fixture:
    root: Path
    rows: list[tuple[str, str]]
    states: dict[str, State]
    files: dict[str, dict[str, bytes]]  # state -> path -> content
    annexed: set[str] = field(default_factory=set)  # annexed files before the table

    def content(self, state: str, path: str) -> bytes:
        """What a client got for ``path`` in ``state``: its file, or for an old name whose
        file left its template earlier, what its old S3 key served."""
        files = self.files[state]
        return files[path] if path in files else self.states[state].s3[path]


class Archive:
    """A superdataset with templates as git repositories."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True)
        git(root, 'init', '-q', '-b', 'master')
        self.files: dict[str, bytes] = {}  # path -> content
        self.annexed: set[str] = set()

    def add(
        self,
        files: dict[str, bytes],
        annexed: set[str],
        root_files: dict[str, bytes],
        frozen: dict[str, bytes] | None = None,
    ):
        """Commit ``files`` in their templates. ``frozen`` files (``n/a`` rows of the
        Archive's ``renames.tsv``) go in an earlier commit, removed by the next one:
        ``build-skeletons.py`` keeps their old names with their last version."""
        frozen = frozen or {}
        by_template: dict[str, list[str]] = {}
        for path in [*files, *frozen]:
            by_template.setdefault(path.split('/', 1)[0], []).append(path)
        for template, paths in sorted(by_template.items()):
            repo = self.root / template
            repo.mkdir()
            git(repo, 'init', '-q', '-b', 'master')
            old = [p for p in paths if p in frozen]
            if old:
                for path in old:
                    self._write(path, frozen[path], path in annexed)
                self._commit(template)
                for path in old:
                    (self.root / path).unlink()
                    del self.files[path]
                    self.annexed.discard(path)
            for path in paths:
                if path in files:
                    self._write(path, files[path], path in annexed)
            self._commit(template)
        for name, data in root_files.items():
            (self.root / name).write_bytes(data)
            git(self.root, 'add', name)
        git(self.root, 'commit', '-q', '-m', 'before')

    def _write(self, path: str, data: bytes, annexed: bool):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        if annexed:
            rel = path.split('/', 1)[1]
            ext = ''.join(Path(rel).suffixes)
            target.symlink_to(annex_target(rel.count('/'), data, ext))
            self.annexed.add(path)
        else:
            target.write_bytes(data)
        self.files[path] = data

    def _commit(self, template: str):
        repo = self.root / template
        git(repo, 'add', '-A')
        git(repo, 'commit', '-q', '--allow-empty', '-m', 'update')
        sha = git(repo, 'rev-parse', 'HEAD')
        git(self.root, 'update-index', '--add', '--cacheinfo', f'160000,{sha},{template}')

    def apply(
        self,
        rows: list[tuple[str, str]],
        gone: set[str] = frozenset(),
        fragment: tuple[str, list[tuple[str, str]]] | None = None,
    ):
        """Apply a renames table as the template action does.

        ``gone``: old paths of the Archive's ``renames.tsv``, whose files left their template
        earlier. A row may name one again, when the migration collapses a chain (A to B and
        B to C become A to C and B to C): the action then changes no file, only what the old
        S3 key serves. With ``fragment`` (a template and its whole ``.renames.tsv``), the
        template's rows of ``renames.tsv`` become those of its table, as the action writes
        them (``LC_ALL=C sort -u``); otherwise ``rows`` are added.
        """
        touched = set()
        for old, new in rows:
            if old not in self.files:
                if old in gone:
                    continue
                raise ValueError(f'{old}: not in the Archive')
            data, annexed = self.files.pop(old), old in self.annexed
            self.annexed.discard(old)
            (self.root / old).unlink()
            touched.add(old.split('/', 1)[0])
            if new in KEYWORDS:
                continue
            if new.split('/', 1)[0] != old.split('/', 1)[0]:
                raise ValueError(f'{old}: renamed into another template')
            if new in self.files:
                # Byte copies merged into one file, which an earlier row wrote or which
                # keeps its name: every old name serves it
                if self.files[new] != data:
                    raise ValueError(f'{new}: already in the Archive, with other bytes')
                continue
            self._write(new, data, annexed)
        for template in sorted(touched):
            self._commit(template)
        table = self.root / 'renames.tsv'
        text = table.read_text() if table.exists() else 'old_path\tnew_path\n'
        lines = [line for line in text.splitlines()[1:] if line]
        if fragment is None:
            lines += [f'{old}\t{new}' for old, new in rows]
        else:
            prefix = f'{fragment[0]}/'
            lines = [line for line in lines if not line.startswith(prefix)]
            lines = sorted(
                {*lines, *(f'{old}\t{new}' for old, new in fragment[1])}, key=str.encode
            )
        table.write_text('old_path\tnew_path\n' + ''.join(f'{line}\n' for line in lines))
        git(self.root, 'add', 'renames.tsv')
        git(self.root, 'commit', '-q', '--allow-empty', '-m', 'after')


def skeleton_files(zip_path: Path) -> dict[str, bytes]:
    with ZipFile(zip_path) as zf:
        return {n: zf.read(n) for n in zf.namelist() if not n.endswith('/')}


def build_skeletons(script: Path, root: Path, out: Path, previous: Path, previous_v2=None):
    args = ['python3', str(script), str(root), str(out), '--previous', str(previous)]
    if previous_v2 is not None:
        args += ['--previous-v2', str(previous_v2)]
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f'build-skeletons.py failed:\n{result.stdout}{result.stderr}')
    return json.loads(result.stdout.strip().splitlines()[-1])


def raw_files(out: Path) -> dict[str, bytes]:
    return {
        p.name: p.read_bytes() for p in out.iterdir() if p.name.startswith('templateflow-skel')
    }


def merge_copies(
    rows: list[tuple[str, str]], files: dict[str, bytes], annexed: set[str], md5: dict[str, str]
):
    """Give the old names that a migration merges into one file (byte copies) one made-up
    content: the target's when it keeps its name, else the first old name's. Only names
    with the same checksum in the manifest share it, so a row that would overwrite
    another file still stops :meth:`Archive.apply`."""
    merged: dict[str, list[str]] = {}
    for old, new in rows:
        if new not in KEYWORDS and old in annexed:
            merged.setdefault(new, []).append(old)
    for new, olds in merged.items():
        source = new if new in files else olds[0]
        for old in olds:
            if old != source and md5.get(old) is not None and md5.get(old) == md5.get(source):
                files[old] = files[source]


def build(
    work: Path,
    v2_zip: Path,
    legacy_zip: Path,
    rows: list[tuple[str, str]],
    script: Path,
    template: str | None = None,
) -> Fixture:
    """Build the fixture Archive and the states the local server serves; with
    ``template``, ``rows`` are that template's ``.renames.tsv``."""
    skeleton = skeleton_files(v2_zip)
    manifest = {
        line.split('\t')[0]: line.split('\t')[1:3]
        for line in skeleton['.templateflow/manifest.tsv'].decode().splitlines()[1:]
    }
    files, annexed = {}, set()
    for path, data in skeleton.items():
        if not path.startswith('tpl-'):
            continue
        if not data and int(manifest.get(path, ['0'])[0]) > 0:
            files[path], annexed = content(path), annexed | {path}
        else:
            files[path] = data
    root_files = {n: d for n, d in skeleton.items() if '/' not in n and n.endswith('.tsv')}
    canaries = read_rows(root_files.get('renames.tsv', b'old_path\tnew_path\n').decode())
    # Rows the Archive's renames.tsv already holds were applied when an earlier change of
    # their template merged (the template action records a row once): they serve as
    # canaries like the others, and only the remaining rows are replayed
    applied = set(canaries)
    table = rows
    rows = [row for row in rows if row not in applied]
    gone = {old for old, _ in canaries if old not in files}
    merge_copies(rows, files, annexed, {path: md5 for path, (_, md5) in manifest.items()})
    # Files the Archive froze (n/a rows) keep their old names and last bytes in the
    # legacy skeleton: the bundled one has them (an empty stub when annexed). An old name
    # whose row the table turns into n/a gets its last version too, which the action
    # serves: the bytes the legacy skeleton lists, or else those of the file it was
    # renamed to, which its old S3 key served
    legacy = skeleton_files(legacy_zip)
    renamed_to = {old: new for old, new in canaries if new not in KEYWORDS}
    frozen = {}
    for old, new in [*canaries, *rows]:
        if new != 'n/a' or old in files:
            continue
        if old in legacy:
            if legacy[old]:
                frozen[old] = legacy[old]
            else:
                frozen[old], annexed = content(old), annexed | {old}
        elif renamed_to.get(old) in files:
            frozen[old] = files[renamed_to[old]]
            if renamed_to[old] in annexed:
                annexed = annexed | {old}

    archive = Archive(work / 'archive')
    archive.add(files, annexed, root_files, frozen)
    before_out, after_out = work / 'before', work / 'after'
    build_skeletons(script, archive.root, before_out, legacy_zip)
    before, before_annexed = dict(archive.files), set(archive.annexed)

    fragment = (template.removesuffix('/'), table) if template else None
    archive.apply(rows, gone, fragment)
    build_skeletons(
        script,
        archive.root,
        after_out,
        before_out / 'templateflow-skel.zip',
        before_out / 'templateflow-skel-v2.zip',
    )
    after = dict(archive.files)

    def old_keys(table, current):
        """Old S3 keys the template action keeps: renamed and removed files."""
        keys = {}
        for old, new in table:
            if new == 'purge':
                continue
            if new in current:
                keys[old] = current[new]
            else:
                keys[old] = before.get(old, frozen.get(old, content(old)))
        return keys

    s3_before = {**before, **old_keys(canaries, before)}
    s3_after = {**after, **old_keys(canaries, after), **old_keys(rows, after)}
    for old, new in rows:
        if new == 'purge':
            s3_after.pop(old, None)
    applied_old = {old for old, _ in rows}
    raw_after = raw_files(after_out)
    states = {
        'before': State(s3_before, raw_files(before_out)),
        'after': State(s3_after, raw_after),
        'no-copies': State({k: v for k, v in s3_after.items() if k not in applied_old}, raw_after),
        'v2-as-legacy': State(
            s3_after,
            {
                **raw_after,
                'templateflow-skel.zip': raw_after['templateflow-skel-v2.zip'],
                'templateflow-skel.md5': raw_after['templateflow-skel-v2.md5'],
            },
        ),
    }
    return Fixture(archive.root, rows, states, {'before': before, 'after': after}, before_annexed)
