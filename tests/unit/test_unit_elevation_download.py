"""Elevation download unit tests."""

from unittest.mock import MagicMock, patch

import pytest
import requests
from requests.auth import HTTPBasicAuth

from lantmateriet.elevation_download import (
    DATA_ASSET,
    bbox_for_radius,
    download_elevation_tiles,
    download_tile,
    is_valid_geotiff,
    location_slug,
    make_basic_auth,
    validate_bbox,
)

TIFF_HEADER = b"II\x2a\x00"
HTTPS_URL = "https://lantmateriet.se/download/tile.tif"


def mock_response(
    chunks: list[bytes] | None = None,
    status_code: int | None = None,
) -> MagicMock:
    """Build a mocked streaming response.

    Args:
        chunks: chunks yielded by iter_content
        status_code: status code attached to a raised HTTP error

    Returns:
        mocked response
    """
    response = MagicMock()
    response.__enter__.return_value = response
    response.iter_content.return_value = chunks or [TIFF_HEADER + b"0" * 100]

    if status_code is not None:
        error_response = MagicMock()
        error_response.status_code = status_code
        response.raise_for_status.side_effect = requests.exceptions.HTTPError(
            response=error_response
        )

    return response


class TestUnitBboxForRadius:
    """Unit tests of bbox_for_radius."""

    def test_unit_bbox_for_radius(self):
        """Unit test of bbox_for_radius."""
        bbox = bbox_for_radius(10.0, 11.97, 57.71)

        assert bbox[0] < bbox[2]
        assert bbox[1] < bbox[3]
        assert (bbox[3] - bbox[1]) == pytest.approx(20.0 / 111.32)

    @pytest.mark.parametrize(
        "radius_km, longitude, latitude",
        [
            (0.0, 11.97, 57.71),
            (-1.0, 11.97, 57.71),
            (float("nan"), 11.97, 57.71),
            (10.0, 181.0, 57.71),
            (10.0, float("inf"), 57.71),
            (10.0, 11.97, 91.0),
            (10.0, 11.97, float("nan")),
            (10.0, 11.97, 90.0),
        ],
    )
    def test_unit_bbox_for_radius_invalid(self, radius_km, longitude, latitude):
        """Unit test of bbox_for_radius with invalid input."""
        with pytest.raises(ValueError):
            bbox_for_radius(radius_km, longitude, latitude)


class TestUnitLocationSlug:
    """Unit tests of location_slug."""

    @pytest.mark.parametrize(
        "name, expected_slug",
        [
            ("Göteborg", "goteborg"),
            ("Åre - By (1)", "are-by-1"),
            ("Stockholm", "stockholm"),
        ],
    )
    def test_unit_location_slug(self, name, expected_slug):
        """Unit test of location_slug."""
        assert location_slug(name) == expected_slug

    @pytest.mark.parametrize("name", ["", "---", "•"])
    def test_unit_location_slug_invalid(self, name):
        """Unit test of location_slug with invalid input."""
        with pytest.raises(ValueError):
            location_slug(name)


class TestUnitValidateBbox:
    """Unit tests of validate_bbox."""

    def test_unit_validate_bbox(self):
        """Unit test of validate_bbox."""
        validate_bbox((11.0, 57.0, 12.0, 58.0))

    @pytest.mark.parametrize(
        "bbox",
        [
            (12.0, 57.0, 11.0, 58.0),
            (-181.0, 57.0, 12.0, 58.0),
            (11.0, 57.0, 181.0, 58.0),
            (11.0, 58.0, 12.0, 57.0),
            (11.0, -91.0, 12.0, 58.0),
            (11.0, 57.0, 12.0, 91.0),
        ],
    )
    def test_unit_validate_bbox_invalid(self, bbox):
        """Unit test of validate_bbox with invalid input."""
        with pytest.raises(ValueError):
            validate_bbox(bbox)


class TestUnitMakeBasicAuth:
    """Unit tests of make_basic_auth."""

    def test_unit_make_basic_auth(self, monkeypatch):
        """Unit test of make_basic_auth."""
        monkeypatch.setenv("LANTMATERIET_USER", "user")
        monkeypatch.setenv("LANTMATERIET_PASSWORD", "pass")

        auth = make_basic_auth()

        assert isinstance(auth, HTTPBasicAuth)
        assert auth.username == "user"
        assert auth.password == "pass"  # noqa: S105

    @pytest.mark.parametrize(
        "username, password",
        [
            (None, "pass"),
            ("user", None),
            ("", "pass"),
            ("user", ""),
        ],
    )
    def test_unit_make_basic_auth_missing_credentials(self, monkeypatch, username, password):
        """Unit test of make_basic_auth with missing credentials."""
        monkeypatch.delenv("LANTMATERIET_USER", raising=False)
        monkeypatch.delenv("LANTMATERIET_PASSWORD", raising=False)

        if username is not None:
            monkeypatch.setenv("LANTMATERIET_USER", username)
        if password is not None:
            monkeypatch.setenv("LANTMATERIET_PASSWORD", password)

        with pytest.raises(ValueError):
            make_basic_auth()


class TestUnitIsValidGeotiff:
    """Unit tests of is_valid_geotiff."""

    @pytest.mark.parametrize(
        "content, expected_result",
        [
            (TIFF_HEADER + b"0" * 100, True),
            (b"MM\x00\x2a" + b"0" * 100, True),
            (b"not a tiff", False),
            (TIFF_HEADER, False),
        ],
    )
    def test_unit_is_valid_geotiff(self, tmp_path, content, expected_result):
        """Unit test of is_valid_geotiff."""
        path = tmp_path / "tile.tif"
        path.write_bytes(content)

        assert is_valid_geotiff(path) is expected_result

    def test_unit_is_valid_geotiff_missing_file(self, tmp_path):
        """Unit test of is_valid_geotiff with a missing file."""
        assert is_valid_geotiff(tmp_path / "missing.tif") is False


class TestUnitDownloadTile:
    """Unit tests of download_tile."""

    def test_unit_download_tile_existing_valid_file(self, tmp_path):
        """Unit test of download_tile with an existing valid file."""
        destination = tmp_path / "tile.tif"
        destination.write_bytes(TIFF_HEADER + b"0" * 100)

        with patch("lantmateriet.elevation_download.requests.get") as mock_get:
            path = download_tile(HTTPS_URL, tmp_path, HTTPBasicAuth("user", "pass"))

        assert path == destination
        mock_get.assert_not_called()

    def test_unit_download_tile_non_https(self, tmp_path):
        """Unit test of download_tile with a non-https href."""
        with pytest.raises(ValueError):
            download_tile(
                "http://lantmateriet.se/download/tile.tif", tmp_path, HTTPBasicAuth("u", "p")
            )

    def test_unit_download_tile(self, tmp_path):
        """Unit test of download_tile."""
        with patch(
            "lantmateriet.elevation_download.requests.get",
            return_value=mock_response(),
        ) as mock_get:
            path = download_tile(HTTPS_URL, tmp_path, HTTPBasicAuth("user", "pass"))

        assert path == tmp_path / "tile.tif"
        assert is_valid_geotiff(path)
        assert mock_get.call_args.kwargs["auth"] == HTTPBasicAuth("user", "pass")

    def test_unit_download_tile_no_auth_for_other_host(self, tmp_path):
        """Unit test of download_tile for a host outside Lantmäteriet."""
        with patch(
            "lantmateriet.elevation_download.requests.get",
            return_value=mock_response(),
        ) as mock_get:
            download_tile(
                "https://example.com/download/tile.tif", tmp_path, HTTPBasicAuth("u", "p")
            )

        assert mock_get.call_args.kwargs["auth"] is None

    def test_unit_download_tile_invalid_content(self, tmp_path):
        """Unit test of download_tile with content that is not a GeoTIFF."""
        with patch(
            "lantmateriet.elevation_download.requests.get",
            return_value=mock_response(chunks=[b"not a tiff"]),
        ):
            with pytest.raises(ValueError):
                download_tile(HTTPS_URL, tmp_path, HTTPBasicAuth("u", "p"))

        assert list(tmp_path.iterdir()) == []

    def test_unit_download_tile_unauthorised(self, tmp_path):
        """Unit test of download_tile with a 401 response."""
        with patch(
            "lantmateriet.elevation_download.requests.get",
            return_value=mock_response(status_code=401),
        ):
            with pytest.raises(RuntimeError, match="rejected the download"):
                download_tile(HTTPS_URL, tmp_path, HTTPBasicAuth("u", "p"))

        assert list(tmp_path.iterdir()) == []

    def test_unit_download_tile_http_error(self, tmp_path):
        """Unit test of download_tile with an http error response."""
        with patch(
            "lantmateriet.elevation_download.requests.get",
            return_value=mock_response(status_code=500),
        ):
            with pytest.raises(RuntimeError, match="Could not download"):
                download_tile(HTTPS_URL, tmp_path, HTTPBasicAuth("u", "p"))

        assert list(tmp_path.iterdir()) == []

    def test_unit_download_tile_connection_error(self, tmp_path):
        """Unit test of download_tile with a connection error."""
        with patch(
            "lantmateriet.elevation_download.requests.get",
            side_effect=requests.exceptions.ConnectionError("boom"),
        ):
            with pytest.raises(RuntimeError, match="Could not download"):
                download_tile(HTTPS_URL, tmp_path, HTTPBasicAuth("u", "p"))

        assert list(tmp_path.iterdir()) == []


class TestUnitDownloadElevationTiles:
    """Unit tests of download_elevation_tiles."""

    def test_unit_download_elevation_tiles_missing_area(self):
        """Unit test of download_elevation_tiles without an area."""
        with pytest.raises(ValueError):
            download_elevation_tiles(name="Göteborg", auth=HTTPBasicAuth("u", "p"))

    def test_unit_download_elevation_tiles_no_tiles(self, tmp_path):
        """Unit test of download_elevation_tiles with no tiles found."""
        with patch("lantmateriet.elevation_download.find_tiles", return_value=[]):
            result = download_elevation_tiles(
                name="Göteborg",
                center_lon=11.97,
                center_lat=57.71,
                output_dir=tmp_path,
                auth=HTTPBasicAuth("u", "p"),
            )

        assert result == []

    def test_unit_download_elevation_tiles(self, tmp_path):
        """Unit test of download_elevation_tiles."""
        item = MagicMock()
        item.id = "tile"
        item.assets = {DATA_ASSET: MagicMock(href=HTTPS_URL)}
        expected_path = tmp_path / "tile.tif"

        with (
            patch("lantmateriet.elevation_download.find_tiles", return_value=[item]) as mock_find,
            patch(
                "lantmateriet.elevation_download.download_tile",
                return_value=expected_path,
            ) as mock_download,
        ):
            result = download_elevation_tiles(
                name="Göteborg",
                center_lon=11.97,
                center_lat=57.71,
                output_dir=tmp_path,
                auth=HTTPBasicAuth("u", "p"),
            )

        assert result == [expected_path]
        assert mock_find.call_args.args[0] == bbox_for_radius(10.0, 11.97, 57.71)
        assert mock_download.call_args.args[0] == HTTPS_URL

    def test_unit_download_elevation_tiles_item_without_data_asset(self, tmp_path):
        """Unit test of download_elevation_tiles with an item without a data asset."""
        item = MagicMock()
        item.id = "tile"
        item.assets = {}

        with (
            patch("lantmateriet.elevation_download.find_tiles", return_value=[item]),
            patch("lantmateriet.elevation_download.download_tile") as mock_download,
        ):
            result = download_elevation_tiles(
                name="Göteborg",
                center_lon=11.97,
                center_lat=57.71,
                output_dir=tmp_path,
                auth=HTTPBasicAuth("u", "p"),
            )

        assert result == []
        mock_download.assert_not_called()

    def test_unit_download_elevation_tiles_requires_credentials(self, monkeypatch, tmp_path):
        """Unit test of download_elevation_tiles with missing credentials."""
        monkeypatch.delenv("LANTMATERIET_USER", raising=False)
        monkeypatch.delenv("LANTMATERIET_PASSWORD", raising=False)

        with pytest.raises(ValueError):
            download_elevation_tiles(
                name="Göteborg",
                center_lon=11.97,
                center_lat=57.71,
                output_dir=tmp_path,
            )
