from pyrogram import Client
import config


def create_client(name: str = "tg_userbot") -> Client:
    return Client(
        name=name,
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        phone_number=config.PHONE_NUMBER or None,
        workdir=config.SESSION_DIR,
    )
