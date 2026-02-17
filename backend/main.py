"""
PsiFur Blok — Module 1: API & WebSocket Server
================================================
FastAPI application that serves as the central orchestrator:

  • POST /api/print/start — receives a print-job payload from the React frontend,
    runs the slicing → IK → dispatch pipeline in the background.
  • WS   /ws/terminal    — streams timestamped log lines to every connected client
    in real time (the "Terminal" panel in the dashboard).
  • GET  /api/health      — simple health-check endpoint.

Run with:
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
"""

import asyncio
from datetime import datetime
from typing import Any, Dict, List

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# ── Local modules ────────────────────────────────────────────────────────────
from slicer import get_layer_height, slice_cube
from kinematics import translate_toolpath
from hardware import dispatch_to_esp32

# ═══════════════════════════════════════════════════════════════════════════════
# App instantiation
# ═══════════════════════════════════════════════════════════════════════════════
app = FastAPI(
    title="PsiFur Blok — 3D Print Backend",
    version="0.1.0",
    description="Backend for a robotic-arm 3D printer controlled via ESP32.",
)

# ── CORS (allow the Next.js dev server) ──────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:9003",
        "http://localhost:3000",
        "http://127.0.0.1:9003",
        "http://127.0.0.1:3000",
        "*",  # During development; lock down in production
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════════════════════════════════
# Shared log bus (asyncio.Queue)
# ═══════════════════════════════════════════════════════════════════════════════
log_queue: asyncio.Queue = asyncio.Queue()


def _ts() -> str:
    """Bracketed timestamp, e.g. '[22:26:42]'."""
    return datetime.now().strftime("[%H:%M:%S]")


# ═══════════════════════════════════════════════════════════════════════════════
# WebSocket connection manager
# ═══════════════════════════════════════════════════════════════════════════════
class ConnectionManager:
    """Track active WebSocket clients and broadcast messages to all of them."""

    def __init__(self) -> None:
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: str) -> None:
        """Send a text message to every connected client."""
        disconnected: List[WebSocket] = []
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except Exception:
                disconnected.append(connection)
        # Clean up dead sockets
        for ws in disconnected:
            self.disconnect(ws)


manager = ConnectionManager()


# ═══════════════════════════════════════════════════════════════════════════════
# Background log broadcaster
# ═══════════════════════════════════════════════════════════════════════════════
async def log_broadcaster() -> None:
    """
    Continuously pull messages from the shared ``log_queue``
    and broadcast them to all connected WebSocket clients.
    """
    while True:
        message = await log_queue.get()
        await manager.broadcast(message)


@app.on_event("startup")
async def startup_event() -> None:
    """Start the background log broadcaster when the server boots."""
    asyncio.create_task(log_broadcaster())


# ═══════════════════════════════════════════════════════════════════════════════
# Pydantic request models
# ═══════════════════════════════════════════════════════════════════════════════
class ShapeData(BaseModel):
    shape_name: str = Field(..., description="Name of the shape, e.g. 'cube'")
    size_mm: float = Field(..., gt=0, description="Size of the shape in mm")
    resolution: str = Field(
        default="standard",
        description="Print resolution: 'draft', 'standard', or 'fine'",
    )


class PrintJobRequest(BaseModel):
    job_id: str = Field(..., description="Unique job identifier from the frontend")
    type: str = Field(..., description="Payload type, e.g. 'shape'")
    data: ShapeData


# ═══════════════════════════════════════════════════════════════════════════════
# Print pipeline (runs in a background task)
# ═══════════════════════════════════════════════════════════════════════════════
async def run_print_pipeline(job: PrintJobRequest) -> None:
    """
    Full print pipeline:
        1. Slice the shape into a Cartesian toolpath.
        2. Translate to joint angles via inverse kinematics.
        3. Dispatch to the ESP32 (or simulate).
    All progress is streamed through ``log_queue`` → WebSocket.
    """
    try:
        await log_queue.put(f"{_ts()} ═══════════════════════════════════════")
        await log_queue.put(f"{_ts()} 📋 Job '{job.job_id}' received")
        await log_queue.put(f"{_ts()} 📐 Shape: {job.data.shape_name}  |  "
                            f"Size: {job.data.size_mm} mm  |  "
                            f"Resolution: {job.data.resolution}")

        # ── Step 1: Slicing ──────────────────────────────────────────────
        await log_queue.put(f"{_ts()} 🔪 Slicing geometry …")
        layer_h = get_layer_height(job.data.resolution)
        await log_queue.put(f"{_ts()} Layer height: {layer_h} mm")

        if job.data.shape_name.lower() == "cube":
            toolpath = slice_cube(job.data.size_mm, layer_h)
        else:
            await log_queue.put(
                f"{_ts()} ❌ Unknown shape '{job.data.shape_name}'. "
                f"Only 'cube' is supported right now."
            )
            return

        num_layers = int(job.data.size_mm / layer_h)
        await log_queue.put(
            f"{_ts()} ✅ Toolpath generated — "
            f"{len(toolpath)} waypoints across {num_layers} layers"
        )

        # ── Step 2: Inverse Kinematics ───────────────────────────────────
        await log_queue.put(f"{_ts()} 🤖 Running inverse kinematics …")
        commands = translate_toolpath(toolpath)
        await log_queue.put(
            f"{_ts()} ✅ IK complete — {len(commands)} joint-angle commands"
        )

        # ── Step 3: Dispatch to hardware ────────────────────────────────
        await log_queue.put(f"{_ts()} 📡 Dispatching to ESP32 …")
        await dispatch_to_esp32(commands, log_queue)

        await log_queue.put(f"{_ts()} ═══════════════════════════════════════")

    except Exception as exc:
        await log_queue.put(f"{_ts()} ❌ Pipeline error: {exc}")


# ═══════════════════════════════════════════════════════════════════════════════
# REST Endpoints
# ═══════════════════════════════════════════════════════════════════════════════
@app.get("/api/health")
async def health_check() -> Dict[str, str]:
    """Simple health-check endpoint."""
    return {"status": "ok", "service": "PsiFur Blok Backend"}


@app.post("/api/print/start", status_code=202)
async def start_print(job: PrintJobRequest) -> Dict[str, Any]:
    """
    Accept a print-job payload from the frontend and kick off
    the print pipeline as a background task.

    Returns 202 Accepted immediately; progress is streamed
    via the ``/ws/terminal`` WebSocket.
    """
    # Fire-and-forget the pipeline
    asyncio.create_task(run_print_pipeline(job))

    return {
        "status": "accepted",
        "job_id": job.job_id,
        "message": f"Print job '{job.job_id}' queued. "
                   f"Connect to /ws/terminal for live progress.",
    }


# ═══════════════════════════════════════════════════════════════════════════════
# WebSocket Endpoint
# ═══════════════════════════════════════════════════════════════════════════════
@app.websocket("/ws/terminal")
async def websocket_terminal(websocket: WebSocket) -> None:
    """
    WebSocket endpoint that streams real-time print logs
    to the frontend terminal panel.
    """
    await manager.connect(websocket)
    await websocket.send_text(f"{_ts()} 🖥  Terminal connected.")
    try:
        # Keep the connection alive — listen for client pings / close
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
