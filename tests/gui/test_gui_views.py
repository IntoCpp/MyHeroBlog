"""A few view flows with NiceGUI's simulated user (no browser, no subprocess)."""

import asyncio
from pathlib import Path

import pytest
from gui_data import anyio_backend  # noqa: F401 - fixture
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from microblogger.gui import app
from microblogger.gui.runner import ToolResult
from microblogger.gui.views.context import Manager


class NoSpawn:
    def __init__(self) -> None:
        self.calls = []

    async def __call__(self, args, started) -> ToolResult:
        self.calls.append(list(args))
        return ToolResult(0, ["ok"])


def _manager(tmp_path: Path) -> Manager:
    spawn = NoSpawn()
    manager = Manager(tmp_path, state_path=tmp_path / "projects.yaml", spawn_factory=lambda: spawn)
    manager.spawn = spawn
    return manager


@pytest.mark.anyio
async def test_empty_app_and_overview(tmp_path: Path, project_dir: Path) -> None:
    """The page starts empty; an added project shows its overview.

    Expected: Title, Dry run and the running count; the state file is saved.
    If it fails: app.build_root / add_folder, views/overview.py.
    """
    manager = _manager(tmp_path)
    async with user_simulation(root=app.build_root(manager)) as user:
        await user.open("/")
        await user.should_see("No project yet")
        app.add_folder(manager, project_dir)
        await user.should_see("THE GIFT OF THE MAGI")
        await user.should_see("Dry run")
        await user.should_see("Running: 0")
    assert manager.state.projects[0].name == "The Gift of the Magi"
    assert (tmp_path / "projects.yaml").is_file()


@pytest.mark.anyio
async def test_folder_without_project_offers_template(tmp_path: Path) -> None:
    """Create project.yaml from template copies the template.

    Expected: The file is the template; the status moves on to the missing source.
    If it fails: views/overview.py _offers.
    """
    folder = tmp_path / "new"
    folder.mkdir()
    manager = _manager(tmp_path)
    async with user_simulation(root=app.build_root(manager)) as user:
        await user.open("/")
        app.add_folder(manager, folder)
        await user.should_see("Create project.yaml from template")
        user.find("Create project.yaml from template").click()
        await user.should_see("source file not found")
    assert (folder / "project.yaml").read_text(encoding="utf-8").startswith("# project.yaml")


@pytest.mark.anyio
async def test_configuration_form_saves(tmp_path: Path, project_dir: Path) -> None:
    """The configuration form saves an edited title.

    Expected: The new title is in project.yaml.
    If it fails: views/config_form.py save.
    """
    manager = _manager(tmp_path)
    async with user_simulation(root=app.build_root(manager)) as user:
        await user.open("/")
        app.add_folder(manager, project_dir)
        manager.select(manager.state.projects[0].path, "config")
        await user.should_see("Configuration")
        user.find("Title").type(" (edited)")
        user.find("Save").click()
        await user.should_see("Saved")
    assert 'title: "The Gift of the Magi (edited)"' in (project_dir / "project.yaml").read_text(
        encoding="utf-8"
    )


@pytest.mark.anyio
async def test_run_refused_in_dry_run_and_logs_view(tmp_path: Path, project_dir: Path) -> None:
    """No Run in a dry run; opening the logs shows them and acknowledges them.

    Expected: No Run button; the warning is shown; the position is stored.
    If it fails: views/overview.py, views/logs.py.
    """
    (project_dir / "blogger.log").write_text(
        "2026-12-10 08:00:00,000 WARNING something odd\n", encoding="utf-8"
    )
    manager = _manager(tmp_path)
    async with user_simulation(root=app.build_root(manager)) as user:
        await user.open("/")
        app.add_folder(manager, project_dir)
        await user.should_see("1 new warning(s)")
        labels = [b.text for b in user.find(ui.button).elements]
        assert "Run" not in labels and "Publish now" in labels  # no Run in a dry run (GUI-15)
        manager.select(manager.state.projects[0].path, "logs")
        await user.should_see("something odd")
    assert manager.state.projects[0].acknowledged["blogger.log"] > 0


@pytest.mark.anyio
async def test_tree_click_shows_view(tmp_path: Path, project_dir: Path) -> None:
    """Selecting a node in the tree shows its view in the right pane.

    Expected: the chronicle view, with its Open chronicle button.
    If it fails: views/tree.py on_select, Manager.select and the page's refresh hooks (app.py).
    """
    manager = _manager(tmp_path)
    manager.state.add(project_dir, "Gift")
    async with user_simulation(root=app.build_root(manager)) as user:
        await user.open("/")
        user.find(ui.tree).trigger("update:selected", "0|chronicle|0")
        await user.should_see("Open chronicle")
    assert manager.selection.view == "chronicle"


@pytest.mark.anyio
async def test_tree_click_with_two_pages_open(tmp_path: Path, project_dir: Path) -> None:
    """With two browser tabs open, a click in the first tab still updates the first tab.

    Expected: the first tab shows the chronicle view.
    If it fails: the refresh hooks must be kept per page (views/context.py Manager.pages).
    """
    import httpx2
    from nicegui import core
    from nicegui.testing.user import User

    manager = _manager(tmp_path)
    manager.state.add(project_dir, "Gift")
    async with user_simulation(root=app.build_root(manager)) as first:
        await first.open("/")
        second = User(httpx2.AsyncClient(transport=httpx2.ASGITransport(core.app),
                                         base_url="http://test"))
        await second.open("/")
        first.find(ui.tree).trigger("update:selected", "0|chronicle|0")
        await first.should_see("Open chronicle")
        await second.should_see("Open chronicle")


@pytest.mark.anyio
async def test_tree_has_no_overview_child_and_keeps_selection(
    tmp_path: Path, project_dir: Path
) -> None:
    """The project node opens the overview; the selected node stays marked after a refresh; the
    Characters node opens the characters list.

    Expected: no Overview child; the tree's selected prop follows the selection.
    If it fails: views/tree.py nodes / selected_id / render, views/characters.py.
    """
    from microblogger.gui.views import tree

    manager = _manager(tmp_path)
    manager.state.add(project_dir, "Gift")
    labels = [child["label"] for child in tree.nodes(manager)[0]["children"]]
    assert "Overview" not in labels and labels[0] == "Configuration"
    async with user_simulation(root=app.build_root(manager)) as user:
        await user.open("/")
        user.find(ui.tree).trigger("update:selected", "0|characters|0")
        await user.should_see("Add character")
        await user.should_see("Enabled")
        manager.refresh_tree()
        assert user.find(ui.tree).elements.pop().props["selected"] == "0|characters|0"
    assert manager.selection.view == "characters"


@pytest.mark.anyio
async def test_dialog_survives_the_periodic_refresh(tmp_path: Path, project_dir: Path) -> None:
    """A dialog opened from the overview stays open when the view and the tree are refreshed.

    Expected: the overview's button is rebuilt, the Restart story dialog is kept.
    If it fails: views/dialogs.py page_dialog (dialogs must live in the page layout).
    """
    manager = _manager(tmp_path)
    manager.state.add(project_dir, "Gift")
    async with user_simulation(root=app.build_root(manager)) as user:
        await user.open("/")
        manager.select(manager.state.projects[0].path)
        await user.should_see("Restart story...")
        button = user.find("Restart story...").elements.pop()
        user.find("Restart story...").click()
        await user.should_see("Set a new origin")
        dialog = user.find(ui.dialog).elements.pop()
        manager.refresh()
        manager.refresh_tree()
        await asyncio.sleep(0.2)  # the refresh runs on the event loop
        assert button.is_deleted and not dialog.is_deleted
        await user.should_see("Set a new origin")
