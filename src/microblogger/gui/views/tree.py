"""The project tree (design §17.6): a node per project (it opens the overview) with its status
dot, name and badge, and the children Configuration, Characters (the list, then one node each,
plus Add character), Chronicle, Cost and Logs. The selected node stays marked across refreshes."""

from nicegui import ui

from microblogger.gui import logs, status
from microblogger.gui.views.context import Manager
from microblogger.gui.views.dialogs import confirm

DOT_ICON = "circle"
CHECK_ICON = "check_circle"


def _node_id(index: int, view: str, sub: int = 0) -> str:
    return f"{index}|{view}|{sub}"


def nodes(manager: Manager) -> list[dict]:
    result = []
    for index, entry in enumerate(manager.state.projects):
        project_status = manager.status(entry)
        config = project_status.config
        title = config.story.title if config else entry.name
        badge = logs.count_new_problems(entry.path, entry.acknowledged)
        label = f"{title} [{badge}]" if badge else title
        runner = manager.runners.get(entry.path)
        if runner is not None and runner.busy:
            label += f" ({runner.state.activity}...)"
        characters = []
        if config is not None:
            for sub, character in enumerate(config.characters):
                missing = bool(
                    character.enabled
                    and any(
                        not project_status.credentials.get(name, True)
                        for name in (character.handle_env, character.app_password_env)
                    )
                )
                colour = "grey" if not character.enabled else ("red" if missing else "green")
                characters.append(
                    {
                        "id": _node_id(index, "character", sub),
                        "label": character.name + ("" if character.enabled else " (disabled)"),
                        "icon": DOT_ICON,
                        "iconColor": colour,
                    }
                )
            characters.append(
                {
                    "id": _node_id(index, "character", len(config.characters)),
                    "label": "+ Add character",
                    "tooltip": "Add a new character to this story",
                }
            )
        logs_label = f"Logs ({badge})" if badge else "Logs"
        result.append(
            {
                "id": _node_id(index, "overview"),
                "label": label,
                "icon": CHECK_ICON if project_status.state == status.COMPLETE else DOT_ICON,
                "iconColor": project_status.colour,
                "tooltip": f"{project_status.state}: {project_status.reason}",
                "children": [
                    {"id": _node_id(index, "config"), "label": "Configuration"},
                    {
                        "id": _node_id(index, "characters"),
                        "label": "Characters",
                        "children": characters,
                    },
                    {"id": _node_id(index, "chronicle"), "label": "Chronicle"},
                    {"id": _node_id(index, "cost"), "label": "Cost"},
                    {"id": _node_id(index, "logs"), "label": logs_label},
                ],
            }
        )
    return result


def selected_id(manager: Manager) -> str | None:
    """The node of the current selection, so the tree marks it after every rebuild."""
    selection = manager.selection
    for index, entry in enumerate(manager.state.projects):
        if entry.path == selection.path:
            sub = selection.index if selection.view == "character" else 0
            return _node_id(index, selection.view, sub)
    return None


def render(manager: Manager) -> None:
    items = nodes(manager)
    if not items:
        ui.label("No project yet. Use Add project.").classes("text-grey-7 p-2")
        return

    def keep_selection() -> None:
        tree.props["selected"] = selected_id(manager)
        tree.update()

    async def on_select(event) -> None:
        if not event.value:  # a click on the selected node unselects it: keep it marked
            keep_selection()
            return
        index, view, sub = event.value.split("|")
        entry = manager.state.projects[int(index)]
        if manager.dirty and not await confirm("Leave the form? Your changes are not saved."):
            keep_selection()
            return
        manager.select(entry.path, view, int(sub))

    tree = ui.tree(items, on_select=on_select).classes("w-full")
    tree.add_slot(
        "default-header",
        r"""
        <div class="row items-center no-wrap">
          <q-icon v-if="props.node.icon" :name="props.node.icon" :color="props.node.iconColor"
                  size="xs" class="q-mr-xs"/>
          <span>{{ props.node.label }}</span>
          <q-tooltip v-if="props.node.tooltip">{{ props.node.tooltip }}</q-tooltip>
        </div>
        """,
    )
    tree.expand([item["id"] for item in items])
    current = selected_id(manager)
    if current:
        tree.props["selected"] = current
