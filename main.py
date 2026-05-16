import asyncio

from loguru import logger
from tg_listen import tg_check
from bitget.manage import manage_positions
from bitget.utils import streaming_prices
from utils import send_telegram_message


async def main():
    queue = asyncio.Queue()
    tasks = set()

    asyncio.create_task(tg_check(queue))
    asyncio.create_task(streaming_prices())

    try:
        while True:
            ticker = await queue.get()

            # всегда приводим к списку
            symbols = ticker if isinstance(ticker, (list, tuple)) else [ticker]

            task = asyncio.create_task(
                manage_positions(symbols)
            )
            tasks.add(task)

            # по завершению — убрать из множества
            task.add_done_callback(lambda t: tasks.discard(t))

            # отдельный воркер для отметки задачи из очереди как завершённой
            async def finalize_queue(qtask, ticker):
                try:
                    result = await qtask
                    logger.info(f"Результат open_until_target: {result}")
                    if result and any(result):
                        message = f'Exchange: Bitget\nTicker: {ticker}\nResults: {result}\nLink: https://www.bitget.com/ru/futures/usdt/{ticker}USDT'
                        asyncio.create_task(send_telegram_message(message))
                except Exception as e:
                    logger.error(f"Ошибка в open_until_target: {e}")
                finally:
                    queue.task_done()

            # Передаем тикер явно, чтобы сохранить до возможной перезаписи
            finalize_task = asyncio.create_task(finalize_queue(task, ticker))
            tasks.add(finalize_task)
            finalize_task.add_done_callback(lambda t: tasks.discard(t))

    except asyncio.CancelledError:
        logger.info("main cancelled")
        raise
    except Exception as e:
        logger.error(f"Ошибка в main: {e}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Остановлено пользователем")