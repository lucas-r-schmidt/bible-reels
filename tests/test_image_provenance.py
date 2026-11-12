import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.collector import backgrounds


def test_is_commercial_wikimedia_license():
    assert backgrounds.is_commercial_wikimedia_license("Public domain") is True
    assert backgrounds.is_commercial_wikimedia_license("CC0 1.0") is True
    assert backgrounds.is_commercial_wikimedia_license("CC BY 4.0") is True
    assert backgrounds.is_commercial_wikimedia_license("CC BY-SA 4.0") is True
    assert backgrounds.is_commercial_wikimedia_license("CC BY-NC 4.0") is False
    assert backgrounds.is_commercial_wikimedia_license("CC BY-ND 4.0") is False
    assert backgrounds.is_commercial_wikimedia_license("") is False


def test_pollinations_removed_from_backgrounds():
    assert not hasattr(backgrounds, "_try_generate_pollinations_flux")


def test_record_image_provenance(tmp_path: Path):
    prov_file = tmp_path / "PROVENANCE.jsonl"
    img_file = tmp_path / "bg_test.jpg"
    img_file.write_bytes(b"img")

    backgrounds.record_image_provenance(
        img_file,
        provider="pexels",
        source_url="https://pexels.com/photo/1",
        author="Maria",
        license_name="Pexels License",
        commercial_use=True,
        provenance_file=prov_file,
    )
    lines = prov_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["file"] == "bg_test.jpg"
    assert row["provider"] == "pexels"
    assert row["commercial_use"] is True


def test_wikimedia_skips_non_commercial_and_records_provenance(tmp_path: Path):
    api_resp = MagicMock(status_code=200)
    api_resp.json.return_value = {
        "query": {
            "pages": {
                "1": {
                    "imageinfo": [{
                        "url": "https://upload.wikimedia.org/nc.jpg",
                        "width": 1200,
                        "height": 1600,
                        "extmetadata": {"LicenseShortName": {"value": "CC BY-NC 4.0"}, "Artist": {"value": "NC Author"}},
                    }]
                },
                "2": {
                    "imageinfo": [{
                        "url": "https://upload.wikimedia.org/pd.jpg",
                        "width": 1200,
                        "height": 1600,
                        "extmetadata": {"LicenseShortName": {"value": "Public domain"}, "Artist": {"value": "<b>Caravaggio</b>"}},
                    }]
                },
            }
        }
    }
    img_resp = MagicMock(status_code=200, content=b"x" * 25000)
    prov_file = tmp_path / "PROVENANCE.jsonl"
    out_file = tmp_path / "bg_pd.jpg"

    def fake_get(url, **kwargs):
        if "commons.wikimedia.org/w/api.php" in url:
            return api_resp
        return img_resp

    with (
        patch("src.collector.backgrounds.PROVENANCE_FILE", prov_file),
        patch("src.collector.backgrounds.requests.get", side_effect=fake_get) as m_get,
    ):
        res = backgrounds._try_fetch_wikimedia_sacred_art("sacred light", "Salmos 23", out_file)
        assert res == out_file
        assert m_get.call_count == 2  # API + pd.jpg (não baixou nc.jpg)
        row = json.loads(prov_file.read_text(encoding="utf-8").strip())
        assert row["author"] == "Caravaggio"
        assert row["license"] == "Public domain"
