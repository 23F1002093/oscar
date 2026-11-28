"""Escalation over Discord DM with Approve / Reject / Reply buttons.

Setup (once):
1. https://discord.com/developers/applications -> New Application -> Bot -> copy token into DISCORD_BOT_TOKEN.
2. OAuth2 -> URL Generator -> scope "bot" -> open the URL and add the bot to any server you're in
   (bots can only DM users who share a server with them).
3. Put your own user id in DISCORD_USER_ID.
"""
from __future__ import annotations

import asyncio
import logging

import discord

from ..models import EscalationResult

log = logging.getLogger("discord")


class _ReplyModal(discord.ui.Modal, title="Reply in the meeting"):
    answer = discord.ui.TextInput(label="What should the assistant say?", style=discord.TextStyle.paragraph)

    def __init__(self, fut: asyncio.Future):
        super().__init__()
        self.fut = fut

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not self.fut.done():
            self.fut.set_result(EscalationResult(approved=True, reply_text=str(self.answer)))
        await interaction.response.send_message("Sent to the meeting.", ephemeral=True)


class _EscalationView(discord.ui.View):
    def __init__(self, fut: asyncio.Future, timeout: int, has_proposal: bool):
        super().__init__(timeout=timeout)
        self.fut = fut
        if not has_proposal:
            self.remove_item(self.approve)

    async def _finish(self, interaction: discord.Interaction, result: EscalationResult, label: str):
        if not self.fut.done():
            self.fut.set_result(result)
        for child in self.children:
            child.disabled = True
        await interaction.response.edit_message(content=interaction.message.content + f"\n**→ {label}**", view=self)

    @discord.ui.button(label="Approve", style=discord.ButtonStyle.success)
    async def approve(self, interaction: discord.Interaction, _):
        await self._finish(interaction, EscalationResult(approved=True), "Approved")

    @discord.ui.button(label="Reject", style=discord.ButtonStyle.danger)
    async def reject(self, interaction: discord.Interaction, _):
        await self._finish(interaction, EscalationResult(approved=False), "Rejected")

    @discord.ui.button(label="Reply…", style=discord.ButtonStyle.primary)
    async def reply(self, interaction: discord.Interaction, _):
        await interaction.response.send_modal(_ReplyModal(self.fut))


class DiscordEscalator:
    def __init__(self, token: str, user_id: int):
        self.token = token
        self.user_id = user_id
        self.client = discord.Client(intents=discord.Intents.default())
        self._ready = asyncio.Event()

        @self.client.event
        async def on_ready():
            log.info("Discord connected as %s", self.client.user)
            self._ready.set()

    async def start(self) -> None:
        asyncio.create_task(self.client.start(self.token))
        await asyncio.wait_for(self._ready.wait(), timeout=30)

    async def ask(self, meeting_title: str, question: str, proposed_reply: str, timeout: int) -> EscalationResult:
        await self._ready.wait()
        user = await self.client.fetch_user(self.user_id)
        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        text = f"**Oscar** · **{meeting_title}** needs you\n> {question}"
        if proposed_reply:
            text += f"\n\nIf you approve, I'll say:\n> {proposed_reply}"
        text += f"\n_(answer within {timeout}s)_"
        await user.send(text, view=_EscalationView(fut, timeout, bool(proposed_reply)))
        try:
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            await user.send("⏱️ No answer in time. I told them you'll follow up after the meeting.")
            return EscalationResult()
