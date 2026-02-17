"""
PsiFur Blok — Module 4: Hardware Dispatcher
============================================
Sends joint-angle commands to the ESP32-based robotic arm over HTTP
while streaming real-time progress logs to the WebSocket terminal.

Two operating modes:
    • SIMULATION_MODE = True  → skips real HTTP calls, logs everything locally.
    • SIMULATION_MODE = False → POSTs each command to the ESP32's REST endpoint.
"""

import asyncio
from datetime import datetime
from typing import Dict, List

import httpx

# ──────────────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────────────
SIMULATION_MODE: bool = True           # Set to False when real hardware is connected
ESP32_BASE_URL: str = "http://192.168.1.100"  # Replace with your ESP32's IP
ESP32_COMMAND_ENDPOINT: str = "/move"          # REST endpoint on ESP32 firmware
COMMAND_DELAY_S: float = 0.05          # Delay between commands (seconds)
HTTP_TIMEOUT_S: float = 5.0            # Timeout per HTTP request


def _timestamp() -> str:
    """Return a bracket-wrapped timestamp string, e.g. '[22:26:42]'."""
    return datetime.now().strftime("[%H:%M:%S]")


async def send_command_to_esp32(
    command: Dict,
    client: httpx.AsyncClient,
) -> bool:
    """
    POST a single joint-angle command to the ESP32.

    Payload sent to the ESP32::

        {
            "theta1": 12.5,
            "theta2": 45.0,
            "theta3": 90.0,
            "extrude": 1.0
        }

    Args:
        command: Dict with keys theta1, theta2, theta3, extrude.
        client:  An open httpx.AsyncClient instance.

    Returns:
        True if the ESP32 acknowledged successfully, False otherwise.
    """
    payload = {
        "theta1": command["theta1"],
        "theta2": command["theta2"],
        "theta3": command["theta3"],
        "extrude": command["extrude"],
    }
    try:
        resp = await client.post(
            f"{ESP32_BASE_URL}{ESP32_COMMAND_ENDPOINT}",
            json=payload,
            timeout=HTTP_TIMEOUT_S,
        )
        return resp.status_code == 200
    except httpx.HTTPError as exc:
        # In production, you'd push this error into the log queue as well
        print(f"ESP32 HTTP error: {exc}")
        return False


async def dispatch_to_esp32(
    commands: List[Dict],
    log_queue: asyncio.Queue,
) -> None:
    """
    Iterate through joint-angle commands and dispatch them to the ESP32
    (or simulate dispatching). Simultaneously push progress logs into
    ``log_queue`` so the WebSocket terminal can stream them.

    Args:
        commands: Ordered list of command dicts from
                  :func:`kinematics.translate_toolpath`.
        log_queue: An :class:`asyncio.Queue` shared with the WebSocket
                   broadcaster in ``main.py``.
    """
    total = len(commands)
    if total == 0:
        await log_queue.put(f"{_timestamp()} ⚠  No commands to dispatch.")
        return

    await log_queue.put(
        f"{_timestamp()} 🚀 Starting dispatch — {total} commands "
        f"({'SIMULATION' if SIMULATION_MODE else 'LIVE'})"
    )

    # Track layers for progress reporting
    last_z: float | None = None
    layer_count = 0

    async with httpx.AsyncClient() as client:
        for idx, cmd in enumerate(commands):
            # ── Detect layer change ──────────────────────────────────────
            current_z = cmd.get("cartesian", {}).get("z", 0.0)
            if current_z != last_z:
                layer_count += 1
                last_z = current_z
                await log_queue.put(
                    f"{_timestamp()} 🔧 Layer {layer_count} — "
                    f"Z = {current_z:.2f} mm"
                )

            # ── Dispatch or simulate ─────────────────────────────────────
            if SIMULATION_MODE:
                # Simulate processing time
                await asyncio.sleep(COMMAND_DELAY_S)
                success = True
            else:
                success = await send_command_to_esp32(cmd, client)

            # ── Log extrusion events ─────────────────────────────────────
            extrude_icon = "🟢" if cmd["extrude"] else "⚪"
            if idx % 5 == 0 or idx == total - 1:
                pct = round((idx + 1) / total * 100, 1)
                status = "OK" if success else "FAIL"
                await log_queue.put(
                    f"{_timestamp()} {extrude_icon} Cmd {idx + 1}/{total} "
                    f"[{pct}%] θ1={cmd['theta1']:.1f}° θ2={cmd['theta2']:.1f}° "
                    f"θ3={cmd['theta3']:.1f}° — {status}"
                )

            if not success:
                await log_queue.put(
                    f"{_timestamp()} ❌ Command {idx + 1} FAILED — aborting job."
                )
                return

    await log_queue.put(f"{_timestamp()} ✅ Print job complete — {total} commands dispatched.")
