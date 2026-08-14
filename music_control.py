import re
from typing import Dict, Optional


# ============================================================
# MUSIC COMMAND DETECTION
# ============================================================

MUSIC_COMMAND_PATTERNS = (
    r"^play\s+(.+)$",
    r"^play\s+music\s*$",
    r"^play\s+some\s+(.+)$",
    r"^play\s+song\s+(.+)$",
    r"^play\s+the\s+song\s+(.+)$",
    r"^play\s+track\s+(.+)$",
    r"^put\s+on\s+(.+)$",
)


def detect_music_command(
    text: str,
) -> Optional[Dict[str, str]]:
    """Detect natural music playback commands.

    Returns a dictionary containing the requested action and search query,
    or None when the message is not a music command.
    """

    if not text:
        return None

    normalized = " ".join(
        text.lower().strip().split()
    )

    # Stop
    if normalized in {
        "stop music",
        "stop the music",
        "music stop",
        "stop song",
    }:
        return {
            "action": "stop_music",
            "query": "",
        }

    # Pause
    if normalized in {
        "pause music",
        "pause the music",
        "pause song",
    }:
        return {
            "action": "pause_music",
            "query": "",
        }

    # Resume
    if normalized in {
        "resume music",
        "resume the music",
        "continue music",
        "continue the music",
    }:
        return {
            "action": "resume_music",
            "query": "",
        }

    # Next
    if normalized in {
        "next song",
        "next music",
        "play next",
        "skip song",
        "skip this song",
    }:
        return {
            "action": "next_music",
            "query": "",
        }

    # Previous
    if normalized in {
        "previous song",
        "previous music",
        "previous track",
        "play previous",
        "back song",
        "go back",
    }:
        return {
            "action": "previous_music",
            "query": "",
        }

    # Plain play commands
    if normalized in {
        "play music",
        "play some music",
        "play a song",
        "play song",
    }:
        return {
            "action": "play_music",
            "query": "music",
        }

    # Search/play patterns
    for pattern in MUSIC_COMMAND_PATTERNS:
        match = re.match(
            pattern,
            normalized,
            flags=re.IGNORECASE,
        )

        if not match:
            continue

        query = ""

        if match.groups():
            query = match.group(1).strip()

        if not query:
            query = "music"

        return {
            "action": "play_music",
            "query": query,
        }

    return None


def music_command_to_response(
    music_command: Dict[str, str],
) -> Optional[str]:
    """Convert a detected music action into the existing playback protocol."""

    action = music_command.get("action", "")
    query = music_command.get("query", "")

    if action == "play_music":
        return f"PLAY_MUSIC|{query}"

    if action == "stop_music":
        return "STOP_MUSIC"

    if action == "pause_music":
        return "PAUSE_MUSIC"

    if action == "resume_music":
        return "RESUME_MUSIC"

    if action == "next_music":
        return "NEXT_MUSIC"

    if action == "previous_music":
        return "PREVIOUS_MUSIC"

    return None
