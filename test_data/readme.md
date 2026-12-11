# test_data

Source material and sample projects for manual runs. The automated tests do not read this folder: they use their own copy in `tests/fixtures/`.

| Folder | Contents |
| --- | --- |
| `the_gift_of_the_magi/` | Sample project: source text, Generation Request, chronicle, project configuration. Default fixture for the tests. |
| `the three musketeers/` | An EPUB source for manual runs (about 1.29 million characters, about 66 parts at the default batch size). Automated EPUB tests build a small EPUB inside the test instead. Only the EPUB is in the repository; the operator's project files and measurements next to it stay local. |

## What is in the repository

`.gitignore` treats this folder as a whitelist: every file here is ignored except the ones it lists (this readme, the four input files of `the_gift_of_the_magi/`, and the Musketeers EPUB). Manual runs write their output here (caches, chronicle, logs, ledger, progress and usage files, measurement folders), and git never sees it. The committed `chronicle.yaml` of the sample can still change after a run; that is expected.

To add a file to the repository, add a `!` line for it in `.gitignore`, or add it once with `git add -f`.
