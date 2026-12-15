"""Run TemplateFlow client operations in the client's own environment; print JSON.

Usage: python scenario.py < ops.json  (a JSON list of operations on stdin)

One process is one session of a user's program: the client is imported fresh, so a new
home is created from the skeleton bundled with the client. Operations:

``{"op": "get", "path": P}``
    ``api.get()`` with the query that names ``P``: every entity of ``P``, and ``None``
    for the entities ``P`` lacks (as in ``desc=None``). The result gives the query: a
    client leaves out the entities it does not know.
``{"op": "query", "path": P}``
    The query that ``get`` would run for ``P``, without running it.
``{"op": "update", "local": false, "migrate": false}``
    ``templateflow.conf.update()``; ``migrate`` only for clients that have it.
``{"op": "files"}``
    The files of the home (not hidden), with their sizes.
``{"op": "bundled", "text": false}``
    The names in the skeleton bundled with the client; with ``text``, the sha256 of each
    file it holds in full (annexed files are empty there).

Only uses the API that every client in the matrix has (25.0 and later).
"""

import hashlib
import json
import sys
import warnings
from pathlib import Path

#: Created by the harness next to every home it makes (tests/compat/test_compat.py)
MARKER = '.templateflow-compat'


def entity_query(layout, path):
    from bids.layout import parse_file_entities

    import templateflow

    config = Path(templateflow.__file__).parent / 'conf' / 'config.json'
    names = {e['name'] for e in json.loads(config.read_text())['entities']}
    names &= set(layout.get_entities())
    found = parse_file_entities('/' + path, config='templateflow')
    query = {name: None for name in names if name not in ('template', 'description')}
    query.update({k: v for k, v in found.items() if k in names | {'template'}})
    return query


def op_query(path):
    from templateflow import api

    return {'query': entity_query(api.TF_LAYOUT, path)}


def op_get(path):
    from templateflow import api

    layout = api.TF_LAYOUT
    root = Path(layout.root)
    query = entity_query(layout, path)
    template = query.pop('template')
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        try:
            out, error = api.get(template, **query), None
        except Exception as exc:  # noqa: BLE001
            out, error = None, f'{type(exc).__name__}: {exc}'
    paths = [] if out is None else [out] if isinstance(out, Path) else list(out)
    return {
        'query': {'template': template, **query},
        'single': isinstance(out, Path),
        'paths': [Path(p).relative_to(root).as_posix() for p in paths],
        'contents': [
            Path(p).read_bytes()[:200].decode(errors='replace') if Path(p).is_file() else None
            for p in paths
        ],
        'sha256': [
            hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).is_file() else None
            for p in paths
        ],
        'warnings': [
            f'{w.category.__name__}: {w.message}'
            for w in caught
            if issubclass(w.category, FutureWarning)
        ],
        'error': error,
    }


def op_update(local=False, migrate=False):
    import templateflow.conf as conf

    kwargs = {'local': local, 'overwrite': True, 'silent': True}
    if migrate:
        kwargs['migrate'] = True
    return {'updated': bool(conf.update(**kwargs))}


def op_files():
    from templateflow import conf

    root = Path(conf.TF_HOME)
    return {
        p.relative_to(root).as_posix(): p.stat().st_size
        for p in sorted(root.rglob('*'))
        if p.is_file() and not any(part.startswith('.') for part in p.relative_to(root).parts)
    }


def op_bundled(text=False):
    from zipfile import ZipFile

    import templateflow

    conf = Path(templateflow.__file__).parent / 'conf'
    name = 'templateflow-skel-v2.zip' if (conf / 'templateflow-skel-v2.zip').exists() else ''
    with ZipFile(conf / (name or 'templateflow-skel.zip')) as zf:
        if text:
            return {
                i.filename: hashlib.sha256(zf.read(i)).hexdigest()
                for i in zf.infolist()
                if not i.is_dir() and i.file_size
            }
        return sorted(n for n in zf.namelist() if not n.endswith('/'))


OPS = {
    'query': op_query,
    'get': op_get,
    'update': op_update,
    'files': op_files,
    'bundled': op_bundled,
}


def main(ops):
    results = []
    for op in ops:
        kind = op.pop('op')
        results.append(OPS[kind](**op))
    print(json.dumps(results))


if __name__ == '__main__':
    import os

    # Only ever against the local server (sitecustomize.py), and in a home of the matrix
    if 'sitecustomize' not in sys.modules or not os.getenv('TEMPLATEFLOW_COMPAT_SERVER'):
        sys.exit('scenario.py runs only in the compat matrix (no local server set)')
    home = Path(os.getenv('TEMPLATEFLOW_HOME', ''))
    if not (home.parent / MARKER).is_file():
        sys.exit(f'scenario.py refuses {home}: not a home of the compat matrix')
    main(json.loads(sys.stdin.read()))  # stdin: a list of ops can exceed one argument's limit
