"""Test helpers: small v2 skeletons, homes, and a stand-in for S3."""

from __future__ import annotations

import json
from hashlib import md5
from pathlib import Path
from zipfile import ZipFile

# A template as the Archive holds it: path -> content. Data files (.nii.gz) are stubs
# in the skeleton.
FILES = {
    'tpl-A/template_description.json': b'{"Name": "A"}\n',
    'tpl-A/tpl-A_atlases.tsv': b'atlas\tname\nAAL\tAAL\n',
    'tpl-A/atlas-AAL_description.json': b'{"Name": "AAL"}\n',
    'tpl-A/tpl-A_res-1_T1w.nii.gz': b'T1w data',
    'tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz': b'CSF data',
    'tpl-A/tpl-A_res-1_label-GM_probseg.nii.gz': b'GM data',
}
RENAMES = [
    ('tpl-A/tpl-A_res-01_T1w.nii.gz', 'tpl-A/tpl-A_res-1_T1w.nii.gz'),
    ('tpl-A/tpl-A_res-01_desc-CSF_probseg.nii.gz', 'tpl-A/tpl-A_res-1_label-CSF_probseg.nii.gz'),
    ('tpl-A/tpl-A_res-01_desc-GM_probseg.nii.gz', 'tpl-A/tpl-A_res-1_label-GM_probseg.nii.gz'),
    ('tpl-A/tpl-A_desc-old_mask.nii.gz', 'n/a'),
    ('tpl-A/tpl-A_desc-gone_mask.nii.gz', 'n/a'),
    ('tpl-A/tpl-A_desc-bad_mask.nii.gz', 'purge'),
]
# Content S3 serves, by path: current files plus removed ones
SERVED = {**FILES, 'tpl-A/tpl-A_desc-old_mask.nii.gz': b'old mask'}


def checksum(data: bytes) -> str:
    return md5(data, usedforsecurity=False).hexdigest()


def renames_tsv(rows=RENAMES) -> str:
    return 'old_path\tnew_path\n' + ''.join(f'{old}\t{new}\n' for old, new in rows)


def manifest_tsv(files=FILES) -> str:
    lines = [f'{p}\t{len(c)}\t{checksum(c)}' for p, c in sorted(files.items())]
    return '\n'.join(['path\tsize\tmd5', *lines]) + '\n'


def write_skeleton(path: Path, files=FILES, rows=RENAMES) -> str:
    """Write a v2 skeleton; returns its checksum."""
    with ZipFile(path, 'w') as zf:
        for name, content in sorted(files.items()):
            zf.writestr(name, b'' if name.endswith('.nii.gz') else content)
        zf.writestr('renames.tsv', renames_tsv(rows))
        zf.writestr('.templateflow/manifest.tsv', manifest_tsv(files))
        zf.writestr(
            '.templateflow/skeleton.json',
            json.dumps(
                {
                    'SkeletonVersion': 2,
                    'Manifest': '.templateflow/manifest.tsv',
                    'Renames': 'renames.tsv',
                }
            ),
        )
    return checksum(path.read_bytes())


def write_files(root: Path, files: dict) -> None:
    for name, content in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(content)


class FakeResponse:
    def __init__(self, content: bytes | None):
        self.status_code = 200 if content is not None else 404
        self.ok = content is not None
        self.content = content or b''
        self.text = self.content.decode(errors='replace')
        self.headers = {'content-length': str(len(self.content))}

    def iter_content(self, size):
        for i in range(0, len(self.content), size):
            yield self.content[i : i + size]


def fake_get(served: dict[str, bytes]):
    """A ``requests.get`` that serves ``served`` (URL -> content) and 404 otherwise."""
    calls = []

    def get(url, *args, **kwargs):
        calls.append(url)
        return FakeResponse(served.get(url))

    get.calls = calls
    return get
