Installation
============
*TemplateFlow Client* is distributed via *Pypi* and can easily be installed
within your Python distribution with::

  python -m pip install templateflow

Alternatively, you can install the bleeding-edge version of the software
directly from the GitHub repo with::

  python -m pip install git+https://github.com/templateflow/python-client.git@master

To verify the installation, you can run the following command::

  python -c "import templateflow as tf; print(tf.__version__)"

You should see the version number.

Settings
--------
Each :class:`~templateflow.client.TemplateFlowClient` takes its settings as
arguments, and three of them have an environment variable that sets their
default.
``templateflow.api``, the command-line interface and the helpers of
:mod:`templateflow.conf` share one default client, configured from these
variables only; :mod:`templateflow.conf` exposes its settings as the attributes
in the last column.

.. list-table:: ``TemplateFlowClient`` settings
   :header-rows: 1

   * - Argument
     - Environment variable
     - Default
     - Default client's value
   * - ``root``
     - ``TEMPLATEFLOW_HOME``
     - ``platformdirs.user_cache_dir('templateflow')`` (e.g., ``~/.cache/templateflow``)
     - ``templateflow.conf.TF_HOME``
   * - ``use_datalad``
     - ``TEMPLATEFLOW_USE_DATALAD``
     - ``False`` (automatically disabled if DataLad is not installed)
     - ``templateflow.conf.TF_USE_DATALAD``
   * - ``autoupdate``
     - ``TEMPLATEFLOW_AUTOUPDATE``
     - ``True`` (currently has no effect)
     - ``templateflow.conf.TF_AUTOUPDATE``
   * - ``timeout``
     - *(none)*
     - ``10`` seconds
     - ``templateflow.conf.TF_GET_TIMEOUT``
   * - ``origin`` (DataLad)
     - *(none)*
     - ``https://github.com/templateflow/templateflow.git``
     - ``templateflow.conf.TF_GITHUB_SOURCE``
   * - ``s3_root`` (direct download)
     - *(none)*
     - ``https://templateflow.s3.amazonaws.com``
     - ``templateflow.conf.TF_S3_ROOT``

A client created with other arguments leaves these attributes unchanged:
read its own settings from ``client.cache.config``.

Cache location
~~~~~~~~~~~~~~
The client stores downloads in a writable folder, the TemplateFlow home, which
defaults to the platform's cache directory.
Point ``templateflow.api`` and the command-line interface to another folder by
exporting ``TEMPLATEFLOW_HOME`` before they start:

.. code-block:: console

   $ export TEMPLATEFLOW_HOME=$DATA/.templateflow
   $ templateflow config

.. code-block:: python

   from templateflow.client import TemplateFlowClient

   client = TemplateFlowClient(root="/data/templateflow")
   print(client.cache.config.root)

DataLad mode
~~~~~~~~~~~~
Two backends are available: direct download from Amazon S3 (the default) and a
DataLad dataset.
Setting ``TEMPLATEFLOW_USE_DATALAD=on`` switches ``templateflow.api`` and the
command-line interface into DataLad mode (they fall back to direct download if
DataLad is not installed), and ``templateflow config`` shows the mode in use.

.. code-block:: console

   $ export TEMPLATEFLOW_USE_DATALAD=on
   $ templateflow config

.. code-block:: python

   from templateflow.client import TemplateFlowClient

   client = TemplateFlowClient(root="/data/tf-datalad", use_datalad=True)
   client.cache.ensure()
   print(client.cache.config.use_datalad)

The client installs the DataLad dataset only into an empty or missing home
folder.
To switch an existing home from direct download to DataLad, delete it first,
with ``templateflow wipe`` while still in direct-download mode (in DataLad mode
it deletes nothing) or with ``rm -r``.

Mirrors and DataLad sources
~~~~~~~~~~~~~~~~~~~~~~~~~~~
In direct-download mode, files are downloaded from ``s3_root``.
The default client's mirror is ``templateflow.conf.TF_S3_ROOT``:

.. code-block:: console

   $ python -c "from templateflow.conf import TF_S3_ROOT; print(TF_S3_ROOT)"
   https://templateflow.s3.amazonaws.com

.. code-block:: python

   from templateflow.client import TemplateFlowClient

   mirror = TemplateFlowClient(s3_root="https://my-mirror.s3.amazonaws.com")
   print(mirror.cache.config.s3_root)

Skeletons (the Archive's lists of files) come from GitHub whatever ``s3_root``
is: ``TEMPLATEFLOW_SKEL_URL`` replaces their base URL (see below).

In DataLad mode, ``origin`` is the dataset a new home is installed from.
An existing home keeps the source it was installed from, and updates from it.

Updates, timeouts, and the index of the home
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
``autoupdate`` (``TEMPLATEFLOW_AUTOUPDATE``) is accepted, but currently has no
effect.
A new home is set up from the skeleton that comes with the client, without
network access, and existing homes are not updated automatically: run
``templateflow update`` (or :func:`templateflow.conf.update`) to follow the
Archive.

Network operations time out after 10 seconds by default.
Pass another ``timeout`` to ``TemplateFlowClient``; the default client's value
is ``templateflow.conf.TF_GET_TIMEOUT``.

Each client indexes its home folder the first time a query needs it
(``templateflow.conf.TF_LAYOUT`` for the default client), and indexes it again
after an update that changed the home.
If the home changes by other means while a program runs (for example, a
``datalad update`` run by hand), restart the program to see the changes.

TemplateFlow 2.0 file names
~~~~~~~~~~~~~~~~~~~~~~~~~~~
TemplateFlow 2.0 renames files to follow BIDS 1.11 (for example, ``desc-CSF_probseg``
becomes ``label-CSF_probseg``), and records each rename in ``renames.tsv``.
Since templateflow 26.0, new home folders hold the current names only.
Home folders created by older versions keep the names they have, because older clients
sharing them expect those names, until you migrate them::

  $ templateflow update --migrate

Migrating removes the stubs of old names, and moves files downloaded under an old name
to the new one when their checksum matches (otherwise they are downloaded again on
demand). Older clients sharing the folder see the old names again after their next
update.

Queries are read by the current names. Queries written for the old names, which match
no current name, keep working until templateflow 27.0, with a
``TemplateFlowAliasWarning`` (a ``FutureWarning``) that gives the query to use instead.
A query that matches current names returns only those files, and warns when it also
matches the old name of another file (a file it found before TemplateFlow 2.0), with
the query that finds that file now. For example,
``get('MNI152Lin', resolution=2, suffix='T1w')`` returns
``tpl-MNI152Lin_res-2_T1w.nii.gz``, and notes that the SPM12 T1w, once ``res-02``, is
``res-3`` now.
In home folders that have not migrated, queries written for the new names find the
files under their old names.

``TEMPLATEFLOW_SKEL_URL`` replaces the base URL the client downloads skeletons from
(the list of file names of the Archive), for mirrors and tests.

Naming conventions
~~~~~~~~~~~~~~~~~~
Naming conventions for templates and atlases are available within the
`Contributing section of the TemplateFlow website
<https://www.templateflow.org/contributing/naming/>`__.

Developers
----------
Advanced users and developers who plan to contribute with bugfixes, documentation,
etc. can first clone our Git repository::

  git clone https://github.com/templateflow/python-client.git templateflow

and install the tool in *editable* mode::

  cd templateflow
  python -m pip install -e .
