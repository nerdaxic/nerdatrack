"""Config loading: candidate search, env var, and the Path('') regression."""

from pathlib import Path

from nerdatrack.config import Config


def test_no_config_anywhere_uses_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NERDATRACK_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))  # isolate ~/.config search
    cfg = Config.load()
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 39539
    assert cfg.keyboard_layout == "us-ansi"


def test_env_var_empty_string_does_not_open_cwd(tmp_path, monkeypatch):
    # Regression: Path("") is Path("."), which exists — the old code tried
    # to open the current directory as TOML (IsADirectoryError).
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NERDATRACK_CONFIG", "")
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = Config.load()  # must not raise
    assert cfg.port == 39539


def test_env_var_points_to_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "custom.toml"
    p.write_text('host = "10.0.0.5"\nport = 40000\n')
    monkeypatch.setenv("NERDATRACK_CONFIG", str(p))
    monkeypatch.setenv("HOME", str(tmp_path))
    cfg = Config.load()
    assert cfg.host == "10.0.0.5"
    assert cfg.port == 40000


def test_cwd_config_toml_wins_over_defaults(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NERDATRACK_CONFIG", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text('fps = 30\n')
    cfg = Config.load()
    assert cfg.fps == 30
    assert cfg.host == "127.0.0.1"  # untouched keys keep defaults


def test_explicit_path(tmp_path):
    p = tmp_path / "explicit.toml"
    p.write_text('mouse_enabled = false\n')
    cfg = Config.load(p)
    assert cfg.mouse_enabled is False


def test_partial_file_keeps_defaults_for_rest(tmp_path):
    p = tmp_path / "partial.toml"
    p.write_text('port = 1234\n')
    cfg = Config.load(p)
    assert cfg.port == 1234
    assert cfg.fps == 60


def test_numeric_string_key_overrides_become_int(tmp_path):
    p = tmp_path / "ovr.toml"
    # NOTE: TOML 1.0 forbids *quoted* keys inside inline tables, so the
    # override key must be a bare key (digits are a valid bare key).
    p.write_text('key_overrides = { 21 = "left_index" }\n')
    cfg = Config.load(p)
    assert cfg.key_overrides == {21: "left_index"}


def test_example_config_is_valid_toml():
    # Guards the documented examples: if someone writes TOML that tomllib
    # (TOML 1.0) rejects, this fails instead of the user hitting it at runtime.
    example = Path(__file__).resolve().parent.parent / "config.example.toml"
    cfg = Config.load(example)
    assert cfg.port == 39539
    assert cfg.keyboard_layout == "us-ansi"
    assert cfg.fps == 60
