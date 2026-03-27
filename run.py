import argparse
import asyncio
import sys

from rich.console import Console

import config
from tg_tools.chat_ref import normalize_chat_ref
from tg_tools.client import create_client
from tg_tools.backup import backup_channel
from tg_tools.alert import start_monitoring
from tg_tools.discover import discover_channels
from tg_tools.bot import setup_and_run

console = Console()


def validate_config():
    if not config.API_ID or not config.API_HASH:
        console.print(
            "[bold red]✗ API_ID and API_HASH are required.[/]\n"
            "  1. Go to https://my.telegram.org/apps\n"
            "  2. Create an app and copy your API_ID and API_HASH\n"
            "  3. Set them in the .env file\n"
        )
        sys.exit(1)


def cmd_backup(args):
    validate_config()
    app = create_client("tg_backup")
    ch = normalize_chat_ref(args.channel.strip())
    if (args.forward or "").strip():
        fwd: str | int | None = normalize_chat_ref(args.forward.strip())
    elif config.BACKUP_FORWARD_TO:
        fwd = normalize_chat_ref(config.BACKUP_FORWARD_TO)
    else:
        fwd = None
    asyncio.run(
        backup_channel(
            app,
            channel=ch,
            download_media=not args.no_media,
            limit=args.limit,
            forward_to=fwd,
        )
    )


def cmd_alert(args):
    validate_config()

    if args.channels:
        config.MONITOR_CHANNELS = [c.strip() for c in args.channels.split(",") if c.strip()]
    if args.keywords:
        config.KEYWORDS = [k.strip().lower() for k in args.keywords.split(",") if k.strip()]

    app = create_client("tg_alert")
    asyncio.run(start_monitoring(app))


def cmd_discover(args):
    validate_config()
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    if not keywords:
        console.print("[bold red]✗ Provide at least one keyword.[/]")
        sys.exit(1)

    app = create_client("tg_discover")
    asyncio.run(
        discover_channels(
            app,
            keywords=keywords,
            search_depth=args.depth,
            export_format=args.export,
            enrich=not args.fast,
        )
    )


def cmd_bot(args):
    validate_config()
    app = create_client("tg_bot")
    setup_and_run(app)


def main():
    parser = argparse.ArgumentParser(
        description="Telegram Tools — Backup, Alerts, Discovery & Interactive Bot",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python run.py bot                                  ← start the interactive bot
  python run.py backup @channelusername
  python run.py backup @channelusername --forward @YourArchive
  python run.py backup -100123456789 --limit 500 --no-media
  python run.py alert
  python run.py alert --keywords "bitcoin,ethereum" --channels "channel1,channel2"
  python run.py discover "machine learning,AI news"
  python run.py discover "crypto trading" --depth 500 --export csv
        """,
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # --- backup ---
    p_backup = subparsers.add_parser("backup", help="Backup a channel's messages and media")
    p_backup.add_argument("channel", help="Channel username (@name), link, or numeric ID")
    p_backup.add_argument("--limit", type=int, default=0, help="Max messages to fetch (0 = all)")
    p_backup.add_argument("--no-media", action="store_true", help="Skip downloading media files")
    p_backup.add_argument("--forward", default=None, help="Also forward all messages to this channel (@username or id)")
    p_backup.set_defaults(func=cmd_backup)

    # --- alert ---
    p_alert = subparsers.add_parser("alert", help="Monitor channels for keyword matches")
    p_alert.add_argument("--channels", help="Override MONITOR_CHANNELS from .env (comma-separated)")
    p_alert.add_argument("--keywords", help="Override KEYWORDS from .env (comma-separated)")
    p_alert.set_defaults(func=cmd_alert)

    # --- discover ---
    p_discover = subparsers.add_parser("discover", help="Find channels across Telegram by keywords")
    p_discover.add_argument("keywords", help="Comma-separated keywords to search for")
    p_discover.add_argument("--depth", type=int, default=300, help="Messages to scan per keyword in global search (default: 300)")
    p_discover.add_argument("--export", choices=["json", "csv"], default=None, help="Export results to file")
    p_discover.add_argument("--fast", action="store_true", help="Skip fetching full channel details (faster but less info)")
    p_discover.set_defaults(func=cmd_discover)

    # --- bot ---
    p_bot = subparsers.add_parser("bot", help="Run interactive bot (control via Saved Messages)")
    p_bot.set_defaults(func=cmd_bot)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
