"""
Turn on the human-sounding Gemini voice.
Run:  gemini_key.bat  -> paste your free key from https://aistudio.google.com/apikey
It tests the key, lets you hear a few voices, and saves your choice to .env
(Jarvis restarts by itself with the new voice).
"""
from __future__ import annotations

import re
import sys
import webbrowser

import config as cfg

SAMPLE = "أهلاً يا {name}، أنا جارفيس. فتحت ليك كروم، والجو هسي حار شوية. في أي حاجة تانية داير أعملها ليك؟"
VOICES = [
    ("Charon", "هادي وواضح"),
    ("Orus", "قوي وثابت"),
    ("Alnilam", "حازم"),
    ("Iapetus", "صافي"),
    ("Algieba", "ناعم"),
    ("Sadaltager", "واثق وفاهم"),
    ("Achird", "ودود"),
    ("Gacrux", "أكبر في السن"),
]


def save(values: dict):
    env = cfg.BASE_DIR / ".env"
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    out, seen = [], set()
    for line in lines:
        m = re.match(r"^\s*([A-Z_]+)\s*=", line)
        if m and m.group(1) in values:
            out.append(f"{m.group(1)}={values[m.group(1)]}")
            seen.add(m.group(1))
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in values.items() if k not in seen]
    env.write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    from jarvis.audio import Player
    from jarvis.tts import TTS

    print("\n=== Gemini voice for Jarvis ===\n")
    key = cfg.GEMINI_API_KEY
    if key:
        print("A key is already saved. Press Enter to keep it, or paste a new one.")
    else:
        print("1) A page will open: sign in with Google and press 'Create API key'.")
        print("2) Copy the key and paste it here (right-click pastes in this window).\n")
        webbrowser.open("https://aistudio.google.com/apikey")
    new = input("Paste the key here (right-click), then Enter: ").strip().strip('"').strip("'")
    new = "".join(ch for ch in new if ch.isprintable() and not ch.isspace())
    if new:
        print(f"  got a key of {len(new)} characters: {new[:6]}...{new[-4:]}")
        if len(new) < 30:
            print("  [!] That looks too short - copy the whole key from the page (the copy icon next to it).")
    key = new or key
    if not key:
        print("No key given.")
        return 1

    cfg.GEMINI_API_KEY = key
    cfg.GEMINI_FOR = "ar"
    tts = TTS(cfg)
    player = Player()
    text = SAMPLE.format(name=cfg.USER_NAME)
    print("\nTesting the key...")
    try:
        cfg.GEMINI_VOICE = VOICES[0][0]
        a = tts._gemini(text, True)
    except Exception as e:
        code = getattr(e, "code", "")
        msg = getattr(e, "message", str(e))
        print(f"[X] Google said: {code} {msg}")
        low = msg.lower()
        if code == 429:
            print("    Free-tier limit reached for now - try again in a minute.")
        elif "api key" in low or "api_key" in low:
            print("    The key is wrong or incomplete - copy it again with the copy icon in AI Studio.")
        elif code == 404 or "not found" in low:
            print(f"    The voice model '{cfg.GEMINI_TTS_MODEL}' is not available for this key.")
        elif "location" in low or "region" in low or "country" in low:
            print("    Google does not offer this in your country without a paid/billing project.")
        return 1
    print("[OK] Key works.\n")
    print("Listen to the voices (Enter = next, a number = pick it, q = keep Charon):")
    clips = {VOICES[0][0]: a}
    for i, (name, desc) in enumerate(VOICES, 1):
        print(f"  [{i}] {name} - {desc}")
    choice = VOICES[0][0]
    i = 0
    while True:
        name, desc = VOICES[i]
        print(f"\n  playing [{i + 1}] {name} ({desc}) ...")
        try:
            if name not in clips:
                cfg.GEMINI_VOICE = name
                clips[name] = tts._gemini(text, True)
            player.play(clips[name])
        except Exception as e:
            print("   (failed:", e, ")")
        ans = input("  Enter = next, number = choose, q = done: ").strip().lower()
        if ans == "q":
            break
        if ans.isdigit() and 1 <= int(ans) <= len(VOICES):
            choice = VOICES[int(ans) - 1][0]
            break
        i = (i + 1) % len(VOICES)
    save({"JARVIS_GEMINI_KEY": key, "JARVIS_GEMINI_VOICE": choice, "JARVIS_GEMINI_FOR": "ar"})
    print(f"\n[OK] Saved. Jarvis now speaks Arabic with the Gemini voice '{choice}'.")
    print("     It restarts by itself in a few seconds.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
