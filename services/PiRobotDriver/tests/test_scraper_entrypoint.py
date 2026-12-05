"""El entry point suelto `python -m agent.serial_scraper` arma el nodo con el catálogo."""

import contextlib
import runpy

import pytest
import rclpy

pytestmark = pytest.mark.skipif(not getattr(rclpy, "__stub__", False), reason="usa los stubs de rclpy del host")

import agent.serial_scraper as serial_scraper_pkg  # noqa: E402


class FakeScraper:
    created: list[dict] = []

    def __init__(self, **kwargs) -> None:
        FakeScraper.created.append(kwargs)

    def __enter__(self):
        return self

    def __exit__(self, *_exc) -> bool:
        return False


@pytest.fixture
def entrypoint(monkeypatch):
    FakeScraper.created.clear()
    monkeypatch.setattr(serial_scraper_pkg, "SerialScraper", FakeScraper)
    monkeypatch.setattr(rclpy, "init", lambda args=None: contextlib.nullcontext(), raising=False)
    monkeypatch.setattr(rclpy, "spin", lambda _node: None, raising=False)
    return lambda: runpy.run_module("agent.serial_scraper", run_name="__main__")


def test_standalone_entrypoint_passes_the_catalog(entrypoint, monkeypatch):
    monkeypatch.setenv("ROBOTS_FILE", "robots.toml")
    entrypoint()
    assert set(FakeScraper.created[0]["catalog"]) == {"MRUV1"}


def test_standalone_entrypoint_exits_on_invalid_catalog(entrypoint, monkeypatch, tmp_path):
    monkeypatch.setenv("ROBOTS_FILE", str(tmp_path / "no.toml"))
    with pytest.raises(SystemExit, match="robots.toml inválido"):
        entrypoint()
    assert FakeScraper.created == []
