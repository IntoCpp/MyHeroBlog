# Rule: line endings

Purpose: keep diffs small and reviewable. A file whose line endings flip between LF and CRLF shows every line as changed, which hides the real change.

## Requirements

1. **Keep a file's line endings.** An edit keeps the line endings the file already has in git. Never convert a whole file from LF to CRLF or back as a side effect of an edit.
2. **New files use LF.** Most files in this repository use LF. Create new text files with LF. Do not use tools that write CRLF by default on Windows (for example PowerShell `Set-Content`, `Out-File`, or `[IO.File]::WriteAllLines`). Use the editor's file tools, or write the text with `\n` explicitly.
3. **Check before reporting a change as done.** Compare `git diff --stat` with `git diff --stat --ignore-cr-at-eol`. If the counts differ, a file changed its line endings: restore the endings it has in `HEAD`, then check again. `git ls-files --eol <file>` shows the endings in the index (`i/`) and in the working tree (`w/`).
4. **A deliberate conversion is its own change.** If the line endings of a file must change, do it in a separate commit that changes nothing else, and only when the operator asks.

## Notes

- This rule uses no project-specific names so it can be copied to other projects unchanged.
