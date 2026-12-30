"""The v2 skeleton: new homes, migration of legacy homes, and updates."""

import json
from pathlib import Path
from shutil import rmtree
from zipfile import ZipFile

import pytest
import requests

from templateflow.conf import _s3
from templateflow.conf.cache import CacheConfig, TemplateFlowCache

from .skeletons import FILES, RENAMES, SERVED, fake_get, renames_tsv, write_files, write_skeleton

SKEL_URL = 'https://skel.test/conf'


@pytest.fixture
def bundled(tmp_path, monkeypatch):
    """Make a small v2 skeleton the one bundled with the client; returns its checksum."""
    zip_path = tmp_path / 'bundled' / 'templateflow-skel-v2.zip'
    zip_path.parent.mkdir()
    checksum = write_skeleton(zip_path)
    monkeypatch.setattr(_s3, 'bundled_v2', lambda: (checksum, zip_path))
    return checksum


@pytest.fixture
def offline(monkeypatch):
    def get(*args, **kwargs):
        raise requests.ConnectionError('offline')

    monkeypatch.setattr(requests, 'get', get)


def legacy_home(root: Path) -> Path:
    """A home as clients up to 25.x leave it, with downloads under old names."""
    write_files(
        root,
        {
            'README.md': b'not touched\n',
            'tpl-A/template_description.json': b'{"Name": "outdated"}\n',
            # Downloaded under the old name, same content: moved
            'tpl-A/tpl-A_res-01_T1w.nii.gz': FILES['tpl-A/tpl-A_res-1_T1w.nii.gz'],
            # Downloaded under the old name, other content: deleted
            'tpl-A/tpl-A_res-01_desc-CSF_probseg.nii.gz': b'outdated CSF',
            # Stub under the old name: pruned
            'tpl-A/tpl-A_res-01_desc-GM_probseg.nii.gz': b'',
            # Downloaded, but the Archive changed it (size differs): reset to a stub
            'tpl-A/tpl-A_res-1_label-GM_probseg.nii.gz': b'GM data, older',
            # Removed from the Archive: kept when downloaded, pruned when a stub
            'tpl-A/tpl-A_desc-old_mask.nii.gz': SERVED['tpl-A/tpl-A_desc-old_mask.nii.gz'],
            'tpl-A/tpl-A_desc-gone_mask.nii.gz': b'',
            # Purged: deleted
            'tpl-A/tpl-A_desc-bad_mask.nii.gz': b'bad',
            # Not the Archive's: downloaded files kept, stubs pruned
            'tpl-A/notes.txt': b'mine',
            'tpl-A/extra/empty.nii.gz': b'',
        },
    )
    return root


def test_new_home(tmp_path, bundled):
    home = tmp_path / 'home'
    assert _s3.generation(home) == 2
    assert _s3.sync_v2(home, local=True, silent=True)

    for name, content in FILES.items():
        expected = b'' if name.endswith('.nii.gz') else content
        assert (home / name).read_bytes() == expected
    assert (home / 'renames.tsv').read_text() == renames_tsv()
    state = _s3.read_state(home)
    assert state['Generation'] == 2
    assert state['Skeleton'] == bundled
    assert _s3.generation(home) == 2

    # The same skeleton again: nothing to do
    assert not _s3.sync_v2(home, local=True, silent=True)


def test_migrate(tmp_path, bundled, offline):
    home = legacy_home(tmp_path / 'home')
    assert _s3.generation(home) == 1

    with ZipFile(_s3.bundled_v2()[1]) as zf:
        report = _s3.apply_v2(home, zf)

    a = home / 'tpl-A'
    assert report.moved == [('tpl-A/tpl-A_res-01_T1w.nii.gz', 'tpl-A/tpl-A_res-1_T1w.nii.gz')]
    assert (a / 'tpl-A_res-1_T1w.nii.gz').read_bytes() == b'T1w data'
    assert not (a / 'tpl-A_res-01_T1w.nii.gz').exists()

    assert sorted(report.deleted) == [
        'tpl-A/tpl-A_desc-bad_mask.nii.gz',
        'tpl-A/tpl-A_res-01_desc-CSF_probseg.nii.gz',
    ]
    assert sorted(report.pruned) == [
        'tpl-A/extra/empty.nii.gz',
        'tpl-A/tpl-A_desc-gone_mask.nii.gz',
        'tpl-A/tpl-A_res-01_desc-GM_probseg.nii.gz',
    ]
    assert not (a / 'extra').exists()
    assert report.reset == ['tpl-A/tpl-A_res-1_label-GM_probseg.nii.gz']
    assert (a / 'tpl-A_res-1_label-GM_probseg.nii.gz').read_bytes() == b''
    assert report.refreshed == ['tpl-A/template_description.json']
    assert (a / 'template_description.json').read_bytes() == FILES[
        'tpl-A/template_description.json'
    ]

    # Kept: a downloaded removed file, files that are not the Archive's, root files
    assert (a / 'tpl-A_desc-old_mask.nii.gz').read_bytes() == b'old mask'
    assert (a / 'notes.txt').read_bytes() == b'mine'
    assert (home / 'README.md').read_bytes() == b'not touched\n'

    # A second pass finds nothing to do
    with ZipFile(_s3.bundled_v2()[1]) as zf:
        assert not _s3.apply_v2(home, zf)


def test_cache_migrates_on_request(tmp_path, bundled, offline):
    home = legacy_home(tmp_path / 'home')
    cache = TemplateFlowCache(CacheConfig(root=home, use_datalad=False))
    assert cache.generation == 'legacy'

    # Offline, a legacy home keeps its skeleton unless asked to migrate
    cache.update(local=True, silent=True)
    assert cache.generation == 'legacy'

    assert cache.update(silent=True, migrate=True)
    assert cache.generation == 'v2'
    assert _s3.read_state(home)['Skeleton'] == bundled
    assert (home / 'tpl-A' / 'tpl-A_res-1_T1w.nii.gz').read_bytes() == b'T1w data'


def test_published_skeleton(tmp_path, bundled, monkeypatch):
    home = tmp_path / 'home'
    _s3.sync_v2(home, local=True, silent=True)

    # The Archive adds a file and publishes a new skeleton
    newer = tmp_path / 'newer.zip'
    files = {**FILES, 'tpl-A/tpl-A_res-2_T1w.nii.gz': b'T1w 2 mm'}
    checksum = write_skeleton(newer, files=files)
    served = {
        f'{SKEL_URL}/templateflow-skel-v2.md5': f'{checksum}\n'.encode(),
        f'{SKEL_URL}/templateflow-skel-v2.zip': newer.read_bytes(),
    }
    monkeypatch.setenv('TEMPLATEFLOW_SKEL_URL', SKEL_URL)
    monkeypatch.setattr(requests, 'get', fake_get(served))

    assert _s3.sync_v2(home, silent=True)
    assert (home / 'tpl-A' / 'tpl-A_res-2_T1w.nii.gz').exists()
    assert _s3.read_state(home)['Skeleton'] == checksum

    # Unchanged: only the checksum is downloaded
    monkeypatch.setattr(requests, 'get', get := fake_get(served))
    assert not _s3.sync_v2(home, silent=True)
    assert get.calls == [f'{SKEL_URL}/templateflow-skel-v2.md5']

    # The bundled skeleton never replaces a published one (it may be older)
    assert not _s3.sync_v2(home, local=True, silent=True)
    assert (home / 'tpl-A' / 'tpl-A_res-2_T1w.nii.gz').exists()


def test_deleted_folder_comes_back(tmp_path, bundled, monkeypatch, offline):
    home = tmp_path / 'home'
    _s3.sync_v2(home, local=True, silent=True)
    rmtree(home / 'tpl-A')
    assert _s3.sync_v2(home, silent=True)  # Offline: the stored skeleton
    assert (home / 'tpl-A' / 'tpl-A_res-1_T1w.nii.gz').exists()
    assert not _s3.sync_v2(home, local=True, silent=True)


def test_corrupt_download(tmp_path, bundled, monkeypatch):
    home = tmp_path / 'home'
    _s3.sync_v2(home, local=True, silent=True)
    served = {
        f'{SKEL_URL}/templateflow-skel-v2.md5': b'0123456789abcdef0123456789abcdef\n',
        f'{SKEL_URL}/templateflow-skel-v2.zip': b'not a zip',
    }
    monkeypatch.setenv('TEMPLATEFLOW_SKEL_URL', SKEL_URL)
    monkeypatch.setattr(requests, 'get', fake_get(served))
    assert not _s3.sync_v2(home, silent=True)
    assert _s3.read_state(home)['Skeleton'] == bundled


def test_datalad_home(tmp_path, bundled):
    home = tmp_path / 'home'
    (home / '.datalad').mkdir(parents=True)
    with pytest.raises(RuntimeError, match='DataLad'):
        _s3.sync_v2(home, local=True, silent=True)


def test_legacy_renames(tmp_path, bundled, monkeypatch):
    home = legacy_home(tmp_path / 'home')
    zip_path = _s3.bundled_v2()[1]
    served = {
        f'{SKEL_URL}/templateflow-skel-v2.md5': f'{bundled}\n'.encode(),
        f'{SKEL_URL}/templateflow-skel-v2.zip': zip_path.read_bytes(),
    }
    monkeypatch.setenv('TEMPLATEFLOW_SKEL_URL', SKEL_URL)
    monkeypatch.setattr(requests, 'get', fake_get(served))

    assert _s3.update_legacy_renames(home, timeout=1)
    assert (home / '.templateflow' / 'renames.tsv').read_text() == renames_tsv()
    assert (home / '.templateflow' / 'manifest.tsv').is_file()
    assert _s3.read_state(home) | {'Updated': None, 'Client': None} == {
        'Generation': 1,
        'Renames': bundled,
        'Updated': None,
        'Client': None,
    }
    # Still a legacy home, and still holding its old names
    assert _s3.generation(home) == 1
    assert (home / 'tpl-A' / 'tpl-A_res-01_T1w.nii.gz').exists()
    assert not _s3.update_legacy_renames(home, timeout=1)


def test_state_file(tmp_path):
    home = tmp_path / 'home'
    (home / '.templateflow').mkdir(parents=True)
    (home / '.templateflow' / 'state.json').write_text('[not, a, dict]')
    assert _s3.read_state(home) == {}
    _s3.write_state(home, {'Generation': 2})
    assert json.loads((home / '.templateflow' / 'state.json').read_text())['Generation'] == 2


def test_rows_point_at_current_names():
    """The fixture is consistent: renamed files point at files the skeleton lists."""
    assert all(new in FILES for _, new in RENAMES if new not in ('n/a', 'purge'))


def test_unlisted_stub_keeps_download(tmp_path):
    """A zero-size entry missing from the manifest never truncates a download."""
    zip_path = tmp_path / 'skel.zip'
    write_skeleton(zip_path)
    with ZipFile(zip_path, 'a') as zf:
        zf.writestr('tpl-A/tpl-A_res-2_T1w.nii.gz', b'')
    home = tmp_path / 'home'
    write_files(home, {'tpl-A/tpl-A_res-2_T1w.nii.gz': b'downloaded'})
    with ZipFile(zip_path) as zf:
        report = _s3.apply_v2(home, zf)
    assert (home / 'tpl-A' / 'tpl-A_res-2_T1w.nii.gz').read_bytes() == b'downloaded'
    assert 'tpl-A/tpl-A_res-2_T1w.nii.gz' not in report.reset + report.refreshed


def test_get_builtin_templates_distinguishes_custom(tmp_path, bundled):
    """Built-in templates come from the Archive skeleton and exclude local custom templates."""
    from templateflow.client import TemplateFlowClient

    home = tmp_path / 'home'
    client = TemplateFlowClient(root=home)

    # Reading built-in templates does not eagerly create or index the home folder
    assert client.get_builtin_templates() == ['A']
    assert not home.exists()

    client.cache.ensure()
    write_files(
        home,
        {
            'tpl-CustomAtlas/template_description.json': b'{"Name": "CustomAtlas"}\n',
            'tpl-CustomAtlas/tpl-CustomAtlas_res-1_T1w.nii.gz': b'custom data',
        },
    )
    client.cache._uncache()

    assert client.templates() == ['A', 'CustomAtlas']
    assert client.get_builtin_templates() == ['A']
    assert set(client.templates()) - set(client.get_builtin_templates()) == {'CustomAtlas'}


def test_get_builtin_templates_updates_with_published_skeleton(tmp_path, bundled, monkeypatch):
    """Updating to a newer published v2 skeleton refreshes built-in template identifiers."""
    from templateflow.client import TemplateFlowClient

    home = tmp_path / 'home'
    client = TemplateFlowClient(root=home)
    client.cache.ensure()
    assert client.get_builtin_templates() == ['A']

    newer = tmp_path / 'newer.zip'
    files = {
        **FILES,
        'tpl-B/template_description.json': b'{"Name": "B"}\n',
        'tpl-B/tpl-B_res-1_T1w.nii.gz': b'B T1w',
    }
    checksum = write_skeleton(newer, files=files)
    served = {
        f'{SKEL_URL}/templateflow-skel-v2.md5': f'{checksum}\n'.encode(),
        f'{SKEL_URL}/templateflow-skel-v2.zip': newer.read_bytes(),
    }
    monkeypatch.setenv('TEMPLATEFLOW_SKEL_URL', SKEL_URL)
    monkeypatch.setattr(requests, 'get', fake_get(served))

    assert client.cache.update(silent=True)
    assert client.get_builtin_templates() == ['A', 'B']


def test_get_builtin_templates_legacy_and_corrupt_fallback(tmp_path, bundled):
    """Legacy homes and corrupt stored skeletons fall back to the bundled v2 skeleton."""
    from templateflow.client import TemplateFlowClient

    legacy = legacy_home(tmp_path / 'legacy')
    assert TemplateFlowClient(root=legacy).get_builtin_templates() == ['A']

    corrupt = tmp_path / 'corrupt'
    write_files(corrupt, {'.templateflow/skeleton.zip': b'not a valid zip'})
    assert TemplateFlowClient(root=corrupt).get_builtin_templates() == ['A']
