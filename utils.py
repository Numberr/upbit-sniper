import asyncio
import time
import json
import aiofiles
import time
import asyncio
import ssl
import certifi

from aiohttp import ClientTimeout
from aiohttp import TCPConnector, ClientSession
from settings import TOKEN, CHAT_ID, MAX_AGE_SECONDS
from loguru import logger


file_lock = asyncio.Lock()

async def read_price_from_file(file_path: str, symbol: str, max_age: int = MAX_AGE_SECONDS):
    try:
        async with file_lock:
            async with aiofiles.open(file_path, mode="r") as f:
                content = await f.read()
                all_data = json.loads(content) if content else {}

        entry = all_data.get(symbol)
        if entry:
            age = time.time() - float(entry.get('ts', 0))
            if age < max_age:
                return float(entry['price'])
            
    except Exception as e:
        logger.error(f"Ошибка при чтении из {file_path}: {e}")

    return None

async def send_telegram_message(msg):
    ssl_ctx = ssl.create_default_context(cafile=certifi.where())
    connector = TCPConnector(ssl=ssl_ctx)

    async with ClientSession(connector=connector) as session:
        url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

        payload = {
            "chat_id": CHAT_ID,
            "text": msg,
            "disable_web_page_preview": True
        }
        try:
            async with session.post(url, data=payload) as resp:
                
                if resp.status == 200:
                    logger.info(f"Сообщение в тг отправлено")

                else:
                    error = await resp.text()
                    logger.error(f"Ошибка отправки: {error}")

        except Exception as e:
            logger.error(f"Исключение при отправке: {e}")