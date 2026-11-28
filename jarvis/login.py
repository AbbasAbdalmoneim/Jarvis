"""
Sign Jarvis in to your Claude Pro/Max account (one time).
Run:  .venv\\Scripts\\python.exe -m jarvis.login      (or login.bat)

Uses the Claude Code program that ships inside the claude-agent-sdk package,
so you don't need to install anything else.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def cli_path() -> str | None:
    try:
        import claude_agent_sdk

        name = "claude.exe" if sys.platform == "win32" else "claude"
        p = Path(claude_agent_sdk.__file__).parent / "_bundled" / name
        if p.is_file():
            return str(p)
    except ImportError:
        pass
    return shutil.which("claude")


def status() -> dict | None:
    """{'loggedIn': bool, 'authMethod': ...} or None if the CLI can't be run."""
    cli = cli_path()
    if not cli:
        return None
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)
    try:
        r = subprocess.run(
            [cli, "auth", "status", "--json"], capture_output=True, text=True, timeout=30, env=env, creationflags=NO_WINDOW
        )
        return json.loads(r.stdout)
    except Exception:
        return None


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cli = cli_path()
    if not cli:
        print("[X] Claude Code CLI not found. Run setup.bat first.")
        return 1
    st = status() or {}
    if st.get("loggedIn"):
        print("[OK] Already signed in:", st.get("email") or st.get("authMethod") or "")
        if "--setup" in sys.argv:
            return 0
        again = input("Sign in with a different account? (y/N): ").strip().lower()
        if again != "y":
            return 0
    print("\nA browser window will open. Sign in with the SAME account you use on claude.ai (your Pro plan).")
    print("If the browser shows a code, copy it and paste it here.\n")
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)  # never fall back to API billing
    subprocess.call([cli, "auth", "login", "--claudeai"], env=env)
    st = status() or {}
    if st.get("loggedIn"):
        print("\n[OK] Signed in. Jarvis will use your Claude subscription.")
        return 0
    print("\n[X] Sign-in didn't complete. Run login.bat to try again.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
