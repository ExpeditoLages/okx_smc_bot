import ccxt.async_support as ccxt
import asyncio
import logging
from config import *

logger = logging.getLogger(__name__)

class ExchangeClient:
    def __init__(self):
        self.exchange_class = getattr(ccxt, EXCHANGE_ID)
        self.exchange = self.exchange_class({
            'apiKey': API_KEY,
            'secret': API_SECRET,
            'enableRateLimit': True,
            'options': {
                'defaultType': 'future',
            }
        })
        if TESTNET:
            self.exchange.set_sandbox_mode(True)

    async def get_balance(self):
        try:
            balance = await self.exchange.fetch_balance()
            return balance['USDT']['total']
        except Exception as e:
            logger.error(f"Error fetching balance: {e}")
            return None

    async def get_ohlcv(self, symbol, timeframe, limit=100):
        try:
            ohlcv = await self.exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            return ohlcv
        except Exception as e:
            logger.error(f"Error fetching OHLCV for {symbol} {timeframe}: {e}")
            return None

    async def create_order(self, symbol, type, side, amount, price=None, params={}):
        try:
            order = await self.exchange.create_order(symbol, type, side, amount, price, params)
            logger.info(f"Order created: {order}")
            return order
        except Exception as e:
            logger.error(f"Error creating order for {symbol}: {e}")
            return None

    async def set_leverage(self, symbol, leverage):
        try:
            await self.exchange.set_leverage(leverage, symbol)
            logger.info(f"Leverage set to {leverage} for {symbol}")
        except Exception as e:
            logger.error(f"Error setting leverage for {symbol}: {e}")

    async def close(self):
        await self.exchange.close()
