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
- **On-screen visual analysis**: Great Sage can transcribe readable text, solve visible exercises, describe photos and animals, interpret charts/maps/plans and diagrams, and answer multiple visible questions. With Inferway, detailed mode enables Qwen4's high reasoning effort; simple mode returns a concise grounded answer with less inference. Clear arithmetic may be solved locally. Captures use lossless PNG when practical to preserve small text. Answer-field filling is only attempted when explicitly requested, requires a clear target, and never submits the page. With local Ollama, images stay on this PC. With Inferway selected, the selected crop is sent to its vision model.
- **Web search**: Say “search the web for …” or “tìm kiếm thông tin về …” to open a DuckDuckGo results page in the default browser. Great Sage hands the query to the browser; it does not scrape results or claim to have verified pages inside the assistant.
- **Related image examples**: When a selected crop is clearly a photo of an identifiable subject, Great Sage can suggest up to three visually similar examples and show Commons thumbnails around the core. The cards show the source and license; breed labels are suggestions, not certain identification. Image lookup runs in the background, and the gallery closes after 45 seconds or when a new request begins.

Image analysis still depends on what the selected crop actually shows: tiny, blurry, handwritten, obscured, or cut-off text may be uncertain, and Great Sage cannot infer details outside the crop or inspect motion/video from one screenshot. For maps and charts it separately checks legends and labels against its written claims, but visual models can still misread images. Treat model interpretations as assistance and verify important results. The visual model now writes its final answer in the same image request, avoiding a second model round trip in normal cases; an extra composition call is only used if a long-form response is incomplete.
- **Approved file search**: Say “grant folder access” to choose a folder in Windows. Great Sage can then search for and open matching files only inside approved folders, asking before opening. Folder grants are stored in `approved_folders.json`; they are local path permissions and should be reviewed/re-approved when moving to another PC or Windows install. The app does not read or upload file contents.

## Configuration
Configuration is stored in the local `.env` file; see `.env.example` for the available keys.

- `AI_PROVIDER=auto`: Uses Inferway when `INFERWAY_API_KEY` is set, otherwise local Ollama. Set explicitly to `inferway` or `ollama` to choose.
- `INFERWAY_API_KEY`: Create an API key in the Inferway Console and keep it in `.env`; never commit or share it.
- `INFERWAY_MODEL` / `INFERWAY_VISION_MODEL`: Default to `qwen/qwen4-35b-a3b-uncensored` for chat and image requests.
- `OLLAMA_MODEL` / `OLLAMA_VISION_MODEL`: Local models used when `AI_PROVIDER=ollama`.
- `HOTKEY`: The global trigger.
- `FISH_API_KEY` & `FISH_VOICE_ID`: Required for high-quality TTS.
