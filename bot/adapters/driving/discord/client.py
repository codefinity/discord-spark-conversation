"""The Discord client: receives events and interactions from Discord and hands them to the core (driving adapter)."""

import logging

import discord
from discord import app_commands

from bot.adapters.driving.discord.ui.add_topic import CardButton, SentDrafts, add_topic_command
from bot.adapters.driving.discord.ui.messages import report_failure
from bot.adapters.driving.discord.ui.review import ReviewButton, check_admin_channels
from bot.adapters.driving.discord.ui.spark import ReactionButton, SparkButton, spark_command
from bot.adapters.driving.discord.use_cases import DiscordUseCases
from bot.core.domain.subject import Subjects

log = logging.getLogger(__name__)


class SparkClient(discord.Client):
    def __init__(self, *, subjects: Subjects, admin_channel_ids: frozenset[int]) -> None:
        intents = discord.Intents.none()
        intents.guilds = True  # servers and their channels
        # Privileged (turned on in the Developer Portal): every member's roles,
        # to check what they can see and whether they are an admin.
        intents.members = True
        # The bot answers in a voice channel's chat but never joins its audio,
        # so it needs no voice libraries (PyNaCl, davey). Without this,
        # discord.py warns at every start that "voice will NOT be supported".
        discord.VoiceClient.warn_nacl = False
        discord.VoiceClient.warn_dave = False
        super().__init__(intents=intents)
        # The conversation channels, and the subject of each, whose topics it sparks.
        self.subjects = subjects
        # Where each server's admins review topics (ui/review.py).
        self.admin_channel_ids = admin_channel_ids
        self.tree = app_commands.CommandTree(self)
        self.tree.add_command(spark_command)
        self.tree.add_command(add_topic_command)
        self.tree.error(self._on_app_command_error)
        # The /addtopic cards already submitted, so a second click doesn't submit them again.
        self.sent_drafts = SentDrafts()
        self._use_cases: DiscordUseCases | None = None

    # The use cases need a ChatPlatform, which needs this client, so main.py
    # sets them after creating the client instead of passing them in.
    @property
    def use_cases(self) -> DiscordUseCases:
        if self._use_cases is None:
            raise RuntimeError("main.py must set use_cases before the bot starts")
        return self._use_cases

    @use_cases.setter
    def use_cases(self, use_cases: DiscordUseCases) -> None:
        self._use_cases = use_cases

    async def setup_hook(self) -> None:
        # Handle clicks on every button (Like, Dislike, New topic, the /addtopic
        # card's, Accept and Reject), including those sent before a restart.
        self.add_dynamic_items(ReactionButton, SparkButton, CardButton, ReviewButton)
        # Register /sparkconversation and /addtopic with Discord. It replaces
        # the bot's global commands with the ones in the tree, so it is safe to
        # run on every start.
        await self.tree.sync()

    async def on_ready(self) -> None:
        # Also called after Discord drops the connection and the bot reconnects.
        for subject in self.subjects.names:
            for channel_id in self.subjects.channels_of(subject):
                channel = self.get_channel(channel_id)
                if isinstance(channel, discord.VoiceChannel):
                    log.info(
                        "Serving conversation channel %r in %r, subject %r", channel.name, channel.guild.name, subject
                    )
                else:
                    log.error(
                        "Conversation channel %s of subject %r in SUBJECTS is not a voice channel the bot can see",
                        channel_id,
                        subject,
                    )
        # Where the review cards of suggested topics go.
        check_admin_channels(self)

    async def _on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        original = error.original if isinstance(error, app_commands.CommandInvokeError) else error
        await report_failure(interaction, original)
