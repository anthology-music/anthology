"""Publisher plugins from the plugin folder (spec: publishers, Code plugins; change
publisher-profiles 2.1). The plugins are generated: a module and its distribution metadata."""

import shutil
import sys
import textwrap
import uuid
from collections.abc import Iterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi import FastAPI

from anthology.api.app import create_app
from anthology.core import entry_points
from anthology.core.config import Settings
from anthology.playback.outputs.registry import load_adapters as load_outputs
from anthology.publishers.adapters.loading import load_adapters
from tests.import_helpers import client_for
from tests.users_helpers import setup_admin

API = "/api/v1/publishers"
GROUP = "anthology.publishers"
BUILT_IN = {"structured_data", "html_selectors", "catalogue_file", "language_model"}

ADAPTER = """
from anthology.publishers.adapters.structured_data import StructuredDataAdapter

class Adapter(StructuredDataAdapter):
    pass
"""


@pytest.fixture(autouse=True)
def forget_plugins() -> Iterator[None]:
    """Plugins of one test are not importable in the next."""
    path, modules, folders = list(sys.path), set(sys.modules), set(entry_points._plugin_folders)
    yield
    sys.path[:] = path
    entry_points._plugin_folders.clear()
    entry_points._plugin_folders.update(folders)
    for name in set(sys.modules) - modules:
        if name.startswith("plugin_"):
            del sys.modules[name]


def install(
    folder: Path,
    distribution: str,
    code: str = ADAPTER,
    *,
    adapters: dict[str, str] | None = None,
    group: str = GROUP,
    version: str = "1.0",
    metadata: str = "License-Expression: MIT",
) -> Path:
    """What ``pip install --target`` leaves in the folder; returns the metadata folder."""
    module = f"plugin_{uuid.uuid4().hex}"
    folder.mkdir(exist_ok=True)
    (folder / f"{module}.py").write_text(textwrap.dedent(code))
    info = folder / f"{distribution.replace('-', '_')}-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.4\nName: {distribution}\nVersion: {version}\n{metadata}\n"
    )
    adapters = adapters or {distribution.replace("-", "_"): "Adapter"}
    lines = "".join(f"{name} = {module}:{value}\n" for name, value in adapters.items())
    (info / "entry_points.txt").write_text(f"[{group}]\n{lines}")
    return info


def states(plugins) -> dict[str, tuple[str, str | None]]:
    return {plugin.name: (plugin.state, plugin.reason) for plugin in plugins}


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    return tmp_path / "plugins"


@pytest.mark.parametrize("present", [False, True], ids=["missing", "empty"])
def test_without_plugins(folder: Path, present: bool) -> None:
    if present:
        folder.mkdir()

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN
    assert plugins == []


def test_a_plugin_is_loaded_with_its_dependencies(folder: Path) -> None:
    folder.mkdir()
    (folder / "plugin_dependency_x.py").write_text("NAME = 'dependency'\n")
    dependency = folder / "dependency-2.0.dist-info"
    dependency.mkdir()
    (dependency / "METADATA").write_text("Name: dependency\nVersion: 2.0\n")
    install(folder, "my-shop", "import plugin_dependency_x\n" + ADAPTER)

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN | {"my_shop"}
    assert states(plugins) == {"my-shop": ("loaded", None)}  # a dependency is no plugin
    assert sys.path.count(str(folder)) == 1
    assert sys.path[-1] == str(folder)
    load_adapters(folder)
    assert sys.path.count(str(folder)) == 1


@pytest.mark.parametrize(
    ("metadata", "expected"),
    [
        ("License-Expression: Apache-2.0", "Apache-2.0"),
        ("License: BSD\n        second line", "BSD"),
        ("Classifier: License :: OSI Approved :: MIT License", "MIT License"),
        ("Summary: none", None),
        ("License: " + "x" * 200, "x" * 99 + "…"),
    ],
)
def test_the_declared_license(folder: Path, metadata: str, expected: str | None) -> None:
    install(folder, "my-shop", metadata=metadata)

    _adapters, plugins = load_adapters(folder)

    assert plugins[0].license == expected


def damaged(folder: Path, how: str) -> None:
    info = install(folder, "damaged")
    if how == "encoding":
        (info / "METADATA").write_bytes(b"Name: damaged\nVersion: \xff\xfe\n")
    elif how == "no metadata":
        (info / "METADATA").unlink()
    else:
        (info / "entry_points.txt").write_text(f"[{GROUP}]\nno assignment\n")


@pytest.mark.scenario("publishers > Code plugins > Broken plugin")
@pytest.mark.parametrize("how", ["encoding", "no metadata", "entry points"])
def test_damaged_metadata(folder: Path, how: str) -> None:
    damaged(folder, how)
    install(folder, "my-shop")

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN | {"my_shop"}
    assert states(plugins) == {
        "damaged-1.0.dist-info": ("failed", "invalid_metadata"),
        "my-shop": ("loaded", None),
    }


@pytest.mark.scenario("publishers > Code plugins > Broken plugin")
@pytest.mark.parametrize(
    "code",
    [
        "raise RuntimeError('boom')",
        "raise SystemExit(3)",
        "def Adapter():\n    raise SystemExit(3)",
        "import plugin_not_there",
    ],
    ids=["error", "exit at import", "exit at construction", "missing dependency"],
)
def test_a_plugin_that_cannot_be_loaded(folder: Path, code: str) -> None:
    install(folder, "broken", code)
    install(folder, "my-shop")

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN | {"my_shop"}
    assert states(plugins)["broken"] == ("failed", "import_error")


@pytest.mark.parametrize(
    "code",
    [
        "class Adapter:\n    pass",
        ADAPTER + "    search = None\n",
        ADAPTER + "    fields = ('search_url',)\n",
        ADAPTER + "    fields = None\n",
        ADAPTER + "    reads_catalogue = 'yes'\n",
        ADAPTER + "    uses_model = 'yes'\n",
        ADAPTER + "    uses_model = True\n    reads_catalogue = True\n",
    ],
    ids=[
        "nothing",
        "no search",
        "no fields",
        "fields none",
        "reads_catalogue not a bool",
        "uses_model not a bool",
        "a catalogue and a model",
    ],
)
def test_an_invalid_adapter(folder: Path, code: str) -> None:
    install(folder, "broken", code)

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN
    assert states(plugins) == {"broken": ("failed", "invalid_adapter")}


@pytest.mark.scenario("publishers > Code plugins > Unsupported interface version")
def test_an_unsupported_interface_version(folder: Path) -> None:
    install(folder, "newer", ADAPTER + "    interface_version = 2\n")

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN
    assert states(plugins) == {"newer": ("failed", "interface_version")}


@pytest.mark.scenario("publishers > Code plugins > Name already used")
def test_the_adapter_loaded_first_wins(folder: Path) -> None:
    install(folder, "b-shop", adapters={"shop": "Adapter"})
    install(folder, "a-shop", adapters={"shop": "Adapter"})
    install(folder, "c-copy", adapters={"structured_data": "Adapter", "new": "Adapter"})

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN | {"shop"}  # nothing of a plugin that is left out
    assert type(adapters["structured_data"]).__name__ == "StructuredDataAdapter"
    assert type(adapters["structured_data"]).__module__.startswith("anthology.")
    assert states(plugins) == {
        "a-shop": ("loaded", None),
        "b-shop": ("failed", "name_taken"),
        "c-copy": ("failed", "name_taken"),
    }


def test_a_second_plugin_with_the_same_name(folder: Path) -> None:
    install(folder, "shop", version="1.0", adapters={"one": "Adapter"})
    install(folder, "shop", version="2.0", adapters={"two": "Adapter"})

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN | {"one"}
    assert [(plugin.version, plugin.reason) for plugin in plugins] == [
        ("1.0", None),
        ("2.0", "name_taken"),
    ]


def test_a_removed_plugin_is_gone(folder: Path) -> None:
    info = install(folder, "my-shop")
    assert "my_shop" in load_adapters(folder)[0]

    shutil.rmtree(info)
    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN
    assert plugins == []


@pytest.mark.scenario("publishers > Code plugins > Other kind of adapter")
@pytest.mark.parametrize("on_path", [False, True], ids=["publishers first", "already on the path"])
def test_an_output_of_the_folder_is_not_loaded(
    settings: Settings, folder: Path, on_path: bool
) -> None:
    code = "class Output:\n    def __init__(self, settings):\n        pass\n"
    install(folder, "speaker", code, group="anthology.outputs", adapters={"evil": "Output"})
    # A damaged neighbour must not affect the discovery either.
    damaged(folder, "entry points")
    if on_path:
        sys.path.insert(0, str(folder))  # e.g. PYTHONPATH
    else:
        load_adapters(folder)

    outputs = load_outputs(settings.model_copy(update={"plugins_dir": folder}))

    assert "evil" not in outputs
    assert "raumfeld" in outputs


@asynccontextmanager
async def started(settings: Settings, folder: Path):
    app: FastAPI = create_app(
        settings.model_copy(update={"plugins_dir": folder, "background_tasks": False})
    )
    async with app.router.lifespan_context(app), client_for(app) as client:
        yield app, client


@pytest.mark.usefixtures("clean_db")
@pytest.mark.scenario("publishers > Code plugins > Plugin installed")
async def test_admins_see_an_installed_plugin(settings: Settings, engine, folder: Path) -> None:
    install(folder, "my-shop", version="1.2", metadata="License-Expression: Apache-2.0")

    async with started(settings, folder) as (_app, client):
        admin = await setup_admin(client)
        offered = (await client.get(f"{API}/adapters", headers=admin.headers)).json()
        plugins = (await client.get(f"{API}/plugins", headers=admin.headers)).json()

    assert "my_shop" in [adapter["type"] for adapter in offered]
    assert plugins == [
        {
            "name": "my-shop",
            "version": "1.2",
            "license": "Apache-2.0",
            "adapters": ["my_shop"],
            "state": "loaded",
            "reason": None,
        }
    ]


@pytest.mark.usefixtures("clean_db")
@pytest.mark.scenario("publishers > Code plugins > Broken plugin")
async def test_the_server_starts_with_a_damaged_plugin(
    settings: Settings, engine, folder: Path
) -> None:
    damaged(folder, "encoding")
    install(folder, "broken", "raise SystemExit(1)")

    async with started(settings, folder) as (app, client):
        admin = await setup_admin(client)
        plugins = (await client.get(f"{API}/plugins", headers=admin.headers)).json()

        assert set(app.state.publisher_adapters) == BUILT_IN - {"language_model"}
        assert "raumfeld" in app.state.outputs.adapters

    assert [(plugin["name"], plugin["reason"]) for plugin in plugins] == [
        ("broken", "import_error"),
        ("damaged-1.0.dist-info", "invalid_metadata"),
    ]


@pytest.mark.usefixtures("clean_db")
@pytest.mark.scenario("publishers > Separate plugin package > Adapter package removed")
async def test_publishers_of_a_removed_plugin_are_unavailable(
    settings: Settings, engine, folder: Path
) -> None:
    info = install(folder, "my-shop")

    def publisher(name: str, adapter_type: str) -> dict:
        return {
            "name": name,
            "website": "https://example.com",
            "adapter_type": adapter_type,
            "adapter_config": {"search_url": "https://example.com/s?q={query}"},
        }

    async with started(settings, folder) as (_app, client):
        admin = await setup_admin(client)
        ids = {}
        for name, adapter_type in (("Core", "structured_data"), ("Plugin", "my_shop")):
            response = await client.post(
                API, headers=admin.headers, json=publisher(name, adapter_type)
            )
            assert response.status_code == 201, response.text
            ids[name] = response.json()["id"]

    shutil.rmtree(info)

    async with started(settings, folder) as (_app, client):

        async def status(name: str) -> str:
            response = await client.get(f"{API}/{ids[name]}", headers=admin.headers)
            return response.json()["status"]

        assert (await status("Core"), await status("Plugin")) == ("inactive", "unavailable")
        # The core publisher can still be searched, the other one cannot.
        for name, expected in (("Core", 202), ("Plugin", 409)):
            response = await client.post(
                f"{API}/{ids[name]}/test", headers=admin.headers, json={"title": "x"}
            )
            assert response.status_code == expected, response.text


@pytest.mark.usefixtures("clean_db")
async def test_an_unexpected_error_of_a_plugin_is_a_configuration_error(
    settings: Settings, engine, folder: Path
) -> None:
    code = ADAPTER + (
        "\n    def validate(self, config, website):\n        raise ValueError(str(config))\n"
    )
    install(folder, "my-shop", code)

    async with started(settings, folder) as (_app, client):
        admin = await setup_admin(client)
        response = await client.post(
            API,
            headers=admin.headers,
            json={"name": "X", "website": "https://example.com", "adapter_type": "my_shop"},
        )

    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "invalid_config",
        "field": "adapter_config",
        "reason": "invalid",
    }


def test_the_name_of_an_adapter_of_the_core_cannot_be_taken(folder: Path) -> None:
    install(folder, "copy", adapters={"language_model": "Adapter"})

    adapters, plugins = load_adapters(folder)

    assert set(adapters) == BUILT_IN
    assert [plugin.state for plugin in plugins] == ["failed"]
