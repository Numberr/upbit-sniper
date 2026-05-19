from pathlib import Path

PRICES_FILE = Path(__file__).parent / 'data' / 'all_prices.json'

#----BITGET----
PER_SYMBOL_CONCURRENCY = 2      # сколько параллельных попыток на 1 тикер одновременно
BITGET_SIZE_IF_UPBIT = 5        # size ~= PER_SYMBOL_CONCURRENCY * BITGET_SIZE_IF_UPBIT (есть множитель примерно компенсирующий)
STOP_LOSS_UPBIT = 2             # стоп лосс в %
GLOBAL_CONCURRENCY = 12         # (макс. одновременных задач по всем тикерам, чтобы не перегружать сеть/биржу
MAX_SL_RETRIES = 5              # Максимальное количество попыток установки стоп-лосса
PLACE_ORDER_RETRIES = 5         # Максимальное количество попыток размещения ордера
RANGE_RATE = 5                  # % для треилинг сл
MAX_TRAILING_RETRIES = 5        # Максимальное количество попыток установки треилинг стоп-лосса


SET_LEVERAGE = False            # Устанавливать ли плечо
LEVERAGE = 10                   # Плечо
MAX_AGE_SECONDS = 120           # Сколько полученную из стриминга цену считать новой
CHUNK_SIZE = 150                # Размер чанков для битгета

#----BITGET_API----
API_KEY    = ""
SECRET_KEY = ""
PASSPHRASE = ""
BASE_URL   = "https://api.bitget.com"

#----TELEGRAM----
TOKEN = ''            # токен созданного бота
CHAT_ID = ''                                               # ID на которое бот созданный будет слать уведомления о позиции (ID мейна)

API_ID = 12345678
API_HASH = ""
SIGNAL_CHAT = "coin_listing"
SESSION = "session_name5"
SKIP_MESSAGES_ON_STARTUP = 5
POLL_INTERVAL = 1
MAX_TRACKED = 100