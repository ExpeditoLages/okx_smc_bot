import pandas as pd
import numpy as np
import pandas_ta as ta
import logging
from config import *

logger = logging.getLogger(__name__)

class Strategy:
    def __init__(self):
        pass

    def prepare_data(self, df_4h, df_1h, df_15m):
        # Calculate Indicators for 4H (Trend & Momentum)
        df_4h.ta.supertrend(length=SUPERTREND_PERIOD, multiplier=SUPERTREND_FACTOR, append=True)
        df_4h.ta.adx(length=ADX_PERIOD, append=True)

        # Calculate Indicators for 1H (Volume Confirmation & ATR)
        df_1h.ta.obv(append=True)
        df_1h['OBV_EMA'] = ta.ema(df_1h[f'OBV'], length=OBV_EMA_PERIOD)
        df_1h.ta.atr(length=ATR_PERIOD, append=True)

        # Calculate Indicators for 15M (Entry Trigger)
        df_15m.ta.rsi(length=RSI_PERIOD, append=True)

        return df_4h, df_1h, df_15m

    def evaluate_signal(self, df_4h, df_1h, df_15m):
        # Get latest values
        try:
            st_dir = df_4h[f'SUPERTd_{SUPERTREND_PERIOD}_{SUPERTREND_FACTOR}.0'].iloc[-1]
            adx_4h = df_4h[f'ADX_{ADX_PERIOD}'].iloc[-1]

            obv_1h = df_1h['OBV'].iloc[-1]
            obv_ema_1h = df_1h['OBV_EMA'].iloc[-1]
            atr_1h = df_1h[f'ATRr_{ATR_PERIOD}'].iloc[-1]

            rsi_15m = df_15m[f'RSI_{RSI_PERIOD}'].iloc[-1]
        except KeyError as e:
             logger.error(f"Error extracting indicator data: {e}. Dataframes might be too small.")
             return None, None

        score_long = 0
        score_short = 0

        # Evaluate Long
        if st_dir == 1 and adx_4h > ADX_THRESHOLD:
            score_long += 4
            if obv_1h > obv_ema_1h: score_long += 3
            if rsi_15m < RSI_OVERSOLD: score_long += 3

        # Evaluate Short
        if st_dir == -1 and adx_4h > ADX_THRESHOLD:
            score_short += 4
            if obv_1h < obv_ema_1h: score_short += 3
            if rsi_15m > RSI_OVERBOUGHT: score_short += 3

        # Return signal if score >= 7
        if score_long >= 7:
            return 'LONG', atr_1h
        elif score_short >= 7:
            return 'SHORT', atr_1h

        return None, None

    def calculate_exits(self, side, entry_price, atr):
        if side == 'LONG':
            sl = entry_price - (atr * SL_ATR_MULTIPLIER)
            tp = entry_price + (atr * TP_ATR_MULTIPLIER)
        else: # SHORT
            sl = entry_price + (atr * SL_ATR_MULTIPLIER)
            tp = entry_price - (atr * TP_ATR_MULTIPLIER)
        return sl, tp
