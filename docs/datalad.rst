DataLad
=======
The *TemplateFlow* Archive is an infrastructure reliant on DataLad.
Therefore, it is possible (and recommended for those who want to
leverage the power of DataLad) to access the Archive using just
DataLad.

.. tip:: Prefer the Python client for routine access

   The high-level :class:`templateflow.client.TemplateFlowClient` can be
   configured with ``use_datalad=True`` (or with the environment variable
   ``TEMPLATEFLOW_USE_DATALAD=on``) to transparently manage the cache with
   DataLad.  This is a good default when you want TemplateFlow to perform
   ``datalad get`` and ``datalad update`` commands automatically while still
   interacting with the archive through the familiar client API.

.. note:: Drop down to raw DataLad when you need full control

   Advanced workflows, such as pinning remotes, creating custom siblings or
   operating entirely offline, are better served by running DataLad commands
   directly.  In those scenarios leave ``use_datalad`` disabled in the client
   and use the instructions below to operate on the repository yourself.

Installing the Archive
----------------------
The archive is indexed by a superdataset, which can be installed with::

  $ datalad install -r https://github.com/templateflow/templateflow.git

Please note the ``-r`` modifier, which will automatically install all the
subdatasets.
In this case, subdatasets (sub-folders) are the individual templates
(signified by the ``tpl-`` prefix).
If the operation finished successfully, you should be able to change directories
into templateflow and see something like::

  $ cd templateflow/
  $ ls
  README.md                 tpl-MNI152NLin2009cSym  tpl-RESILIENT
  dataset_description.json  tpl-MNI152NLin6Asym     tpl-SUIT
  docs                      tpl-MNI152NLin6Sym      tpl-UNCInfant
  renames.tsv               tpl-MNI305              tpl-VALiDATe29
  templates.tsv             tpl-MNIColin27          tpl-WHS
  tpl-Fischer344            tpl-MNIInfant           tpl-dhcpAsym
  tpl-MNI152Lin             tpl-MNIPediatricAsym    tpl-dhcpSym
  tpl-MNI152NLin2009aAsym   tpl-MouseIn             tpl-dhcpVol
  tpl-MNI152NLin2009aSym    tpl-NKI                 tpl-fsLR
  tpl-MNI152NLin2009bAsym   tpl-NMT31Sym            tpl-fsaverage
  tpl-MNI152NLin2009bSym    tpl-OASIS30ANTs         tpl-onavg
  tpl-MNI152NLin2009cAsym   tpl-PNC

.. important ::

   The DataLad install operation DOES NOT download the data.
   Please see how to get the data below.

Accessing templates
-------------------
Before going ahead, make sure you understand how DataLad works.
Once the TemplateFlow superdataset has been installed, as well as all or
some of the subdatasets, it is possible to access data.
For example, pulling down all T1-weighted NIfTI images of all datasets
would look like::

  $ find . -name "*_T1w.nii.gz" -exec datalad get {} +

Let's unpack what happened.
DataLad (or more precisely, the *git-annex* working under the hood)
replaces large files with symbolic links which point to files that
permit the location of the actual resource.
This technique ("annexing" to git) permits keeping the actual files
outside the version control system that (unless set up with some
special extension such as LFS) is not adequate to track large data
files.
Because annexed files are indeed in the file tree, it is possible to
search with tools like ``find`` or ``tree``::

  $ tree tpl-MNI152Lin
  tpl-MNI152Lin
  ├── CHANGES
  ├── LICENSE
  ├── README.md
  ├── scripts
  │   ├── headmask.py
  │   ├── normalize.py
  │   ├── restore_anatomicals.py
  │   ├── restore_spm12.py
  │   └── sanitize.py
  ├── template_description.json
  ├── tpl-MNI152Lin_res-1_desc-brain_mask.nii.gz -> .git/annex/objects/q0/Mg/MD5E-s131839--6a80080a52e92a58540d0103af422275.nii.gz/MD5E-s131839--6a80080a52e92a58540d0103af422275.nii.gz
  ├── tpl-MNI152Lin_res-1_desc-head_mask.nii.gz -> .git/annex/objects/1g/XK/MD5E-s168509--089a7d2236e39a194b6b13000968af0a.nii.gz/MD5E-s168509--089a7d2236e39a194b6b13000968af0a.nii.gz
  ├── tpl-MNI152Lin_res-1_PD.nii.gz -> .git/annex/objects/W1/Z5/MD5E-s10928465--165d9f6ee963a905c0c990486b5a09ef.nii.gz/MD5E-s10928465--165d9f6ee963a905c0c990486b5a09ef.nii.gz
  ├── tpl-MNI152Lin_res-1_T1w.nii.gz -> .git/annex/objects/kK/zk/MD5E-s11410729--4b982a6fda08f05abfd92c76020e7382.nii.gz/MD5E-s11410729--4b982a6fda08f05abfd92c76020e7382.nii.gz
  ├── tpl-MNI152Lin_res-1_T2w.nii.gz -> .git/annex/objects/W7/z6/MD5E-s10792671--51f3fcf8fc1995c18ffdb41f0473db8d.nii.gz/MD5E-s10792671--51f3fcf8fc1995c18ffdb41f0473db8d.nii.gz
  ├── tpl-MNI152Lin_res-2_desc-brain_mask.nii.gz -> .git/annex/objects/p3/8w/MD5E-s25649--80eed30cae5fca717a15eef684d2e0dd.nii.gz/MD5E-s25649--80eed30cae5fca717a15eef684d2e0dd.nii.gz
  ├── tpl-MNI152Lin_res-2_desc-head_mask.nii.gz -> .git/annex/objects/xz/mJ/MD5E-s32857--b77860487be3d3718440ab7cf4e7ce8b.nii.gz/MD5E-s32857--b77860487be3d3718440ab7cf4e7ce8b.nii.gz
  ├── tpl-MNI152Lin_res-2_PD.nii.gz -> .git/annex/objects/29/ZF/MD5E-s1597920--af352b4160cd16fd448fdb3a7d44f48d.nii.gz/MD5E-s1597920--af352b4160cd16fd448fdb3a7d44f48d.nii.gz
  ├── tpl-MNI152Lin_res-2_T1w.nii.gz -> .git/annex/objects/pp/75/MD5E-s1624495--dfabd89fcd6362d1e6247fe059bb0935.nii.gz/MD5E-s1624495--dfabd89fcd6362d1e6247fe059bb0935.nii.gz
  ├── tpl-MNI152Lin_res-2_T2w.nii.gz -> .git/annex/objects/F6/mk/MD5E-s1574832--eee4cd55abb9ab7d7ec96b1e916dfbe5.nii.gz/MD5E-s1574832--eee4cd55abb9ab7d7ec96b1e916dfbe5.nii.gz
  ├── tpl-MNI152Lin_res-3_desc-SPM12_epi.json
  ├── tpl-MNI152Lin_res-3_desc-SPM12_epi.nii.gz -> .git/annex/objects/Zm/G5/MD5E-s319194--a4748d032e9487c0a52330001917d287.nii.gz/MD5E-s319194--a4748d032e9487c0a52330001917d287.nii.gz
  ├── tpl-MNI152Lin_res-3_desc-SPM12_PDw.json
  ├── tpl-MNI152Lin_res-3_desc-SPM12_PDw.nii.gz -> .git/annex/objects/1W/j3/MD5E-s426285--f91d47d68fea926d48a13210d4130486.nii.gz/MD5E-s426285--f91d47d68fea926d48a13210d4130486.nii.gz
  ├── tpl-MNI152Lin_res-3_desc-SPM12_pet.json
  ├── tpl-MNI152Lin_res-3_desc-SPM12_pet.nii.gz -> .git/annex/objects/95/wW/MD5E-s448546--1804f3b42f895edd9cf8862b5c3d541c.nii.gz/MD5E-s448546--1804f3b42f895edd9cf8862b5c3d541c.nii.gz
  ├── tpl-MNI152Lin_res-3_desc-SPM12_SPECT.json
  ├── tpl-MNI152Lin_res-3_desc-SPM12_SPECT.nii.gz -> .git/annex/objects/kG/68/MD5E-s934208--b9c51cfa58b5c15565f33d9d6e3391ec.nii.gz/MD5E-s934208--b9c51cfa58b5c15565f33d9d6e3391ec.nii.gz
  ├── tpl-MNI152Lin_res-3_desc-SPM12_T1w.json
  ├── tpl-MNI152Lin_res-3_desc-SPM12_T1w.nii.gz -> .git/annex/objects/G6/PG/MD5E-s448679--078e0789206d8e19e6bb5ece6c29053e.nii.gz/MD5E-s448679--078e0789206d8e19e6bb5ece6c29053e.nii.gz
  ├── tpl-MNI152Lin_res-3_desc-SPM12_T2w.json
  └── tpl-MNI152Lin_res-3_desc-SPM12_T2w.nii.gz -> .git/annex/objects/5f/m3/MD5E-s366565--95678e84fc273918537ce6fe09adc3d2.nii.gz/MD5E-s366565--95678e84fc273918537ce6fe09adc3d2.nii.gz

  2 directories, 31 files

If your terminal has advanced coloring, you will also see that only the three
links ending with ``_T1w.nii.gz`` are not "broken" links.
This is because we did ``datalad get`` on the three of them in the previous step.
DataLad only pulls the actual file objects when they are requested.
