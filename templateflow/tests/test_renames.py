"""The renames table, and alias resolution in ``ls()`` and ``get()``."""

import warnings
from zipfile import ZipFile

import pytest
import requests
from bids.layout import Query

from templateflow.client import TemplateFlowClient
from templateflow.conf import _s3
from templateflow.conf.renames import (
    RenameTable,
    TemplateFlowAliasWarning,
    match_entities,
    path_entities,
)

from .skeletons import (
    FILES,
    RENAMES,
    SERVED,
    checksum,
    fake_get,
    manifest_tsv,
    renames_tsv,
    write_files,
    write_skeleton,
)

S3 = 'https://s3.test'


def test_table():
    table = RenameTable.from_text(
        renames_tsv() + 'malformed row\n' + 'tpl-A/x.nii.gz\t\n' + 'a\tb\tc\n'
    )
    assert len(table) == len(RENAMES)
    assert table['tpl-A/tpl-A_desc-old_mask.nii.gz'].removed
    assert table['tpl-A/tpl-A_desc-bad_mask.nii.gz'].purged
    assert table['tpl-A/tpl-A_res-01_T1w.nii.gz'].renamed
    assert [r.old for r in table.by_new['tpl-A/tpl-A_res-1_T1w.nii.gz']] == [
        'tpl-A/tpl-A_res-01_T1w.nii.gz'
    ]
    assert not RenameTable.from_text('old\tnew\na\tb\n')
    assert not RenameTable.from_text('')

    newer = RenameTable({'tpl-A/tpl-A_desc-old_mask.nii.gz': 'purge'})
    assert (table | newer)['tpl-A/tpl-A_desc-old_mask.nii.gz'].purged
    assert len(table | newer) == len(table)


@pytest.mark.parametrize(
    'template', ['A', 'B', ['A', 'B'], ['B', 'B'], 'C', Query.ANY, None, '[AB]']
)
def test_rows_by_template(template):
    """Rows are looked up by the templates a query names: same rows as a scan."""
    rows = [*RENAMES, ('tpl-B/tpl-B_res-01_T1w.nii.gz', 'tpl-B/tpl-B_res-1_T1w.nii.gz')]
    table = RenameTable.from_text(renames_tsv(rows))
    regex = template == '[AB]'
    for query in (
        {'template': template, 'regex_search': regex},
        {'template': template, 'suffix': 'T1w', 'regex_search': regex},
    ):
        assert {r.old for r in table.matching_old(query)} == {
            r.old
            for r in table.values()
            if not r.purged and match_entities(path_entities(r.old), query)
        }
        assert {r.new for r in table.matching_new(query)} == {
            r.new
            for r in table.values()
            if r.renamed and match_entities(path_entities(r.new), query)
        }


# Queries for the parity check: (template, filters)
QUERIES = [
    ('MNI152NLin2009cAsym', {'suffix': 'T1w'}),
    ('MNI152NLin2009cAsym', {'resolution': 1}),
    ('MNI152NLin2009cAsym', {'resolution': '02', 'suffix': 'T1w', 'desc': None}),
    ('MNI152NLin2009cAsym', {'resolution': [1, '2'], 'desc': 'brain'}),
    ('MNI152NLin2009cAsym', {'resolution': None}),
    ('MNI152NLin2009cAsym', {'desc': Query.ANY, 'suffix': 'mask'}),
    ('MNI152NLin2009cAsym', {'desc': [None, 'brain'], 'suffix': 'mask'}),
    ('MNI152NLin2009cAsym', {'desc': Query.OPTIONAL, 'suffix': 'T1w'}),
    ('MNI152NLin2009cAsym', {'atlas': 'Schaefer2018', 'desc': '400Parcels7Networks'}),
    ('MNI152NLin2009cAsym', {'extension': ['.tsv', '.json'], 'atlas': Query.ANY}),
    ('MNI152NLin2009cAsym', {'label': 'C.F', 'regex_search': True}),
    ('MNI152NLin2009cAsym', {'resolution': 'iso4mm'}),
    ('MNI152NLin2009cAsym', {'resolution': []}),
    ('MNIInfant', {'cohort': 1, 'suffix': 'T1w'}),
    ('MNIInfant', {'cohort': ['1', 2], 'label': Query.NONE}),
    ('fsLR', {'hemi': 'L', 'density': '32k', 'suffix': 'sphere', 'space': None}),
    ('fsaverage', {'segmentation': 'aparc'}),
    ('SUIT', {'stat': 'confidence'}),
    ('SUIT', {'atlas': 'Buckner2011', 'stat': None, 'extension': '.nii.gz'}),
    ('fsaverage', {'atlas': 'Lausanne2018', 'scale': 2}),
    ('MNI152NLin6Asym', {'from': 'MNIInfant+10', 'mode': 'image'}),
    ('MNI152NLin6Asym', {'suffix': 'xfm', 'from': Query.ANY, 'extension': '.h5'}),
    (None, {'suffix': 'xfm'}),
    (['MNI152Lin', 'MNI305'], {'suffix': 'T1w', 'resolution': Query.ANY}),
]


@pytest.fixture(scope='module')
def archive(tmp_path_factory):
    """A client on a home made from the v2 skeleton bundled with the client."""
    home = tmp_path_factory.mktemp('archive')
    with ZipFile(_s3.bundled_v2()[1]) as zf:
        _s3.apply_v2(home, zf)
    return TemplateFlowClient(root=home, use_datalad=False)


@pytest.mark.parametrize(('template', 'filters'), QUERIES)
def test_parity_with_pybids(archive, template, filters):
    """``match_entities`` selects what ``BIDSLayout.get()`` selects."""
    layout = archive.cache.layout
    root = layout.root
    every = layout.get(return_type='file')
    query = {'template': Query.ANY if template is None else template, **filters}
    expected = sorted(layout.get(return_type='file', **query))
    selected = sorted(p for p in every if match_entities(path_entities(p[len(root) + 1 :]), query))
    assert selected == expected


def v2_home(root):
    """A migrated home: current names, ``renames.tsv`` at the root."""
    zip_path = root.parent / f'{root.name}.zip'
    write_skeleton(zip_path)
    with ZipFile(zip_path) as zf:
        _s3.apply_v2(root, zf)
    _s3.write_state(root, {'Generation': 2, 'Skeleton': 'fixture'})
    return root


def legacy_home(root, new_names=False):
    """A home of clients up to 25.x: old names, and the 2.0 tables left out.

    ``new_names`` adds the current names too, as updates by released clients do once a
    template renames files.
    """
    files = {
        'tpl-A/template_description.json': FILES['tpl-A/template_description.json'],
        'tpl-A/tpl-A_res-01_T1w.nii.gz': b'',
        'tpl-A/tpl-A_res-01_desc-CSF_probseg.nii.gz': b'',
        'tpl-A/tpl-A_res-01_desc-GM_probseg.nii.gz': b'',
        'tpl-A/tpl-A_desc-old_mask.nii.gz': b'',
        'tpl-A/tpl-A_desc-bad_mask.nii.gz': b'',
        '.templateflow/renames.tsv': renames_tsv().encode(),
        '.templateflow/manifest.tsv': manifest_tsv().encode(),
    }
    if new_names:
        files |= {name: b'' for name in FILES if name.endswith('.nii.gz')}
    write_files(root, files)
    _s3.write_state(root, {'Generation': 1, 'Renames': 'fixture'})
    return root


def client_for(home, monkeypatch=None):
    client = TemplateFlowClient(root=home, use_datalad=False, s3_root=S3)
    if monkeypatch is not None:
        monkeypatch.setattr(requests, 'get', fake_get({f'{S3}/{k}': v for k, v in SERVED.items()}))
    return client


def names(paths):
    return [p.name for p in paths]


def query(client, *args, **kwargs):
    """``ls()`` and the alias warnings it emitted."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        paths = client.ls(*args, **kwargs)
    return names(paths), [str(w.message) for w in caught if w.category is TemplateFlowAliasWarning]


def test_old_query_in_v2_home(tmp_path):
    client = client_for(v2_home(tmp_path / 'home'))

    found, warned = query(client, 'A', desc='CSF', suffix='probseg')
    assert found == ['tpl-A_res-1_label-CSF_probseg.nii.gz']
    assert len(warned) == 1
    assert "ls('A', suffix='probseg', label='CSF')" in warned[0]
    assert 'templateflow 27.0' in warned[0]

    # Current queries do not warn
    assert query(client, 'A', label='CSF', suffix='probseg') == (
        ['tpl-A_res-1_label-CSF_probseg.nii.gz'],
        [],
    )
    assert query(client, 'A', suffix='probseg') == (
        ['tpl-A_res-1_label-CSF_probseg.nii.gz', 'tpl-A_res-1_label-GM_probseg.nii.gz'],
        [],
    )
    # Queries that match no name, old or new
    assert query(client, 'A', desc='WM', suffix='probseg') == ([], [])


def test_current_query_beside_old_names(tmp_path):
    """A query that matches current names returns those files only, and warns about the
    files only their old names match (what it found before TemplateFlow 2.0)."""
    home = v2_home(tmp_path / 'home')
    for name in ('tpl-A_res-1_desc-brain_probseg.nii.gz', 'tpl-A_desc-brain_mask.nii.gz'):
        (home / 'tpl-A' / name).write_bytes(b'')
    client = client_for(home)

    found, warned = query(client, 'A', desc=['CSF', 'brain'], suffix='probseg')
    assert found == ['tpl-A_res-1_desc-brain_probseg.nii.gz']
    assert len(warned) == 1
    assert warned[0].startswith('This query matches current names and returns only those')
    assert (
        'tpl-A/tpl-A_res-01_desc-CSF_probseg.nii.gz, now '
        'tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz. Query it with '
        "ls('A', resolution=1, label='CSF', suffix='probseg', extension='.nii.gz')."
    ) in warned[0]

    # Entities required absent or present are read in current names too
    for filters in ({'label': None}, {'desc': Query.ANY}):
        found, warned = query(client, 'A', suffix='probseg', **filters)
        assert found == ['tpl-A_res-1_desc-brain_probseg.nii.gz']
        assert 'now tpl-A/tpl-A_res-1_label-GM_probseg.nii.gz' in warned[0]
    # Files removed from the Archive are listed, not returned
    found, warned = query(client, 'A', suffix='mask')
    assert found == ['tpl-A_desc-brain_mask.nii.gz']
    assert 'tpl-A/tpl-A_desc-old_mask.nii.gz, removed from the Archive' in warned[0]
    # No old name matches: no warning
    assert query(client, 'A', label='CSF', suffix='probseg') == (
        ['tpl-A_res-1_label-CSF_probseg.nii.gz'],
        [],
    )


# MNI152Lin: res-02 became res-2, but its SPM12 images (res-02 too) became res-3
INDEX_ROWS = [
    ('tpl-A/tpl-A_res-02_T1w.nii.gz', 'tpl-A/tpl-A_res-2_T1w.nii.gz'),
    ('tpl-A/tpl-A_desc-SPM12_res-02_T1w.nii.gz', 'tpl-A/tpl-A_res-3_desc-SPM12_T1w.nii.gz'),
]


@pytest.mark.parametrize('migrated', [True, False])
def test_index_reused_by_a_rename(tmp_path, migrated):
    if migrated:
        home = v2_home(tmp_path / 'home')
        write_files(
            home,
            {
                'renames.tsv': renames_tsv([*RENAMES, *INDEX_ROWS]).encode(),
                **{new: b'' for _, new in INDEX_ROWS},
            },
        )
    else:
        home = legacy_home(tmp_path / 'home')
        write_files(
            home,
            {
                '.templateflow/renames.tsv': renames_tsv([*RENAMES, *INDEX_ROWS]).encode(),
                **{old: b'' for old, _ in INDEX_ROWS},
            },
        )
    client = client_for(home)
    t1w, spm12 = (
        [new.split('/')[1] for _, new in INDEX_ROWS]
        if migrated
        else [old.split('/')[1] for old, _ in INDEX_ROWS]
    )

    # A current query: the current file only, and a note on the SPM12 image
    found, warned = query(client, 'A', resolution=2, suffix='T1w')
    assert found == [t1w]
    assert len(warned) == 1
    assert (
        'tpl-A/tpl-A_desc-SPM12_res-02_T1w.nii.gz, now '
        'tpl-A/tpl-A_res-3_desc-SPM12_T1w.nii.gz. Query it with '
        "ls('A', resolution=3, desc='SPM12', suffix='T1w', extension='.nii.gz')."
    ) in warned[0]
    assert query(client, 'A', resolution=2, desc=None, suffix='T1w') == ([t1w], [])
    assert query(client, 'A', resolution=3, suffix='T1w') == ([spm12], [])

    # An old query: no current name matches it
    found, warned = query(client, 'A', resolution=2, desc='SPM12', suffix='T1w')
    assert found == [spm12]
    assert warned[0].startswith('This query found files by names TemplateFlow no longer uses')
    assert "ls('A', resolution=3, desc='SPM12', suffix='T1w')" in warned[0]


def test_warning_points_at_caller(tmp_path):
    client = client_for(v2_home(tmp_path / 'home'))
    with pytest.warns(TemplateFlowAliasWarning) as caught:
        client.ls('A', desc='GM', suffix='probseg')
    assert caught[0].filename == __file__


def test_removed_file_in_v2_home(tmp_path, monkeypatch):
    home = v2_home(tmp_path / 'home')
    client = client_for(home, monkeypatch)

    found, warned = query(client, 'A', desc='old', suffix='mask')
    assert found == ['tpl-A_desc-old_mask.nii.gz']
    assert 'removed from the Archive' in warned[0]

    with pytest.warns(TemplateFlowAliasWarning):
        path = client.get('A', desc='old', suffix='mask')
    assert path.read_bytes() == b'old mask'
    # Notes give the query in the call that was made
    with pytest.warns(
        TemplateFlowAliasWarning, match=r"get\('A', suffix='probseg', label='CSF'\)"
    ):
        client.get('A', desc='CSF', suffix='probseg')

    # Purged files are not served
    assert query(client, 'A', desc='bad', suffix='mask') == ([], [])


def test_new_query_in_legacy_home(tmp_path):
    client = client_for(legacy_home(tmp_path / 'home'))
    assert client.cache.generation == 'legacy'

    # Resolved silently: the query is current
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        assert names(client.ls('A', label='CSF', suffix='probseg')) == [
            'tpl-A_res-01_desc-CSF_probseg.nii.gz'
        ]
        assert names(client.ls('A', resolution=1, suffix='T1w')) == ['tpl-A_res-01_T1w.nii.gz']
        assert names(client.ls('A', label=Query.ANY, suffix='probseg')) == [
            'tpl-A_res-01_desc-CSF_probseg.nii.gz',
            'tpl-A_res-01_desc-GM_probseg.nii.gz',
        ]

    # Old queries find the old names, and warn: they break after migrating
    found, warned = query(client, 'A', desc='CSF', suffix='probseg')
    assert found == ['tpl-A_res-01_desc-CSF_probseg.nii.gz']
    assert "label='CSF'" in warned[0]

    # A purged stub cannot be downloaded: not listed
    assert query(client, 'A', desc='bad', suffix='mask') == ([], [])


def test_current_value_beside_old_files(tmp_path):
    """In legacy homes, queries are read by the current names of the files they hold."""
    home = legacy_home(tmp_path / 'home')
    (home / 'tpl-A' / 'tpl-A_res-01_label-WM_probseg.nii.gz').write_bytes(b'')
    client = client_for(home)

    assert query(client, 'A', label=['CSF', 'WM'], suffix='probseg') == (
        ['tpl-A_res-01_desc-CSF_probseg.nii.gz', 'tpl-A_res-01_label-WM_probseg.nii.gz'],
        [],
    )
    # Entities required present too: desc-CSF and desc-GM are label-CSF and label-GM now
    assert query(client, 'A', label=Query.ANY, suffix='probseg') == (
        [
            'tpl-A_res-01_desc-CSF_probseg.nii.gz',
            'tpl-A_res-01_desc-GM_probseg.nii.gz',
            'tpl-A_res-01_label-WM_probseg.nii.gz',
        ],
        [],
    )


def test_both_names_in_legacy_home(tmp_path):
    client = client_for(legacy_home(tmp_path / 'home', new_names=True))

    # One file per name, the current one
    assert query(client, 'A', suffix='T1w') == (['tpl-A_res-1_T1w.nii.gz'], [])
    found, warned = query(client, 'A', desc='CSF', suffix='probseg')
    assert found == ['tpl-A_res-1_label-CSF_probseg.nii.gz']
    assert len(warned) == 1


@pytest.mark.parametrize(
    ('copy', 'expected', 'labeled'),
    [
        # Neither old name matches the query: the first row's file
        (
            'tpl-A_res-01_desc-copy_probseg.nii.gz',
            'tpl-A_res-01_desc-CSF_probseg.nii.gz',
            ['tpl-A_res-01_desc-CSF_probseg.nii.gz', 'tpl-A_res-01_desc-GM_probseg.nii.gz'],
        ),
        # One old name matches it (found by the home's names): that file only
        (
            'tpl-A_res-01_label-CSF_probseg.nii.gz',
            'tpl-A_res-01_label-CSF_probseg.nii.gz',
            ['tpl-A_res-01_desc-GM_probseg.nii.gz', 'tpl-A_res-01_label-CSF_probseg.nii.gz'],
        ),
    ],
)
def test_merged_copies_in_legacy_home(tmp_path, copy, expected, labeled):
    """Old names of one file (byte copies the Archive merged into it): a current query
    finds one of them, not both."""
    home = legacy_home(tmp_path / 'home')
    data = FILES['tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz']
    write_files(
        home,
        {
            '.templateflow/renames.tsv': renames_tsv(
                [*RENAMES, (f'tpl-A/{copy}', 'tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz')]
            ).encode(),
            'tpl-A/tpl-A_res-01_desc-CSF_probseg.nii.gz': data,
            f'tpl-A/{copy}': data,
        },
    )
    client = client_for(home)

    assert query(client, 'A', label='CSF', suffix='probseg') == ([expected], [])
    # Entities required present are read by current names: one file per current name
    assert query(client, 'A', label=Query.ANY, suffix='probseg') == (labeled, [])


def test_2_0_tables_in_legacy_home(tmp_path, monkeypatch):
    home = legacy_home(tmp_path / 'home')
    client = client_for(home, monkeypatch)
    assert not (home / 'tpl-A' / 'tpl-A_atlases.tsv').exists()

    assert query(client, 'A', suffix='atlases') == (['tpl-A_atlases.tsv'], [])
    path = client.get('A', suffix='atlases')
    assert path.read_bytes() == FILES['tpl-A/tpl-A_atlases.tsv']

    assert client.get_atlas_metadata('A', 'AAL') == {'Name': 'AAL'}
    with pytest.raises(ValueError, match='atlas <Unknown>'):
        client.get_atlas_metadata('A', 'Unknown')


def test_atlas_metadata_in_v2_home(tmp_path, monkeypatch):
    client = client_for(v2_home(tmp_path / 'home'))
    monkeypatch.setattr(requests, 'get', fake_get({}))  # No downloads needed
    assert client.get_atlas_metadata('A', 'AAL') == {'Name': 'AAL'}
    # Atlas descriptions are not queried through the layout
    assert query(client, 'A', atlas='AAL') == ([], [])


def test_purged_copy(tmp_path):
    home = legacy_home(tmp_path / 'home')
    (home / 'tpl-A' / 'tpl-A_desc-bad_mask.nii.gz').write_bytes(b'downloaded before')
    found, warned = query(client_for(home), 'A', desc='bad', suffix='mask')
    assert found == ['tpl-A_desc-bad_mask.nii.gz']
    assert 'no longer serves it' in warned[0]


def test_annexed_links(tmp_path):
    """DataLad homes hold annexed files as symbolic links, broken until fetched."""
    home = tmp_path / 'home'
    write_files(home, {'renames.tsv': renames_tsv().encode()})
    for name, content in FILES.items():
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith('.nii.gz'):
            path.symlink_to(tmp_path / 'annex' / checksum(content))
        else:
            path.write_bytes(content)

    found, warned = query(client_for(home), 'A', desc='CSF', suffix='probseg')
    assert found == ['tpl-A_res-1_label-CSF_probseg.nii.gz']
    assert len(warned) == 1
