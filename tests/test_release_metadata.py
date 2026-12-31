from __future__ import annotations

import json
import tomllib
from pathlib import Path

from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship.cli.ui import __version__
from hermes_project_stewardship.persistence.store import Store


ROOT = Path(__file__).resolve().parents[1]


def test_active_release_metadata_is_coherent(tmp_path):
    version = "0.6.0"
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["version"] == version
    assert __version__ == version
    manifest = json.loads(
        (ROOT / "hermes_dockyard_plugin/dashboard/manifest.json").read_text(
            encoding="utf-8"))
    package = json.loads(
        (ROOT / "hermes_dockyard_plugin/dashboard/package.json").read_text(
            encoding="utf-8"))
    package_lock = json.loads(
        (ROOT / "hermes_dockyard_plugin/dashboard/package-lock.json").read_text(
            encoding="utf-8"))
    plugin_text = (ROOT / "plugin.yaml").read_text(encoding="utf-8")
    assert manifest["version"] == version
    assert package["version"] == version
    assert package_lock["version"] == version
    assert package_lock["packages"][""]["version"] == version
    assert f"version: {version}" in plugin_text
    store = Store(tmp_path / "version.db")
    app = create_app(store)
    assert app.version == version
    store.close()
    assert version in (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"[{version}]" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")


def test_installing_never_asks_for_the_token_of_a_backend_on_its_own():
    """Hermes asks for everything under requires_env at install; hardly anybody runs the HTTP API on its own."""
    manifest = (ROOT / "plugin.yaml").read_text(encoding="utf-8")
    assert "requires_env" not in manifest
    declared = manifest[manifest.index("optional_env:"):manifest.index("python_dependencies:")]
    assert "- name: STEWARD_RPC_TOKEN" in declared and "secret: true" in declared


def test_vanilla_plugin_distribution_layout_exists():
    assert (ROOT / "__init__.py").is_file()
    assert (ROOT / "dashboard/manifest.json").is_file()
    assert (ROOT / "dashboard/plugin_api.py").is_file()
    assert (ROOT / "dashboard/dist/index.js").is_file()
    assert (ROOT / "desktop/plugin.js").is_file()


def test_runtime_dependencies_are_declared():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    plugin_deps = project["project"]["optional-dependencies"]["plugin"]
    assert any(dep.startswith("httpx2") for dep in plugin_deps)
    assert any(dep.startswith("fastapi") for dep in plugin_deps)


def test_no_requirement_pins_an_exact_version():
    """Issue #5: Hermes admits a plugin by locking its own pinned dependencies together
    with the plugin's dependencies and EVERY extra, dev tooling included (one uv
    workspace, `uv lock`). An exact pin anywhere here therefore stops the plugin being
    enabled as soon as Hermes pins another version (ty==0.0.21 vs Hermes' ty==0.0.82).
    Our own CI stays reproducible through uv.lock, not through pins in pyproject.toml.
    """
    from packaging.requirements import Requirement

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    groups = {"dependencies": project.get("dependencies", []),
              **project.get("optional-dependencies", {})}
    exact = [
        f"{group}: {spec}"
        for group, specs in groups.items()
        for spec in specs
        if any(s.operator == "===" or (s.operator == "==" and not s.version.endswith(".*"))
               for s in Requirement(spec).specifier)
    ]
    assert exact == [], f"exact pins stop Hermes admitting the plugin (#5): {exact}"


def test_verify_bootstrap_installs_the_host_side_yaml_libraries():
    """R-GATE (3b). The native tests import a Hermes source tree that is not
    installed, so the test venv needs the packages that tree imports. The
    minimum supported Hermes imports `yaml` (pyyaml); newer supported revisions
    also import `ruamel.yaml` (their hermes_yaml.py), and without it those tests
    error. `hermes verify` must therefore install both, or the release gate
    only passes where someone installed them by hand."""
    recipe = json.loads((ROOT / ".hermes" / "environment.json").read_text(encoding="utf-8"))
    installed = {
        token
        for command in recipe["bootstrap"]
        if command.startswith("uv pip install ")
        for token in command.split()[3:]
        if not token.startswith("-") and token != ".venv/bin/python"
    }
    assert {"pyyaml", "ruamel.yaml"} <= installed, installed


def test_the_python_floor_is_one_number_everywhere():
    """Hermes itself needs Python 3.11, and 3.10 went out of support in October
    2026 with no patched filelock release, so 3.11 is the floor. The package
    metadata, the CI matrix and the public docs must all say so."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["requires-python"] == ">=3.11"
    versions = [c.rsplit(" ", 1)[-1] for c in project["classifiers"]
                if c.startswith("Programming Language :: Python :: 3.")]
    assert versions[0] == "3.11"
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    [matrix] = [line for line in workflow.splitlines() if line.strip().startswith("python: [")]
    assert json.loads(matrix.split(":", 1)[1])[0] == "3.11"
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Python 3.11+" in readme and "Python 3.11 or later" in readme
    assert "3.10" not in readme
    assert "3.10" not in (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")


def test_audit_tool_constraints_are_secure_on_each_supported_python():
    """The audit tooling must not admit a release with a known advisory."""
    from packaging.markers import default_environment
    from packaging.requirements import Requirement
    from packaging.version import Version

    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = [Requirement(dep) for dep in project["project"]["optional-dependencies"]["dev"]]
    for python in ("3.11", "3.12", "3.14"):
        environment = {**default_environment(), "python_version": python,
                       "python_full_version": python + ".0"}
        active = [dep for dep in requirements
                  if dep.marker is None or dep.marker.evaluate(environment)]
        locking = [dep for dep in active if dep.name == "filelock"]
        certificates = [dep for dep in active if dep.name == "certifi"]
        assert len(locking) == len(certificates) == 1, python
        assert Version("4.3.0") in locking[0].specifier, python
        for vulnerable in ("3.20.3", "4.2.1", "4.2.4", "4.2.12"):
            assert Version(vulnerable) not in locking[0].specifier, (python, vulnerable)
        assert Version("2026.10.19") in certificates[0].specifier
        assert Version("2026.7.22") not in certificates[0].specifier
        msgpacks = [dep for dep in active if dep.name == "msgpack"]
        assert len(msgpacks) == 1, python
        assert Version("1.2.3") in msgpacks[0].specifier, python
        assert Version("1.2.2") not in msgpacks[0].specifier, python


def test_the_dependency_audit_has_no_exceptions():
    """CI and the local mirror run the same plain audit: no advisory is ignored
    on any Python version, so a new one always turns the check red."""
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    local = (ROOT / "scripts" / "local-ci.sh").read_text(encoding="utf-8")
    for text in (workflow, local):
        assert text.count("-m pip_audit") == 1
        assert "--ignore-vuln" not in text
    assert not (ROOT / "scripts" / "audit_python.py").exists()
