"""
PsiFur Blok — Module 3: Kinematics Translator
==============================================
Converts Cartesian (X, Y, Z) coordinates from the Slicer Engine
into joint angles (Theta1, Theta2, Theta3) for a 3-DOF robotic arm.

This module implements **analytical inverse kinematics** for a
simplified 3-link revolute arm in 3-D space.

           ┌─────────────┐
           │   End-Effector (hot glue gun)
           │      ▲
           │     /  L3 (upper arm / wrist)
           │    /
           │   ● Joint 3  (elbow)
           │  /
           │ / L2 (forearm)
           │/
           ● Joint 2  (shoulder)
           │
           │ L1 (base height / turret)
           │
          ═╧═  Joint 1  (base rotation, yaw)

Angles:
    θ1 — Base rotation around the vertical axis (top-down yaw).
    θ2 — Shoulder angle (elevation of the forearm from horizontal).
    θ3 — Elbow angle (angle between forearm and upper arm).

** IMPORTANT **
Replace L1, L2, L3 below with your real arm's link lengths (in mm)
measured from joint centre to joint centre.
"""

import math
from typing import Dict, List, Tuple

# ──────────────────────────────────────────────────────────────────────────────
# ARM CONFIGURATION — set your physical link lengths here (millimetres)
# ──────────────────────────────────────────────────────────────────────────────
L1: float = 95.0    # Base height: ground to shoulder joint (mm)
L2: float = 105.0   # Forearm length: shoulder to elbow (mm)
L3: float = 100.0   # Upper arm / wrist length: elbow to end-effector (mm)

# Optional: workspace offset so the cube's (0,0,0) maps to a reachable zone
WORKSPACE_OFFSET_X: float = 150.0   # mm — shift the workspace away from base
WORKSPACE_OFFSET_Y: float = -25.0   # mm — centre the workspace
WORKSPACE_OFFSET_Z: float = 0.0     # mm — raise if the arm sits on a platform


def cartesian_to_angles(x: float, y: float, z: float) -> Tuple[float, float, float]:
    """
    Compute the inverse kinematics for a 3-DOF revolute robotic arm.

    The function converts a desired Cartesian end-effector position
    (x, y, z) into the three joint angles needed to reach that point.

    Args:
        x: Target X position in mm (after workspace offset is applied).
        y: Target Y position in mm.
        z: Target Z position in mm.

    Returns:
        (theta1_deg, theta2_deg, theta3_deg) — joint angles in **degrees**.

    Raises:
        ValueError: If the target point is outside the arm's reachable workspace.
    """
    # Apply workspace offsets so (0,0,0) in slicer space maps to a
    # reachable region in the arm's coordinate frame.
    x += WORKSPACE_OFFSET_X
    y += WORKSPACE_OFFSET_Y
    z += WORKSPACE_OFFSET_Z

    # ── θ1: Base rotation (yaw) ──────────────────────────────────────────
    theta1 = math.atan2(y, x)

    # ── Planar distance from base axis to target (projected onto XY) ─────
    r = math.sqrt(x ** 2 + y ** 2)

    # Height relative to the shoulder joint
    dz = z - L1

    # Distance from shoulder joint to the target in the (r, dz) plane
    d = math.sqrt(r ** 2 + dz ** 2)

    # ── Reachability check ───────────────────────────────────────────────
    if d > (L2 + L3):
        raise ValueError(
            f"Target ({x:.1f}, {y:.1f}, {z:.1f}) is out of reach. "
            f"Distance {d:.1f} mm exceeds max reach {L2 + L3:.1f} mm."
        )
    if d < abs(L2 - L3):
        raise ValueError(
            f"Target ({x:.1f}, {y:.1f}, {z:.1f}) is too close to the base. "
            f"Distance {d:.1f} mm is below minimum reach {abs(L2 - L3):.1f} mm."
        )

    # ── θ3: Elbow angle (law of cosines) ─────────────────────────────────
    cos_theta3 = (d ** 2 - L2 ** 2 - L3 ** 2) / (2 * L2 * L3)
    cos_theta3 = max(-1.0, min(1.0, cos_theta3))   # clamp for float safety
    theta3 = math.acos(cos_theta3)

    # ── θ2: Shoulder angle ───────────────────────────────────────────────
    alpha = math.atan2(dz, r)
    beta  = math.atan2(L3 * math.sin(theta3), L2 + L3 * math.cos(theta3))
    theta2 = alpha + beta

    # ── Convert to degrees ───────────────────────────────────────────────
    theta1_deg = round(math.degrees(theta1), 2)
    theta2_deg = round(math.degrees(theta2), 2)
    theta3_deg = round(math.degrees(theta3), 2)

    return theta1_deg, theta2_deg, theta3_deg


def translate_toolpath(
    toolpath: List[Dict[str, float]],
) -> List[Dict]:
    """
    Batch-convert an entire slicer toolpath from Cartesian waypoints
    to joint-angle commands.

    Args:
        toolpath: List of dicts with keys ``x``, ``y``, ``z``, ``e``
                  as produced by :func:`slicer.slice_cube`.

    Returns:
        List of command dicts::

            {
                "theta1": float,  # base rotation (°)
                "theta2": float,  # shoulder angle (°)
                "theta3": float,  # elbow angle (°)
                "extrude": float, # 1.0 = glue ON, 0.0 = glue OFF
                "cartesian": {"x": float, "y": float, "z": float}
            }
    """
    commands: List[Dict] = []
    for wp in toolpath:
        t1, t2, t3 = cartesian_to_angles(wp["x"], wp["y"], wp["z"])
        commands.append({
            "theta1": t1,
            "theta2": t2,
            "theta3": t3,
            "extrude": wp["e"],
            "cartesian": {"x": wp["x"], "y": wp["y"], "z": wp["z"]},
        })
    return commands


# ──────────────────────────────────────────────────────────────────────────────
# Quick smoke test
# ──────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    test_points = [
        (0.0, 0.0, 0.0),
        (50.0, 0.0, 0.0),
        (50.0, 50.0, 0.0),
        (25.0, 25.0, 20.0),
    ]
    for x, y, z in test_points:
        try:
            t1, t2, t3 = cartesian_to_angles(x, y, z)
            print(f"  ({x:6.1f}, {y:6.1f}, {z:6.1f})  →  "
                  f"θ1={t1:7.2f}°  θ2={t2:7.2f}°  θ3={t3:7.2f}°")
        except ValueError as e:
            print(f"  ({x:6.1f}, {y:6.1f}, {z:6.1f})  →  UNREACHABLE: {e}")
