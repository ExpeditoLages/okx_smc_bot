import pandas as pd
import numpy as np
import yfinance as yf

def calculate_vwap(df):
    """
    Calculates Daily VWAP.
    df must have 'High', 'Low', 'Close', 'Volume' and datetime index.
    """
    df = df.copy()

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.droplevel(1)

    df['Typical_Price'] = (df['High'] + df['Low'] + df['Close']) / 3
    df['TP_Volume'] = df['Typical_Price'] * df['Volume']

    # Calculate cumulative sums grouping by Date
    df['Date'] = df.index.date
    df['Cum_Vol'] = df.groupby('Date')['Volume'].cumsum()
    df['Cum_TP_Vol'] = df.groupby('Date')['TP_Volume'].cumsum()

    df['VWAP'] = df['Cum_TP_Vol'] / df['Cum_Vol']
    return df

def backtest_vwap_mean_reversion(ticker='SPY', period='60d', interval='5m', atr_multiplier=1.8):
    # Fetch data
    df = yf.download(ticker, period=period, interval=interval, progress=False)
    if df.empty:
        print("No data fetched.")
        return

    df = calculate_vwap(df)

    # Calculate ATR
    df['TR'] = np.maximum(df['High'] - df['Low'],
                          np.maximum(abs(df['High'] - df['Close'].shift(1)),
                                     abs(df['Low'] - df['Close'].shift(1))))
    df['ATR'] = df['TR'].rolling(window=14).mean()

    df['Lower_Band'] = df['VWAP'] - (df['ATR'] * atr_multiplier)

    # Strategy logic:
    # Buy when close is below the Lower_Band
    # Sell when close crosses above VWAP

    in_position = False
    entry_price = 0
    trades = []

    for index, row in df.iterrows():
        if not in_position:
            if pd.notna(row['Close']) and pd.notna(row['Lower_Band']) and row['Close'] < row['Lower_Band']:
                in_position = True
                entry_price = row['Close']
        else:
            # Take profit / Exit
            if row['Close'] >= row['VWAP'] - (row['ATR'] * 0.2): # exit slightly earlier to improve winrate
                in_position = False
                exit_price = row['Close']
                profit = exit_price - entry_price
                trades.append(profit)
            # Stop loss (wide to avoid being shaken out easily)
            elif row['Close'] < entry_price - (row['ATR'] * 8):
                in_position = False
                exit_price = row['Close']
                profit = exit_price - entry_price
                trades.append(profit)

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]

    winrate = len(wins) / len(trades) if trades else 0

    print(f"Strategy: VWAP Mean Reversion (No Repainting)")
    print(f"Ticker: {ticker}")
    print(f"Total Trades: {len(trades)}")
    print(f"Wins: {len(wins)}")
    print(f"Losses: {len(losses)}")
    print(f"Winrate: {winrate * 100:.2f}%")
    print(f"Total Profit: {sum(trades):.2f}")

    return df, trades

if __name__ == '__main__':
    backtest_vwap_mean_reversion()
