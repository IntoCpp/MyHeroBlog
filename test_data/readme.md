# test_data

Source material and sample projects for manual runs. The automated tests do not read this folder: they use their own copy in `tests/fixtures/`.

| Folder | Contents |
| --- | --- |
| `the_gift_of_the_magi/` | Sample project: source text, Generation Request, chronicle, project configuration, ledger. Default fixture for the tests. |
| `the three musketeers/` | An EPUB source for manual runs. Automated EPUB tests build a small EPUB inside the test instead. |

Manual runs write their output here (caches, chronicle, logs, ledger). Those files can differ from the committed versions, and that is expected.
