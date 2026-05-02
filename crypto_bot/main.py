import asyncio
import logging
import os
import pandas as pd
from exchange_client import ExchangeClient
from risk_manager import RiskManager
from strategy import Strategy
from config import *

# Create logs directory if it doesn't exist
os.makedirs('logs', exist_ok=True)

# Logging Configuration
logging.basicConfig(
    level=logging.INFO,
    format='{"timestamp": "%(asctime)s", "level": "%(levelname)s", "message": "%(message)s"}',
    handlers=[
        logging.FileHandler("logs/bot.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

async def ohlcv_to_df(client, symbol, timeframe, limit=100):
    ohlcv = await client.get_ohlcv(symbol, timeframe, limit)
    if ohlcv:
        df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        df.set_index('timestamp', inplace=True)
        return df
    return None

async def close_position_paper(symbol, active_positions, risk_manager, current_price, is_sl):
    logger.info(f"Closing position for {symbol} at {current_price:.2f} (SL: {is_sl})")
    risk_manager.register_trade_result(is_stop_loss=is_sl)
    active_positions[symbol] = None

async def manage_active_positions(symbol, active_positions, risk_manager, current_price, atr_1h):
    pos = active_positions[symbol]
    if pos is None:
        return

    side = pos['side']
    entry = pos['entry']
    sl = pos['sl']
    tp = pos['tp']

    if side == 'LONG':
        # Check Stop Loss
        if current_price <= sl:
            await close_position_paper(symbol, active_positions, risk_manager, current_price, is_sl=True)
            return

        # Check Take Profit
        if current_price >= tp:
            await close_position_paper(symbol, active_positions, risk_manager, current_price, is_sl=False)
            return

        # Trailing Stop Logic
        profit_r = (current_price - entry) / (entry - sl) if (entry - sl) > 0 else 0
        if profit_r >= TRAILING_ACTIVATION_R:
            new_sl = current_price - (atr_1h * TRAILING_DISTANCE_ATR)
            if new_sl > sl:
                pos['sl'] = new_sl
                logger.info(f"Trailing Stop updated for {symbol} LONG to {new_sl:.2f}")

    elif side == 'SHORT':
        # Check Stop Loss
        if current_price >= sl:
            await close_position_paper(symbol, active_positions, risk_manager, current_price, is_sl=True)
            return

        # Check Take Profit
        if current_price <= tp:
            await close_position_paper(symbol, active_positions, risk_manager, current_price, is_sl=False)
            return

        # Trailing Stop Logic
        profit_r = (entry - current_price) / (sl - entry) if (sl - entry) > 0 else 0
        if profit_r >= TRAILING_ACTIVATION_R:
            new_sl = current_price + (atr_1h * TRAILING_DISTANCE_ATR)
            if new_sl < sl:
                pos['sl'] = new_sl
                logger.info(f"Trailing Stop updated for {symbol} SHORT to {new_sl:.2f}")


async def main():
    logger.info("Starting Crypto Trading Bot...")
    client = ExchangeClient()
    risk_manager = RiskManager()
    strategy = Strategy()

    # Set Leverage for all symbols
    for symbol in SYMBOLS:
        await client.set_leverage(symbol, MAX_LEVERAGE)

    # Dictionary to keep track of active positions
    active_positions = {symbol: None for symbol in SYMBOLS}

    try:
        while True:
            current_capital = await client.get_balance()
            if current_capital is None:
                await asyncio.sleep(60)
                continue

            risk_manager.update_daily_capital(current_capital)

            for symbol in SYMBOLS:
                # 1. Flash Crash check
                df_1m = await ohlcv_to_df(client, symbol, '1m', limit=2)
                if df_1m is not None:
                     risk_manager.detect_flash_crash(df_1m['close'].tolist())

                if not risk_manager.is_trading_allowed():
                    continue

                # Fetch 15M Data for analysis and position management
                df_15m = await ohlcv_to_df(client, symbol, TIMEFRAME_ENTRY, limit=100)
                df_1h = await ohlcv_to_df(client, symbol, TIMEFRAME_CONFIRM, limit=100)
                df_4h = await ohlcv_to_df(client, symbol, TIMEFRAME_TREND, limit=100)

                if df_4h is None or df_1h is None or df_15m is None:
                    continue

                # Calculate indicators
                df_4h, df_1h, df_15m = strategy.prepare_data(df_4h, df_1h, df_15m)

                current_price = df_15m['close'].iloc[-1]

                try:
                    atr_1h = df_1h[f'ATRr_{ATR_PERIOD}'].iloc[-1]
                except KeyError:
                    atr_1h = 0.0

                # 2. Position Management
                if TESTNET:
                    await manage_active_positions(symbol, active_positions, risk_manager, current_price, atr_1h)
                else:
                     # In live trading, fetch open orders and positions from exchange
                     # Ensure we have reduceOnly orders in place for SL/TP
                     pass

                # If we have an active position, skip new entries for this symbol
                if active_positions[symbol] is not None:
                    continue

                # Fetch Funding Rate to check for extremes
                try:
                    funding_rate = await client.exchange.fetch_funding_rate(symbol)
                    funding = funding_rate.get('fundingRate', 0)
                except Exception as e:
                    logger.error(f"Error fetching funding rate for {symbol}: {e}")
                    funding = 0

                # 3. Strategy Execution
                signal, atr = strategy.evaluate_signal(df_4h, df_1h, df_15m)

                # Filter extreme funding (e.g., > 0.1% per period indicates heavy imbalance)
                if signal == 'LONG' and funding > 0.001:
                     logger.info(f"Skipping LONG on {symbol} due to extreme positive funding rate: {funding*100:.3f}%")
                     signal = None
                elif signal == 'SHORT' and funding < -0.001:
                     logger.info(f"Skipping SHORT on {symbol} due to extreme negative funding rate: {funding*100:.3f}%")
                     signal = None

                if signal:
                    logger.info(f"Signal generated: {signal} on {symbol}")

                    sl, tp = strategy.calculate_exits(signal, current_price, atr)

                    size = risk_manager.calculate_position_size(current_capital, current_price, sl)

                    if size > 0:
                        logger.info(f"Executing {signal} on {symbol}. Size: {size:.4f}, Entry: {current_price:.2f}, SL: {sl:.2f}, TP: {tp:.2f}")

                        if TESTNET:
                             active_positions[symbol] = {'side': signal, 'entry': current_price, 'sl': sl, 'tp': tp, 'amount': size}
                        else:
                             # Exemplo de execução real usando ccxt
                             try:
                                 side_order = 'buy' if signal == 'LONG' else 'sell'

                                 # 1. Abre a posição
                                 await client.create_order(symbol, 'market', side_order, size)

                                 # 2. Coloca ordens OCO (Stop Loss e Take Profit)
                                 # Depende fortemente da exchange. Exemplo simplificado Binance:
                                 inverse_side = 'sell' if signal == 'LONG' else 'buy'
                                 await client.create_order(symbol, 'STOP_MARKET', inverse_side, size, params={'stopPrice': sl, 'reduceOnly': True})
                                 await client.create_order(symbol, 'TAKE_PROFIT_MARKET', inverse_side, size, params={'stopPrice': tp, 'reduceOnly': True})

                                 logger.info(f"Live orders placed for {symbol}")

                             except Exception as e:
                                 logger.error(f"Error placing live orders: {e}")

            await asyncio.sleep(60)

    except KeyboardInterrupt:
        logger.info("Bot stopped by user.")
    finally:
        await client.close()

if __name__ == "__main__":
    asyncio.run(main())
