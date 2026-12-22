# Rule: project documentation

Purpose: keep a hierarchy of readme files so that anyone can browse the project from the root and get an overview of every folder.

## Requirements

1. **Every folder has its own readme.** Each folder contains a readme file that explains what the folder holds and what it is used for. The root folder uses `README.md` (uppercase, the GitHub convention). All other folders use `readme.md`.
2. **Overview with links to sub-folders.** When a folder has sub-folders, its readme gives an overview of them and links to each sub-folder's readme, which holds the details for that part.
3. **Test folders are an exception.** Folders that contain only test data or test code do not need their own readme. Only the main test folder has a readme with details.
4. **Code folders double as design documents.** If a folder contains code, its readme also serves as the design document for that folder: modules, responsibilities, and how they interact.
5. **The design stays in its own reference document after the initial coding phase.** Once the initial coding phase is complete, the main design document is kept as a separate file, at the root or in the documentation folder that the root `README.md` names, and becomes a reference document: it gives an overview of the design and references the readmes in the sub-folders. The root `README.md` has a short section titled "Design" that only points to it. This keeps the root readme small, so working on it does not mean reading the whole design.
6. **Root lists the sub-folders.** The root `README.md` lists every sub-folder with a one-line description and a link to that folder's readme.
7. **Maintenance.** After the initial coding phase, documentation is updated in the same change as the code it describes.

## Applying the rule

- When a folder is created, create its readme in the same change.
- When a sub-folder is added or removed, update the parent readme and, for the root, the folder list.
- When the behaviour or contract of a folder changes, update its readme in the same change.

## Notes

- This rule uses no project-specific names so it can be copied to other projects unchanged.
