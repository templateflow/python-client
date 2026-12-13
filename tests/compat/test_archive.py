"""The fixture Archive on rows that merge byte copies into one file (no clients needed)."""

from __future__ import annotations

import archive
import pytest

A, B, C = (f'tpl-A/tpl-A_desc-{name}_mask.nii.gz' for name in ('a', 'b', 'c'))


def make(tmp_path, files):
    built = archive.Archive(tmp_path / 'archive')
    built.add(files, set(files), {})
    return built


def test_apply_merges_into_kept_file(tmp_path):
    """A row onto a file that keeps its name and has the same bytes merges into it."""
    built = make(tmp_path, {A: b'same', B: b'same'})
    built.apply([(A, B)])
    assert built.files == {B: b'same'}
    assert not (built.root / A).is_symlink()
    assert (built.root / 'renames.tsv').read_text() == f'old_path\tnew_path\n{A}\t{B}\n'


def test_apply_merges_into_written_file(tmp_path):
    """Two rows onto one new name: the second merges into what the first wrote."""
    built = make(tmp_path, {A: b'same', B: b'same'})
    built.apply([(A, C), (B, C)])
    assert built.files == {C: b'same'}


def test_apply_refuses_other_bytes(tmp_path):
    built = make(tmp_path, {A: b'one', B: b'two'})
    with pytest.raises(ValueError, match='other bytes'):
        built.apply([(A, B)])


@pytest.mark.parametrize(
    ('rows', 'md5', 'shared'),
    [
        # Into a file that keeps its name: its content
        ([(A, B)], {A: 'x', B: 'x'}, {A: B}),
        # Into a new name: the first old name's
        ([(A, C), (B, C)], {A: 'x', B: 'x'}, {B: A}),
        # Other checksums: nothing shared, so Archive.apply stops
        ([(A, B)], {A: 'x', B: 'y'}, {}),
        ([(A, C), (B, C)], {A: 'x', B: 'y'}, {}),
    ],
)
def test_merge_copies(rows, md5, shared):
    files = {A: archive.content(A), B: archive.content(B)}
    expected = {path: files[shared.get(path, path)] for path in files}
    archive.merge_copies(rows, files, {A, B}, md5)
    assert files == expected
