# J.A.R.V.I.S — a voice assistant for Windows

<p align="center"><img src="docs/hud_preview.gif" width="560" alt="Jarvis HUD"></p>

Say one word and an Iron Man style HUD animates on your screen. Jarvis listens in Sudanese Arabic or English, understands you with Claude, answers out loud, and carries out the command on your PC.

---

## 1. What Jarvis can do

**Calling him**
- Say "Jarvis"
- Clap twice 👏👏
- Press `Ctrl + Alt + J`

He answers "Yes, sir?" and waits for your command.

**Gaming**
- **Game mode**: when a game starts, Jarvis frees the graphics card, stops listening for his name, and shows no animation or sound effects over the game. Press the hotkey to talk to him.
- **Discord control**: mute, deafen, or leave the voice channel
- **VALORANT stats**: your rank and your last match
- **Clips**: saves the last moments with NVIDIA Instant Replay

**Your PC**
- Opens and closes apps, and opens folders
- Controls volume, music (play, pause, next, previous) and laptop screen brightness
- Reports battery, CPU, RAM and GPU temperature
- Takes screenshots, or looks at your screen and explains what is on it, such as an error message
- Locks, shuts down or restarts the PC, after checking with you
- Follows Windows when you switch speakers, headset or microphone

**Everyday help**
- Weather in any city
- Google, YouTube and Spotify searches, plus fresh news and facts from the web
- Timers and reminders
- **Long-term memory**: tell him "remember my exam is on the 15th" and ask him about it next week
- **Routines**: one sentence that does several things. You can create new ones by voice.
- **Project launcher**: opens your project in VS Code and starts its servers

---

## 2. Requirements

- Windows 10 or 11
- Python 3.12 (recommended)
- A microphone and speakers
- An internet connection (for Claude and the voices)
- A Claude Pro or Max subscription, or an API key
- Optional: an NVIDIA graphics card, which makes speech recognition much faster

---

## 3. Installation

**Step 1: Install Python**

Download it from the link below and tick the checkbox during setup:
```
https://www.python.org/downloads/
☑ Add python.exe to PATH
```

**Step 2: Download the project**

On the [project page](https://github.com/AbbasAbdalmoneim/Jarvis), choose **Code → Download ZIP**, or use Git:
```
git clone https://github.com/AbbasAbdalmoneim/Jarvis.git
```
Extract it somewhere permanent, such as Documents. Avoid Downloads, where it could be deleted by accident.

**Step 3: Run the installer**

Double-click:
```
setup.bat
```
If Windows shows a blue protection message, choose **More info → Run anyway**.

The installer sets up the libraries, opens your browser so you can sign in to Claude, and then checks the microphone, speakers, graphics card, voice and Claude connection. The first run also downloads the speech models (about 1.7 GB with a graphics card), so it can take a while.

To sign in again at any time, run `login.bat`.

**Step 4: Start Jarvis**
```
run.bat
```
A small icon appears next to the clock and Jarvis greets you.

To start him with Windows, run `add_to_startup.bat`. To undo that, run `remove_from_startup.bat`.

### Optional: a more natural Arabic voice (Gemini)

1. Run `gemini_key.bat`. It opens Google AI Studio.
2. Sign in with a Google account and choose **Create API key**.
3. Paste the key into the console window, listen to the voices and pick one.

The free tier has a limit. When you reach it, Jarvis uses the standard voice for a few minutes and then returns to Gemini by himself.

---

## 4. Using Jarvis

Say "Jarvis" and the command in one sentence, or say "Jarvis", wait for the animation, and then speak. After he answers he keeps listening for a few seconds, so you can continue without calling him again.

You can say any of these in English or Sudanese Arabic:
```
Jarvis, open Chrome
Jarvis, set the volume to 70
Jarvis, play some music on YouTube
Jarvis, what's the weather now?
Jarvis, remind me in 20 minutes to take the food off the stove
Jarvis, how much battery is left?
Jarvis, look at my screen and tell me what's wrong
Jarvis, remember my database exam is on December 15
Jarvis, when is my exam?
Jarvis, gaming mode
Jarvis, make a routine called late night: open Spotify and set the volume to 30
Jarvis, mute my mic on Discord
Jarvis, what's my rank?
Jarvis, how was my last match?
Jarvis, clip that
Jarvis, start the chat project
```

**Built-in routines**

| Routine | What it does |
|---|---|
| `gaming` | Opens Discord and VALORANT |
| `work` | Opens VS Code, Chrome and Spotify |
| `study` | Closes Discord and plays study music |
| `goodnight` | Stops the music and lowers the volume |

**Good to know**
- To interrupt him while he is talking, press `Ctrl + Alt + J`.
- VALORANT stats need the Riot Client or VALORANT to be running.
- Clips need Instant Replay turned on once: press `Alt + Z`, then **Instant Replay → Turn on**.
- The tray icon next to the clock lets you pause the wake word, open the logs folder, or quit.
- To see the animation on its own, run `demo.bat`.

### Game mode

| | Normal | In a game |
|---|---|---|
| How to call him | "Jarvis", double clap or hotkey | Hotkey only |
| Speech recognition | Graphics card | CPU, loaded the first time you press the hotkey |
| Animation and sound effects | On | Off (you still hear his voice) |
| After an answer | Keeps listening for a few seconds | Stops listening until you press the hotkey again |

The wake word is off in games because every gunshot and callout the microphone picks up would otherwise be checked for the word "Jarvis", which uses the CPU for the whole match. If you prefer to keep it, set `JARVIS_GAME_WAKE=voice`.

When you alt-tab out, the wake word works again, and the graphics card stays free until you close the game.

---

## 5. Settings

All settings live in the `.env` file inside the Jarvis folder. Open it with Notepad. When you save it, Jarvis restarts by himself within a few seconds.

| Setting | What it does |
|---|---|
| `JARVIS_BRAIN=pro` | Uses your Claude subscription. Set it to `api` to use a pay-per-use key. |
| `ANTHROPIC_API_KEY=` | Your key, only needed with `JARVIS_BRAIN=api` |
| `JARVIS_MODEL=claude-haiku-5-5` | The fastest option. `claude-sonnet-5-5` is smarter and a little slower. |
| `JARVIS_USER_NAME=Boss` | What Jarvis calls you |
| `JARVIS_CITY=Cairo` | Your city for the weather |
| `JARVIS_ACK=Yes, sir?\|Sir?` | What he says when called. Separate the choices with `\|`. |
| `JARVIS_GAME_WAKE=hotkey` | In games, only the hotkey calls him. `voice` keeps the wake word on. |
| `JARVIS_GAME_HUD=false` | Shows the animation over games when `true` |
| `JARVIS_GAME_SOUNDS=false` | Plays sound effects over games when `true` |
| `JARVIS_WHISPER_DEVICE=auto` | `cpu` keeps speech recognition off the graphics card at all times |
| `JARVIS_CLAP=true` | Turns the double clap on or off |
| `JARVIS_CLAP_SENSITIVITY=1.0` | Raise it if he misses your claps |
| `JARVIS_MIC_SENSITIVITY=1.0` | Raise it if he doesn't hear you, lower it if noise wakes him |
| `JARVIS_HOTKEY=ctrl+alt+j` | The keyboard shortcut |
| `JARVIS_HUD_COLOR=#3DF5FF` | Animation color |
| `JARVIS_HUD_SCALE=1.0` | Animation size |
| `JARVIS_HUD_POSITION=center` | `center`, `top` or `bottom-right` |
| `JARVIS_WEB_SEARCH=true` | Lets him search the web |
| `JARVIS_DISCORD_MUTE_KEY=ctrl+shift+m` | Must match your Discord keybind |
| `JARVIS_DISCORD_DEAFEN_KEY=ctrl+shift+d` | Must match your Discord keybind |
| `JARVIS_DISCORD_DISCONNECT_KEY=` | Add a Disconnect keybind in Discord, then write it here |
| `JARVIS_CLIP_APP=nvidia` | `nvidia` or `gamebar` |
| `JARVIS_PROJECT_DIRS=D:\Code;E:\Work` | Extra folders that contain your projects |

To choose an Arabic voice, run `voices.bat`, listen to them all, and pick a number.

---

## 6. Cost

- **With a Claude subscription**: nothing extra. Commands count toward your plan's usage limits, which are shared with the Claude app.
- **With an API key**: roughly a tenth of a cent per command, plus one cent per web search.
- **Speech recognition**: free, runs on your PC with faster-whisper.
- **Voices**: free, from Microsoft Edge.

---

## 7. Privacy

- Your voice recordings never leave your PC. Speech is turned into text locally.
- The text of your command goes to Claude.
- The text of the reply goes to Microsoft, or to Google if you turned on the Gemini voice, to be turned into speech.
- Your screen is only sent to Claude when you ask Jarvis to look at it.
- Memory and routines are saved in the `data/` folder and are not uploaded to GitHub.

---

## 8. Troubleshooting

**He doesn't hear me**

Run `run_debug.bat` to see what he hears. If nothing appears, raise `JARVIS_MIC_SENSITIVITY` or choose the right microphone in Windows sound settings. In a game, use the hotkey.

**He wakes up on his own**

Set `JARVIS_MIC_SENSITIVITY=0.7`. If typing sets off the clap detection, set `JARVIS_CLAP_SENSITIVITY=0.7`.

**Frames drop while he is running**

Check that `JARVIS_GAME_WAKE` is not set to `voice`. Then look in `logs/jarvis.log` for `Game in front`. If that line is missing, Jarvis didn't recognize the game: add its `.exe` name to `KNOWN_GAMES` in `jarvis/games.py`. If frames are still low, set `JARVIS_WHISPER_DEVICE=cpu`.

**Speech recognition is slow**

See whether it runs on the graphics card or the CPU:
```
.venv\Scripts\python.exe check.py
```
If it says CPU and you have an NVIDIA card, update the driver and run `setup.bat` again.

**The animation doesn't show over a game**

It is hidden in games by default. Set `JARVIS_GAME_HUD=true` and run the game in borderless or windowed fullscreen.

**He says he isn't signed in**

Run `login.bat` and sign in with your Claude account.

**He says the usage limit was reached**

This is your Claude plan's limit. It resets by itself.

**He says the API key is wrong**

Check that `ANTHROPIC_API_KEY` in `.env` holds the whole key with no spaces.

**The voice suddenly sounds robotic**

The internet or Microsoft's voice service is down, so Jarvis is using the built-in Windows voice. It recovers by itself.

**The hotkey does nothing**

Another program may be using it. Choose a different one, for example `JARVIS_HOTKEY=ctrl+alt+k`.

---

## 9. Project structure

```
main.py              Entry point: animation, tray icon, hotkey
config.py            All settings
check.py             Full self-check
jarvis/
  assistant.py       The conductor: wake, record, ask, answer, follow up
  overlay.py         The HUD animation
  audio.py           Microphone, speakers, speech and clap detection, sound effects
  stt.py             Speech to text (Whisper)
  tts.py             Text to speech
  brain_pro.py       Claude through your subscription (Agent SDK)
  brain.py           Claude through an API key
  login.py           Claude sign-in
  tools.py           PC skills
  textutil.py        Wake word matching and sentence splitting
  hotkey.py          Keyboard shortcut
  voices.py          Arabic voice picker
  gemini_key.py      Gemini voice setup
  games.py           Game detection (game mode)
  memory.py          Long-term memory
  projects.py        Finds and launches projects
  valorant.py        VALORANT stats
  keys.py            Sends keyboard shortcuts (Discord and clips)
```
