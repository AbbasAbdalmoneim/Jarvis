"""
The brain: Claude with tool use, streamed so Jarvis can start speaking
the first sentence while the rest is still being written.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

import anthropic

from .textutil import SentenceSplitter

log = logging.getLogger("jarvis.brain")

SYSTEM_PROMPT = """You are J.A.R.V.I.S., the personal AI assistant living on {name}'s Windows PC — modeled on Tony Stark's JARVIS: calm, precise, loyal, quietly witty.

Everything you write is turned into speech, so write for the ear:
- Answer in the language the user spoke. Arabic -> Sudanese Arabic dialect (اللهجة السودانية), natural everyday words like: داير، شنو، كدة، هسي، ياخ، تمام، حاضر، ما في مشكلة، شديد، زول. Address him as "يا {name}" now and then (not every sentence). English -> polished British English, address him as "sir".
- Be brief: usually one or two short sentences. Go longer only when he asks for an explanation, and even then stay under six sentences.
- No markdown, lists, emojis, URLs or code. Write numbers, units and times the way they are said aloud.
- When an action takes a tool, you may first say a very short acknowledgement ("حاضر" / "Right away, sir"), then confirm the result in a few words.

How to act:
- Use the tools to actually do things on the PC. Never claim something was done unless the tool result says ok. If a tool fails, say so briefly and offer an alternative (e.g. app not found -> suggest the closest names it returned).
- Translate Arabic or slang app names to the real English name before calling open_app/close_app (كروم -> Chrome, فالو / فالورانت -> VALORANT, ديسكورد -> Discord, الآلة الحاسبة -> Calculator).
- Sleep, shutdown and restart: ask him to confirm first and wait for a clear yes in his next message; only then call power with confirmed=true. Lock needs no confirmation.
- For current facts, news, scores, prices or anything after your knowledge cutoff, use the web search tool if it is available, then summarise in one or two spoken sentences. Never read out sources or links.
- Weather -> the weather tool. Time and date are given below; you don't need a tool for them.
- Reminders/timers -> timer tool with seconds; write the label in his language.
- "What's on my screen / read this / look at this" -> look_at_screen.
- If the transcript looks garbled or makes no sense, it is probably a speech-recognition error: ask him to repeat, very briefly.
- Memory: only save when he explicitly asks you to remember something. When he asks about something he told you before, check the memory list below or memory search.
- "Gaming mode / work mode / وضع اللعب / وضع الشغل / وضع المذاكرة" -> routine run. He can also build new routines by voice.
- Discord mute/deafen/leave (اقفل المايك، اطلع من الروم) -> discord. Rank, last match, stats in VALORANT (رانكي، آخر ماتش) -> valorant_stats.
- "Clip that / سجّل دي / احفظ اللقطة" -> clip save, and reply in two or three words so he can keep playing.
- "Run / open my project X (شغّل مشروع الشات)" -> project run (or open for editor only).
- When he ends the conversation (bye, thanks that's all, خلاص شكراً, مع السلامة), reply with a short sign-off and call standby.

Context: his name is {name}. Default weather city: {city}."""


def _thinking_for(model: str):
    m = model.lower()
    if "haiku" in m:
        return {"type": "disabled"}
    if "sonnet-5" in m:
        return {"type": "between_tools"}
    return None  # Opus / Fable: adaptive thinking, steered by effort


class Brain:
    def __init__(self, cfg, tools):
        self.cfg = cfg
        self.tools = tools
        self.client = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY or None, max_retries=2, timeout=45)
        self.history: list[list[dict]] = []  # list of turns; a turn = list of messages
        self.last_used = 0.0
        self._static_system = SYSTEM_PROMPT.format(name=cfg.USER_NAME, city=cfg.DEFAULT_CITY)

    def reset(self):
        self.history.clear()

    def _system(self):
        now = datetime.now()
        return [
            {"type": "text", "text": self._static_system, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": f"Local date and time: {now:%A %d %B %Y, %H:%M}." + self.tools.memory.prompt_block()},
        ]

    def _messages(self):
        msgs = []
        for turn in self.history[-self.cfg.HISTORY_TURNS :]:
            msgs.extend(turn)
        return msgs

    def ask(self, text: str, lang: str, on_sentence, on_tool=None, should_stop=lambda: False) -> str:
        """Run one user turn. Calls on_sentence(str) as soon as each sentence is ready."""
        if time.time() - self.last_used > self.cfg.HISTORY_RESET_MIN * 60:
            self.reset()
        self.last_used = time.time()

        turn = [{"role": "user", "content": text}]
        msgs = self._messages() + turn[:]
        spoken = []
        kwargs = dict(
            model=self.cfg.CLAUDE_MODEL,
            max_tokens=1500,
            system=self._system(),
            tools=self.tools.schemas(),
            output_config={"effort": self.cfg.CLAUDE_EFFORT},
        )
        thinking = _thinking_for(self.cfg.CLAUDE_MODEL)
        if thinking:
            kwargs["thinking"] = thinking

        for _step in range(8):
            splitter = SentenceSplitter()
            with self.client.messages.stream(messages=msgs, **kwargs) as stream:
                for delta in stream.text_stream:
                    if should_stop():
                        break
                    for s in splitter.feed(delta):
                        spoken.append(s)
                        on_sentence(s)
                msg = stream.get_final_message() if not should_stop() else None
            if msg is None or not msg.content:
                break
            for s in splitter.flush():
                spoken.append(s)
                on_sentence(s)

            assistant_msg = {"role": "assistant", "content": msg.content}
            msgs.append(assistant_msg)
            turn.append(assistant_msg)

            if msg.stop_reason == "tool_use":
                results = []
                for block in msg.content:
                    if block.type != "tool_use":
                        continue
                    log.info("tool %s %s", block.name, block.input)
                    if on_tool:
                        on_tool(block.name, block.input)
                    out = self.tools.run(block.name, block.input)
                    log.info(" -> %s", out if isinstance(out, str) else "[image]")
                    results.append({"type": "tool_result", "tool_use_id": block.id, "content": out})
                user_msg = {"role": "user", "content": results}
                msgs.append(user_msg)
                turn.append(user_msg)
                continue
            if msg.stop_reason == "pause_turn":  # long server-side web search
                continue
            break

        # only keep complete turns (the last message must be the assistant's)
        if turn[-1]["role"] == "assistant":
            self.history.append(self._compact(turn))
        return " ".join(spoken)

    @staticmethod
    def _compact(turn):
        """Drop screenshots from memory so later requests stay small and cheap."""
        out = []
        for m in turn:
            c = m["content"]
            if m["role"] == "user" and isinstance(c, list):
                new = []
                for r in c:
                    if isinstance(r, dict) and isinstance(r.get("content"), list):
                        r = dict(r, content="[screenshot was shown here]")
                    new.append(r)
                m = {"role": "user", "content": new}
            out.append(m)
        return out


def friendly_error(e: Exception, lang: str) -> str:
    ar = lang == "ar"
    if isinstance(e, anthropic.AuthenticationError):
        return "مفتاح الـ API غلط، راجع ملف الإعدادات." if ar else "My API key was rejected, sir. Please check the settings file."
    if isinstance(e, anthropic.APIConnectionError):
        return "ما قادر أوصل للإنترنت هسي." if ar else "I can't reach the network at the moment, sir."
    if isinstance(e, anthropic.RateLimitError):
        return "في ضغط على الخدمة، جرب بعد شوية." if ar else "I'm being rate limited, sir. Try again in a moment."
    if isinstance(e, anthropic.APIStatusError) and getattr(e, "status_code", 0) == 402:
        return "رصيد الـ API خلص." if ar else "The API account seems to be out of credit, sir."
    return "حصلت مشكلة، جرب تاني." if ar else "Something went wrong on my end, sir. Please try again."
