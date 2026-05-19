import asyncio
import aiohttp
from aiohttp import ClientTimeout
from bitget.utils import *
from bitget.orders import *
from loguru import logger
from typing import List


async def manage_positions(symbols: List[str], 
                            per_symbol_concurrency: int = PER_SYMBOL_CONCURRENCY,
                            global_concurrency: int = GLOBAL_CONCURRENCY,
                            size = BITGET_SIZE_IF_UPBIT * LEVERAGE,
                            set_stop: bool = True):
    
    async with aiohttp.ClientSession() as session:

        global_sem = asyncio.Semaphore(global_concurrency)

        async def place_order_sem(sem, **kwargs):
            async with sem:
                return await place_order(**kwargs)

        async def open_for_symbol(sym):
            position_opened = False
            symbol = f"{sym}USDT"
            product_type = "USDT-FUTURES"
            margin_coin  = "USDT"
            margin_mode  = "isolated"
            trade_side = "open"
            order_type = "market"
            side = "buy"
            hold_side  = "long"

            if SET_LEVERAGE:
                logger.info(f"Bitget - {sym} - Устанавливаем плечо")
                await set_leverage(symbol=symbol, 
                                product_type=product_type, 
                                margin_coin=margin_coin,
                                leverage=LEVERAGE, 
                                hold_side=hold_side, 
                                session=session)

            calcilated_amount = await calculate_size_usd(session=session, symbol=symbol, product_type=product_type, usd_amount=size)

            
            tasks = [asyncio.create_task(place_order_sem(
                    global_sem,
                    session=session,
                    symbol=symbol,
                    product_type=product_type,
                    margin_mode=margin_mode,
                    margin_coin=margin_coin,
                    size=calcilated_amount,
                    trade_side=trade_side,
                    order_type=order_type,
                    side=side
                )) for _ in range(per_symbol_concurrency)]


            for coro in asyncio.as_completed(tasks):
                try:
                    result = await coro

                    order_data = result["data"]
                    order_id = order_data["orderId"]
                    contract_info = await get_contract_info(session=session, symbol=symbol, product_type=product_type)
                    price_place = int(contract_info.get("pricePlace", "2"))
                    fmt_price = "{:." + str(price_place) + "f}"
                    opened_price = None

                    ts = get_timestamp_ms()
                    request_path = "/api/v2/mix/order/fill-history"
                    query = f"?orderId={order_id}&productType={product_type}"
                    sign = sign_request(ts, "GET", request_path + query)
                    headers = get_headers(sign=sign, timestamp=ts)

                    try:
                        async with session.get(BASE_URL + request_path + query, headers=headers, timeout=ClientTimeout(total=1)) as response:
                            if response.status != 200:
                                logger.debug(f"Bitget - {sym} - HTTP {response.status} при получении fills")
                                continue

                            open_pos_data = await response.json()

                    except asyncio.TimeoutError:
                        logger.debug(f"Bitget - {sym} - timeout при получении fills")
                        continue

                    except Exception as e:
                        logger.debug(f"Bitget - {sym} - Ошибка API fills: {e}")
                        continue

                    if open_pos_data.get("code") == "00000":
                        fills = open_pos_data["data"].get("fillList", [])
                        if fills:
                            opened_price = float(fills[0]["price"]) 
                    
                    if opened_price is None:
                        try:
                            opened_price_market = await asyncio.wait_for(
                                get_ticker_price(session=session, symbol=symbol, product_type=product_type),
                                timeout=1
                            )
                            logger.info(f"Bitget - {sym} - используем цену = {opened_price_market}")
                            opened_price = opened_price_market
                            stop_loss_percent = STOP_LOSS_UPBIT - 1

                            if opened_price_market is None:
                                return None
                            
                        except Exception:
                            logger.exception(f"Bitget - {sym} - не удалось получить цену тикера в fallback")
                            return None

                    sl_percent = stop_loss_percent if 'stop_loss_percent' in locals() else STOP_LOSS_UPBIT
                    stop_price_raw = opened_price * ((100 - sl_percent) / 100)
                    stop_price_str = fmt_price.format(stop_price_raw)
                    
                    if set_stop:
                        logger.info(
                        f"Bitget - {sym} - Устанавливаем стоп-лосс: trigger={stop_price_str} для order_id={order_id}"
                        )
                        await place_sl_order(session=session,
                                                symbol=symbol, 
                                                product_type=product_type, 
                                                margin_coin=margin_coin, 
                                                stop_price=stop_price_str, 
                                                price_place=price_place)
                        
                    logger.success(f'Bitget - {sym} - ✅ Успех: позиция открыта. price={opened_price}, order_id={order_id}')  
                    position_opened = True  
                    break
                
                except Exception as e:
                    logger.warning(f"{sym} - coro упала: {e}")
                    continue

            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Псевдо TS
            if position_opened:
                current_stop = None
                for _ in range(5):
                    await asyncio.sleep(1)

                    try:
                        new_price = await get_ticker_price(session=session, symbol=symbol, product_type=product_type)

                        if new_price is None:
                            continue

                        proposed = new_price * 0.99
                        if current_stop is None or proposed > current_stop:
                            new_stop_str = fmt_price.format(proposed)

                            logger.info(
                                f"{sym} - Псевдо-Трейлинг SL: обновление до {new_stop_str} (цена={new_price})"
                            )
                            sl_data = await place_sl_order(
                                session=session,
                                symbol=symbol,
                                product_type=product_type,
                                margin_coin=margin_coin,
                                stop_price=new_stop_str,
                                price_place=price_place,
                            )

                            results.append({'sl_data': sl_data})

                            current_stop = float(new_stop_str)
                            logger.info(f"{sym} - Трейлинг SL обновлён до {new_stop_str} (цена={new_price})")

                    except Exception as e:
                        logger.debug(f"{sym} - ошибка при трейлинге SL: {e}")
            
                try:
                    position = await get_position(
                        session=session,
                        symbol=symbol,
                        product_type=product_type,
                        margin_coin=margin_coin
                        )
                    
                    position_size = None

                    if position and position.get("total") and float(position.get("total", 0)) > 0:
                        position_size = position.get("total")             # строка, например "0.01"
                        available = position.get("available")
                        locked = position.get("locked")
                        avg_price = position.get("openPriceAvg")
                        logger.info(f"Bitget - {sym} - [TRAILING SL] Позиция найдена: total={position_size}, available={available}, locked={locked}, avg={avg_price}")

                    if not position_size:
                        logger.warning(
                            f"{sym} - не удалось определить size для автоматического TRAILING CLOSE (передайте через close_size_map)."
                        )
                    else:
                        triling_results = await place_trailing_close_long(
                            session=session,
                            symbol=symbol,
                            size=position_size,
                            price_place=price_place,
                            product_type=product_type,
                            margin_coin=margin_coin
                            )
                        if triling_results:
                            results.append({'t_sl_data': triling_results})
                        
                except Exception as e:
                    logger.error(f"Не удалось установить T-SL, ошибка: {e}")
            
            return results
                
        symbol_tasks = [asyncio.create_task(open_for_symbol(sym)) for sym in symbols]
        all_results = await asyncio.gather(*symbol_tasks, return_exceptions=True)
        logger.info(f"Итоговые результаты: {all_results}")
    
    return all_results                


        

    