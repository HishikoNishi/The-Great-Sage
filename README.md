# Great Sage Assistant

Analytical Engine // Core - A highly capable desktop assistant with a cold, superior persona.

## Installation & Setup

### 1. Dependencies
- **Ollama**: Install from [ollama.com](https://ollama.com).
- **Python 3.10+**: Ensure Python is installed and added to your PATH.
- **Audio Devices**: A working microphone and speaker.

### 2. Model Setup
You need to pull the following model via Ollama:
```bash
ollama pull qwen2.5:3b  # Used for classification and translation
```

## Usage

## Usage

### Launching
Run the main application:
```bash
python main.py
```

### Features
- **Hotkeys**: Trigger the assistant using the configured hotkey (default: `ctrl+alt+s`).
- **Modes**:
    - `LISTENING`: Recording audio via VAD.
    - `THINKING`: Classifying request via LLM.
    - `SPEAKING`: Playing Japanese audio with synced captions.
- **Overlay**: A futuristic visualizer that reacts to audio amplitude.
- **Computer controls**: Voice commands can adjust volume, control media playback, capture a confirmed screenshot, show the desktop, and open display or sound settings. Shutdown, restart, sleep, and other shell commands require confirmation.
- **System tray menu**: Right-click the Great Sage tray icon for Listen, Pause/Resume, Settings, Conversation history, and Quit. Settings and history open native Windows dialogs so they remain available even while the transparent core is hidden.
- **Desktop context and confirmations**: Great Sage can use the active window title and running app names to understand context. Uncertain app/game matches are spoken back for a yes/no confirmation before launching. It does not inspect unapproved file contents.
- **On-screen study help**: Say “solve this problem on my screen” or “read this page” to request a one-time screenshot analysis. Great Sage explains visible exercises and can fill a clearly identified answer field only when explicitly asked; it never submits the page. The screenshot is sent to the configured `OLLAMA_HOST` vision model (`OLLAMA_VISION_MODEL`, default `gemma4:12b`) and is not saved by Great Sage. With the default localhost Ollama setup, image processing stays on this PC.
- **Approved file search**: Say “grant folder access” to choose a folder in Windows. Great Sage can then search for and open matching files only inside approved folders, asking before opening. Folder grants are stored in `approved_folders.json`; they are local path permissions and should be reviewed/re-approved when moving to another PC or Windows install. The app does not read or upload file contents.

## Configuration
Edit `config.py` to customize:
- `HOTKEY`: The global trigger.
- `OLLAMA_MODEL`: The model used for brain classification and translation.
- `FISH_API_KEY` & `FISH_VOICE_ID`: Required for high-quality TTS.
