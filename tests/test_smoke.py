from importlib import import_module
import sys


def test_python_environment():
    assert sys.version_info[:2] == (3, 12)
    for module in ("pandas", "psycopg"):
        import_module(module)


def test_pipeline_modules():
    for module in ("extraction", "transformation", "loading", "config", "orchestration"):
        import_module(f"src.{module}")
