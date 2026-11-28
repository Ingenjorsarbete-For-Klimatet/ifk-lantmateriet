"""Elevation download module.

Download elevation tiles from Lantmäteriet's height STAC API.
"""

import math
import os
import re
import unicodedata
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

import requests
from pystac import Item
from pystac_client import Client
from requests.auth import HTTPBasicAuth

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STAC_URL = "https://api.lantmateriet.se/stac-hojd/v1/"
COLLECTION = "dtm-cog"
DEFAULT_OUTPUT_ROOT = PROJECT_ROOT / "data" / "elevation"
REQUEST_TIMEOUT_SECONDS = 200
DOWNLOAD_CHUNK_SIZE = 1024 * 1024
DATA_ASSET = "data"
TIFF_MAGIC_BYTES = (b"II\x2a\x00", b"MM\x00\x2a")


def bbox_for_radius(
    radius_km: float, longitude: float, latitude: float
) -> tuple[float, float, float, float]:
    """Return an approximate WGS84 bounding box around a coordinate.

    Args:
        radius_km: search radius in kilometres, must be greater than zero
        longitude: center longitude in degrees
        latitude: center latitude in degrees

    Returns:
        bounding box as (min_lon, min_lat, max_lon, max_lat)

    Raises:
        ValueError
    """
    if not math.isfinite(radius_km) or radius_km <= 0:
        raise ValueError("The search radius must be greater than zero.")
    if not math.isfinite(longitude) or not -180 <= longitude <= 180:
        raise ValueError("Center longitude must be between -180 and 180 degrees.")
    if not math.isfinite(latitude) or not -90 <= latitude <= 90:
        raise ValueError("Center latitude must be between -90 and 90 degrees.")

    lat_delta = radius_km / 111.32
    longitude_scale = 111.32 * math.cos(math.radians(latitude))
    if abs(longitude_scale) < 1e-8:
        raise ValueError("A radius-based search is not supported at the poles; use a bounding box.")
    lon_delta = radius_km / longitude_scale
    return (
        longitude - lon_delta,
        latitude - lat_delta,
        longitude + lon_delta,
        latitude + lat_delta,
    )


def location_slug(name: str) -> str:
    """Convert a display name to a safe, portable output-directory name.

    Args:
        name: location display name

    Returns:
        slugified name

    Raises:
        ValueError
    """
    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name).strip("-")
    if not slug:
        raise ValueError("The location name must contain at least one letter or number.")
    return slug


def validate_bbox(bbox: tuple[float, float, float, float]) -> None:
    """Validate a WGS84 STAC bounding box.

    Args:
        bbox: bounding box as (min_lon, min_lat, max_lon, max_lat)

    Raises:
        ValueError
    """
    min_lon, min_lat, max_lon, max_lat = bbox
    if not (-180 <= min_lon < max_lon <= 180):
        raise ValueError("Longitude bounds must satisfy -180 <= min < max <= 180.")
    if not (-90 <= min_lat < max_lat <= 90):
        raise ValueError("Latitude bounds must satisfy -90 <= min < max <= 90.")


def find_tiles(bbox: tuple[float, float, float, float], collection: str = COLLECTION) -> list[Item]:
    """Search the collection for tiles intersecting the bounding box.

    Args:
        bbox: bounding box as (min_lon, min_lat, max_lon, max_lat)
        collection: STAC collection to search

    Returns:
        all items intersecting the bounding box
    """
    client = Client.open(STAC_URL)
    search = client.search(collections=[collection], bbox=list(bbox))
    return list(search.items())


def make_basic_auth() -> HTTPBasicAuth:
    """Build HTTP basic authentication from environment variables.

    Returns:
        HTTP basic authentication object

    Raises:
        ValueError
    """
    username = os.environ.get("LANTMATERIET_USER")
    password = os.environ.get("LANTMATERIET_PASSWORD")
    if not username or not password:
        raise ValueError(
            "Lantmäteriet download credentials are required. Set both "
            "LANTMATERIET_USER and LANTMATERIET_PASSWORD in the environment."
        )
    return HTTPBasicAuth(username, password)


def is_valid_geotiff(path: Path) -> bool:
    """Return whether a file is a non-empty TIFF.

    Args:
        path: path to the file

    Returns:
        whether the file starts with a TIFF header and has content
    """
    try:
        with path.open("rb") as file:
            header = file.read(4)
            file.seek(0, os.SEEK_END)
            size = file.tell()
        return size > len(header) and header in TIFF_MAGIC_BYTES
    except OSError:
        return False


def download_tile(href: str, output_dir: Path, auth: HTTPBasicAuth) -> Path:
    """Download one tile atomically, keeping valid existing files.

    Args:
        href: https href of the tile asset
        output_dir: directory to save the tile to
        auth: HTTP basic authentication for Lantmäteriet hosts

    Returns:
        path to the downloaded tile

    Raises:
        ValueError
        RuntimeError
    """
    parsed_href = urlsplit(href)
    if parsed_href.scheme != "https":
        raise ValueError("Refusing to download an elevation asset over non-HTTPS.")
    filename = unquote(PurePosixPath(parsed_href.path).name)
    if not filename:
        raise ValueError("A STAC data asset did not include a filename.")

    destination = output_dir / filename
    if destination.exists() and is_valid_geotiff(destination):
        return destination
    if destination.exists():
        destination.unlink()

    hostname = parsed_href.hostname or ""
    request_auth = (
        auth if hostname == "lantmateriet.se" or hostname.endswith(".lantmateriet.se") else None
    )
    headers = {"User-Agent": "ifk-lantmateriet elevation downloader"}

    partial_file = destination.with_name(destination.name + ".part")
    try:
        with requests.get(  # noqa: S113
            href,
            headers=headers,
            auth=request_auth,
            timeout=REQUEST_TIMEOUT_SECONDS,
            stream=True,
        ) as response:
            response.raise_for_status()
            with partial_file.open("wb") as output:
                for chunk in response.iter_content(DOWNLOAD_CHUNK_SIZE):
                    output.write(chunk)
        if not is_valid_geotiff(partial_file):
            raise ValueError(f"Downloaded asset {filename} is not a valid GeoTIFF.")
        partial_file.replace(destination)
    except requests.exceptions.HTTPError as error:
        partial_file.unlink(missing_ok=True)
        if error.response is not None and error.response.status_code == 401:
            raise RuntimeError(
                "Lantmäteriet rejected the download. Check account access and the "
                "LANTMATERIET_USER / LANTMATERIET_PASSWORD environment variables."
            ) from error
        raise RuntimeError(f"Could not download {filename}: {error}") from error
    except requests.exceptions.RequestException as error:
        partial_file.unlink(missing_ok=True)
        raise RuntimeError(f"Could not download {filename}: {error}") from error
    except Exception:
        partial_file.unlink(missing_ok=True)
        raise
    return destination


def download_elevation_tiles(
    *,
    name: str,
    center_lon: float | None = None,
    center_lat: float | None = None,
    radius_km: float = 10.0,
    bbox: tuple[float, float, float, float] | None = None,
    output_dir: Path | None = None,
    collection: str = COLLECTION,
    auth: HTTPBasicAuth | None = None,
) -> list[Path]:
    """Find and download elevation tiles intersecting a WGS84 area.

    Args:
        name: display name of the location, used for the output directory
        center_lon: center longitude in degrees, required if bbox is not given
        center_lat: center latitude in degrees, required if bbox is not given
        radius_km: search radius in kilometres around the center coordinate
        bbox: bounding box as (min_lon, min_lat, max_lon, max_lat)
        output_dir: directory to save tiles to, defaults to a slugified subdirectory
        collection: STAC collection to search
        auth: HTTP basic authentication, defaults to environment credentials

    Returns:
        paths to all downloaded tiles

    Raises:
        ValueError
    """
    slug = location_slug(name)
    if bbox is None:
        if center_lon is None or center_lat is None:
            raise ValueError("Supply either bbox or both center longitude and latitude.")
        selected_bbox = bbox_for_radius(radius_km, center_lon, center_lat)
    else:
        selected_bbox = bbox
    validate_bbox(selected_bbox)

    destination_dir = output_dir or DEFAULT_OUTPUT_ROOT / slug
    authorization = auth or make_basic_auth()
    destination_dir.mkdir(parents=True, exist_ok=True)

    print(f"Searching for {name} in collection {collection} within bbox {selected_bbox} ...")
    items = find_tiles(selected_bbox, collection)
    if not items:
        print("No elevation tiles found for this area.")
        return []

    print(f"Found {len(items)} tiles. Saving to {destination_dir}.")
    downloaded: list[Path] = []
    for item in items:
        asset = item.assets.get(DATA_ASSET)
        if asset is None or not asset.href:
            print(f"Skipping {item.id}: no data asset.")
            continue
        path = download_tile(asset.href, destination_dir, authorization)
        print(f"Ready: {path.name}")
        downloaded.append(path)
    print(f"Finished. {len(downloaded)} tile(s) are available in {destination_dir}.")
    return downloaded
