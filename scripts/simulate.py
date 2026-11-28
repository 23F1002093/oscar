"""Demo without a real meeting: load a brief, replay a transcript, escalate in the terminal, write the report.

    python scripts/simulate.py                      # interactive escalations
    python scripts/simulate.py --auto approve       # or reject / timeout, for a hands-free demo
    python scripts/simulate.py --discord            # escalate to your Discord instead
"""
import argparse
import asyncio
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import store  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.escalation.console import ConsoleEscalator  # noqa: E402
from app.meeting.simulator import ConsoleChat, replay  # noqa: E402
from app.models import MeetingBrief  # noqa: E402
from app.session import MeetingSession  # noqa: E402


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--brief", default=ROOT / "samples" / "brief.yaml", type=Path)
    p.add_argument("--transcript", default=ROOT / "samples" / "transcript.txt", type=Path)
    p.add_argument("--auto", choices=["approve", "reject", "timeout"])
    p.add_argument("--discord", action="store_true")
    p.add_argument("--delay", type=float, default=0.3)
    a = p.parse_args()

    brief = MeetingBrief.model_validate(yaml.safe_load(a.brief.read_text(encoding="utf-8")))
    brief.rules = store.load_default_rules()
    meeting_id = store.new_meeting(brief)
    s = get_settings()
    print(f"Meeting {meeting_id}: {brief.title}  (assistant: {s.bot_name}, model: {s.model})\n")

    if a.discord:
        from app.escalation.discord_bot import DiscordEscalator
        esc = DiscordEscalator(s.discord_bot_token, s.discord_user_id)
        await esc.start()
    else:
        esc = ConsoleEscalator(auto_answer=a.auto)

    await replay(MeetingSession(meeting_id, ConsoleChat(), esc), a.transcript, a.delay)
    report = s.data_dir / "meetings" / meeting_id / "report.md"
    print(f"\nReport: {report}\n")
    print(report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    asyncio.run(main())
