"""Normalize @usernames, numeric IDs, and t.me links for Pyrogram."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:
    from pyrogram import Client

# Private invite: t.me/+xxxx or t.me/joinchat/xxxx (same as Pyrogram's invite matcher)
_INVITE_LINK = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:t(?:elegram)?\.(?:org|me|dog)/)(?:\+|joinchat/)([\w-]+)/?\s*$",
    re.IGNORECASE,
)
# Public channel / user: t.me/username (not + or joinchat)
_PUBLIC_TM = re.compile(
    r"^(?:https?://)?(?:www\.)?(?:t(?:elegram)?\.(?:org|me|dog)/)(?:s/)?([a-zA-Z][a-zA-Z0-9_]{3,31})/?\s*$",
    re.IGNORECASE,
)


def normalize_chat_ref(value: str) -> str | int:
    """
    Accepts:
    - Numeric chat id: -100123..., 12345
    - @username or username
    - https://t.me/+InviteHash, t.me/+InviteHash, joinchat/…
    - https://t.me/public_channel, t.me/s/channel
    """
    s = (value or "").strip()
    if not s:
        raise ValueError("Empty chat reference")

    if re.fullmatch(r"-?\d+", s):
        return int(s)

    m_inv = _INVITE_LINK.match(s)
    if m_inv:
        return f"https://t.me/+{m_inv.group(1)}"

    m_pub = _PUBLIC_TM.match(s)
    if m_pub:
        return f"@{m_pub.group(1)}"

    if s.startswith("@"):
        return s
    return f"@{s.lstrip('@')}"


async def get_chat_or_join(client: Client, ref: Union[str, int]):
    """
    Resolve chat; if the ref is an invite link and the account is not a member yet,
    join first (required before history / backup).
    """
    from pyrogram.types import ChatPreview

    if isinstance(ref, str):
        ref = normalize_chat_ref(ref)

    chat = await client.get_chat(ref)
    if isinstance(chat, ChatPreview):
        invite = ref if isinstance(ref, str) else str(ref)
        chat = await client.join_chat(invite)
    return chat
