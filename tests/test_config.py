from pathlib import Path

from desktopc.config import Config


def test_save_and_load_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    config = Config()
    config.gestures.number_hold_ms = 123
    config.gestures.mirror_x = False
    config.camera.fps = 15
    config.save(path)

    loaded = Config.load(path)

    assert loaded.gestures.number_hold_ms == 123
    assert loaded.gestures.mirror_x is False
    assert loaded.camera.fps == 15
    assert not path.with_name(path.name + ".tmp").exists()


def test_missing_file_returns_defaults(tmp_path: Path) -> None:
    config = Config.load(tmp_path / "absent.json")

    assert config.gestures.number_hold_ms == 650
