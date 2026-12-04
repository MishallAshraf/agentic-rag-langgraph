"""The repository's layout rules, checked on every run (docs/architecture.md).

    python -m unittest tests.test_boundaries -v

- Arrows point one way: camillo/ may import engine/, never the other way round, and nothing
  shipped imports the lab bench (dev/), the benchmarks (bench/), the evals or the tests.
- Files are named by role: no build-order names like step7_agent.py inside engine/ or camillo/.
- The engine's top level holds only its config and model setup; everything else lives in a folder.

Reads the source with ast, so no module is imported and no database is needed.
"""

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# folder -> top-level packages it must never import
FORBIDDEN = {
    "engine": {"camillo", "dev", "bench", "evals", "tests", "scripts"},
    "camillo": {"dev", "tests", "scripts"},
}
ENGINE_TOP_LEVEL = {"__init__.py", "bot_config.py", "llm.py"}


def imports(path: Path) -> set[str]:
    """The top-level package of every module a file imports."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def python_files(folder: str):
    return [p for p in (ROOT / folder).rglob("*.py") if "__pycache__" not in p.parts]


class Boundaries(unittest.TestCase):
    def test_imports_point_one_way(self):
        for folder, banned in FORBIDDEN.items():
            for path in python_files(folder):
                with self.subTest(file=str(path.relative_to(ROOT))):
                    self.assertFalse(imports(path) & banned, f"{path.relative_to(ROOT)} imports {imports(path) & banned}")

    def test_the_check_catches_a_bad_import(self):
        planted = ROOT / "data" / "test_boundaries_planted.py"
        planted.parent.mkdir(exist_ok=True)
        try:
            planted.write_text("from camillo.textbook import Block\nimport engine.llm\n", encoding="utf-8")
            self.assertEqual(imports(planted), {"camillo", "engine"})
        finally:
            planted.unlink()

    def test_no_build_order_file_names(self):
        for folder in ("engine", "camillo"):
            for path in python_files(folder):
                with self.subTest(file=str(path.relative_to(ROOT))):
                    self.assertFalse(path.stem.startswith("step"), "name files by role, not by the step that built them")

    def test_the_engine_top_level_stays_small(self):
        files = {p.name for p in (ROOT / "engine").iterdir() if p.is_file()}
        self.assertEqual(files, ENGINE_TOP_LEVEL)


if __name__ == "__main__":
    unittest.main()
