from aimlab.config.schema import AppConfig
from aimlab.meta import collect_meta, git_sha, package_versions


def test_collect_meta_keys():
    m = collect_meta(AppConfig())
    for key in ("timestamp", "git_sha", "version", "config_hash", "config", "environment", "packages"):
        assert key in m
    assert len(m["config_hash"]) == 64


def test_package_versions_and_git():
    assert "aimlab" in package_versions()
    assert isinstance(git_sha(), str)
