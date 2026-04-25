import asyncio
import logging
import subprocess

import discord
from discord import app_commands
from dotenv import load_dotenv
import os

load_dotenv()

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("musicdj")

SINK_NAME = "MusicDJ"
MONITOR_SOURCE = f"{SINK_NAME}.monitor"


class MusicDJBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.sink_module_id: str | None = None

    async def setup_hook(self):
        await self.tree.sync()

    async def on_ready(self):
        log.info(f"Logged in as {self.user}")
        self._load_sink()

    def _load_sink(self):
        """Create virtual PulseAudio/PipeWire null sink."""
        try:
            result = subprocess.run(
                [
                    "pactl", "load-module", "module-null-sink",
                    f"sink_name={SINK_NAME}",
                    f"sink_properties=device.description={SINK_NAME}",
                ],
                capture_output=True, text=True, check=True,
            )
            self.sink_module_id = result.stdout.strip()
            log.info(f"Loaded sink module: {self.sink_module_id}")
        except subprocess.CalledProcessError as e:
            log.error(f"Failed to load sink: {e.stderr}")

    def _unload_sink(self):
        """Remove the virtual sink."""
        if self.sink_module_id:
            try:
                subprocess.run(
                    ["pactl", "unload-module", self.sink_module_id],
                    check=True,
                )
                log.info("Unloaded sink module")
            except subprocess.CalledProcessError as e:
                log.error(f"Failed to unload sink: {e}")
            self.sink_module_id = None

    async def close(self):
        self._unload_sink()
        await super().close()


bot = MusicDJBot()


def _make_source() -> discord.FFmpegPCMAudio:
    return discord.FFmpegPCMAudio(
        MONITOR_SOURCE,
        before_options="-f pulse",
        options="-ac 2 -ar 48000",
    )


@bot.tree.command(name="join", description="Join your voice channel and start streaming")
async def join(interaction: discord.Interaction):
    if not interaction.user.voice:
        await interaction.response.send_message("You must be in a voice channel.", ephemeral=True)
        return

    channel = interaction.user.voice.channel
    vc = interaction.guild.voice_client

    if vc and vc.is_connected():
        await vc.move_to(channel)
    else:
        vc = await channel.connect()

    if not vc.is_playing():
        vc.play(_make_source())

    await interaction.response.send_message(f"Joined **{channel.name}** and streaming audio.", ephemeral=True)


@bot.tree.command(name="leave", description="Leave the voice channel")
async def leave(interaction: discord.Interaction):
    vc = interaction.guild.voice_client
    if not vc:
        await interaction.response.send_message("Not in a voice channel.", ephemeral=True)
        return

    await vc.disconnect()
    await interaction.response.send_message("Left the voice channel.", ephemeral=True)


@bot.tree.command(name="stop", description="Stop streaming audio")
async def stop(interaction: discord.Interaction):
    vc = interaction.guild.voice_client
    if not vc or not vc.is_playing():
        await interaction.response.send_message("Nothing is playing.", ephemeral=True)
        return

    vc.stop()
    await interaction.response.send_message("Stopped streaming.", ephemeral=True)


@bot.tree.command(name="play", description="Resume streaming audio")
async def play(interaction: discord.Interaction):
    vc = interaction.guild.voice_client
    if not vc or not vc.is_connected():
        await interaction.response.send_message("Not in a voice channel. Use `/join` first.", ephemeral=True)
        return

    if vc.is_playing():
        await interaction.response.send_message("Already streaming.", ephemeral=True)
        return

    vc.play(_make_source())
    await interaction.response.send_message("Resumed streaming.", ephemeral=True)


def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        log.error("DISCORD_TOKEN not set in .env")
        return
    bot.run(token)


if __name__ == "__main__":
    main()
