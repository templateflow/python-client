"""A one-template DataLad Archive for DataLad homes, before and after a renames table.

DataLad homes are clones of the superdataset and its templates: they follow the
Archive's git history, not the skeletons and S3. The fixture is a plain git
superdataset with one template, a git-annex repository holding real content. Client
processes reach it through a git configuration (:meth:`DataladArchive.gitconfig`) that
rewrites the GitHub URLs the clients clone from. git-annex comes from the ``git-annex``
wheel installed with DataLad in the clients' environments (``bin_dir``), so the fixture and
the clients use the same version.
"""

from __future__ import annotations

import os
import subprocess
from collections import Counter
from functools import partial
from pathlib import Path

from archive import GIT_ENV, KEYWORDS

TEXT = ('template_description.json', 'LICENSE', 'CHANGES')


def busiest(rows: list[tuple[str, str]]) -> str:
    """The template with the most rows: the one the DataLad fixture holds."""
    return Counter(old.split('/', 1)[0] for old, _ in rows).most_common(1)[0][0]


def run(cwd: Path, *args: str, bin_dir: Path) -> str:
    env = {**os.environ, **GIT_ENV, 'GIT_CONFIG_NOSYSTEM': '1'}
    env['PATH'] = f'{bin_dir}{os.pathsep}{env["PATH"]}'
    return subprocess.run(
        list(args),
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


class DataladArchive:
    def __init__(
        self,
        work: Path,
        rows: list[tuple[str, str]],
        text: dict[str, bytes],
        files: dict[str, bytes],
        bin_dir,
    ):
        """The rows of the :func:`busiest` template; ``text`` the Archive's text files;
        ``files`` the bytes of the rows' old paths, as S3 serves them before the table (made
        up for annexed files, real for text files); ``bin_dir`` the folder with
        ``git-annex``."""
        self.run = partial(run, bin_dir=bin_dir)
        self.template = template = busiest(rows)
        self.root = work / 'origin' / 'templateflow'
        self.rows = [(o, n) for o, n in rows if o.startswith(f'{template}/') and o in files]
        self.contents = {old: files[old] for old, _ in self.rows}
        self.repo = self.root / template
        self.repo.mkdir(parents=True)
        self.run(self.root, 'git', 'init', '-q', '-b', 'master')
        self.run(self.repo, 'git', 'init', '-q', '-b', 'master')
        self.run(self.repo, 'git', 'annex', 'init', '-q', 'origin')
        (self.repo / '.gitattributes').write_text(
            '* annex.backend=MD5E\n*.nii.gz annex.largefiles=anything\n'
        )
        for name in TEXT:
            if f'{self.template}/{name}' in text:
                (self.repo / name).write_bytes(text[f'{self.template}/{name}'])
        for old, data in self.contents.items():
            (self.root / old).parent.mkdir(parents=True, exist_ok=True)
            (self.root / old).write_bytes(data)
        self.run(self.repo, 'git', 'annex', 'add', '-q', '.')
        self.run(
            self.repo,
            'git',
            'add',
            '.gitattributes',
            *(n for n in TEXT if (self.repo / n).exists()),
        )
        self.run(self.repo, 'git', 'commit', '-q', '-m', 'before')
        (self.root / '.gitmodules').write_text(
            f'[submodule "{self.template}"]\n\tpath = {self.template}\n'
            f'\turl = https://github.com/templateflow/{self.template}\n'
        )
        (self.root / 'renames.tsv').write_text('old_path\tnew_path\n')
        self._record('before')

    def _record(self, message: str):
        sha = self.run(self.repo, 'git', 'rev-parse', 'HEAD')
        self.run(
            self.root,
            'git',
            'update-index',
            '--add',
            '--cacheinfo',
            f'160000,{sha},{self.template}',
        )
        self.run(self.root, 'git', 'add', '.gitmodules', 'renames.tsv')
        self.run(self.root, 'git', 'commit', '-q', '-m', message)

    def apply(self):
        """The renames, as a template PR merged on GitHub and recorded by the superdataset."""
        for old, new in self.rows:
            rel = old.split('/', 1)[1]
            if new in KEYWORDS or (self.repo / new.split('/', 1)[1]).exists():
                # Removed, or a byte copy merged into a file renamed by an earlier row
                self.run(self.repo, 'git', 'rm', '-q', rel)
            else:
                # A rename may go into a folder the template does not have yet
                (self.repo / new.split('/', 1)[1]).parent.mkdir(parents=True, exist_ok=True)
                self.run(self.repo, 'git', 'mv', rel, new.split('/', 1)[1])
        self.run(self.repo, 'git', 'commit', '-q', '-m', 'after')
        with (self.root / 'renames.tsv').open('a') as table:
            table.writelines(f'{old}\t{new}\n' for old, new in self.rows)
        self._record('after')

    def gitconfig(self, path: Path) -> Path:
        """A global git configuration that sends clients' clones to this Archive."""
        path.write_text(
            '[user]\n\tname = compat\n\temail = compat@example.org\n'
            '[protocol "file"]\n\tallow = always\n'
            f'[url "{self.root}"]\n'
            '\tinsteadOf = https://github.com/templateflow/templateflow.git\n'
            f'[url "{self.root}/tpl-"]\n'
            '\tinsteadOf = https://github.com/templateflow/tpl-\n'
        )
        return path
