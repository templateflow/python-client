from pathlib import Path

import click.testing
import pytest

from .. import cli


@pytest.fixture
def runner():
    return click.testing.CliRunner()


def test_ls_one(runner):
    result = runner.invoke(cli.main, ['ls', 'MNI152Lin', '--res', '1', '-s', 'T1w'])

    # One result
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 1

    assert 'tpl-MNI152Lin/tpl-MNI152Lin_res-01_T1w.nii.gz' in lines[0]

    path = Path(lines[0])

    assert path.exists()


def test_ls_multi(runner):
    result = runner.invoke(cli.main, ['ls', 'MNI152Lin', '--res', '1', '-s', 'T1w', '-s', 'T2w'])

    # Two results
    lines = result.stdout.strip().splitlines()
    assert len(lines) == 2

    assert 'tpl-MNI152Lin/tpl-MNI152Lin_res-01_T1w.nii.gz' in lines[0]
    assert 'tpl-MNI152Lin/tpl-MNI152Lin_res-01_T2w.nii.gz' in lines[1]

    paths = [Path(line) for line in lines]

    assert all(path.exists() for path in paths)


def test_get_one(runner):
    result = runner.invoke(cli.main, ['get', 'MNI152Lin', '--res', '1', '-s', 'T1w'])

    # One result, possible download status before
    lines = result.stdout.strip().splitlines()[-2:]

    assert 'tpl-MNI152Lin/tpl-MNI152Lin_res-01_T1w.nii.gz' in lines[0]

    path = Path(lines[0])

    stat_res = path.stat()
    assert stat_res.st_size == 10669511


def test_get_multi(runner):
    result = runner.invoke(cli.main, ['get', 'MNI152Lin', '--res', '1', '-s', 'T1w', '-s', 'T2w'])

    # Two result, possible download status before
    lines = result.stdout.strip().splitlines()[-3:]

    assert 'tpl-MNI152Lin/tpl-MNI152Lin_res-01_T1w.nii.gz' in lines[0]
    assert 'tpl-MNI152Lin/tpl-MNI152Lin_res-01_T2w.nii.gz' in lines[1]

    paths = [Path(line) for line in lines]

    stats = [path.stat() for path in paths]
    assert [stat_res.st_size for stat_res in stats] == [10669511, 10096230]


def test_config(runner):
    result = runner.invoke(cli.main, ['config'])
    assert result.exit_code == 0
    assert 'Home layout: ' in result.stdout


def test_update_options(runner):
    result = runner.invoke(cli.main, ['update', '--help'])
    assert result.exit_code == 0
    assert '--migrate' in result.stdout


@pytest.mark.parametrize(
    ('use_datalad', 'answers', 'wiped'),
    [
        (False, ['y', '{root}'], True),
        (False, ['y', 'elsewhere'], False),
        (False, ['n'], False),
        (True, ['y', '{root}'], False),
    ],
)
def test_wipe(runner, monkeypatch, tmp_path, use_datalad, answers, wiped):
    from types import SimpleNamespace

    import templateflow.conf
    from templateflow.conf.cache import DataladManager, S3Manager

    root = tmp_path / 'templateflow'
    (root / 'tpl-Test').mkdir(parents=True)
    manager = DataladManager('origin') if use_datalad else S3Manager('s3')
    monkeypatch.setattr(cli, 'CONFIG', SimpleNamespace(root=root, use_datalad=use_datalad))
    monkeypatch.setattr(templateflow.conf, 'wipe', lambda: manager.wipe(root))

    answers = ''.join(f'{answer}\n' for answer in answers).format(root=root)
    result = runner.invoke(cli.main, ['wipe'], input=answers)

    assert result.exit_code == 0
    assert root.exists() is not wiped
    assert result.output.endswith(f'{root} was wiped out.\n') is wiped
    if use_datalad:
        # No prompts, and no claim that anything was deleted
        assert (
            result.output == 'TemplateFlow is configured in DataLad mode, wipe() has no effect\n'
        )
