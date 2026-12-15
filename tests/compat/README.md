# Compatibility matrix

Released clients and this branch, run against a fixture Archive before and after a
renames table. It checks the promise of TemplateFlow 2.0: renaming files in the Archive
breaks no released client that reads it through S3.

## How it works

```text
test_compat.py (pytest, the branch installed)
├── archive.py         the fixture Archive: names from the bundled v2 skeleton, made-up
│                      content for annexed files (MD5E symlinks), the bundled content of
│                      text files; skeletons built by the real build-skeletons.py
│                      (templateflow/templateflow), before and after the table
├── datalad_archive.py a one-template git-annex Archive for DataLad homes
├── server.py          local S3 (404 answers as S3 sends them) and skeleton URLs
└── client processes   one uv environment per client (25.0.4, 25.1.2, branch)
    ├── runtime/sitecustomize.py  sends requests to server.py; no other network
    └── runtime/scenario.py       get / update / files, with the API all clients share
```

The server serves one state at a time:

| State | S3 | Skeleton URLs |
|---|---|---|
| `before` | every file, and the old names of the Archive's `renames.tsv` | built before the table |
| `after` | the table applied: new names, old names kept, purged names gone | rebuilt |
| `no-copies` (control) | `after` without the old names of the table | rebuilt |
| `v2-as-legacy` (control) | `after` | the v2 skeleton at the legacy URL |

## Scenarios

| Test | Expects |
|---|---|
| `test_pinned` | a client that never updates downloads every old name; purged names fail |
| `test_released_update` | after `update()`, released clients get one file per old name |
| `test_branch_update` | the branch finds old queries (with a `FutureWarning` when entities changed) and removed files |
| `test_shared_home` | a released client's home, used without and with `--migrate`; migration moves downloads, nothing is downloaded again |
| `test_branch_datalad` | in DataLad homes, the branch resolves old names after `datalad update` |
| `test_released_datalad` | released clients in DataLad homes keep renames that preserve entities |
| `test_released_datalad_break` | expected failure (strict): released clients in DataLad homes lose old names that changed entities, and removed files. Accepted for 2.0 and announced with 26.0 |
| `*_control_*` | the matrix notices a missing S3 copy, and the v2 skeleton served at the legacy URL |

Released clients 25.0 and older save S3's error body as the file when a key is missing,
and never download it again; the tests count that as a miss.

Released clients create their home from the skeleton they bundle and never replace a
file the home holds, even when `update()` asks to overwrite: a text file that the Archive
changed in place after their release keeps its bundled bytes in their homes, and the tests
of released clients in S3 homes expect those bytes.

## Running it

```bash
git clone --depth 1 --filter=blob:none --sparse https://github.com/templateflow/templateflow
git -C templateflow sparse-checkout set .github/scripts
pip install . pytest
TEMPLATEFLOW_ARCHIVE_SCRIPTS=$PWD/templateflow/.github/scripts \
    python -m pytest -o addopts="" -rxXs tests/compat
```

It needs `uv` and `git`; the DataLad environments install `datalad` and the
`git-annex` wheel. Client processes never see the `TEMPLATEFLOW_HOME` of your
environment, and `scenario.py` refuses any home the matrix did not make.

| Variable | Default | Meaning |
|---|---|---|
| `TEMPLATEFLOW_ARCHIVE_SCRIPTS` | (required) | `.github/scripts` of templateflow/templateflow |
| `TEMPLATEFLOW_COMPAT_RENAMES` | `sample-renames.tsv` | the table to replay |
| `TEMPLATEFLOW_COMPAT_TEMPLATE` | | with a template's `.renames.tsv`, its name (`tpl-X`) |
| `TEMPLATEFLOW_COMPAT_CLIENTS` | `25.0.4 25.1.2 branch` | clients to run |
| `TEMPLATEFLOW_COMPAT_PYTHON` | `3.13` | Python of the client environments |

## Replaying a table

Before merging a template PR with a `.renames.tsv`, run the *Compatibility* workflow
with its raw URL and the template's name, or locally:

```bash
TEMPLATEFLOW_COMPAT_RENAMES=path/to/.renames.tsv TEMPLATEFLOW_COMPAT_TEMPLATE=tpl-X \
TEMPLATEFLOW_ARCHIVE_SCRIPTS=... python -m pytest -o addopts="" -rxXs tests/compat
```

Rows that the Archive's `renames.tsv` already holds were applied when an earlier change
of their template merged, and are not replayed: a template's `.renames.tsv` keeps all its
rows. The old names of the other rows must be in the skeleton bundled with this branch.
Tests the replayed rows do not exercise (no removed files, say) are skipped; when every
row was applied before, all of them are.

The template action rewrites the template's rows of the Archive's `renames.tsv` with its
`.renames.tsv`, and so does the fixture for a template's table (the sample table adds its
rows). A migration collapses chains: an old row A to B and a new row B to C become A to C
and B to C. A's file left the template with the old row, so its new row changes no file,
only what the old S3 key serves; when it is `n/a`, A goes in an earlier commit of its
template, with the bytes the bundled legacy skeleton lists, as frozen files do
(`tpl-fsaverage_dseg.tsv` in `tpl-fsaverage`). Several old names may also point at one
file, when the migration merges byte copies into one (MNI152NLin2009cAsym's
`res-01_desc-brain_probseg` and `res-01_label-brain_probseg`), which may be a file that
keeps its name. Names the manifest gives one checksum share their made-up content; a row
onto a file with other bytes stops the build.

The negative control without the old S3 keys checks annexed files only: a skeleton holds
text files in full, so a pinned client finds a renamed table without S3.

A client leaves out of its queries the entities it does not know: 25.x does not know
`stat`, so its query for SUIT's `seg-17n_dseg` also names `seg-17n_stat-confidence_dseg`,
and returns both. Where a released client's query names several files of the Archive
before the table, the tests require the same files, with the same bytes, after it.
In DataLad homes, released clients do not download such files: when one query names
several missing files, 25.x fetches every other one with DataLad and the rest from S3,
over their annex symlinks, which leaves the template's checkout modified and out of
`datalad update`'s reach (MouseIn's `inv-1` and `inv-2` MP2RAGE images).

The sample table makes up a later migration of `tpl-MNI152NLin2009cSym`, whose images
kept their names in TemplateFlow 2.0 (so no row of the Archive's `renames.tsv` names
them): `res-1` to `res-01` (entities kept), entity order with `res` (kept), `PD` to `PDw`
and `desc-eye` to `label-eye` (entities changed), one removed file (`n/a`) and one purged.
Every template is at TemplateFlow 2.0, so these rows go against its rules (`res-01`, the
order of entities); they exercise the clients, they are not a plan.
It also removes a text file, the brainnetome lookup table of `tpl-fsaverage` (`n/a`),
which that template's 2.0 migration rewrote in place after 25.0.4 and 25.1.2 were
released. Results compare the whole file (its sha256).

Files the Archive already froze (`n/a` rows of its `renames.tsv`, such as the CerebA table
of `tpl-MNI152NLin2009cSym`) go in an earlier commit of their template, with the bytes the
bundled legacy skeleton lists: `build-skeletons.py` keeps their old names with the last
version in the template's history.
