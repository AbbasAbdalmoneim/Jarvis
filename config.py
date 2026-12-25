"""
J.A.R.V.I.S settings.
Most values can be overridden from the .env file (see .env.example).
"""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # dotenv is optional
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent
if load_dotenv:
    load_dotenv(BASE_DIR / ".env")


def _env(name, default):
    v = os.getenv(name)
    return default if v is None or v.strip() == "" else v.strip()


def _bool(name, default):
    return str(_env(name, default)).lower() in ("1", "true", "yes", "on")


def _float(name, default):
    try:
        return float(_env(name, default))
    except ValueError:
        return default


# ------------------------------------------------------------- the brain
# "pro" = use your Claude Pro/Max subscription (sign in once with login.bat, no extra cost)
# "api" = use an API key from platform.claude.com (pay per use, a bit faster)
BRAIN = _env("JARVIS_BRAIN", "pro").lower()
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = _env("JARVIS_MODEL", "claude-haiku-5-5")  # fastest + cheapest; try claude-sonnet-5-5 for smarter
CLAUDE_EFFORT = _env("JARVIS_EFFORT", "low")  # low = fastest replies
ENABLE_WEB_SEARCH = _bool("JARVIS_WEB_SEARCH", True)  # api mode: $10 per 1000 searches
WEB_SEARCH_MAX_USES = 2
HISTORY_TURNS = 8  # how many past exchanges Jarvis remembers
HISTORY_RESET_MIN = 20  # forget the conversation after this many idle minutes

# ------------------------------------------------------------ personality
USER_NAME = _env("JARVIS_USER_NAME", "Boss")
DEFAULT_CITY = _env("JARVIS_CITY", "Cairo")
GREETING = _bool("JARVIS_GREETING", True)  # say hello when it starts

# ------------------------------------------------------------- the voice
# run voices.bat to hear every Arabic voice and pick the one you like
VOICE_AR = _env("JARVIS_VOICE_AR", "ar-EG-ShakirNeural")
VOICE_EN = _env("JARVIS_VOICE_EN", "en-GB-RyanNeural")  # British, like the films
TTS_RATE_AR = _env("JARVIS_TTS_RATE_AR", "+0%")
TTS_PITCH_AR = _env("JARVIS_TTS_PITCH_AR", "+0Hz")
TTS_RATE_EN = _env("JARVIS_TTS_RATE_EN", "+4%")
TTS_PITCH_EN = _env("JARVIS_TTS_PITCH_EN", "-2Hz")
# Gemini voice (sounds human). Needs a free key from https://aistudio.google.com/apikey -> run gemini_key.bat
GEMINI_API_KEY = _env("JARVIS_GEMINI_KEY", os.getenv("GEMINI_API_KEY", "") or "")
GEMINI_TTS_MODEL = _env("JARVIS_GEMINI_TTS_MODEL", "gemini-3.1-flash-tts-preview")
GEMINI_VOICE = _env("JARVIS_GEMINI_VOICE", "Charon")
GEMINI_FOR = _env("JARVIS_GEMINI_FOR", "ar").lower()  # ar = Arabic only, all = English too, off
GEMINI_STYLE_AR = _env("JARVIS_GEMINI_STYLE_AR", "Read this aloud in natural, everyday Sudanese Arabic, like a calm, confident, "
                       "warm male assistant talking to a friend, at a natural conversational pace")
GEMINI_STYLE_EN = _env("JARVIS_GEMINI_STYLE_EN", "Read this aloud in a calm, refined British accent, like a loyal butler")
VOICE_FX = _bool("JARVIS_VOICE_FX", False)  # optional "digital" shimmer on the voice
# .env files made by the first version still carry its old voice defaults -> use the newer, more natural ones
if _env("JARVIS_VOICE_AR", "") == "ar-SA-HamedNeural" and _env("JARVIS_VOICE_FX", "").lower() == "true":
    VOICE_AR, VOICE_FX = "ar-EG-ShakirNeural", False
# what he says when you call him (always the English voice, Jarvis style)
ACK_PHRASES = [p.strip() for p in _env("JARVIS_ACK", "Yes, sir?|Yes, sir?|Yes, sir?|At your service, sir.|Sir?").split("|") if p.strip()]

# ------------------------------------------------------------- the ears
WHISPER_MODEL = _env("JARVIS_WHISPER_MODEL", "large-v3-turbo")  # used on the GPU
WHISPER_MODEL_CPU = _env("JARVIS_WHISPER_MODEL_CPU", "small")  # used if no GPU
WAKE_MODEL = _env("JARVIS_WAKE_MODEL", "base")  # small model that only listens for "Jarvis"
WHISPER_DEVICE = _env("JARVIS_WHISPER_DEVICE", "auto")  # auto | cuda | cpu
PREFERRED_LANG = _env("JARVIS_LANG", "ar")  # when unsure whether you spoke Arabic or English

SAMPLE_RATE = 16000
BLOCK = 480  # 30 ms
MIC_DEVICE = _env("JARVIS_MIC_DEVICE", None)  # name or index, None = default
OUTPUT_DEVICE = _env("JARVIS_OUTPUT_DEVICE", None)
MIC_SENSITIVITY = _float("JARVIS_MIC_SENSITIVITY", 1.0)  # >1 = picks up quieter speech
MIN_SPEECH_RMS = 0.008
END_SILENCE_SEC = _float("JARVIS_END_SILENCE", 0.8)  # pause that ends a sentence
WAKE_CHECK_SEC = 1.6  # audio checked for the word "Jarvis"
MAX_UTTERANCE_SEC = 15
LISTEN_TIMEOUT_SEC = 7  # after "Jarvis" with no command
FOLLOWUP_SEC = 6  # keep listening after an answer (no wake word needed)

# ------------------------------------------------------------ the look
HOTKEY = _env("JARVIS_HOTKEY", "ctrl+alt+j")
HUD_COLOR = _env("JARVIS_HUD_COLOR", "#3DF5FF")
HUD_SCALE = _float("JARVIS_HUD_SCALE", 1.0)
HUD_POSITION = _env("JARVIS_HUD_POSITION", "center")  # center | top | bottom-right
SOUND_FX = _bool("JARVIS_SOUND_FX", True)

# ------------------------------------------------------------ extra wake-ups
CLAP_WAKE = _bool("JARVIS_CLAP", True)  # clap twice to call him
CLAP_MODE = _env("JARVIS_CLAP_MODE", "double")  # double | single
CLAP_SENSITIVITY = _float("JARVIS_CLAP_SENSITIVITY", 1.0)  # higher = quieter claps work
CLAP_DEBUG = _bool("JARVIS_CLAP_DEBUG", False)  # write clap measurements to logs/jarvis.log
GAME_MODE = _bool("JARVIS_GAME_MODE", True)  # step aside when a game is in front (frees the GPU)
# in a game: "hotkey" = only the hotkey calls him (costs no frames) | "voice" = keep listening for "Jarvis" (costs CPU)
GAME_WAKE = _env("JARVIS_GAME_WAKE", "hotkey").lower()
GAME_HUD = _bool("JARVIS_GAME_HUD", False)  # show the animation over games?
GAME_SOUNDS = _bool("JARVIS_GAME_SOUNDS", False)  # play the beeps/whooshes over games? (his voice still talks)
FOLLOW_DEFAULT_DEVICES = _bool("JARVIS_FOLLOW_DEVICES", True)  # switch with Windows' sound output/mic

# Discord keybinds (Discord > Settings > Keybinds). Ctrl+Shift+M / Ctrl+Shift+D are Discord's defaults.
DISCORD_MUTE_KEY = _env("JARVIS_DISCORD_MUTE_KEY", "ctrl+shift+m")
DISCORD_DEAFEN_KEY = _env("JARVIS_DISCORD_DEAFEN_KEY", "ctrl+shift+d")
DISCORD_DISCONNECT_KEY = _env("JARVIS_DISCORD_DISCONNECT_KEY", "")  # add one in Discord, then put it here
# Clips: "nvidia" (Instant Replay, Alt+F10 / Alt+F9) or "gamebar" (Win+Alt+G / Win+Alt+R)
CLIP_APP = _env("JARVIS_CLIP_APP", "nvidia").lower()
CLIP_SAVE_KEY = _env("JARVIS_CLIP_SAVE_KEY", "win+alt+g" if CLIP_APP == "gamebar" else "alt+f10")
CLIP_RECORD_KEY = _env("JARVIS_CLIP_RECORD_KEY", "win+alt+r" if CLIP_APP == "gamebar" else "alt+f9")
PROJECT_DIRS = [d.strip() for d in _env("JARVIS_PROJECT_DIRS", "").split(";") if d.strip()]  # extra folders with code

DATA_DIR = BASE_DIR / "data"  # memory, routines, saved projects (kept out of git)
LOG_DIR = BASE_DIR / "logs"
SCREENSHOT_DIR = Path.home() / "Pictures" / "Jarvis"
