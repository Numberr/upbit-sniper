import json
import random
import asyncio
import re
from aiohttp import ClientTimeout
from bitget.utils import *
from loguru import logger


async def place_order(
    session,
    symbol: str,
    product_type: str,
    margin_mode: str,
    margin_coin: str,
    size: str,
    side: str,
    trade_side: str,
    order_type: str
):
    request_path = "/api/v2/mix/order/place-order"
    url = BASE_URL + request_path

    payload = {
        "symbol":      symbol,
        "productType": product_type,
        "marginMode":  margin_mode,
        "marginCoin":  margin_coin,
        "size":        size,
        "side":        side,
        "tradeSide":   trade_side,
        "orderType":   order_type,
    }

    client_oid = f"order_usd_{random.randint(1,99999)}"
    payload["clientOid"] = client_oid

    # Механизм повторных попыток
    for attempt in range(PLACE_ORDER_RETRIES):
        try:
            # Генерируем новый client_oid для каждой попытки (кроме первой)
            if attempt > 0:
                payload["clientOid"] = f"order_usd_{random.randint(1, 99999)}"
            
            logger.info(
                f"Bitget - {symbol} - [ORDER][TRY {attempt + 1}/{PLACE_ORDER_RETRIES}]; clientOid={payload.get('clientOid')}, size={size}"
            )

            body = json.dumps(payload)
            ts = get_timestamp_ms()
            sign = sign_request(ts, "POST", request_path, body)
            headers = get_headers(sign, ts)


            async with session.post(url, json=payload, headers=headers, timeout=ClientTimeout(total=2)) as response:

                if response.status != 200:
                    error_text = await response.text()
                    logger.warning(f"{symbol} - HTTP {response.status}: {error_text}")
                    
                    if attempt < PLACE_ORDER_RETRIES - 1:
                        await asyncio.sleep(0.1)
                        continue
                    
                    else:
                        raise Exception(f"HTTP {response.status}: {error_text}")
                
                data = await response.json()


            if data is None or data.get("code") != "00000":
                msg = data.get("msg", "") if data else "no response"
                
                if attempt < PLACE_ORDER_RETRIES - 1:
                    logger.warning(
                        f"{symbol} - ORDER попытка {attempt + 1}/{PLACE_ORDER_RETRIES} неудачна: {msg}. "
                    )
                    await asyncio.sleep(random.uniform(0.03, 0.1))
                    continue

                else:
                    raise Exception(f"place_order error после {PLACE_ORDER_RETRIES} попыток: {data.get('code')} – {data.get('msg')}")
                
            else:
                logger.success(
                    f"Bitget - {symbol} - [ORDER] Успех с попытки {attempt + 1}: resp={data['data']}"
                )
                return data
                
        except Exception as e:
            if attempt < PLACE_ORDER_RETRIES - 1:
                logger.warning(
                    f"{symbol} - ORDER попытка {attempt + 1}/{PLACE_ORDER_RETRIES} исключение: {type(e).__name__}: {str(e) or 'пустое исключение'}. "
                )
                await asyncio.sleep(0.1)
                continue

            else:
                logger.error(f"{symbol} - ORDER неудачен после {PLACE_ORDER_RETRIES} попыток: {e}")
                raise

async def place_sl_order( 
    session,
    symbol: str, 
    product_type: str, 
    margin_coin: str, 
    stop_price: str, 
    tp: bool = False,
    size: str = None,
    price_place = None
):
    request_path = "/api/v2/mix/order/place-tpsl-order"
    url = BASE_URL + request_path

    plan_type = "pos_profit" if tp else "pos_loss"
    
    client_oid = f"{'stp' if tp else 'ssl'}_{random.randint(1, 999999)}"

    payload = {
        "marginCoin": margin_coin,
        "productType": product_type,
        "symbol": symbol,
        "planType": plan_type,
        "triggerPrice": stop_price,
        "triggerType": "mark_price",
        "executePrice": "0",
        "holdSide": "long",
        "clientOid": client_oid
    }

    if tp:
        if not size:
            raise ValueError("Для тейк-профита необходимо указать size.")
        
        payload["size"] = size

    # Механизм повторных попыток
    for attempt in range(MAX_SL_RETRIES):
        try:
            if attempt > 0:
                payload["clientOid"] = f"{'sanektp' if tp else 'saeksl'}_{random.randint(1, 999999)}"
            
            logger.info(
                f"Bitget - {symbol} - [{'TP' if tp else 'SL'}][TRY {attempt + 1}/{MAX_SL_RETRIES}], clientOid={payload['clientOid']} "
            )

            body = json.dumps(payload)
            ts = get_timestamp_ms()
            sign = sign_request(ts, "POST", request_path, body)
            headers = get_headers(sign, ts)

            try:
                async with session.post(url, json=payload, headers=headers, timeout=ClientTimeout(total=2)) as response:

                    if response.status != 200:
                        error_text = await response.text()
                        logger.warning(f"{symbol} - SL HTTP {response.status}: {error_text}"
                                       )
                        if attempt < MAX_SL_RETRIES - 1:
                            await asyncio.sleep(0.05)
                            continue

                        else:
                            raise Exception(f"HTTP {response.status}: {error_text}")
                    
                    data = await response.json()

            except asyncio.TimeoutError:
                logger.warning(f"{symbol} - Timeout при установке SL, попытка {attempt + 1}")
                if attempt < MAX_SL_RETRIES - 1:
                    await asyncio.sleep(0.05)
                    continue

                else:
                    raise Exception("Timeout при установке SL")

            if data is None or data.get("code") != "00000":
                msg = data.get("msg", "") if data else "no response"
                
                # Ловим именно ситуацию "stop price >= mark price"
                if "Stop price for long" in msg and "mark price" in msg:
                    try:
                        # достаём mark price из текста (последнее число в строке)
                        match = re.search(r"([0-9]*\.?[0-9]+)$", msg)
                        if match:
                            mark_price = float(match.group(1))
                            new_price = mark_price * 0.995   # минус 0.5%
                            fmt_price = "{:." + str(price_place) + "f}"
                            stop_price_str = fmt_price.format(new_price)
                            payload["triggerPrice"] = f"{stop_price_str}"
                            logger.warning(
                                f"{symbol} - SL скорректирован: исходно={stop_price}, "
                                f"mark={mark_price}, новый={payload['triggerPrice']}"
                            )

                            # Продолжаем с новой ценой без задержки
                            continue
                    except Exception as e:
                        logger.error(f"{symbol} - не удалось скорректировать SL: {e}")
                
                # Если это не последняя попытка, логируем ошибку и ждём
                if attempt < MAX_SL_RETRIES - 1:
                    delay = 0.05
                    logger.warning(
                        f"{symbol} - SL попытка {attempt + 1}/{MAX_SL_RETRIES} неудачна: {msg}. "
                        f"Повтор через {delay:.2f}с"
                    )
                    await asyncio.sleep(delay)
                    continue
                else:
                    # Последняя попытка неудачна
                    raise Exception(f"'SL' ошибка после {MAX_SL_RETRIES} попыток: {data}")
            else:
                # Успех!
                logger.success(
                    f"Bitget - {symbol} - [{'TP' if tp else 'SL'}] установлен с попытки {attempt + 1}; clientOid={client_oid} "
                )
                return data
                
        except Exception as e:
            if attempt < MAX_SL_RETRIES - 1:
                delay = 0.05
                logger.warning(
                    f"{symbol} - SL попытка {attempt + 1}/{MAX_SL_RETRIES} исключение: {e}. "
                    f"Повтор через {delay:.2f}с"
                )
                await asyncio.sleep(delay)
                continue
            else:
                # Последняя попытка с исключением
                logger.error(f"{symbol} - SL неудачен после {MAX_SL_RETRIES} попыток: {e}")
                raise

async def place_trailing_close_long(
    session,
    symbol: str,
    size: str,
    price_place: int,
    product_type: str,
    margin_coin: str, 
    percent_drop: float = RANGE_RATE,
    trigger_type: str = "fill_price",
    margin_mode: str = "isolated",
    max_retries: int = MAX_TRAILING_RETRIES,
):

    request_path = "/api/v2/mix/order/place-plan-order"
    url = BASE_URL + request_path

    callback_ratio = float(percent_drop)

    payload = {
        "planType": "track_plan",
        "symbol": symbol,
        "productType": product_type,
        "marginMode": margin_mode,
        "marginCoin": margin_coin,
        "size": str(size),
        # "price": "",                         # для track_plan должно быть пусто
        # "triggerPrice": trigger_price_str,   # ставим текущую цену -> активный немедленно
        "triggerType": trigger_type,         # fill_price / mark_price
        "orderType": "market",               # для track_plan обычно market
        "side": "sell",                      # закрываем лонг
        "tradeSide": "close",
        "callbackRatio": str(callback_ratio),
        "clientOid": f"trail_close_{random.randint(1,999999)}",
        "reduceOnly": "yes",
    }

    for attempt in range(max_retries):
        try:
            current_price = await get_ticker_price(session=session, symbol=symbol, product_type=product_type)
            if current_price is None:
                logger.error(f"Bitget - {symbol} - не удалось получить текущую цену")
                return None

            fmt_price = "{:." + str(int(price_place)) + "f}"
            # 1.1 - буфер жестко задан чтобы >= цена была
            trigger_price_str = fmt_price.format(float(current_price * 1.1))
            payload['triggerPrice'] = trigger_price_str

            body = json.dumps(payload)
            ts = get_timestamp_ms()
            sign = sign_request(ts, "POST", request_path, body)
            headers = get_headers(sign, ts)

            logger.info(f"Bitget - {symbol} - ставим TRAILING CLOSE (sell) size={payload['size']} trigger={payload['triggerPrice']} callback={payload['callbackRatio']}% (try {attempt+1}/{max_retries})")
            async with session.post(url, json=payload, headers=headers, timeout=ClientTimeout(total=6)) as resp:
                data = await resp.json()
                logger.debug(f"place-plan-order response: {data}; payload: {payload}")

                if data is None or data.get("code") != "00000":
                    msg = data.get("msg") if data else "no response"
                    logger.warning(f"Bitget - {symbol} - place-plan-order returned error: {msg}")

                    # # если API жалуется на triggerPrice, можно немного подвинуть его вниз и попробовать снова
                    # if isinstance(msg, str) and ("Stop price for long" in msg or "mark price" in msg):
                    #     # простая корректировка: уменьшить triggerPrice на 0.1% и попробовать снова
                    #     try:
                    #         new_trigger = float(trigger_price_str) * 1.01
                    #         payload["triggerPrice"] = fmt_price.format(new_trigger)
                    #         logger.info(f"{symbol} - скорректирован triggerPrice -> {payload['triggerPrice']}, повторная отправка")
                    #         await asyncio.sleep(0.01)
                    #         continue
                    #     except Exception:
                    #         logger.exception("Ошибка при попытке скорректировать triggerPrice")
                    #         # fallthrough и возможный повтор
                    if attempt < max_retries - 1:
                        await asyncio.sleep(0.01)
                        continue
                    else:
                        logger.error(f"Bitget - {symbol} - TRAILING CLOSE failed: {data}; payload: {payload}")
                        return None
                else:
                    logger.success(f"Bitget - {symbol} - TRAILING CLOSE установлен: {data.get('data')}; payload: {payload}")
                    # Возвращаем информацию о трейлинг стопе включая triggerPrice
                    trailing_info = {
                        'order_id': data.get('data', {}).get('orderId'),
                        'client_oid': data.get('data', {}).get('clientOid'),
                        'trigger_price': payload.get('triggerPrice'),
                        'callback_ratio': payload.get('callbackRatio'),
                        'size': payload.get('size')
                    }
                    return trailing_info

        except Exception as e:
            logger.exception(f"Bitget - {symbol} - исключение при установке TRAILING CLOSE: {e}")
            if attempt < max_retries - 1:
                await asyncio.sleep(0.05)
                continue
            else:
                raise

    return None