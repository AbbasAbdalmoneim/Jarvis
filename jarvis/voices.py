"""
Voice picker: plays the same Sudanese sentence in every Arabic voice so you can
choose the one that sounds most natural, then saves it to .env.
Run:  voices.bat   (Jarvis restarts by itself with the new voice)
"""
from __future__ import annotations

import asyncio
import re
import sys

import config as cfg

SAMPLE_AR = "أهلاً يا {name}، أنا جارفيس. فتحت ليك كروم، والجو هسي حار شوية، أي حاجة تانية داير أعملها ليك؟"


def list_voices():
    import edge_tts

    voices = asyncio.run(edge_tts.list_voices())
    ar = [v for v in voices if v["Locale"].startswith("ar-")]
    multi = [v for v in voices if "Multilingual" in v["ShortName"] and v["Locale"].startswith("en-")]
    order = sorted(ar, key=lambda v: (v["Gender"] != "Male", v["ShortName"])) + sorted(multi, key=lambda v: v["ShortName"])
    return order


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    from .audio import Player
    from .tts import TTS

    print("Loading the voice list...")
    voices = list_voices()
    tts = TTS(cfg)
    player = Player(cfg.OUTPUT_DEVICE)
    text = SAMPLE_AR.format(name=cfg.USER_NAME)
    print(f"\n{len(voices)} voices. Listen, then type the number you like.\n")
    for i, v in enumerate(voices, 1):
        tag = "male" if v["Gender"] == "Male" else "female"
        print(f"  [{i:2}] {v['ShortName']:38} {tag}")
    print()
    while True:
        cmd = input("Number to LISTEN (Enter = play all one by one, s = save, q = quit): ").strip().lower()
        if cmd == "q":
            return 0
        if cmd == "s":
            n = input("Number to SAVE as Jarvis' Arabic voice: ").strip()
            if n.isdigit() and 1 <= int(n) <= len(voices):
                save(voices[int(n) - 1]["ShortName"])
                return 0
            continue
        picks = range(1, len(voices) + 1) if cmd == "" else [int(cmd)] if cmd.isdigit() else []
        for n in picks:
            if not 1 <= n <= len(voices):
                continue
            name = voices[n - 1]["ShortName"]
            print(f"  playing [{n}] {name} ...")
            try:
                a = tts._edge(text, name)
                player.play(a)
            except Exception as e:
                print("   (failed:", e, ")")


def save(name: str):
    env = cfg.BASE_DIR / ".env"
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    wanted = {"JARVIS_VOICE_AR": name, "JARVIS_VOICE_FX": "false"}
    out, seen = [], set()
    for line in lines:
        m = re.match(r"^\s*(JARVIS_VOICE_AR|JARVIS_VOICE_FX)\s*=", line)
        if m:
            out.append(f"{m.group(1)}={wanted[m.group(1)]}")
            seen.add(m.group(1))
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in wanted.items() if k not in seen]
    env.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"\n[OK] Saved {name}. Jarvis restarts by itself in a few seconds with the new voice.")


if __name__ == "__main__":
    sys.exit(main())
