import re
from app.core.config import settings
from app.domain.enums import SourceType
from telethon import TelegramClient
from telethon.errors import (
    ChannelPrivateError,
    ChatAdminRequiredError,
    ChatWriteForbiddenError,
    FloodWaitError,
    MessageTooLongError,
    RPCError,
    ServerError
)
SITE_URL_RE = re.compile(r'^https?://[^\s/$.?#][^\s]*$', re.IGNORECASE)
TG_URL_RE = re.compile(
    r'^(?:@|(?:https?://)?t\.me/)?([a-z][a-z0-9_]{3,30}[a-z0-9])/?$',
    re.IGNORECASE,
)


def normalize_source_url(source_type: SourceType, url: str) -> str:
    """Validate and normalize site URLs and public Telegram channel links."""
    if source_type is SourceType.site:
        if not SITE_URL_RE.match(url):
            raise ValueError('для сайта нужен url вида https://example.com')
        return url

    match = TG_URL_RE.match(url)
    if not match:
        raise ValueError('для Telegram нужен @channel или https://t.me/channel')
    return f'https://t.me/{match.group(1).lower()}'