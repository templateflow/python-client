"""Released clients and the client under test, before and after a renames table.

See README.md. Each client runs in its own environment (``uv``), against a local
stand-in for S3 and the skeleton URLs (``server.py``) that serves a fixture Archive
(``archive.py``).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import archive
import pytest
from datalad_archive import TEXT, DataladArchive
from server import Server

HERE = Path(__file__).parent
REPO = HERE.parent.parent
#: Released clients in the SPEC 0 window (two years), and the working tree
CLIENTS = os.getenv('TEMPLATEFLOW_COMPAT_CLIENTS', '25.0.4 25.1.2 branch').split()
RELEASED = [c for c in CLIENTS if c != 'branch']
PYTHON = os.getenv('TEMPLATEFLOW_COMPAT_PYTHON', '3.13')


class Break(Exception):
    """A released client lost a file it found before: the expected failure of a test."""


@pytest.fixture(scope='session')
def builder() -> Path:
    """``build-skeletons.py`` from a templateflow/templateflow checkout."""
    scripts = os.getenv('TEMPLATEFLOW_ARCHIVE_SCRIPTS')
    if not scripts or not (Path(scripts) / 'build-skeletons.py').is_file():
        pytest.skip('set TEMPLATEFLOW_ARCHIVE_SCRIPTS to templateflow/.github/scripts')
    return Path(scripts) / 'build-skeletons.py'


@pytest.fixture(scope='session')
def fixture(tmp_path_factory, builder) -> archive.Fixture:
    """The Archive before and after the sample table, or the table to replay
    (``TEMPLATEFLOW_COMPAT_RENAMES``; a template's fragment with
    ``TEMPLATEFLOW_COMPAT_TEMPLATE``)."""
    table = Path(os.getenv('TEMPLATEFLOW_COMPAT_RENAMES') or HERE / 'sample-renames.tsv')
    template = os.getenv('TEMPLATEFLOW_COMPAT_TEMPLATE')
    rows = archive.read_rows(table.read_text(), template)
    conf = REPO / 'templateflow' / 'conf'
    built = archive.build(
        tmp_path_factory.mktemp('archive'),
        conf / 'templateflow-skel-v2.zip',
        conf / 'templateflow-skel.zip',
        rows,
        builder,
        template,
    )
    if rows and not built.rows:
        pytest.skip("every row of the table is in the Archive's renames.tsv: nothing to replay")
    return built


@pytest.fixture(scope='session')
def server():
    with Server() as running:
        yield running


@pytest.fixture(scope='session')
def environments(tmp_path_factory):
    """One environment per client (and DataLad), made on first use."""
    made: dict[tuple[str, bool], Path] = {}
    root = tmp_path_factory.mktemp('envs')
    uv = shutil.which('uv')
    if uv is None:
        pytest.skip('the compat matrix makes its environments with uv')

    def make(client: str, datalad: bool = False) -> Path:
        if (client, datalad) not in made:
            venv = root / (f'{client}-datalad' if datalad else client)
            subprocess.run([uv, 'venv', '-q', '--python', PYTHON, str(venv)], check=True)
            target = str(REPO) if client == 'branch' else f'templateflow=={client}'
            subprocess.run(
                [uv, 'pip', 'install', '-q', '--python', str(venv / 'bin' / 'python'), target]
                + (['datalad', 'git-annex'] if datalad else []),
                check=True,
            )
            made[client, datalad] = venv / 'bin' / 'python'
        return made[client, datalad]

    return make


class Client:
    """A client version, its environment, and a home folder.

    With ``gitconfig``, the home is a DataLad home cloned through that configuration.
    """

    def __init__(self, name, python: Path, server: Server, home: Path, gitconfig=None):
        self.name, self.python, self.server, self.home = name, python, server, home
        self.gitconfig = gitconfig

    def run(self, *ops: dict) -> list:
        # Nothing inherited may point a client at a real home or at the network
        inherited = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(('TEMPLATEFLOW_', 'PYTHON')) and k != 'VIRTUAL_ENV'
        }
        env = {
            **inherited,
            **archive.GIT_ENV,
            'TEMPLATEFLOW_HOME': str(self.home),
            'TEMPLATEFLOW_USE_DATALAD': 'on' if self.gitconfig else 'off',
            'TEMPLATEFLOW_COMPAT_SERVER': self.server.url,
            'PYTHONPATH': str(HERE / 'runtime'),
        }
        if self.gitconfig:
            env['GIT_CONFIG_GLOBAL'] = str(self.gitconfig)
            env['PATH'] = f'{self.python.parent}{os.pathsep}{env["PATH"]}'  # git-annex
        assert env['TEMPLATEFLOW_HOME'] == str(self.home)
        self.home.parent.mkdir(parents=True, exist_ok=True)
        (self.home.parent / '.templateflow-compat').touch()
        proc = subprocess.run(
            [str(self.python), str(HERE / 'runtime' / 'scenario.py')],
            input=json.dumps(list(ops)),
            env=env,
            capture_output=True,
            text=True,
            cwd=self.home.parent,
        )
        if proc.returncode:
            raise RuntimeError(f'{self.name}: scenario failed\n{proc.stderr[-3000:]}')
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def get(self, *paths: str) -> dict[str, dict]:
        return dict(zip(paths, self.run(*({'op': 'get', 'path': p} for p in paths)), strict=True))

    def query(self, *paths: str) -> dict[str, dict]:
        return dict(
            zip(paths, self.run(*({'op': 'query', 'path': p} for p in paths)), strict=True)
        )

    def update(self, **kwargs) -> bool:
        return self.run({'op': 'update', **kwargs})[0]['updated']

    def files(self) -> dict[str, int]:
        return self.run({'op': 'files'})[0]


@pytest.fixture
def client_for(tmp_path, environments, server):
    def make(name: str, home: Path | None = None, datalad: DataladArchive | None = None):
        python = environments(name, datalad=datalad is not None)
        config = datalad.gitconfig(tmp_path / f'gitconfig-{name}') if datalad else None
        return Client(name, python, server, home or tmp_path / 'home', config)

    return make


def entities_change(old: str, new: str) -> bool:
    """Whether a query naming ``old`` misses ``new`` (the rename changed entities)."""
    from templateflow.conf.renames import path_entities

    return path_entities(old) != path_entities(new)


def indexed(path: str) -> bool:
    """Whether a query can name ``path``: the client's layout leaves some files out (pages
    under ``docs/``, scripts, the Archive's tables). The template action keeps their old S3
    keys all the same, but no query reaches them, before or after a table.

    >>> indexed('tpl-A/tpl-A_res-1_T1w.nii.gz'), indexed('tpl-A/docs/licenses/CC0-1.0.txt')
    (True, False)

    """
    from templateflow.conf.cache import LAYOUT_IGNORE

    return not any(pattern.search(f'/{path}') for pattern in LAYOUT_IGNORE)


def queried(rows, new: bool = False):
    """The rows whose old name a query can name; with ``new``, only the renames whose new
    name a query can name too, for the tests that expect a query to find the new file.

    >>> rows = [
    ...     ('tpl-A/tpl-A_T1w.nii.gz', 'tpl-A/docs/tpl-A_T1w.nii.gz'),
    ...     ('tpl-A/docs/notes.txt', 'n/a'),
    ... ]
    >>> queried(rows), queried(rows, new=True)
    ([('tpl-A/tpl-A_T1w.nii.gz', 'tpl-A/docs/tpl-A_T1w.nii.gz')], [])

    """
    return [
        (o, n) for o, n in rows if indexed(o) and (not new or n in archive.KEYWORDS or indexed(n))
    ]


def renamed(fixture, client=None, new: bool = False):
    """Rows of renamed files; with ``client``, those whose old name it knows; with ``new``,
    those whose new name a query can name."""
    rows = [(o, n) for o, n in fixture.rows if n not in archive.KEYWORDS]
    return _known(queried(rows, new), client)


def removed(fixture, client=None):
    return _known(queried([(o, n) for o, n in fixture.rows if n == 'n/a']), client)


def purged(fixture, client=None):
    return _known(queried([(o, n) for o, n in fixture.rows if n == 'purge']), client)


def _known(rows, client):
    if client is None:
        return rows
    bundled = set(client.run({'op': 'bundled'})[0])
    return [(o, n) for o, n in rows if o in bundled]


def need(rows, what: str):
    """Skip a test the table does not exercise (a replayed table may lack a kind)."""
    if not rows:
        pytest.skip(f'the replayed rows have no {what}')
    return rows


def missed(result: dict) -> bool:
    """The client got no file. 25.0 and older save the S3 error body as the file and
    return it; that file stays broken, since only empty files are downloaded again."""
    return bool(result['error']) or any(c and 'NoSuchKey' in c for c in result['contents'])


def named(result: dict, files: dict[str, bytes], path: str) -> list[str]:
    """The files of ``path``'s template in ``files`` that the client's query names.

    A released client leaves out of its query the entities it does not know (25.x:
    ``stat``), so its query for one file can name others too: SUIT's Buckner2011
    ``seg-17n_dseg`` and ``seg-17n_stat-confidence_dseg``.
    """
    from templateflow.conf.renames import path_entities

    query = result.get('query') or {}
    folder = path.split('/', 1)[0] + '/'
    out = []
    for candidate in files:
        if not candidate.startswith(folder):
            continue
        found = path_entities(candidate)
        if all(
            k not in found if v is None else str(found.get(k)) == str(v) for k, v in query.items()
        ):
            out.append(candidate)
    return sorted(out)


def twins(client, paths, files: dict) -> set[str]:
    """The ``paths`` whose query by ``client`` also names other files of ``files``."""
    queries = client.query(*paths)
    return {p for p in paths if [n for n in named(queries[p], files, p) if n != p]}


def assert_found(
    result: dict,
    path: str,
    expected: bytes,
    files: dict | None = None,
    held: dict[str, str] | None = None,
):
    """The client found ``path``, with content ``expected``.

    With ``files`` (path to content, the Archive the client saw before the table), a query
    that also names other files of it finds them all, as it did before: the table must not
    change what a client gets, even where the client cannot tell files apart. ``held``
    (path to sha256) gives the content of the text files the client's home keeps from its
    bundled skeleton (:func:`held`), in place of the Archive's.
    """
    held = held or {}

    def sha(p: str, data: bytes) -> str:
        return held.get(p) or hashlib.sha256(data).hexdigest()

    assert result['error'] is None, result
    twins = [p for p in named(result, files, path) if p != path] if files else []
    if twins:
        want = {path: expected, **{p: files[p] for p in twins}}
        assert sorted(result['paths']) == sorted(want), result
        for found, got in zip(result['paths'], result['sha256'], strict=True):
            assert got == sha(found, want[found]), result
        return
    assert result['single'], result
    assert result['paths'] == [path], result
    assert result['sha256'][0] == sha(path, expected), result


def held(client) -> dict[str, str]:
    """The sha256 of the text files a released client's home keeps from its bundled
    skeleton.

    A released client creates its home from the skeleton it bundles and never replaces a
    file the home has (25.x ``_update_skeleton`` skips it, even with ``overwrite``). A text
    file the Archive changed in place since that release keeps its bundled bytes in such
    homes, before and after a table.
    """
    return client.run({'op': 'bundled', 'text': True})[0] if client.name in RELEASED else {}


# Pinned clients: no update, the bundled skeleton ######################################


@pytest.mark.parametrize('name', CLIENTS)
def test_pinned(fixture, server, client_for, name):
    """A client that never updates still downloads every file by its old name."""
    server.serve(fixture.states['after'])
    client = client_for(name)
    rows = need(renamed(fixture, client) + removed(fixture, client), f'names {name} knows')
    found, kept = client.get(*(old for old, _ in rows)), held(client)
    for old, _ in rows:
        assert_found(
            found[old], old, fixture.content('before', old), fixture.files['before'], kept
        )
    for old, result in client.get(*(o for o, _ in purged(fixture, client))).items():
        assert missed(result), f'{old} is purged, yet {name} downloaded it'


@pytest.mark.parametrize('name', CLIENTS)
def test_pinned_control_no_copies(fixture, server, client_for, name):
    """Negative control: without the old S3 keys, pinned clients miss the annexed files
    (their skeleton holds text files in full)."""
    server.serve(fixture.states['no-copies'])
    client = client_for(name)
    rows = need(
        [(o, n) for o, n in renamed(fixture, client) if o in fixture.annexed],
        f'renames of annexed files {name} knows',
    )
    found = client.get(*(old for old, _ in rows))
    assert all(missed(found[old]) for old, _ in rows), found


# Clients that update ##################################################################


@pytest.mark.parametrize('name', RELEASED)
def test_released_update(fixture, server, client_for, name):
    """After ``update()``, released clients find one file per old name."""
    server.serve(fixture.states['after'])
    client = client_for(name)
    rows = need(renamed(fixture, client) + removed(fixture, client), f'names {name} knows')
    client.files()  # Create the home from the bundled skeleton
    client.update()
    found, kept = client.get(*(old for old, _ in rows)), held(client)
    for old, _ in rows:
        assert_found(
            found[old], old, fixture.content('before', old), fixture.files['before'], kept
        )


@pytest.mark.parametrize('name', RELEASED)
def test_released_update_control_v2_at_legacy_url(fixture, server, client_for, name):
    """Negative control: the v2 skeleton at the legacy URL gives released clients two
    files for renames that keep the entities (``res-01`` to ``res-1``, reordering)."""
    server.serve(fixture.states['v2-as-legacy'])
    client = client_for(name)
    rows = [(o, n) for o, n in renamed(fixture, client, new=True) if not entities_change(o, n)]
    need(rows, 'renames that keep the entities')
    client.files()
    client.update()
    found = client.get(*(old for old, _ in rows))
    assert all(not found[old]['single'] for old, _ in rows), found


def test_branch_update(fixture, server, client_for):
    """The client under test follows the renames, and warns on old queries."""
    server.serve(fixture.states['after'])
    client = client_for('branch')
    client.files()
    assert client.update()
    rows = need(renamed(fixture, new=True), 'renames')
    found = client.get(*(old for old, _ in rows), *(new for _, new in rows))
    for old, new in rows:
        assert_found(found[old], new, fixture.content('before', old))
        assert bool(found[old]['warnings']) is entities_change(old, new), found[old]
        assert_found(found[new], new, fixture.content('before', old))
        assert not found[new]['warnings']
    for old, _ in removed(fixture):
        result = client.get(old)[old]
        assert_found(result, old, fixture.content('before', old))
        assert any('removed from the Archive' in w for w in result['warnings'])


# Shared homes #########################################################################


@pytest.mark.parametrize('name', RELEASED)
def test_shared_home(fixture, server, client_for, name, tmp_path):
    """A home of a released client, used and migrated by the client under test."""
    home = tmp_path / 'home'
    released, branch = client_for(name, home), client_for('branch', home)
    rows = need(renamed(fixture, released, new=True), f'renames {name} knows')

    # Before the table: the released client downloads files by their old names
    server.serve(fixture.states['before'])
    found, kept = released.get(*(old for old, _ in rows)), held(released)
    for old, _ in rows:
        assert_found(
            found[old], old, fixture.content('before', old), fixture.files['before'], kept
        )

    # The table lands; the released client updates and keeps its files
    server.serve(fixture.states['after'])
    released.update()
    found = released.get(*(old for old, _ in rows))
    for old, _ in rows:
        assert_found(
            found[old], old, fixture.content('before', old), fixture.files['before'], kept
        )

    # The client under test, without migrating: current queries find the old files; one
    # of them for the old names of one file (byte copies merged into it), and the file
    # itself when it keeps its name
    branch.update()
    found = branch.get(*(new for _, new in rows))
    copies: dict[str, list[str]] = {}
    for old, new in rows:
        copies.setdefault(new, []).append(old)
    for old, new in rows:
        got = found[new]['paths'][:1]
        if new in fixture.files['before']:
            want = new
        elif len(copies[new]) > 1 and got and got[0] in copies[new]:
            want = got[0]
        else:
            want = old
        assert_found(found[new], want, fixture.content('before', want))
        assert not found[new]['warnings']

    # Migrating moves the downloads to the new names: nothing is downloaded again
    branch.update(migrate=True)
    files = branch.files()
    assert not any(old in files for old, _ in rows)
    server.requests.clear()
    found = branch.get(*(new for _, new in rows))
    for old, new in rows:
        assert_found(found[new], new, fixture.content('before', old))
    assert not [r for r in server.requests if r.startswith('/s3/')], server.requests

    # The released client, without updating, finds renamed files whose entities did not
    # change (its queries match the new names)
    found = released.get(*(old for old, _ in rows))
    for old, new in rows:
        if not entities_change(old, new):
            assert_found(found[old], new, fixture.content('before', old), fixture.files['after'])


# DataLad homes ########################################################################
#
# DataLad homes clone the Archive and follow it with ``datalad update --merge``: the
# skeletons and the old S3 keys do not reach them. After an update, the old names are
# gone from the home; 26.0 resolves them through the home's ``renames.tsv``.


@pytest.fixture
def datalad_archive(tmp_path, fixture, environments) -> DataladArchive:
    text = {
        path: data
        for path, data in fixture.files['before'].items()
        if path.count('/') == 1 and path.split('/', 1)[1] in TEXT
    }
    # Rows whose old file left its template earlier change nothing in git
    before = fixture.files['before']
    files = {old: before[old] for old, _ in fixture.rows if old in before}
    bin_dir = environments('branch', datalad=True).parent
    return DataladArchive(tmp_path / 'datalad', fixture.rows, text, files, bin_dir)


def datalad_rows(archive_):
    """Renamed rows, whose old names resolve to the new files after ``datalad update`` (so
    a query must reach both names), and removed rows."""
    renamed_ = [(o, n) for o, n in archive_.rows if n not in archive.KEYWORDS]
    removed_ = [(o, n) for o, n in archive_.rows if n == 'n/a']
    return queried(renamed_, new=True), queried(removed_)


def install_and_update(client, datalad_archive) -> list[tuple[str, str]]:
    """The client downloads the old names, then the Archive applies the table; returns
    the rows (renamed or removed) whose old names the client downloaded.

    Released clients leave out the old names their queries cannot tell apart from other
    files: when one query names several missing files, 25.x fetches every other one with
    DataLad (it removes items from the list it loops over) and downloads the rest from
    S3 over their annex symlinks. The template's checkout is then modified, and
    ``datalad update`` leaves it as it was, with or without a table.
    """
    renamed_, removed_ = datalad_rows(datalad_archive)
    rows = renamed_ + removed_
    if client.name != 'branch':
        apart = twins(client, [old for old, _ in rows], datalad_archive.contents)
        rows = [(o, n) for o, n in rows if o not in apart]
    found = client.get(*(old for old, _ in rows))
    for old, _ in rows:
        assert_found(found[old], old, datalad_archive.contents[old], datalad_archive.contents)
    datalad_archive.apply()
    client.update()
    return rows


def test_branch_datalad(fixture, server, client_for, datalad_archive):
    """In DataLad homes, 26.0 resolves old queries after ``datalad update``."""
    renamed_, removed_ = datalad_rows(datalad_archive)
    need(renamed_ + removed_, 'renames or removed files')
    server.serve(fixture.states['after'])
    client = client_for('branch', datalad=datalad_archive)
    install_and_update(client, datalad_archive)
    found = client.get(*(old for old, _ in renamed_ + removed_))
    for old, new in renamed_:
        assert_found(found[old], new, datalad_archive.contents[old])
        assert bool(found[old]['warnings']) is entities_change(old, new), found[old]
    for old, _ in removed_:
        assert_found(found[old], old, datalad_archive.contents[old])
        assert any('removed from the Archive' in w for w in found[old]['warnings'])


@pytest.mark.parametrize('name', RELEASED)
def test_released_datalad(fixture, server, client_for, datalad_archive, name):
    """Released clients in DataLad homes still find renames that keep the entities."""
    server.serve(fixture.states['after'])
    client = client_for(name, datalad=datalad_archive)
    kept = install_and_update(client, datalad_archive)
    rows = [(o, n) for o, n in kept if n not in archive.KEYWORDS and not entities_change(o, n)]
    need(rows, 'renames that keep the entities, of files the client can tell apart')
    found = client.get(*(old for old, _ in rows))
    for old, new in rows:
        assert_found(found[old], new, datalad_archive.contents[old])


@pytest.mark.xfail(
    strict=True,
    raises=Break,
    reason='Accepted: in DataLad homes, released clients lose old names that changed '
    'entities, and removed files, after datalad update (announced with 26.0)',
)
@pytest.mark.parametrize('name', RELEASED)
def test_released_datalad_break(fixture, server, client_for, datalad_archive, name):
    """Released clients in DataLad homes lose the other old names after an update."""
    server.serve(fixture.states['after'])
    client = client_for(name, datalad=datalad_archive)
    kept = install_and_update(client, datalad_archive)
    rows = [
        (o, n)
        for o, n in kept
        if n == 'n/a' or (n not in archive.KEYWORDS and entities_change(o, n))
    ]
    need(rows, 'renames that change the entities, or removed files')
    found = client.get(*(old for old, _ in rows))
    lost = [old for old, _ in rows if not found[old]['single']]
    if lost:
        raise Break(f'{name} lost {lost}')
