import asyncio
import csv
import json
import os
from datetime import datetime
from pyrogram import Client, raw, utils
from pyrogram.enums import ChatType
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn

import config

console = Console()

CHAT_TYPE_LABELS = {
    ChatType.CHANNEL: "Channel",
    ChatType.SUPERGROUP: "Supergroup",
    ChatType.GROUP: "Group",
}


def _format_count(n: int | None) -> str:
    if n is None:
        return "?"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def _peer_id_from_raw_chat(chat: raw.base.Chat) -> int | None:
    if isinstance(chat, raw.types.Channel):
        return utils.get_peer_id(raw.types.PeerChannel(chat.id))
    if isinstance(chat, raw.types.Chat):
        return -chat.id
    return None


async def _search_contacts_global_directory(app: Client, query: str) -> dict:
    """Telegram directory search — only ``Found.results`` (global), not ``my_results`` (your chats)."""
    channels = {}
    try:
        result = await app.invoke(raw.functions.contacts.Search(q=query, limit=100))
        if not isinstance(result, raw.types.contacts.Found):
            return channels

        global_peer_ids: set[int] = set()
        for peer in result.results:
            try:
                global_peer_ids.add(utils.get_peer_id(peer))
            except (ValueError, TypeError):
                continue

        for chat in result.chats:
            cid = _peer_id_from_raw_chat(chat)
            if cid is None or cid not in global_peer_ids:
                continue
            if hasattr(chat, "megagroup") and chat.megagroup:
                chat_type = "Supergroup"
            elif hasattr(chat, "broadcast") and chat.broadcast:
                chat_type = "Channel"
            else:
                chat_type = "Group"

            uname = getattr(chat, "username", None)
            channels[cid] = {
                "id": cid,
                "title": chat.title,
                "username": uname if uname else None,
                "type": chat_type,
                "members": getattr(chat, "participants_count", None),
                "source": "telegram_directory",
                "message_hits": 0,
            }
    except Exception as e:
        console.print(f"  [yellow]⚠ contacts.Search failed: {e}[/]")
    return channels


async def _load_subscribed_chat_ids(app: Client, limit: int = 2000) -> set[int]:
    """Channel / group IDs you already have in your dialog list."""
    ids: set[int] = set()
    try:
        async for dialog in app.get_dialogs(limit=limit):
            if dialog.chat and dialog.chat.type in (
                ChatType.CHANNEL,
                ChatType.SUPERGROUP,
                ChatType.GROUP,
            ):
                ids.add(dialog.chat.id)
    except Exception:
        pass
    return ids


async def _search_global_messages(
    app: Client,
    query: str,
    limit: int = 300,
    subscribed_ids: set[int] | None = None,
) -> dict:
    """messages.searchGlobal — biased toward your indexed dialogs; use for extra hits only."""
    channels = {}
    subscribed_ids = subscribed_ids or set()
    try:
        async for msg in app.search_global(query, limit=limit):
            if not msg.chat:
                continue
            if msg.chat.type not in (ChatType.CHANNEL, ChatType.SUPERGROUP, ChatType.GROUP):
                continue

            cid = msg.chat.id
            if cid in channels:
                channels[cid]["message_hits"] += 1
            else:
                channels[cid] = {
                    "id": cid,
                    "title": msg.chat.title or str(cid),
                    "username": msg.chat.username,
                    "type": CHAT_TYPE_LABELS.get(msg.chat.type, "Other"),
                    "members": msg.chat.members_count,
                    "source": "message_search",
                    "message_hits": 1,
                    "in_my_chats": cid in subscribed_ids,
                }
            channels[cid]["in_my_chats"] = cid in subscribed_ids
    except Exception as e:
        console.print(f"  [yellow]⚠ Global message search failed: {e}[/]")
    return channels


async def _enrich_channel(app: Client, channel: dict) -> dict:
    """Fetch full chat info for member count and description."""
    try:
        if channel.get("username"):
            chat = await app.get_chat(f"@{channel['username']}")
        else:
            chat = await app.get_chat(channel["id"])
        channel["members"] = chat.members_count or channel.get("members")
        channel["description"] = chat.description or ""
        channel["verified"] = getattr(chat, "is_verified", False)
    except Exception:
        channel["description"] = ""
        channel["verified"] = False
    return channel


def _merge_sources(a: str, b: str) -> str:
    if a == b:
        return a
    return "mixed"


async def discover_channels_inner(
    app: Client,
    keywords: list[str],
    search_depth: int = 300,
    enrich: bool = True,
    status_callback=None,
) -> list[dict]:
    """
    Run discovery on an already-started client.

    Uses Telegram's public directory (contacts.Search ``results`` only), then optional
    message global search (skewed toward your dialogs — ranked lower).
    """
    subscribed = await _load_subscribed_chat_ids(app)
    all_channels: dict[int, dict] = {}

    for kw in keywords:
        if status_callback:
            await status_callback(f"Directory search: **{kw}**")

        directory = await _search_contacts_global_directory(app, kw)
        for cid, ch in directory.items():
            ch["in_my_chats"] = cid in subscribed
            if cid in all_channels:
                all_channels[cid]["message_hits"] += ch.get("message_hits", 0)
                all_channels[cid]["source"] = _merge_sources(
                    all_channels[cid]["source"], ch["source"]
                )
            else:
                all_channels[cid] = dict(ch)
        await asyncio.sleep(1)

        if status_callback:
            await status_callback(f"Message index (optional): **{kw}**")

        msg_hits = await _search_global_messages(
            app, kw, limit=search_depth, subscribed_ids=subscribed
        )
        for cid, ch in msg_hits.items():
            ch["in_my_chats"] = cid in subscribed
            if cid in all_channels:
                all_channels[cid]["message_hits"] += ch.get("message_hits", 0)
                all_channels[cid]["source"] = _merge_sources(
                    all_channels[cid]["source"], ch["source"]
                )
                for key in ("title", "username", "members", "type"):
                    if key in ch and (not all_channels[cid].get(key)) and ch.get(key):
                        all_channels[cid][key] = ch[key]
            else:
                all_channels[cid] = dict(ch)
        await asyncio.sleep(1)

    for cid, ch in all_channels.items():
        ch["in_my_chats"] = cid in subscribed

    if enrich and all_channels:
        if status_callback:
            await status_callback(f"Enriching **{len(all_channels)}** channels…")
        batch = 0
        for cid in list(all_channels.keys()):
            all_channels[cid] = await _enrich_channel(app, all_channels[cid])
            batch += 1
            if batch % 15 == 0:
                await asyncio.sleep(2)

    ranked = sorted(
        all_channels.values(),
        key=lambda c: (
            1 if c.get("in_my_chats") else 0,
            1 if c.get("source") == "message_search" else 0,
            -(c.get("members") or 0),
            -(c.get("message_hits") or 0),
        ),
    )
    return ranked


async def discover_channels(
    app: Client,
    keywords: list[str],
    search_depth: int = 300,
    export_format: str | None = None,
    enrich: bool = True,
):
    async with app:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Discovering…", total=None)

            async def _cb(msg: str):
                progress.update(task, description=msg)

            ranked = await discover_channels_inner(
                app, keywords, search_depth, enrich, status_callback=_cb
            )

        _print_results(ranked, keywords)

        if export_format:
            _export_results(ranked, keywords, export_format)

        return ranked


def _print_results(channels: list[dict], keywords: list[str]):
    console.print(f"\n[bold cyan]🔍 Found {len(channels)} channels for: {', '.join(keywords)}[/]\n")

    if not channels:
        console.print("[dim]No channels found. Try broader keywords.[/]")
        return

    table = Table(show_header=True, header_style="bold magenta", show_lines=False, pad_edge=True)
    table.add_column("#", style="dim", width=4, justify="right")
    table.add_column("New", width=5, justify="center")
    table.add_column("Channel", min_width=25)
    table.add_column("Type", width=12)
    table.add_column("Members", width=10, justify="right")
    table.add_column("Hits", width=6, justify="right")
    table.add_column("Username", min_width=15)
    table.add_column("Description", max_width=40, no_wrap=True)

    for i, ch in enumerate(channels[:50], 1):
        verified_badge = " ✓" if ch.get("verified") else ""
        title = ch["title"][:30] + verified_badge
        desc = (ch.get("description") or "")[:40].replace("\n", " ")
        username = f"@{ch['username']}" if ch.get("username") else "[dim]private[/]"

        is_new = not ch.get("in_my_chats", False)
        table.add_row(
            str(i),
            "yes" if is_new else "—",
            title,
            ch["type"],
            _format_count(ch.get("members")),
            str(ch["message_hits"]),
            username,
            desc,
        )

    console.print(table)

    if len(channels) > 50:
        console.print(f"\n[dim]  ... and {len(channels) - 50} more. Use --export to see all.[/]")
    console.print()


def _export_results(channels: list[dict], keywords: list[str], fmt: str):
    os.makedirs(config.BACKUP_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    kw_slug = "_".join(keywords[:3])[:30]

    if fmt == "json":
        filepath = os.path.join(config.BACKUP_DIR, f"discover_{kw_slug}_{timestamp}.json")
        export_data = []
        for ch in channels:
            export_data.append({
                "id": ch["id"],
                "title": ch["title"],
                "username": ch.get("username"),
                "type": ch["type"],
                "members": ch.get("members"),
                "description": ch.get("description", ""),
                "verified": ch.get("verified", False),
                "message_hits": ch["message_hits"],
                "source": ch.get("source", ""),
                "in_my_chats": ch.get("in_my_chats", False),
                "link": f"https://t.me/{ch['username']}" if ch.get("username") else None,
            })
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(export_data, f, indent=2, ensure_ascii=False)

    elif fmt == "csv":
        filepath = os.path.join(config.BACKUP_DIR, f"discover_{kw_slug}_{timestamp}.csv")
        with open(filepath, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=[
                "id", "title", "username", "type", "members",
                "description", "verified", "message_hits", "source",
                "in_my_chats", "link",
            ])
            writer.writeheader()
            for ch in channels:
                writer.writerow({
                    "id": ch["id"],
                    "title": ch["title"],
                    "username": ch.get("username", ""),
                    "type": ch["type"],
                    "members": ch.get("members", ""),
                    "description": (ch.get("description") or "").replace("\n", " "),
                    "verified": ch.get("verified", False),
                    "message_hits": ch["message_hits"],
                    "source": ch.get("source", ""),
                    "in_my_chats": ch.get("in_my_chats", False),
                    "link": f"https://t.me/{ch['username']}" if ch.get("username") else "",
                })
    else:
        console.print(f"[yellow]Unknown export format: {fmt}. Use 'json' or 'csv'.[/]")
        return

    console.print(f"[green]✓ Exported {len(channels)} channels to:[/] {filepath}")
