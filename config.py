import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Base Directory
BASE_DIR = Path(__file__).parent.absolute()

# Ollama Config
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "gemma4:e2b")
OLLAMA_TIMEOUT = int(os.getenv("OLLAMA_TIMEOUT", "120"))

# Fish Audio Config
FISH_API_KEY = os.getenv("FISH_API_KEY", "")
FISH_VOICE_ID = os.getenv("FISH_VOICE_ID", "")
FISH_MODEL = os.getenv("FISH_MODEL", "")

# Application Settings
HOTKEY = os.getenv("HOTKEY", "alt+1")
INTENTS_FILE = BASE_DIR / os.getenv("INTENTS_FILE", "intents.yaml")
AUDIO_DIR = BASE_DIR / os.getenv("AUDIO_DIR", "voice_lines")
SFX_DIR = BASE_DIR / os.getenv("SFX_DIR", "assets/sfx")

# Overlay Settings
OVERLAY_FILE = BASE_DIR / os.getenv("OVERLAY_FILE", "overlay/great-sage-core.html")
APP_REGISTRY_FILE = BASE_DIR / "app_registry.json"
APP_CATEGORIES_FILE = BASE_DIR / "app_categories.yaml"
APPROVED_FOLDERS_FILE = BASE_DIR / "approved_folders.json"
VISUAL_SETTINGS_FILE = BASE_DIR / "visual_settings.json"
CONVERSATION_HISTORY_FILE = BASE_DIR / "conversation_history.json"

# Global Settings
LOG_FILE = BASE_DIR / "great_sage.log"

def get_audio_path(filename):
    """Helper to get absolute path to a voice line."""
    return str(AUDIO_DIR / filename)
