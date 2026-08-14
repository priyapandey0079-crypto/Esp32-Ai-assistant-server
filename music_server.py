import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
import uvicorn


# ============================================================
# CONFIG
# ============================================================

BASE_DIR = Path(__file__).resolve().parent
MUSIC_DIR = BASE_DIR / "music"

HOST = "0.0.0.0"
PORT = 8100
LAPTOP_IP = "192.168.31.246"

ALLOWED_EXTENSIONS = {
    ".mp3",
    ".wav",
    ".ogg",
    ".opus",
    ".m4a",
    ".aac",
    ".flac",
}

MEDIA_TYPES = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
}


# ============================================================
# APP
# ============================================================

app = FastAPI(
    title="Megatron Local Music Server",
    version="2.0.0",
)


# ============================================================
# HELPERS
# ============================================================

def safe_music_path(filename: str) -> Path:
    requested = Path(filename)

    # Keep this endpoint limited to a single filename.
    if requested.name != filename:
        raise HTTPException(
            status_code=400,
            detail="Invalid filename.",
        )

    file_path = (MUSIC_DIR / filename).resolve()
    music_root = MUSIC_DIR.resolve()

    if music_root not in file_path.parents:
        raise HTTPException(
            status_code=403,
            detail="Access denied.",
        )

    return file_path


# ============================================================
# ROUTES
# ============================================================

@app.get("/")
async def home():
    return {
        "server": "Megatron Local Music Server",
        "status": "online",
        "port": PORT,
        "music_folder": str(MUSIC_DIR),
        "library_url": f"http://{LAPTOP_IP}:{PORT}/music",
        "example_url": f"http://{LAPTOP_IP}:{PORT}/music/test.mp3",
    }


@app.get("/music")
async def list_music():
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)

    songs = []

    for file in sorted(MUSIC_DIR.iterdir(), key=lambda p: p.name.lower()):
        if not file.is_file():
            continue
        if file.suffix.lower() not in ALLOWED_EXTENSIONS:
            continue

        songs.append(
            {
                "name": file.name,
                "url": f"http://{LAPTOP_IP}:{PORT}/music/{file.name}",
                "size_mb": round(file.stat().st_size / (1024 * 1024), 2),
                "content_type": MEDIA_TYPES.get(
                    file.suffix.lower(),
                    "application/octet-stream",
                ),
            }
        )

    return {
        "count": len(songs),
        "songs": songs,
    }


@app.get("/music/{filename}")
async def get_music(filename: str, request: Request):
    file_path = safe_music_path(filename)

    if not file_path.exists() or not file_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Music file not found.",
        )

    if file_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported audio format.",
        )

    media_type = MEDIA_TYPES.get(
        file_path.suffix.lower(),
        mimetypes.guess_type(file_path.name)[0]
        or "application/octet-stream",
    )

    # FileResponse handles normal HTTP file delivery and supports
    # range requests in modern Starlette versions.
    response = FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=None,
        headers={
            "Content-Disposition": "inline",
            "Accept-Ranges": "bytes",
            "Cache-Control": "no-cache",
            "Access-Control-Allow-Origin": "*",
        },
    )

    # Some clients expose the Range header; leaving normal GET behavior
    # intact keeps this compatible with simple ESP32 HTTP clients.
    _ = request
    return response


@app.get("/health")
async def health():
    return JSONResponse(
        {
            "status": "ok",
            "music_directory_exists": MUSIC_DIR.exists(),
        }
    )


# ============================================================
# START
# ============================================================

if __name__ == "__main__":
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("MEGATRON LOCAL MUSIC SERVER")
    print("=" * 60)
    print("Music folder:", MUSIC_DIR)
    print("Laptop IP:", LAPTOP_IP)
    print("Port:", PORT)
    print("Library:", f"http://{LAPTOP_IP}:{PORT}/music")
    print("Test URL:", f"http://{LAPTOP_IP}:{PORT}/music/test.mp3")
    print("Health:", f"http://{LAPTOP_IP}:{PORT}/health")
    print("\nStarting server...")

    uvicorn.run(
        app,
        host=HOST,
        port=PORT,
    )
