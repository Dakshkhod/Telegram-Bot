import re
from datetime import datetime

from pyrogram import Client, filters, idle
from pyrogram.types import Message
from pyrogram.enums import ChatType
from rich.console import Console

import config
from tg_tools.chat_ref import get_chat_or_join

console = Console()


def _build_keyword_pattern(keywords: list[str]) -> re.Pattern | None:
    if not keywords:
        return None
    escaped = [re.escape(k) for k in keywords]
    return re.compile(r"\b(" + "|".join(escaped) + r")\b", re.IGNORECASE)


async def _resolve_alert_destination(app: Client) -> int:
    dest = config.ALERT_DESTINATION.strip().lower()
    if dest in ("saved", "me", "self"):
        me = await app.get_me()
        return me.id
    ch = await get_chat_or_join(app, config.ALERT_DESTINATION.strip())
    return ch.id


def _format_alert(msg: Message, matched_keywords: list[str]) -> str:
    chat_name = msg.chat.title or msg.chat.first_name or str(msg.chat.id)
    chat_link = f"@{msg.chat.username}" if msg.chat.username else str(msg.chat.id)
    text = msg.text or msg.caption or "[media without text]"

    # Telegram message link
    if msg.chat.username:
        msg_link = f"https://t.me/{msg.chat.username}/{msg.id}"
    else:
        chat_id_str = str(msg.chat.id).replace("-100", "")
        msg_link = f"https://t.me/c/{chat_id_str}/{msg.id}"

    preview = text[:500] + ("..." if len(text) > 500 else "")
    keywords_str = ", ".join(f'"{k}"' for k in matched_keywords)

    return (
        f"🔔 **Keyword Alert**\n\n"
        f"**Channel:** {chat_name} ({chat_link})\n"
        f"**Keywords matched:** {keywords_str}\n"
        f"**Time:** {msg.date.strftime('%Y-%m-%d %H:%M:%S') if msg.date else 'N/A'}\n"
        f"**Link:** [Open Message]({msg_link})\n\n"
        f"**Preview:**\n{preview}"
    )


async def start_monitoring(app: Client):
    keyword_pattern = _build_keyword_pattern(config.KEYWORDS)

    if not keyword_pattern:
        console.print("[bold red]✗ No keywords configured in .env[/]")
        return
    if not config.MONITOR_CHANNELS:
        console.print("[bold red]✗ No channels configured in .env[/]")
        return

    async with app:
        alert_dest = await _resolve_alert_destination(app)

        chat_ids: list[int] = []
        resolved_names: list[str] = []
        for c in config.MONITOR_CHANNELS:
            try:
                chat = await get_chat_or_join(app, c.strip())
                chat_ids.append(chat.id)
                resolved_names.append(chat.title or chat.first_name or str(chat.id))
            except Exception as e:
                console.print(f"[bold red]✗ Cannot open channel `{c}`: {e}[/]")
                return

        console.print("\n[bold cyan]🔍 Keyword Alert Monitor[/]\n")
        console.print(f"  [bold]Channels:[/] {', '.join(resolved_names)}")
        console.print(f"  [bold]Keywords:[/] {', '.join(config.KEYWORDS)}")
        dest_label = "Saved Messages" if config.ALERT_DESTINATION.lower() in ("saved", "me", "self") else config.ALERT_DESTINATION
        console.print(f"  [bold]Alerts to:[/] {dest_label}")
        console.print(f"\n  [dim]Listening... Press Ctrl+C to stop.[/]\n")

        @app.on_message(filters.chat(chat_ids))
        async def on_new_message(client: Client, msg: Message):
            content = (msg.text or msg.caption or "").strip()
            if not content:
                return

            found = keyword_pattern.findall(content)
            if not found:
                return

            unique_matches = list(dict.fromkeys(k.lower() for k in found))
            chat_name = msg.chat.title or msg.chat.first_name or str(msg.chat.id)
            console.print(
                f"  [green]✓[/] Match in [bold]{chat_name}[/]: "
                f"{', '.join(unique_matches)} "
                f"[dim]({msg.date.strftime('%H:%M:%S') if msg.date else ''})[/]"
            )

            alert_text = _format_alert(msg, unique_matches)
            try:
                await client.send_message(alert_dest, alert_text, disable_web_page_preview=True)
            except Exception as e:
                console.print(f"  [yellow]⚠ Failed to send alert: {e}[/]")

        await idle()
