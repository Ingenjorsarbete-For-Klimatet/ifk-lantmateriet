"""CLI module."""

from pathlib import Path

import typer
from tqdm import tqdm

from lantmateriet.api import Lantmateriet
from lantmateriet.elevation_download import download_elevation_tiles
from lantmateriet.extract import extract

app = typer.Typer()


@app.callback()
def callback():
    """Lantmäteriet CLI client."""


@app.command()
def download_all(order_id: str, save_path: str):
    """Download files.

    Args:
        order_id: lantmäteriet order id
        save_path: path to save files to
    """
    client = Lantmateriet(order_id, save_path)
    all_files = client.available_files
    for file in tqdm(all_files):
        client.download(file)


@app.command()
def download_elevation(
    name: str,
    lon: float,
    lat: float,
    radius_km: float = 10.0,
    output_dir: Path | None = None,
):
    """Download elevation tiles.

    Args:
        name: name of the location, used for the output directory
        lon: center longitude of the search area
        lat: center latitude of the search area
        radius_km: search radius around the center coordinate
        output_dir: path to save tiles to, defaults to a slug subdirectory
    """
    download_elevation_tiles(
        name=name,
        center_lon=lon,
        center_lat=lat,
        radius_km=radius_km,
        output_dir=output_dir,
    )


@app.command()
def extract_all(source_path: str, target_path):
    """Extract geojson from gpkg files.

    Args:
        source_path: path to search for files
        target_path: path to save extracted files to
    """
    extract(source_path, target_path)
