"""Elevation download integration tests."""

from lantmateriet.elevation_download import (
    DATA_ASSET,
    bbox_for_radius,
    find_tiles,
    validate_bbox,
)


class TestIntegrationElevationDownload:
    """Integration tests for Lantmäteriet elevation download."""

    def test_integration_find_tiles(self):
        """Integration test for find_tiles."""
        bbox = bbox_for_radius(2.0, 11.97, 57.71)
        validate_bbox(bbox)

        items = find_tiles(bbox)

        assert len(items) > 0
        assert DATA_ASSET in items[0].assets
        assert items[0].assets[DATA_ASSET].href.startswith("https://")
