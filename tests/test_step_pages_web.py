"""Step pages (polish pass, 2026-12-10): Welcome and "Something changed?" share one layout, so the situation pages get
the same heading, step label and card as Welcome instead of browser defaults."""
import pytest


@pytest.fixture
def client(tmp_path):
    from autoapply.config import Settings
    from autoapply.db import DB
    from web_client import client as make
    (tmp_path / "data").mkdir()
    s = Settings(root=tmp_path, profile={"first_name": "Alex"}, raw={"data_dir": str(tmp_path / "data")})
    return make(s, DB(tmp_path / "data" / "autoapply.db"))


@pytest.mark.parametrize("path", ["/situation", "/welcome?step=0"])
def test_step_layout_is_styled_once(client, path):
    html = client.get(path).text
    assert html.count(".wl-head{display") == 1
    assert html.count(".wl-card{background") == 1
