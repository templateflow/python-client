Using the client with the Command-line interface (CLI)
======================================================

.. click:: templateflow.cli:main
  :prog: templateflow
  :nested: full

Examples
--------
Listing all the compressed NIfTI files in ``fsaverage``::

        $ templateflow ls fsaverage -x .nii.gz
        ~/.cache/templateflow/tpl-fsaverage/tpl-fsaverage_res-1_desc-brain_mask.nii.gz
        ~/.cache/templateflow/tpl-fsaverage/tpl-fsaverage_res-1_desc-fsaverage6_T1w.nii.gz
        ~/.cache/templateflow/tpl-fsaverage/tpl-fsaverage_res-1_T1w.nii.gz

Showing the configuration
-------------------------
``templateflow config`` prints the settings the client runs with::

        $ templateflow config
        Current TemplateFlow settings:

            TEMPLATEFLOW_HOME=/home/user/.cache/templateflow
            TEMPLATEFLOW_USE_DATALAD=off
            TEMPLATEFLOW_AUTOUPDATE=on

        Home layout: v2

The home layout is ``v2`` for home folders created by templateflow 26.0 or
migrated to the TemplateFlow 2.0 names, ``legacy`` for those created by older
clients, and ``DataLad`` in DataLad mode.

The command only reports these values.
They come from environment variables, read each time the client starts,
so a change applies to the commands run after it::

        $ export TEMPLATEFLOW_HOME=$HOME/data/templateflow

:doc:`installation` describes each variable.
In Python, :class:`~templateflow.client.TemplateFlowClient` also takes these
settings as arguments, for example ``TemplateFlowClient(use_datalad=True)``.

Updating the Archive
--------------------
``templateflow update`` brings the home folder up to date with the Archive.
In the default mode (direct download), the home follows the Archive's skeleton:
every file of every template, with the text files complete and empty
placeholders for images and surfaces.
Data are downloaded later, when ``templateflow get`` or the Python client
asks for them.

In ``v2`` homes, the command makes the home match the skeleton: it adds missing
files, refreshes text files, prunes placeholders of names the Archive no longer
uses, and turns downloads the Archive changed back into placeholders, so that
they are downloaded again when needed.
Other downloads are kept.
It prints what changed, or that nothing did::

        $ templateflow update
        Updating TEMPLATEFLOW_HOME using S3. Changes: 13 added.
        Successfully updated local TemplateFlow Archive: /home/user/.cache/templateflow.

        $ templateflow update
        TEMPLATEFLOW_HOME directory (S3 type) was up-to-date.
        TemplateFlow Archive not updated.

``legacy`` homes keep the names older clients use, so that those clients can
still share them.
There, the command adds the files the home is missing and keeps those it
already has::

        $ templateflow update
        Updating TEMPLATEFLOW_HOME using S3. Adding:
        tpl-Fischer344/
        tpl-Fischer344/template_description.json
        ...
        Successfully updated local TemplateFlow Archive: /home/user/.cache/templateflow.

The list shows every file of the skeleton, including those the home already has.
With ``--no-overwrite`` it shows only the files added, and the command prints
``TemplateFlow Archive not updated.`` when there are none.
``--no-overwrite`` has no effect in ``v2`` homes.

``--migrate`` moves a ``legacy`` home to the TemplateFlow 2.0 names, making it a
``v2`` home: placeholders of old names are removed, and files downloaded under an
old name move to the new one when their checksum matches.
Older clients sharing the home lose the old names until they update it::

        $ templateflow update --migrate
        Updating TEMPLATEFLOW_HOME using S3. Changes: 1 added.
        Successfully updated local TemplateFlow Archive: /home/user/.cache/templateflow.

``--local`` does not download the latest skeleton: a ``v2`` home applies the
skeleton it already follows, and a ``legacy`` home the one that comes with the
installed client.

In DataLad mode, the command runs ``datalad update --merge`` recursively from
``origin``, which brings in the new commits of the superdataset and of every
template.
``--migrate`` has no effect there.

Wiping the home folder
----------------------
``templateflow wipe`` deletes the home folder and everything downloaded into it.
It asks twice first: once to confirm, and once to type the folder's path::

        $ templateflow wipe
        This will wipe out all data downloaded into /home/user/.cache/templateflow.
        Do you want to continue? [y/N]: y
        Please write the path of your local archive (/home/user/.cache/templateflow): /home/user/.cache/templateflow
        /home/user/.cache/templateflow was wiped out.

The next ``templateflow`` command sets the home folder up again, with the
skeleton and no data.
In DataLad mode nothing is deleted: the command prints
``TemplateFlow is configured in DataLad mode, wipe() has no effect``.
