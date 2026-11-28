"""
J.A.R.V.I.S self-check: microphone, speakers, GPU, speech models, voice, Claude API.
Run:  .venv\\Scripts\\python.exe check.py
(First run downloads the speech models, ~1.7 GB on GPU / ~0.6 GB on CPU.)
"""
import os
import sys
import time

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import numpy as np

import config as cfg

OK, BAD, WARN = "[ OK ]", "[ X  ]", "[ !! ]"
problems = []


def step(title):
    print(f"\n--- {title} " + "-" * max(0, 50 - len(title)))


step("Python")
print(OK, sys.version.split()[0])

step("Audio devices")
try:
    import sounddevice as sd

    print(OK, "input :", sd.query_devices(cfg.MIC_DEVICE and (int(cfg.MIC_DEVICE) if str(cfg.MIC_DEVICE).isdigit() else cfg.MIC_DEVICE), "input")["name"])
    print(OK, "output:", sd.query_devices(cfg.OUTPUT_DEVICE and (int(cfg.OUTPUT_DEVICE) if str(cfg.OUTPUT_DEVICE).isdigit() else cfg.OUTPUT_DEVICE), "output")["name"])
except Exception as e:
    print(BAD, e)
    problems.append("audio devices")

step("Microphone (say something for 3 seconds)")
try:
    from jarvis.audio import MicStream

    mic = MicStream(cfg.SAMPLE_RATE, cfg.BLOCK, cfg.MIC_DEVICE)
    mic.start()
    peak, t_end = 0.0, time.time() + 3
    while time.time() < t_end:
        b = mic.read(0.2)
        if b is not None:
            peak = max(peak, float(np.sqrt(np.mean(b * b))))
            bar = int(min(1.0, peak * 8) * 30)
            print("\r     level |" + "#" * bar + " " * (30 - bar) + "|", end="", flush=True)
    mic.stop()
    print()
    if peak < 0.01:
        print(WARN, f"very quiet (peak {peak:.3f}). Check the default microphone in Windows Sound settings,")
        print("       or raise JARVIS_MIC_SENSITIVITY in .env")
        problems.append("quiet microphone")
    else:
        print(OK, f"peak level {peak:.3f}")
except Exception as e:
    print(BAD, e)
    problems.append("microphone")

step("Speech recognition (Whisper) - may download models")
try:
    from jarvis.stt import STT

    t = time.time()
    stt = STT(cfg)
    print(OK if stt.device == "cuda" else WARN, f"running on {stt.device.upper()} ({time.time() - t:.1f}s)")
    if stt.device != "cuda":
        print("       CPU works, just slower. For the GPU: run setup.bat again with an NVIDIA driver installed.")
except Exception as e:
    print(BAD, e)
    problems.append("whisper")

step("Voice (edge-tts) + speakers")
try:
    from jarvis.audio import Player, sfx_activate
    from jarvis.tts import TTS

    pl = Player(cfg.OUTPUT_DEVICE)
    pl.play(sfx_activate())
    tts = TTS(cfg)
    for line in ("جارفيس جاهز يا " + cfg.USER_NAME + ".", "All systems online, sir."):
        a = tts.synth(line)
        if a is not None:
            pl.play(a)
    print(OK, "you should have heard a chime and two sentences")
    pl.close()
except Exception as e:
    print(BAD, e, "(needs internet; Jarvis falls back to the Windows voice)")
    problems.append("voice")

if cfg.BRAIN == "api":
    step("Claude (API key)")
    if not cfg.ANTHROPIC_API_KEY:
        print(BAD, "ANTHROPIC_API_KEY is empty in .env")
        problems.append("api key")
    else:
        try:
            import anthropic

            c = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
            kw = {"thinking": {"type": "disabled"}} if "haiku" in cfg.CLAUDE_MODEL else {}
            r = c.messages.create(
                model=cfg.CLAUDE_MODEL, max_tokens=30, messages=[{"role": "user", "content": "Reply with just: Online."}],
                output_config={"effort": "low"}, **kw,
            )
            txt = "".join(b.text for b in r.content if b.type == "text").strip()
            print(OK, f"{cfg.CLAUDE_MODEL} says: {txt}")
        except Exception as e:
            print(BAD, e)
            problems.append("claude api")
else:
    step("Claude (your Pro subscription)")
    from jarvis.login import status

    st = status()
    if st is None:
        print(BAD, "Claude Code CLI not found (claude-agent-sdk not installed?)")
        problems.append("claude sdk")
    elif not st.get("loggedIn"):
        if os.environ.get("JARVIS_SETUP"):
            print(WARN, "not signed in yet - setup signs you in next")
        else:
            print(BAD, "not signed in -> run login.bat")
            problems.append("claude login")
    else:
        print(OK, "signed in:", st.get("email") or st.get("authMethod") or "yes")
        try:
            from jarvis.brain_pro import ProBrain
            from jarvis.tools import ToolBox

            t = time.time()
            b = ProBrain(cfg, ToolBox(cfg))
            out = []
            b.ask("Reply with just the word: Online.", "en", out.append)
            print(OK, f"{cfg.CLAUDE_MODEL} says: {' '.join(out)}  ({time.time() - t:.1f}s incl. startup)")
            b.reset()
        except Exception as e:
            print(BAD, e)
            problems.append("claude")

print("\n" + "=" * 56)
if problems:
    print("Some checks need attention:", ", ".join(problems))
    print("See README.md -> 'مشاكل وحلول' (troubleshooting).")
else:
    print("Everything looks good." + ("" if os.environ.get("JARVIS_SETUP") else " Start Jarvis with run.bat and say: Jarvis!"))
print("=" * 56)
