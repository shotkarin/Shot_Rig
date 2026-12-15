"""Test adapters for module ownership and isolated source-level fixtures."""

import ast
import importlib
import importlib.util
from pathlib import Path
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "shotrig"


class SourceFixtureNames(ast.NodeTransformer):
    """Translate qualified addon names to the names used by small mock fixtures."""
    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name) and node.value.id.startswith("_m_"):
            return ast.copy_location(ast.Name(id=node.attr, ctx=node.ctx), node)
        return self.generic_visit(node)

    def visit_FunctionDef(self, node):
        # Assignments to shared state correspond to global variables in these
        # deliberately single-namespace mock fixtures.
        writes = {item.attr for stmt in node.body for item in ast.walk(stmt)
                  if isinstance(item, ast.Attribute) and isinstance(item.ctx, (ast.Store, ast.Del))
                  and isinstance(item.value, ast.Name) and item.value.id.startswith("_m_")}
        node = self.generic_visit(node)
        if writes:
            index = int(ast.get_docstring(node) is not None)
            node.body.insert(index, ast.copy_location(ast.Global(names=sorted(writes)), node.body[index]))
        return node


def source_tree():
    modules = []
    for file in sorted(PACKAGE.glob("*.py")):
        if file.name != "__init__.py":
            modules.extend(ast.parse(file.read_text(encoding="utf-8"), filename=str(file)).body)
    return ast.fix_missing_locations(SourceFixtureNames().visit(ast.Module(body=modules, type_ignores=[])))


class FixtureAddon(ModuleType):
    def __getattr__(self, name):
        owner = self._owners.get(name)
        if owner is not None:
            return getattr(owner, name)
        raise AttributeError(name)

    def __setattr__(self, name, value):
        owner = vars(self).get("_owners", {}).get(name)
        if owner is not None and name not in vars(self):
            setattr(owner, name, value)
        else:
            super().__setattr__(name, value)


def load_source_module(spec):
    """Load the real modular package under a fixture-specific name."""
    if Path(spec.origin).resolve() != PACKAGE / "__init__.py":
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    spec = importlib.util.spec_from_file_location(
        spec.name, PACKAGE / "__init__.py", submodule_search_locations=[str(PACKAGE)]
    )
    package = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = package
    spec.loader.exec_module(package)
    importlib.import_module(".registry", package.__name__)
    modules = [module for name, module in tuple(sys.modules.items()) if name.startswith(spec.name + ".")]
    owners = {}
    for module in modules:
        for name, value in vars(module).items():
            if not name.startswith("_"):
                owners.setdefault(name, module)
                if getattr(value, "__module__", None) == module.__name__:
                    owners[name] = module
    package.__class__ = FixtureAddon
    package._owners = owners
    return package
