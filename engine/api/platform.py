"""The bots this server serves, and one compiled graph per bot (or per user, for a bot whose
tools keep per-user data). Shared by every request: app.state.platform."""

import asyncio
import logging
from dataclasses import dataclass, field

from engine import ROOT
from engine.agent import guarded
from engine.agent import research as research_team
from engine.bot_config import BotConfig, load_bot
from engine.search.tool_registry import load_tools, uses_user_data
from engine.users.auth import User

log = logging.getLogger("api")

BOTS_DIR = ROOT / "bots"


@dataclass
class BotEntry:
    config: BotConfig
    graphs: dict = field(default_factory=dict)  # "" for a shared graph, or one per user
    build_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class Platform:
    """Everything the server shares between requests."""

    def __init__(self, checkpointer, llm):
        self.checkpointer, self.llm = checkpointer, llm
        self.bots: dict[str, BotEntry] = {}

    def load_bots(self):
        for path in sorted(BOTS_DIR.glob("*.yaml")):
            try:
                bot = load_bot(path)
            except Exception as e:  # one broken file must not take the others down
                log.error("skipping %s: %s", path.name, e)
                continue
            self.bots[bot.id] = BotEntry(bot)

    def add_bot(self, bot_id: str):
        """Serve a bot the builder just saved, without a restart (Step 15)."""
        bot = load_bot(BOTS_DIR / f"{bot_id}.yaml")
        self.bots[bot.id] = BotEntry(bot)

    async def graph_for(self, entry: BotEntry, user: User):
        # A bot whose tools keep per-user data (notes) gets one graph per user,
        # with tools bound to that user's folder; other bots share one graph.
        key = user.username if uses_user_data(entry.config) else ""
        async with entry.build_lock:
            if key not in entry.graphs:
                if entry.config.research:  # Step 14: a research team over other bots' documents
                    bots = {bot_id: e.config for bot_id, e in self.bots.items()}
                    entry.graphs[key] = research_team.build_graph(entry.config, bots, self.llm, self.checkpointer)
                else:
                    tools = await load_tools(entry.config.tools, entry.config, user=key or None)
                    entry.graphs[key] = guarded.build_graph(entry.config, tools, self.llm, self.checkpointer)
        return entry.graphs[key]
