# AI Telegram Post Generator

Сервис собирает новости с RSS/HTML и Telegram-каналов, фильтрует их, генерирует посты через OpenAI и публикует в Telegram через бота BotFather или Telethon.

## Архитектура

Проект разделён по ответственности:

- `app/routers` и `app/schemas` — HTTP API и контракты запросов/ответов.
- `app/services` — прикладные сценарии сбора и генерации.
- `app/domain` — правила фильтрации, идентификации новостей, валидации источников и доменные статусы.
- `app/repositories`, `app/db`, `app/models` — доступ к PostgreSQL и ORM-модели.
- `app/news_parser`, `app/ai`, `app/telegram`, `app/infrastructure` — адаптеры внешних систем (сайты, OpenAI, Telegram и Redis).
- `app/celery_tasks` — фоновые точки входа и планирование; `celery_worker.py` — конфигурация Celery.
- `app/core` — конфигурация приложения и настройка логирования.

HTTP-ошибки формируются на API-слое; репозитории возвращают данные или `None` и не импортируют FastAPI. Доменные правила не читают конфигурацию и не зависят от ORM. Настройки фильтров передаются в доменные функции из прикладного слоя.

## Быстрый запуск

### Docker Compose

```bash
cp .env.example .env
docker compose up -d --build
docker compose ps
```

API: `http://localhost:8000`  
Swagger: `http://localhost:8000/docs`  
RabbitMQ: `http://localhost:15672`  

Миграции применяются автоматически при запуске API-сервиса.

### Локальный запуск

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Запуск Celery:

```bash
celery -A celery_worker worker -Q default -c 2 -n default@%%h
celery -A celery_worker worker -Q collect_telegram -c 1 -n telegram@%%h
celery -A celery_worker beat -s /tmp/celerybeat-schedule
```

## Переменные окружения

### Базы данных и очереди

- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`
- `POSTGRES_HOST`, `POSTGRES_PORT`
- `RABBITMQ_USER`, `RABBITMQ_PASSWORD`, `RABBITMQ_HOST`, `RABBITMQ_PORT`
- `REDIS_HOST`, `REDIS_PORT`

### OpenAI

- `OPENAI_API_KEY` — обязательный ключ для генерации постов
- `OPENAI_MODEL` — например, `gpt-4o-mini`
- `OPENAI_TIMEOUT`, `OPENAI_MAX_RETRIES`, `OPENAI_MAX_TOKENS`
- `OPENAI_TEMPERATURE` — необязательная температура

### Telegram

Для публикации через BotFather:

- `TG_BOT_TOKEN`
- `TG_CHANNEL` — `@channel_name` или числовой ID вида `-100...`

Получить токен: создать или выбрать бота через `@BotFather`, получить токен `/token`.
Бота нужно добавить администратором канала с разрешением на публикацию.

Для чтения Telegram-каналов через Telethon:

- `TG_API_ID`
- `TG_API_HASH`
- `TG_SESSION`

Получить Session можно интерактивно:

```bash
python -m app.telegram.bot
```

Если `TG_BOT_TOKEN` не указан, публикация использует Telethon-fallback.

### Сбор и фильтрация

- `PARSE_LIMIT`
- `PARSE_SINSE_HOURS`
- `HTTP_TIMEOUT`
- `DEDUP_TTL_DAYS`
- `FILTER_LANGUAGES` — языки через запятую, например `ru,en`
- `FILTER_SOURCES` — имена источников через запятую
- `COLLECT_INTERVAL_MINUTES`

## API

Интерактивная документация: `GET /docs`.

### Источники

- `GET /api/v1/sources/` — список источников
- `POST /api/v1/sources/` — создать источник
- `GET /api/v1/sources/{source_id}` — получить источник
- `PATCH /api/v1/sources/{source_id}` — изменить имя или enabled
- `DELETE /api/v1/sources/{source_id}` — удалить источник

Пример сайта:

```bash
curl -X POST http://localhost:8000/api/v1/sources/ \
  -H 'Content-Type: application/json' \
  -d '{"type":"site","name":"BBC News","url":"https://feeds.bbci.co.uk/news/rss.xml","enabled":true}'
```

Пример Telegram-источника:

```bash
curl -X POST http://localhost:8000/api/v1/sources/ \
  -H 'Content-Type: application/json' \
  -d '{"type":"tg","name":"Telegram News","url":"@channelname","enabled":true}'
```

### Ключевые слова

- `GET /api/v1/keywords/`
- `POST /api/v1/keywords/`
- `PATCH /api/v1/keywords/{keyword_id}`
- `DELETE /api/v1/keywords/{keyword_id}`

```bash
curl -X POST http://localhost:8000/api/v1/keywords/ \
  -H 'Content-Type: application/json' \
  -d '{"word":"экономика"}'
```

### Сбор и генерация

- `POST /api/v1/pipeline-run` — запустить сбор новостей
- `POST /api/v1/generate?news_id=...` — сгенерировать и опубликовать пост
- `GET /api/v1/posts/?limit=50&offset=0` — история постов с данными исходной новости
- `GET /api/v1/tasks/{task_id}` — состояние Celery-задачи
- `GET /api/v1/filters` — текущие фильтры

Плановый и ручной сбор после завершения обоих парсеров автоматически ставит новые новости в очередь генерации и публикации. Повторно обнаруженные записи не попадают в эту очередь.

Статусы Celery: `PENDING`, `STARTED`, `SUCCESS`, `FAILURE`.

Статусы Celery: `PENDING`, `STARTED`, `SUCCESS`, `FAILURE`.

### Защита от повторной генерации

Каждая новость может иметь только один объект `Post`. Повторный вызов генерации:

- для конкретного `news_id` не создаёт второй пост;
- при генерации без `news_id` выбирает только новость, у которой ещё нет поста;
- сохраняет Telegram `message_id` в поле `telegram_message_id` после успешной публикации.

При сохранении также сравниваются нормализованные заголовок и основной текст новости; уникальные ограничения в PostgreSQL защищают от дублей при параллельном сборе.

Вычисленный Telegram ID доступен в ответе задачи и в записи Post через API схемы.

## Тесты

```bash
python -m unittest discover -s test -p 'test_*.py'
```

Покрываются unit-сценарии парсинга, фильтрации, дедупликации, роутеров и генерации, а также HTTP-интеграция FastAPI.
