"""
PsiFur Blok — Module 2: Slicer Engine
======================================
Pure-math toolpath generator for 3D shapes.
Converts shape definitions into sequential (X, Y, Z, E) coordinates
that describe the extruder's movement path.

No AI/ML — only geometry.
"""

from typing import List, Dict

# ---------------------------------------------------------------------------
# Resolution presets: map human-readable names → layer heights in mm
# ---------------------------------------------------------------------------
RESOLUTION_MAP: Dict[str, float] = {
    "draft":    0.6,   # Fast, coarse layers
    "standard": 0.4,   # Balanced quality/speed
    "fine":     0.2,   # Slow, high detail
}


def get_layer_height(resolution: str) -> float:
    """
    Convert a resolution preset string into a layer height in millimetres.

    Args:
        resolution: One of "draft", "standard", or "fine".

    Returns:
        Layer height in mm.

    Raises:
        ValueError: If the resolution string is not recognised.
    """
    resolution = resolution.lower().strip()
    if resolution not in RESOLUTION_MAP:
        raise ValueError(
            f"Unknown resolution '{resolution}'. "
            f"Choose from: {list(RESOLUTION_MAP.keys())}"
        )
    return RESOLUTION_MAP[resolution]


def slice_cube(size_mm: float, layer_height_mm: float) -> List[Dict[str, float]]:
    """
    Generate the full toolpath for a solid-walled cube (perimeter only).

    Strategy per layer:
        1. Travel (E=0) to the starting corner of the square at the current Z.
        2. Trace the four edges of the square perimeter (E=1).
        3. Step Z up by ``layer_height_mm`` and repeat.

    The cube sits with its bottom-left corner at the origin (0, 0, 0).

    Coordinate system (right-hand rule):
        X → right,  Y → forward,  Z → up

    Perimeter path at each layer (counter-clockwise):
        (0,0) → (S,0) → (S,S) → (0,S) → (0,0)
        where S = size_mm

    Args:
        size_mm:        Side length of the cube in mm.
        layer_height_mm: Vertical distance between layers in mm.

    Returns:
        Ordered list of dicts, each with keys:
            x  – X coordinate (mm)
            y  – Y coordinate (mm)
            z  – Z coordinate (mm)
            e  – Extrusion flag (1.0 = glue ON, 0.0 = glue OFF)
    """
    if size_mm <= 0:
        raise ValueError("size_mm must be positive.")
    if layer_height_mm <= 0:
        raise ValueError("layer_height_mm must be positive.")

    toolpath: List[Dict[str, float]] = []
    num_layers = int(size_mm / layer_height_mm)

    for layer_idx in range(num_layers):
        z = round(layer_idx * layer_height_mm, 4)

        # --- Step 1: Travel to the starting corner (extrusion OFF) ----------
        toolpath.append({"x": 0.0, "y": 0.0, "z": z, "e": 0.0})

        # --- Step 2: Trace the perimeter (extrusion ON) ---------------------
        # Edge 1  →  (0,0) → (S,0)
        toolpath.append({"x": size_mm, "y": 0.0,     "z": z, "e": 1.0})
        # Edge 2  →  (S,0) → (S,S)
        toolpath.append({"x": size_mm, "y": size_mm,  "z": z, "e": 1.0})
        # Edge 3  →  (S,S) → (0,S)
        toolpath.append({"x": 0.0,     "y": size_mm,  "z": z, "e": 1.0})
        # Edge 4  →  (0,S) → (0,0)  — close the perimeter
        toolpath.append({"x": 0.0,     "y": 0.0,      "z": z, "e": 1.0})

    return toolpath


# ---------------------------------------------------------------------------
# Quick smoke test when run directly
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    path = slice_cube(size_mm=20, layer_height_mm=0.4)
    print(f"Generated {len(path)} waypoints over "
          f"{int(20 / 0.4)} layers.\n")
    for i, pt in enumerate(path[:15]):
        tag = "EXTRUDE" if pt["e"] else "TRAVEL "
        print(f"  [{i:03d}] {tag}  X={pt['x']:6.1f}  Y={pt['y']:6.1f}  Z={pt['z']:6.2f}")
    if len(path) > 15:
        print(f"  ... ({len(path) - 15} more waypoints)")
