import json
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def openmeteo_json():
    return json.loads((FIX / "openmeteo_dhaka.json").read_text())


@pytest.fixture
def owm_json():
    return json.loads((FIX / "owm_forecast.json").read_text())
