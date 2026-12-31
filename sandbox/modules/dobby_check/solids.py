"""Reads a solid back from its file."""

from pathlib import Path

import trimesh


def check_solid(path: str | Path) -> None:
    solid = trimesh.load_mesh(path)
    if not len(solid.faces):
        raise ValueError(f"There is nothing in {path}.")
    if not solid.is_watertight:
        raise ValueError(
            f"{path} is not closed, so it has no inside to print. Join its parts with "
            "trimesh.boolean.union, each of them closed."
        )
    if not solid.is_winding_consistent or solid.volume <= 0:
        raise ValueError(f"Some faces of {path} look inwards. Call fix_normals() before export.")
