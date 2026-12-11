from pathlib import Path

from src.scan import environment_ignores


def test_environment_ignores_only_cover_non_standard_names():
    target = Path("/repo/mono")
    envs = [target / ".venv", target / "service-a" / "env", target / "web" / "node_modules",
            Path("/elsewhere/env")]
    assert environment_ignores(target, envs) == ["mono/service-a/env", "mono/service-a/env/*"]
