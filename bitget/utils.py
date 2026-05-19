import time
import json
import hmac
import hashlib
import base64
import asyncio
import aiohttp
import aiofiles
from aiohttp import ClientTimeout
from loguru import logger
from settings import *
from utils import read_price_from_file, file_lock


def get_timestamp_ms() -> str:
    return str(int(time.time() * 1000))

def sign_request(timestamp: str, method: str, request_path: str, body: str = "", query_string: str = "") -> str:
    message = timestamp + method.upper() + request_path + query_string + body
    mac = hmac.new(SECRET_KEY.encode("utf-8"), message.encode("utf-8"), hashlib.sha256)
    return base64.b64encode(mac.digest()).decode()

def get_headers(sign: str, timestamp: str) -> dict:
    return {
        "Content-Type":      "application/json",
        "ACCESS-KEY":        API_KEY,
        "ACCESS-SIGN":       sign,
        "ACCESS-PASSPHRASE": PASSPHRASE,
        "ACCESS-TIMESTAMP":  timestamp,
    }

async def get_contract_info(session, symbol: str, product_type: str) -> dict:
    request_path = "/api/v2/mix/market/contracts"
    url = BASE_URL + request_path
    params = {"productType": product_type, "symbol": symbol}

    try:
        async with session.get(url, params=params, timeout=ClientTimeout(total=2)) as response:

            if response.status != 200:
                raise Exception(f"HTTP {response.status}: {await response.text()}")
            
            data = await response.json()

    except asyncio.TimeoutError:
        raise Exception(f"Timeout при получении contract_info для {symbol}")
    
    except Exception as e:
        raise Exception(f"Ошибка при получении contract_info для {symbol}: {e}")

    lst = data.get("data", [])

    if not lst:
        raise Exception(f"get_contract_info: пустой data для {symbol}")
    
    return lst[0]

async def set_leverage(session, symbol: str, product_type: str, margin_coin: str, leverage: str, hold_side: str):
    request_path = "/api/v2/mix/account/set-leverage"
    url = BASE_URL + request_path
    payload = {
        "symbol":      symbol,
        "productType": product_type,
        "marginCoin":  margin_coin,
        "leverage":    leverage,
        "holdSide":    hold_side
    }

    body = json.dumps(payload)
    ts   = get_timestamp_ms()
    sign = sign_request(ts, "POST", request_path, body)
    headers = get_headers(sign, ts)

    try:
        async with session.post(url, json=payload, headers=headers, timeout=ClientTimeout(total=2)) as response:

            if response.status != 200:
                raise Exception(f"HTTP {response.status}: {await response.text()}")
            
            data = await response.json()

    except asyncio.TimeoutError:
        raise Exception(f"Timeout при установке плеча для {symbol}")
    
    except Exception as e:
        raise Exception(f"Ошибка при установке плеча для {symbol}: {e}")

    if data is None or data.get("code") != "00000":
        raise Exception(f"set_leverage error: {data}")
    
    logger.info(f"Bitget - {symbol} - [LEVERAGE] Успешно установлено плечо:{data['data']}")
    return data

async def get_ticker_price(session, symbol: str, product_type: str,) -> float:

    request_path = "/api/v2/mix/market/ticker"
    url = BASE_URL + request_path
    params = {"symbol": symbol, "productType": product_type}

    try:
        async with session.get(url, params=params, timeout=ClientTimeout(total=2)) as response:

            if response.status != 200:
                logger.error(f"get_ticker_price HTTP {response.status}: {await response.text()}")
                return None
            
            data = await response.json()

    except asyncio.TimeoutError:
        logger.error(f"Timeout при получении цены для {symbol}")
        return None
    
    except Exception as e:
        logger.error(f"Ошибка при получении цены для {symbol}: {e}")
        return None

    if data is None or data.get("code") != "00000":
        logger.error(f"get_ticker_price error: {data.get('code')} – {data.get('msg')}")
        return None
    
    entry = data.get("data", [])
    if not entry:
        raise Exception(f"get_ticker_price: пустой data для {symbol}")
    
    last_pr = entry[0].get("lastPr")
    if last_pr is None:
        raise Exception(f"get_ticker_price: нет поля lastPr для {symbol}")
    
    return float(last_pr)

async def calculate_size_usd(session, symbol: str, product_type: str, usd_amount: float) -> str:
    price = await read_price_from_file(file_path=PRICES_FILE, symbol=symbol, max_age=MAX_AGE_SECONDS)

    if price is None:
        logger.info(f'Bitget - {symbol} - Не удалось прочитать файл, отправляем запрос...')
        price = await get_ticker_price(session=session, symbol=symbol, product_type=product_type)
        if price is None:
            return None

    size = int((usd_amount / price) * 0.9)
    logger.info(f"Bitget - {symbol} - Расчет размера: usd_amount={usd_amount}, price={price}, size={size}")
    contract_info = await get_contract_info(session=session, symbol=symbol, product_type=product_type)
    if contract_info is None:
        return None

    volume_place = int(contract_info['volumePlace'])
    min_trade_num = float(contract_info['minTradeNum'])

    size = round((usd_amount / price) * 0.9, volume_place)

    if size < min_trade_num:
        logger.warning(f"Bitget - {symbol} - size={size} меньше minTradeNum={min_trade_num}")
        return None

    logger.info(f"Bitget - {symbol} - Расчет размера: usd_amount={usd_amount}, price={price}, size={size}")
    return f"{size:.{volume_place}f}"

async def streaming_prices():
    async with aiohttp.ClientSession() as session:
        while True:
            try:
                request_path = "/api/v2/mix/market/tickers"
                url = BASE_URL + request_path
                prarms = {
                    'productType' : 'USDT-FUTURES'
                }

                async with session.get(url=url, params=prarms) as response:
                    if response.status != 200:
                        logger.warning(f'Код ответа api/v2/mix/market/tickers: {response.status}')
                        continue
                    resp_json = await response.json()

                all_data = {
                    ticker_info['symbol'] : {
                        'price': ticker_info['lastPr'],
                        'ts': ticker_info['ts']
                    }
                    for ticker_info in resp_json['data']}
                
                async with file_lock:
                    async with aiofiles.open(PRICES_FILE, mode="w", encoding='utf-8') as f:
                        await f.write(json.dumps(all_data))
      
                await asyncio.sleep(30)

            except Exception as e:
                logger.error(f'Ошибка при попытке собрать актуальные цены: {e}')
                await asyncio.sleep(60)
                continue

async def get_position(session, symbol: str, product_type: str = "USDT-FUTURES", margin_coin: str = "USDT"):
    request_path = "/api/v2/mix/position/single-position"
    query = f"?symbol={symbol}&productType={product_type}&marginCoin={margin_coin}"

    ts = get_timestamp_ms()
    sign = sign_request(ts, "GET", request_path, "", query)
    headers = get_headers(sign, ts)

    url = BASE_URL + request_path + query
    try:
        async with session.get(url, headers=headers, timeout=ClientTimeout(total=2)) as response:
            resp = await response.json()
            if resp is None:
                return None

            if resp.get("code") != "00000":
                logger.error(f"get_position error: {resp}")
                return None

            data = resp.get("data", [])
            if not data:
                return None

            pos = data[0]
            return pos  # pos — dict с полями: total, available, locked, openPriceAvg, markPrice и т.п.
    except Exception as e:
        logger.error(f"get_position error: {e}")
        return None