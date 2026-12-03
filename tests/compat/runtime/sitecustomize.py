"""Send a TemplateFlow client's requests to the local compat server.

Loaded at startup by client processes that have this folder on ``PYTHONPATH`` and
``TEMPLATEFLOW_COMPAT_SERVER`` set. Released clients hard-code their URLs, so the
redirect happens in ``requests``: S3 and the skeleton URLs go to the local server, and
any other request fails, which keeps the matrix off the network.
"""

import os

SERVER = os.getenv('TEMPLATEFLOW_COMPAT_SERVER')
ROUTES = {
    'https://templateflow.s3.amazonaws.com/': '/s3/',
    'https://raw.githubusercontent.com/templateflow/python-client/': '/raw/',
}

if SERVER:
    import requests
    import requests.sessions

    _request = requests.sessions.Session.request

    def request(self, method, url, *args, **kwargs):
        for prefix, route in ROUTES.items():
            if url.startswith(prefix):
                return _request(self, method, SERVER + route + url[len(prefix) :], *args, **kwargs)
        if not url.startswith(SERVER):
            raise requests.ConnectionError(f'compat: no network outside the matrix ({url})')
        return _request(self, method, url, *args, **kwargs)

    requests.sessions.Session.request = request
