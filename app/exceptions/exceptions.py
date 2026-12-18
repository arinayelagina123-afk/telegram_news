
class TelegramNotConfigured(RuntimeError):
    pass
class PublishError(Exception):
    """Этот пост не опубликовать: повтор не поможет - статус failed"""


class PublishConfigError(Exception):
    """Канал не неайден или нет прав. Нужен человек, посты остаются generated"""
    

class PublishFloodWait(Exception):
    """Telegram просит паузу: поавторить позже"""
    
    def __init__(self, seconds: int):
        super().__init__(f'FloodWait подождать {seconds} с')
        self.seconds: int = seconds
        

class PublishUnavailable(Exception):
    """Временная проблема"""
    
class AIError(Exception):
    """Запрос не выполнить, повтор не может"""
    pass


class AIConfigError(AIError):
    """Проблема настройки: ключ, модель, баланс. Нужен человек"""
    pass


class AIUnavailable(AIError):
    """Временная недоступность: повторить позже"""
    pass

class SiteParseException(Exception):
    pass
class TelegramParseError(Exception):
    pass

class TelegramPublishError(PublishError):
    """Telegram Bot API or Telethon publishing configuration/request error."""
