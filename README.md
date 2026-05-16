# Bitget Trading Bot

Автоматизированный торговый бот для платформы Bitget, который прослушивает сигналы из Telegram и автоматически открывает позиции на фьючерсах.

## Особенности

- Автоматическое размещение ордеров на основе сигналов Telegram
- Поддержка одновременной торговли по нескольким парам
- Установка стоп-лосса и тейк-профита
- Асинхронная архитектура для высокой производительности
- Стриминг цен в реальном времени
- Механизм повторных попыток при ошибках
- Логирование всех операций
- Поддержка изолированного маржин-трейдинга

## Требования

- Python 3.8+
- Аккаунт на [Bitget](https://bitget.com)
- Телеграм аккаунт с доступом к API
- Телеграм бот для уведомлений

## Установка

### 1. Клонирование репозитория
```bash
git clone 
cd bitget
```

### 2. Создание виртуального окружения
```bash
python -m venv .venv
.venv\Scripts\activate  # На Windows
source .venv/bin/activate  # На Linux/Mac
```

### 3. Установка зависимостей
```bash
pip install -r req.txt
```

## Конфигурация

### Переменные окружения
Заполните файл settings.example.py необходимыми настройками и переменными, переименуйте в settings.py

```
# Bitget API
BITGET_API_KEY=your_api_key
BITGET_SECRET_KEY=your_secret_key
BITGET_PASSPHRASE=your_passphrase
BITGET_BASE_URL=https://api.bitget.com

# Telegram Bot
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id

# Telegram Account (для прослушивания сигналов)
TELEGRAM_API_ID=your_api_id
TELEGRAM_API_HASH=your_api_hash
TELEGRAM_SESSION=session_name
SIGNAL_CHAT=chat_username_or_id
```

Отредактируйте параметры торговли в `settings.py`:

```python
# Bitget параметры
PER_SYMBOL_CONCURRENCY = 2      # Параллельные попытки на 1 тикер
BITGET_SIZE_IF_UPBIT = 5        # Размер позиции в USD
STOP_LOSS_UPBIT = 2             # Стоп-лосс в %
GLOBAL_CONCURRENCY = 12         # Макс. одновременных задач
LEVERAGE = 10                   # Плечо (если SET_LEVERAGE=True)

# Telegram параметры
SKIP_MESSAGES_ON_STARTUP = 5    # Пропустить последние N сообщений при старте
POLL_INTERVAL = 1               # Интервал проверки сообщений (секунды)
MAX_TRACKED = 100               # Макс. отслеживаемых сообщений
```

## Структура проекта

```
├── main.py                  # Главная точка входа
├── tg_listen.py            # Прослушивание сигналов Telegram
├── utils.py                # Утилиты (отправка сообщений, чтение цен)
├── settings.py             # Конфигурация (см. БЕЗОПАСНОСТЬ)
├── req.txt                 # Зависимости
├── bitget/
│   ├── manage.py           # Управление позициями
│   ├── orders.py           # Размещение ордеров
│   └── utils.py            # API функции Bitget
├── data/
│   └── all_prices.json     # Кэш цен в реальном времени
└── README.md
```

## Использование

### Формат сигналов (Telegram Message Pattern)

Бот ищет сообщения с следующим паттерном:

```
[UPBIT] $SYMBOL1, $SYMBOL2, $SYMBOL3, ...
```

**Описание паттерна:**
- `[UPBIT]` - обязательный префикс (чувствителен к регистру)
- Пробел после префикса
- `$SYMBOL` - тикеры в формате `$BTCUSDT`, `$ETH`, `$SOL` и т.д.
- Символы могут разделяться запятыми с пробелами
- Поддерживается любое количество тикеров в одном сообщении

**Регулярное выражение:**
```regex
\[UPBIT\]\s+((?:\$\w+(?:,\s*)?)+)
```

## Примеры

### Пример успешного выполнения

При получении сигнала:
```
[UPBIT] $BTC, $ETH
```

Бот выполнит:
1. Открытие позиции на BTCUSDT
2. Открытие позиции на ETHUSDT
3. Отправка уведомления в Telegram с результатами