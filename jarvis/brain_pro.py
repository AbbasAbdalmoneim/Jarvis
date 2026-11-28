"""
The brain, Pro edition: Claude through the official Claude Agent SDK, signed in
with your Claude Pro/Max account (no API key, no extra bill — it uses your plan's
usage limits, shared with the Claude app).

Same interface as brain.Brain:  ask(text, lang, on_sentence, on_tool, should_stop)
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import threading
import time
from datetime import datetime

from .brain import SYSTEM_PROMPT, _thinking_for
from .textutil import SentenceSplitter
from .tools import TOOL_SCHEMAS

log = logging.getLogger("jarvis.brain")
SERVER = "jarvis"


class ProBrainError(Exception):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind


def _hide_console_windows():
    """claude.exe is a console program; without this a black window flashes when Jarvis runs via pythonw."""
    if sys.platform != "win32":
        return
    try:
        import anyio

        if getattr(anyio.open_process, "_jarvis_patched", False):
            return
        original = anyio.open_process

        async def open_process_hidden(*args, **kwargs):
            kwargs["creationflags"] = kwargs.get("creationflags", 0) | 0x08000000  # CREATE_NO_WINDOW
            return await original(*args, **kwargs)

        open_process_hidden._jarvis_patched = True
        anyio.open_process = open_process_hidden
    except Exception as e:  # cosmetic only
        log.debug("could not hide console windows: %s", e)


class ProBrain:
    def __init__(self, cfg, tools):
        # make sure the subscription is used, never API billing
        os.environ.pop("ANTHROPIC_API_KEY", None)
        _hide_console_windows()
        self.cfg = cfg
        self.tools = tools
        self.client = None
        self.last_used = 0.0
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True, name="claude-sdk").start()

    # ------------------------------------------------------------ setup
    def _server(self):
        from claude_agent_sdk import create_sdk_mcp_server, tool

        sdk_tools = []
        for schema in TOOL_SCHEMAS:
            name = schema["name"]

            async def handler(args, _name=name):
                out = await asyncio.to_thread(self.tools.run, _name, args)
                if isinstance(out, str):
                    return {"content": [{"type": "text", "text": out}]}
                content = []
                for block in out:  # look_at_screen -> image + text
                    if block.get("type") == "image":
                        src = block["source"]
                        content.append({"type": "image", "data": src["data"], "mimeType": src["media_type"]})
                    else:
                        content.append({"type": "text", "text": block.get("text", "")})
                return {"content": content}

            sdk_tools.append(tool(name, schema["description"], schema["input_schema"])(handler))
        return create_sdk_mcp_server(SERVER, tools=sdk_tools)

    def _options(self):
        from claude_agent_sdk import ClaudeAgentOptions

        allowed = [f"mcp__{SERVER}__{t['name']}" for t in TOOL_SCHEMAS]
        builtins = ["WebSearch"] if self.cfg.ENABLE_WEB_SEARCH else []
        system = (
            SYSTEM_PROMPT.format(name=self.cfg.USER_NAME, city=self.cfg.DEFAULT_CITY)
            + "\n\nEach message starts with the local date and time in square brackets."
            + self.tools.memory.prompt_block()
        )
        kw = dict(
            system_prompt=system,
            model=self.cfg.CLAUDE_MODEL,
            tools=builtins,  # no Bash / file editing: only Jarvis' own skills (+ web search)
            allowed_tools=allowed + builtins,
            mcp_servers={SERVER: self._server()},
            setting_sources=[],  # ignore any Claude Code settings / CLAUDE.md on this PC
            include_partial_messages=True,  # word-by-word streaming so Jarvis speaks sooner
            max_turns=10,
            cwd=str(self.cfg.BASE_DIR),
            effort=self.cfg.CLAUDE_EFFORT,
        )
        thinking = _thinking_for(self.cfg.CLAUDE_MODEL)
        if thinking:
            kw["thinking"] = thinking
        return ClaudeAgentOptions(**kw)

    async def _ensure(self):
        if self.client is None:
            from claude_agent_sdk import ClaudeSDKClient

            t = time.time()
            client = ClaudeSDKClient(options=self._options())
            await client.connect()
            self.client = client
            self.last_used = time.time()
            log.info("Claude (Pro subscription) session ready in %.1fs", time.time() - t)

    async def _reset(self):
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:
                pass
            self.client = None

    def _run(self, coro, timeout):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    # ------------------------------------------------------------ public
    def warmup(self):
        """Start the Claude session early so the first answer is fast."""
        self._run(self._ensure(), 90)

    def reset(self):
        self._run(self._reset(), 30)

    def ask(self, text, lang, on_sentence, on_tool=None, should_stop=lambda: False) -> str:
        try:
            return self._run(self._ask(text, on_sentence, on_tool, should_stop), 180)
        except ProBrainError:
            raise
        except Exception as e:
            # broken session (CLI crashed, network dropped...): start fresh next time
            self._run(self._reset(), 30)
            raise ProBrainError("connection", str(e)) from e

    async def _ask(self, text, on_sentence, on_tool, should_stop):
        from claude_agent_sdk import AssistantMessage, RateLimitEvent, ResultMessage, StreamEvent

        if self.client is not None and time.time() - self.last_used > self.cfg.HISTORY_RESET_MIN * 60:
            await self._reset()  # long pause -> new conversation
        self.last_used = time.time()
        await self._ensure()

        await self.client.query(f"[{datetime.now():%A %d %B %Y, %H:%M}] {text}")
        splitter = SentenceSplitter()
        spoken: list[str] = []
        interrupted = False

        def emit(sentences):
            for s in sentences:
                spoken.append(s)
                on_sentence(s)

        async for msg in self.client.receive_response():
            if should_stop() and not interrupted:
                interrupted = True
                try:
                    await self.client.interrupt()
                except Exception:
                    pass
            if interrupted:
                continue  # drain until the ResultMessage

            if isinstance(msg, StreamEvent):
                if msg.parent_tool_use_id:
                    continue
                ev = msg.event or {}
                et = ev.get("type")
                if et == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                    emit(splitter.feed(ev["delta"].get("text", "")))
                elif et == "content_block_start":
                    block = ev.get("content_block", {})
                    if block.get("type") in ("tool_use", "server_tool_use"):
                        emit(splitter.flush())
                        tname = block.get("name", "").replace(f"mcp__{SERVER}__", "")
                        log.info("tool: %s", tname)
                        if on_tool:
                            on_tool(tname, {})
                elif et in ("message_stop", "content_block_stop"):
                    emit(splitter.flush())
            elif isinstance(msg, AssistantMessage) and msg.error:
                raise ProBrainError(str(msg.error))
            elif isinstance(msg, RateLimitEvent):
                info = msg.rate_limit_info
                if getattr(info, "status", "") == "rejected":
                    raise ProBrainError("rate_limit")
            elif isinstance(msg, ResultMessage):
                emit(splitter.flush())
                log.info("claude: %.1fs, %s turn(s)%s", (msg.duration_ms or 0) / 1000, msg.num_turns, " ERROR" if msg.is_error else "")
                if not spoken and msg.result and not msg.is_error:
                    emit([msg.result])  # streaming events missing: speak the final text
                if msg.is_error and not spoken:
                    raise ProBrainError(msg.subtype or "error", "; ".join(msg.errors or []))
        return " ".join(spoken)


def friendly_pro_error(e: Exception, lang: str) -> str:
    ar = lang == "ar"
    kind = getattr(e, "kind", "")
    if "auth" in kind:
        return "ما مسجّل دخول بحساب Claude. شغّل ملف login.bat وبعدها جرّب تاني." if ar else "I'm not signed in to Claude, sir. Please run login.bat."
    if "rate_limit" in kind:
        return "وصلت حد الاستخدام في اشتراك Pro، بيتجدد بعد شوية." if ar else "We've hit the Pro plan's usage limit, sir. It resets shortly."
    if "billing" in kind:
        return "في مشكلة في الاشتراك، راجع حسابك في Claude." if ar else "There seems to be a problem with the Claude subscription, sir."
    if "connection" in kind or "server" in kind:
        return "ما قادر أوصل لـ Claude هسي، جرّب تاني." if ar else "I can't reach Claude at the moment, sir."
    return "حصلت مشكلة، جرّب تاني." if ar else "Something went wrong on my end, sir. Please try again."
