import re
import asyncio
from loguru import logger
from settings import SESSION, API_ID, API_HASH, SIGNAL_CHAT, SKIP_MESSAGES_ON_STARTUP, POLL_INTERVAL, MAX_TRACKED
from telethon import TelegramClient, events, errors
from collections import OrderedDict


async def ensure_client_connected(client: TelegramClient, max_retries: int = 3) -> bool:

    if client.is_connected():
        return True
    
    logger.warning("Telegram client is not connected, attempting to reconnect...")
    
    for attempt in range(max_retries):
        try:
            if not client.is_connected():
                await client.connect()
                logger.info(f"✅ Successfully reconnected to Telegram (attempt {attempt + 1})")
                return True
            
        except Exception as e:
            logger.error(f"❌ Reconnection attempt {attempt + 1} failed: {e}")

            if attempt < max_retries - 1:
                wait_time = (attempt + 1) * 2
                logger.info(f"⏳ Waiting {wait_time}s before next attempt...")
                await asyncio.sleep(wait_time)
    
    logger.error(f"❌ Failed to reconnect after {max_retries} attempts")
    return False


async def tg_check(queue: asyncio.Queue):
    UPBIT_PATTERN = re.compile(r"\[UPBIT\]\s+((?:\$\w+(?:,\s*)?)+)")
    TICKER_PATTERN = re.compile(r"\$(\w+)")

    client = TelegramClient(
        session=SESSION,
        api_id=API_ID,
        api_hash=API_HASH,
        system_version="4.16.30-vxCUSTOM",
        device_model="iPhone 13 Pro Max",
        app_version="1.0.0"
    )

    await client.start()

    if not await ensure_client_connected(client):
        return

    entity = await client.get_entity(SIGNAL_CHAT)

    # processed: {msg_id: (edit_date_or_none, was_signal_found)}
    processed = OrderedDict()

    initial = await client.get_messages(entity, limit=SKIP_MESSAGES_ON_STARTUP)
    for m in initial:
        processed[m.id] = (m.edit_date, False)
    logger.info(f"🧹 Skipped {len(initial)} messages on startup")

    while True:
        try:
            if not await ensure_client_connected(client):
                await asyncio.sleep(10)
                continue

            msgs = await client.get_messages(entity, limit=5)
            for m in reversed(msgs or []):
                prev = processed.get(m.id)

                # Пропускаем если уже видели и ничего не изменилось / сигнал найден
                if prev:
                    prev_edit, found_before = prev
                    if found_before:
                        continue
                    if m.edit_date == prev_edit:
                        continue

                text = m.raw_text or ""
                tickers = []

                upbit_match = UPBIT_PATTERN.search(text)
                if upbit_match:
                    tickers_str = upbit_match.group(1)
                    tickers = TICKER_PATTERN.findall(tickers_str)
                    
                    if tickers:
                        logger.info(f"🎯 UPBIT signal (id={m.id}): {tickers}")
                        await queue.put(tickers)

                processed[m.id] = (m.edit_date, bool(tickers))
                if len(processed) > MAX_TRACKED:
                    processed.popitem(last=False)

            await asyncio.sleep(POLL_INTERVAL)

        except Exception as e:
            logger.exception(f"Polling loop error: {e}")
            await asyncio.sleep(3.0)