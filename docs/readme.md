# docs

The project's reference documents: the specification, the design overview, and the operator guides. The user manual is the root [README.md](../README.md).

| File | Purpose |
| --- | --- |
| [requirements.md](requirements.md) | The specification. When the README and this file disagree, this file applies. |
| [design.md](design.md) | The design overview: principles, technology, layout, data flow, errors, secrets, decisions. It points to the folder readmes for the details of each code folder. |
| [design-data-flow.svg](design-data-flow.svg) | The data-flow diagram shown in `design.md` §1 and §8. |
| [bluesky_how.md](bluesky_how.md) | How to create a Bluesky account and its app password. |
| `project_template.yaml` | The documented `project.yaml` that the Project Manager copies into a new project (added in task A2). |

**`project_template.yaml`: do not edit it for one project.** It is copied as it is into every new project. Change it only for a change meant for every new project (a new setting, a better default, a clearer comment), and keep it valid: a test loads it with `load_project`.
