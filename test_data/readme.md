# test_data

Source material and sample projects used by the tests and by manual runs.

| Folder | Contents |
| --- | --- |
| `the_gift_of_the_magi/` | Sample project: source text, Generation Request, chronicle, project configuration, ledger. Default fixture for the tests. |
| `the three musketeers/` | An EPUB source for manual runs. Automated EPUB tests build a small EPUB inside the test instead. |

The files here are fixtures. Tests copy them to a temporary folder before use, so the originals are never changed by a test.
