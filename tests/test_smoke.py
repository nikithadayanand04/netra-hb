import importlib
from pathlib import Path

import pytest

PACKAGES = [
    "numpy", "pandas", "sklearn", "imblearn", "cv2", "skimage", "scipy", "matplotlib",
    "seaborn", "plotly", "streamlit", "streamlit_image_coordinates", "openpyxl", "xlrd",
    "joblib", "jupyter", "config", "netra", "netra.scratch",
]


@pytest.mark.parametrize("name", PACKAGES)
def test_import(name: str) -> None:
    importlib.import_module(name)


def test_config_paths() -> None:
    import config
    assert config.ROOT == Path(__file__).resolve().parents[1]
    assert config.DATA_DIR == config.ROOT / "data" / "cp_anemic" / "All Categories"
    assert config.METADATA_FILE.parent == config.DATA_DIR.parent
    assert config.OUT_DIR == config.ROOT / "outputs"
