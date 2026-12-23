"""Every browser module that a bundled browser module imports is in the Mac app's resource list, so a package starts."""

###############
# Imports and constants
###############

import ast
import json
import os
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import check_bundle, play, roster_store
else:
    import check_bundle
    import play
    import roster_store

ROOT = Path(__file__).resolve().parents[1]
BROWSER = ROOT / 'browser'
CONFIG = ROOT / 'app' / 'src-tauri' / 'tauri.conf.json'


###############
# Imports read from source
###############


def bundled(resources: dict[str, str]) -> set[str]:
    """Browser module names the resource list copies into the app."""
    return {Path(target).stem for target in resources.values()
            if target.startswith('browser/') and target.endswith('.py')}


def runtime_nodes(tree: ast.Module) -> list[ast.AST]:
    """Every node of a module except those under `if TYPE_CHECKING:`, which never run."""
    skipped = {id(n) for node in ast.walk(tree) if isinstance(node, ast.If)
               and isinstance(node.test, ast.Name) and node.test.id == 'TYPE_CHECKING'
               for child in node.body for n in ast.walk(child)}
    return [node for node in ast.walk(tree) if id(node) not in skipped]


def imported(path: Path) -> set[str]:
    """Sibling browser modules a file imports at run time, including importlib.import_module by name."""
    names: set[str] = set()
    for node in runtime_nodes(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module.split('.')[0])
        elif isinstance(node, ast.ImportFrom):
            names.update(alias.name for alias in node.names)  # from . import a, b
        elif isinstance(node, ast.Call) and getattr(node.func, 'attr', getattr(node.func, 'id', '')) == 'import_module':
            names.update(part.value.rsplit('.', 1)[-1] for arg in node.args for part in ast.walk(arg)
                         if isinstance(part, ast.Constant) and isinstance(part.value, str))
    return {name for name in names if (BROWSER / f'{name}.py').is_file()}


def missing(resources: dict[str, str]) -> list[str]:
    """Browser modules imported by bundled ones but not bundled themselves."""
    present = bundled(resources)
    needed = set().union(*(imported(BROWSER / f'{name}.py') for name in present))
    return sorted(f'browser/{name}.py' for name in needed - present)


###############
# Cases
###############


def test_every_imported_module_is_bundled() -> None:
    """The shipped list covers every browser module the bundled code imports."""
    resources = json.loads(CONFIG.read_text())['bundle']['resources']
    assert missing(resources) == [], f'add to {CONFIG.name} bundle.resources: {missing(resources)}'


def test_a_dropped_module_is_caught() -> None:
    """Taking ai_worker.py out of the list is reported, as it would have been before 79dd8b5."""
    resources = {k: v for k, v in json.loads(CONFIG.read_text())['bundle']['resources'].items()
                 if v != 'browser/ai_worker.py'}
    assert missing(resources) == ['browser/ai_worker.py'], missing(resources)


def test_named_imports_are_seen() -> None:
    """A module loaded by importlib.import_module is counted like a plain import."""
    assert 'payments' in imported(BROWSER / 'host_store.py')


def test_the_rust_server_is_built_and_bundled() -> None:
    """The app's build makes the server of the level Admiral, and the bundle takes the file that build and the checker name."""
    config = json.loads(CONFIG.read_text())
    script = config['build']['beforeBuildCommand'].split()[0]
    assert os.access(CONFIG.parent.parent / script, os.X_OK), script        # Tauri runs it from the folder of package.json
    files = config['bundle']['macOS']['files']
    assert (CONFIG.parent / files['MacOS/grandline-engine']).resolve() == check_bundle.ADMIRAL.resolve()
    assert 'dist/grandline-engine' in (ROOT / 'tools' / 'build_admiral.sh').read_text()
    with patch.object(roster_store, 'ROOT', Path('/Apps/Grandline.app/Contents/Resources')), patch.object(Path, 'is_file', lambda _: True):
        assert play.admiral_server() == Path('/Apps/Grandline.app/Contents/MacOS/grandline-engine')


def test_release_versions_match() -> None:
    """The app, executable, Python project, desktop host and locked manifests must agree."""
    version = json.loads(CONFIG.read_text())['version']
    app = CONFIG.parent.parent
    assert json.loads((app / 'package.json').read_text())['version'] == version
    npm = json.loads((app / 'package-lock.json').read_text())
    assert npm['version'] == npm['packages']['']['version'] == version
    assert tomllib.loads((CONFIG.parent / 'Cargo.toml').read_text())['package']['version'] == version
    assert tomllib.loads((ROOT / 'pyproject.toml').read_text())['project']['version'] == version
    for lock in (CONFIG.parent / 'Cargo.lock', ROOT / 'uv.lock'):
        versions = [p['version'] for p in tomllib.loads(lock.read_text())['package'] if p['name'] == 'grandline']
        assert versions == [version], lock
    code = ast.parse((BROWSER / 'desktop.py').read_text())
    hosts = [ast.literal_eval(node.value) for node in code.body if isinstance(node, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == 'VERSION' for t in node.targets)]
    assert hosts == [version]


CASES = [test_the_rust_server_is_built_and_bundled, test_release_versions_match, test_every_imported_module_is_bundled, test_a_dropped_module_is_caught, test_named_imports_are_seen]


def load_tests(loader: unittest.TestLoader, tests: unittest.TestSuite, pattern: str | None) -> unittest.TestSuite:
    """Run the cases above as unittest function cases."""
    return unittest.TestSuite(map(unittest.FunctionTestCase, CASES))
