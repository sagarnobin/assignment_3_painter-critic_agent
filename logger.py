"""Writes conversation_log.txt and rounds_log.md from the ADK event stream."""
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path


class RunLogger:
    """Logs every Painter/Critic event and builds a summary of each round."""

    def __init__(self, out_dir: Path, max_rounds: int):
        self.out_dir = out_dir
        self.max_rounds = max_rounds
        self.started = datetime.now()
        self.rounds = []  # one dict per round: calls, summary, critique
        self.last_author = None
        self.critic_stopped = False
        self.file = open(out_dir / "conversation_log.txt", "w", encoding="utf-8")
        self._write(f"Run started {self.started:%Y-%m-%d %H:%M:%S}, max {max_rounds} rounds")

    def log_event(self, event) -> None:
        """Log one event as it arrives."""
        if event.author == "painter" and self.last_author != "painter":
            self.rounds.append({"calls": Counter(), "summary": "", "critique": ""})
            self._write(f"\n===== Round {len(self.rounds)} =====")
        self.last_author = event.author
        if not self.rounds:
            return

        current = self.rounds[-1]
        who = event.author.upper()
        if event.error_code or event.error_message:
            self._say(f"{who} ERROR: {event.error_code} {event.error_message}")
        for part in (event.content.parts if event.content else None) or []:
            if part.text and part.text.strip() and not part.thought:
                text = part.text.strip()
                self._say(f"{who}: {text}")
                key = "critique" if event.author == "critic" else "summary"
                current[key] = f"{current[key]}\n{text}".strip()
            if part.function_call:
                call = part.function_call
                args = json.dumps(call.args or {}, ensure_ascii=False)
                self._say(f"{who} -> tool {call.name}({args})")
                if event.author == "painter":
                    current["calls"][call.name] += 1
            if part.function_response:
                response = part.function_response.response or {}
                self._say(f"TOOL    <- {response.get('result', response)}")
        if event.actions and event.actions.escalate:
            self.critic_stopped = True
        if event.author == "critic":
            self._write_rounds_log("run in progress")

    def finish(self, completed: bool) -> str:
        """Write the final summary and return why the run stopped."""
        if not completed:
            reason = "run stopped early (error or interrupted)"
        elif self.critic_stopped:
            reason = "the Critic called exit_loop"
        else:
            reason = f"the {self.max_rounds}-round limit was reached"
        self._write(f"\nRun ended after {len(self.rounds)} round(s): {reason}.")
        self.file.close()
        self._write_rounds_log(reason)
        return reason

    def _say(self, text: str) -> None:
        self._write(f"[Round {len(self.rounds)}] {text}")

    def _write(self, text: str) -> None:
        # Flush every line so a crash still leaves a usable log.
        print(text, file=self.file, flush=True)
        print(text, flush=True)

    def _write_rounds_log(self, status: str) -> None:
        lines = [
            "# Rounds log",
            "",
            f"Run started {self.started:%Y-%m-%d %H:%M:%S}.",
            "",
            "| Round | Painter tool calls | Painter summary | Critic score "
            "| Critic feedback (short) | Image |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for number, data in enumerate(self.rounds, 1):
            image = f"round_{number:03d}.png"
            lines.append(
                f"| {number} | {_calls(data['calls'])} | {_cell(data['summary'])} "
                f"| {_score(data['critique'])} | {_cell(_to_change(data['critique']))} "
                f"| [{image}]({image}) |"
            )
        lines += ["", f"**Stop reason:** {status} ({len(self.rounds)} round(s)).", ""]

        lines += ["# Full Critic reviews", ""]
        for number, data in enumerate(self.rounds, 1):
            lines += [
                f"## Round {number}",
                "",
                f"![Round {number}](round_{number:03d}.png)",
                "",
                f"**Painter:** {data['summary'] or '-'}",
                "",
                "**Critic:**",
                "",
                "```text",
                data["critique"] or "(no written feedback)",
                "```",
                "",
            ]
        (self.out_dir / "rounds_log.md").write_text("\n".join(lines), encoding="utf-8")


def _calls(calls: Counter) -> str:
    """Format tool calls, for example '7 (polygon x4, ellipse x3)'."""
    if not calls:
        return "0"
    names = ", ".join(f"{n.removeprefix('draw_')} x{c}" for n, c in calls.most_common())
    return f"{calls.total()} ({names})"


def _score(critique: str) -> str:
    match = re.search(r"SCORE:\W*(\d+(?:\.\d+)?)", critique)
    return match.group(1) if match else "-"


def _to_change(critique: str) -> str:
    match = re.search(r"TO CHANGE:(.*?)(?:NEXT STEPS|\Z)", critique, re.DOTALL)
    return match.group(1) if match else critique


def _cell(text: str, limit: int = 200) -> str:
    """Make text safe and short enough for a Markdown table cell."""
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text.replace("|", "\\|") or "-"
