26.0.0 (December 15, 2026)
==========================
TemplateFlow 2.0 file names: the client reads the v2 skeleton and resolves old names.

* Python 3.13 or newer, following `SPEC 0 <https://scientific-python.org/specs/spec-0000/>`__
  (tested on 3.13 to 3.15). Python 3.10 to 3.12 users keep templateflow 25.x.
* New home folders start from the v2 skeleton (``templateflow-skel-v2.zip``): current
  names only, with ``renames.tsv`` and a manifest of every file's size and checksum.
  Updates make the home match it: they add files, refresh text files, prune stubs of
  names the Archive no longer uses, and reset downloads the Archive changed.
* Existing home folders keep the legacy skeleton, which older clients read, until
  ``templateflow update --migrate`` (or ``templateflow.update(migrate=True)``) moves
  them to the v2 skeleton. Files downloaded under an old name move to the new one when
  their checksum matches. ``templateflow config`` shows the home's layout.
* ``ls()`` and ``get()`` resolve old names through ``renames.tsv``: old-style queries
  find the renamed files with a ``TemplateFlowAliasWarning`` (a ``FutureWarning``)
  that gives the query to use instead, and files removed from the Archive are still
  served until templateflow 27.0. Queries are read by the current names in every
  home: in homes that have not migrated, they find the files under their old names,
  one per current name where the Archive merged byte copies into one file, and
  ``ls()`` returns one file when a home holds both names. A query that matches
  current names returns only those files; when it also matches old names of other
  files (files it found before TemplateFlow 2.0), the warning lists them with the
  query that finds each one now. For example, ``get('MNI152Lin', resolution=2,
  suffix='T1w')`` returns ``tpl-MNI152Lin_res-2_T1w.nii.gz`` and notes that the SPM12
  T1w, once ``res-02``, is ``res-3`` now. Old names only answer queries that match no
  current name.
* New ``get_atlas_metadata(template, atlas)`` reads
  ``tpl-<template>/atlas-<atlas>_description.json``. Homes that have not migrated
  download the 2.0 tables (``atlases.tsv``, ``cohorts.tsv``) and atlas descriptions on
  first use.
* Entities follow the TemplateFlow 2.0 rule set: new ``inversion`` (``inv-``) and
  ``stat`` (``stat-``, maps of a statistic such as SUIT's Buckner2011 confidence maps),
  ``label`` accepts ``+``, and ``scale`` accepts letters.
* ``TEMPLATEFLOW_SKEL_URL`` replaces the base URL of the skeletons.
* FIX: ``get_metadata()`` called ``_datalad_get`` with the wrong arguments.
* FIX: ``get()`` skipped files when DataLad fetched several at once, and failed for
  files without a stub in the home.
* FIX: Network errors other than connection errors no longer break skeleton updates.
* FIX: DataLad homes update from ``origin`` (GitHub) only: a template's GIN remote
  refusing a fetch no longer makes ``update()`` fail.
* FIX: In DataLad mode, ``templateflow wipe`` no longer asks for confirmation, nor
  reports the home as wiped out: it deletes nothing there.
* DOC: The README and the documentation have a quickstart, a settings section (each
  ``TemplateFlowClient`` argument with its environment variable, its default and the
  default client's value), and CLI pages that describe the commands as they behave.
  ``autoupdate`` (``TEMPLATEFLOW_AUTOUPDATE``) is documented as having no effect, as
  in earlier releases.
* DOC: The example notebooks (``docs/notebooks``) query the TemplateFlow 2.0 names and
  show ``get_atlas_metadata()``; their stored outputs come from 26.0.0rc3.
* MAINT: A compatibility matrix (``tests/compat``, workflow *Compatibility*) runs the
  released clients and this one against an Archive before and after a renames table,
  in S3 and DataLad homes. It replays a proposed table before it is merged, text files
  included, on an Archive whose earlier migrations froze files (``n/a`` rows), and
  only the rows that the Archive has not applied yet. A query of a released client that
  names several files (25.x does not know ``stat``) must find the same files after the
  table as before. Rows of files that no query can name (pages under ``docs/``, scripts)
  keep their S3 keys and stay out of the query tests. Tables of any size replay (the
  operations reach each client on stdin). Released clients in S3 homes are expected to
  keep the bundled bytes of text files the Archive changed in place after their release,
  since they never replace a file their home holds.
* MAINT: The documentation builds on CircleCI again: Python 3.13, the ``doc`` extra
  instead of a conda environment, and pandoc for the notebooks.

25.1.2 (March 11, 2026)
=======================
Patch release to update templateflow skeleton.

25.1.1 (October 21, 2025)
=========================
Patch release to remove use of Python 3.13+ parameter.

25.1.0 (October 21, 2025)
=========================
New feature release in the 25.1 series.

This release introduces a new ``TemplateFlowClient`` class that provides the
functionality previously exposed in ``templateflow.api``.
``templateflow.api`` is now a thin wrapper around a global instance of ``TemplateFlowClient``,
so existing code using ``templateflow.api`` should continue to work as before.

These changes allow multiple independent clients to coexist in the same Python process,
as well as defer loading of data from the filesystem until it is requested,
significantly improving import time.

* RF: Factor TemplateFlow into Cache and Client classes (#149)
* FIX: Error on missing S3 files, do not write error data to disk (#148)

25.0.4 (October 1, 2025)
========================
Patch release to update templateflow skeleton.

25.0.3 (August 20, 2025)
========================
Patch release to escape special characters when fetching data from S3.

* FIX: Quote s3 path to handle special characters (#147)

25.0.2 (August 20, 2025)
========================
Patch release containing a fix for `get` queries including the "+" character.

* FIX: Allow plus signs in 'to' and 'from' entities (#146)

25.0.1 (August 13, 2025)
========================
Patch release containing fixes to transform names in two templates.

25.0.0 (August 12, 2025)
========================
Minor release including updated templates.

* FIX: Fix crash in templateflow get when matching one file (#140)
* MAINT: Update Python support, datalad and git-annex deps (#143)

24.2.2 (September 14, 2024)
===========================
Patch release containing one bugfix and updating the default skeleton.

* FIX: Avoid directory clobber during zip extraction (#131)
* MAINT: Overdue updates and revision of CircleCI (#136)

24.2.1 (September 13, 2024; RECALLED)
=====================================
Release recalled because it was uploaded in a stale status of the client.

24.2.0 (March 18, 2024)
=======================
Minor release including a new command line interface for the Client.

* ENH: Add a command line interface (#123)
* MAINT: Update *DataLad*'s pinned version (#128)
* MAINT: Revise failing *Pypi* deployment and ``twine check`` (#127)
* MAINT: Generate a requirements file with ``test`` dependencies (#125)
* MAINT: Add codespell and make it fix some typos (#121)
* MAINT: Revise code style according to ruff (#124)
* MAINT: Add license header in all Python files (#122)
* MAINT: Migrate to hatchling packaging (#120)
* MAINT: Run ruff and address some issues (#119)
* MAINT: Finalize migration of package build to PEP517/8 (#117)

24.1.0 (March 15, 2024)
=======================
Minor release updating *PyBIDS*'s configuration to enable new entities
that allow the selection of recently added *FreeSurfer*'s surface parcellations in
`templateflow/tpl-fsaverage#5 <https://github.com/templateflow/tpl-fsaverage/pull/5>`__.

* ENH: Add `seg-<label>` and `scale-<number>` entities (#114)

24.0.0 (March 4, 2024)
======================
Minor release to update skeleton to include recently added templates.

* CI: Add manual trigger, bump action versions (#113)

23.1.0 (October 12, 2023)
=========================
Minor release including support for Python 3.12.

Python 3.7 support has been removed.

* FIX: Use Path.as_posix() and f-strings to build correct URLs on Windows (#107)
* MNT: Python 3.12 support, drop Python 3.7 and pkg_resources (#109)

23.0.0 (February 2, 2023)
=========================
Minor release including additional API features and an updated skeleton.

* FIX: Preempt ``BIDSLayout`` from indexing dot-folders (#99)
* ENH: Make sure existing ``layout.get_*`` are not bubbled in (#102)
* ENH: Allow access to PyBIDS' magic ``get_*`` (#101)
* ENH: Add an ``api.ls()`` function to list (without getting) files (#97)
* MAINT: Discontinue legacy docker runners of CircleCI (#104)
* MAINT: Rotate CircleCI secrets and setup up org-level context (#103)
* MAINT: Fix docs build environment in CircleCI (#96)

0.8.1 (May 7, 2022)
===================
Patch release updating the S3 skeleton to include the fixed version of ``tpl-MouseIn``.

0.8.0 (March 31, 2022)
======================
Minor release including the feedback received through peer-review of the preprint.
Please note that this release is supported by Python +3.7.

* FIX: Normalize extensions for leading dot & update doctests to new resources (#92)
* ENH: Add a ``wipe()`` utility to clear up the cache (#91)
* DOC: Update notebooks submodule (#94)
* MAINT: Drop Python 3.6 (#93)

0.7.2 (November 16, 2021)
=========================
Patch release with a substantially documentation update, as well as usage improvements.
Additionally, new surface meshes were added for the `fsLR` template.

* DOC: Substantial update and re-structuring to the documentation (#77) (#79)
* FIX: layout is ``None`` when PyBIDS not correctly installed (#72)
* FIX: Drop ``doi2bib`` and query doi.org directly (#76)
* MAINT: Pin ``setuptools >=45``, new dependency as of ``setuptools_scm>=6.0.1`` (#73)

0.7.1 (December 9, 2020)
========================
Patch release with improvements to the template fetching experience.
With thanks to Lea Waller for the contribution.

* FIX: Use ``BIDSLayoutIndexer`` when initiating ``BIDSLayout`` (#61)
* FIX: Display correct units when downloading templates (#63)
* FIX: GitHub Actions build (#64)
* ENH: Add option to raise exception on empty ``get`` queries (#57)
* ENH: Ensure templates layout is re-indexed when updated (#59)

0.7.0 - Withdrawn
=================
Release 0.7.0 was withdrawn because of inconsistencies in deployment.

0.6.3 (July 06, 2020)
=====================
Patch release including an updated PyBIDS configuration file for the PyBIDS 0.11.x series.

* FIX: Include leading dots in extensions (#56)

0.6.2 (May 09, 2020)
====================
Patch release including some minimal improvements to package building and CI.

* MAINT: Some additional distribution improvements (#51)


0.6.1 (May 09, 2020)
====================
Patch release to generate and distribute wheels.

* MAINT: Run ``black`` (#50)
* MAINT: Distribute wheel + Revise CI framework (#49)


0.6.0 (May 1st, 2020)
=====================
Minor release in preparation of a new CalVer versioning following the lead of *fMRIPrep*.
This release contains a fair amount of maintenance work to ensure synchronicity with the TemplateFlow Archive (https://github.com/templateflow/templateflow). These maintenance actions drive the development towards establishing a peer-reviewed, lightweight template submission protocol. The release includes an update mechanism, enabling users of the *S3-backed mode of operation* (default) to update their local Archive structure without reinstalling the client. This feature is enabled by default on import time, to disable it make sure you export ``TEMPLATEFLOW_AUTOUPDATE=off``.
With thanks to Yarik for a datalad-related bug-fix.
With thanks to V. Fonov for contributing with the new ``tpl-MNI152NLin2009cSym``.

* FIX: Provide path to the dataset as ``dataset`` argument (#48)
* ENH: Run an automatic S3-skeleton update on import by default (#45)
* ENH: Update the internal index of *TemplateFlow* (#40)
* ENH: Automatic generation of template citations (#35)
* MAINT: Set-up a GitHub action to test installation alternatives (see #23).
* MAINT: Migrate to ``setuptools_scm`` (#42)
* MAINT: Run ``black`` on the whole tree (#41)
* MAINT: Transfer the burden of keeping the S3-skeleton updated over to the archive (#39)

0.5.2 (March 20, 2020)
======================
Patch release in the 0.5 series, adding a soft brainmask for numerical stability in
floating-point rounding of atlas-based brain-extraction methods using the
``MNI152NLin2009cAsym`` template.

0.5.1 (March 20, 2020)
======================
Patch of the new 0.5.x series, including a `new rodent template
<https://github.com/templateflow/tpl-WHS/tree/eee3069910cdaa2a4a7e2f880485ad0e67f031d3>`__
and file fixes for ``fsaverage`` and ``fsLR`` templates.
With thanks to E. MacNicol for contributing the new ``tpl-WHS``.

* MAINT: Drop Python 3.5 (#36)

0.5.0 (March 12, 2020)
======================
This release has been removed and should not be used.

Version 0.4.2 (January 28, 2020)
================================
Patch release including a bugfix, adding a DataLad pin, and making PyBIDS pin more flexible.

  * MAINT: Update PyBIDS pin and DataLad pin
  * FIX: Density key (#31)

Version 0.4.1 (July 22, 2019)
=============================
First release after a deep revision of the tests and the continuous integration setup.
Also includes minor reliability improvements over the previous release and some bugfixes.

* MAINT: Testing Automatically update CHANGES after merge (51988f8) (#27)
* MAINT: Enable code coverage collection (#25)
* MAINT: Switch to a ``setup.cfg``-style of installation (#24)
* FIX: Check and update ``$HOME`` if needed with every installation (#20)
* FIX: Do not merge branches into master when pushing back skell (#19)
* FIX: Commit newly generated S3 skeletons back to repo (#17)
* FIX: Add ``extension`` entity for selection (#16) @effigies

Version 0.4.0 (July 9, 2019)
============================
* MAINT: Use PyBIDS 0.9.x (#15) @effigies

Version 0.3.0 (June 4, 2019)
============================
* ENH: Add ``MNIInfant`` template.

Version 0.2.0 (June 4, 2019)
============================
* ENH: Added ``MNIPediatricAsym`` template.
* ENH: Updated spec to allow several *cohorts* (``cohort-``).

Version 0.1.9 (May 28, 2019)
============================
* ENH: Added the `Schaefer 2018 atlas <https://github.com/ThomasYeoLab/CBIG/tree/master/stable_projects/brain_parcellation/Schaefer2018_LocalGlobal/Parcellations/MNI>`__) to ``MNI152NLin6Asym``.
* ENH: Mapped the Schaefer atlas and the Harvard-Oxford atlas into ``MNI152NLin2009cAsym``.

Version 0.1.8 (May 9, 2019)
===========================
* ENH: Added FSL's Harvard-Oxford template to ``MNI152NLin6Asym``.

Version 0.1.7 (April 3, 2019)
=============================
* ENH: New release including bugfixes for ``MNI152NLin2009cAsym`` (particularly https://github.com/templateflow/tpl-MNI152NLin2009cAsym/commit/6e6d5915c7d8055d4af5efbf5e5457a0ab3246b9)

Version 0.1.6 (March 29, 2019)
==============================
* ENH: Finish adding ``MNI152NLin6Sym`` after curation of NIfTI volumes and exporting to S3.

Version 0.1.5 (March 29, 2019)
==============================
* ENH: Add volumetric data to the ``fsLR`` template.
* ENH: Rename the segmentation of subcortical structures to be consistent with the new files.

Version 0.1.4 (March 28, 2019)
==============================
* ENH: New release to include the new ``MNI152NLin6Asym`` template (the default MNI template of FSL).

Version 0.1.3 (March 14, 2019)
==============================
* FIX: Update TemplateFlow skeleton to include ``tpl-fsaverage/tpl-fsaverage_dseg.tsv``, after TemplateFlow update.

Version 0.1.2 (March 12, 2019)
==============================
* FIX: ``api.get`` - robuster fetcher algorithm (allows S3 download on DL repos) and better error messages (#10)

Version 0.1.1 (March 12, 2019)
==============================
* FIX: Require environment variable to use DataLad (#8)

Version 0.1.0.post1 (March 05, 2019)
====================================
* ENH: Testing a better ``.zenodo.json`` settings.

Version 0.1.0 (March 05, 2019)
==============================
* ENH: First minimally functional TemplateFlow client release.

Version 0.0.5.post1 (March 04, 2019)
====================================
Hotfix release to retrieve correct version when pip installed.

* MAINT: Add a ``.zenodo.json`` file.

Version 0.0.5 (March 04, 2019)
==============================
* ENH: Datalad-free alternative for TemplateFlow (#7)
* ENH: Use a BIDSLayout to index TemplateFlow (#6)

Version 0.0.4 (January 18, 2019)
================================
* ENH: Add a ``get_metadata`` utility

Version 0.0.3 (January 16, 2019)
================================
* ENH: Add ``api.templates()`` + one doctest

Version 0.0.2 (January 16, 2019)
================================
* ENH: Add one doctest

Version 0.0.1 (January 16, 2019)
================================
* ENH: First functional release
