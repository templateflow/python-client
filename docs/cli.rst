Using the client with the Command-line interface (CLI)
======================================================

.. click:: templateflow.cli:main
  :prog: templateflow
  :nested: full

Examples
--------
Listing all the compressed NIfTI files in ``fsaverage``::

        $ templateflow ls fsaverage -x .nii.gz
        ~/.cache/templateflow/tpl-fsaverage/tpl-fsaverage_res-01_den-41k_T1w.nii.gz
        ~/.cache/templateflow/tpl-fsaverage/tpl-fsaverage_res-01_desc-brain_mask.nii.gz
        ~/.cache/templateflow/tpl-fsaverage/tpl-fsaverage_res-01_T1w.nii.gz

Showing the configuration
-------------------------
``templateflow config`` prints the settings the client runs with::

        $ templateflow config
        Current TemplateFlow settings:

            TEMPLATEFLOW_HOME=/home/user/.cache/templateflow
            TEMPLATEFLOW_USE_DATALAD=off
            TEMPLATEFLOW_AUTOUPDATE=on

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
In the default mode (direct download), it fetches the Archive's skeleton:
every file of every template, with the text files complete and empty
placeholders for images and surfaces.
It adds the files the home is missing and keeps those it already has,
downloaded or not.
Data are downloaded later, when ``templateflow get`` or the Python client
asks for them::

        $ templateflow update
        Updating TEMPLATEFLOW_HOME using S3. Adding:
        tpl-Fischer344/
        tpl-Fischer344/template_description.json
        tpl-Fischer344/tpl-Fischer344_T2w.nii.gz
        ...
        Successfully updated local TemplateFlow Archive: /home/user/.cache/templateflow.

The list shows every file of the skeleton, including those the home already has.
With ``--no-overwrite`` it shows only the files added, and the command
prints ``TemplateFlow Archive not updated.`` when there are none.
``--local`` uses the skeleton that comes with the installed client instead of
downloading the latest one.

In DataLad mode, the command runs ``datalad update --merge`` recursively,
which brings in the new commits of the superdataset and of every template.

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
