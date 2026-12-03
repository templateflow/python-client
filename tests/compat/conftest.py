"""Keep the matrix away from real TemplateFlow homes.

The test process imports the client under test (to parse entities), and importing it
creates or reads ``TEMPLATEFLOW_HOME``. A developer's environment usually points that
variable at a real home, so the matrix's tests run with a scratch home. Client
processes get their own homes (``Client.run``).
"""

import pytest


@pytest.fixture(scope='session', autouse=True)
def scratch_home(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        home = tmp_path_factory.mktemp('test-process') / 'templateflow'
        patch.setenv('TEMPLATEFLOW_HOME', str(home))
        patch.setenv('TEMPLATEFLOW_USE_DATALAD', 'off')
        patch.setenv('TEMPLATEFLOW_AUTOUPDATE', 'off')
        yield home
