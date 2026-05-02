import datetime
import logging
from config import *

logger = logging.getLogger(__name__)

class RiskManager:
    def __init__(self):
        self.daily_pnl = 0.0
        self.consecutive_stops = 0
        self.cooldown_until = None
        self.flash_crash_pause_until = None
        self.initial_daily_capital = None
        self.last_reset_date = None

    def update_daily_capital(self, current_capital):
        now = datetime.datetime.utcnow()
        current_date = now.date()

        if self.initial_daily_capital is None or self.last_reset_date != current_date:
            self.initial_daily_capital = current_capital
            self.last_reset_date = current_date
            self.daily_pnl = 0.0
            logger.info(f"Daily capital reset. Initial capital: {self.initial_daily_capital}")
        else:
            self.daily_pnl = (current_capital - self.initial_daily_capital) / self.initial_daily_capital

    def check_daily_drawdown(self):
        if self.daily_pnl <= -MAX_DAILY_DRAWDOWN_PCT:
            logger.warning("Daily drawdown limit reached. Pausing trading until tomorrow.")
            return True
        return False

    def register_trade_result(self, is_stop_loss):
        if is_stop_loss:
            self.consecutive_stops += 1
            if self.consecutive_stops >= 2:
                self.cooldown_until = datetime.datetime.utcnow() + datetime.timedelta(hours=COOLDOWN_HOURS_AFTER_2_STOPS)
                logger.warning(f"2 consecutive stops. Cooldown until {self.cooldown_until} UTC")
        else:
            self.consecutive_stops = 0

    def check_cooldown(self):
        if self.cooldown_until and datetime.datetime.utcnow() < self.cooldown_until:
            return True
        self.cooldown_until = None
        return False

    def detect_flash_crash(self, close_prices_1m):
        if len(close_prices_1m) >= 2:
            pct_change = abs((close_prices_1m[-1] - close_prices_1m[-2]) / close_prices_1m[-2])
            if pct_change >= FLASH_CRASH_THRESHOLD_PCT:
                self.flash_crash_pause_until = datetime.datetime.utcnow() + datetime.timedelta(hours=FLASH_CRASH_PAUSE_HOURS)
                logger.warning(f"Flash crash detected ({pct_change*100:.2f}%). Pausing until {self.flash_crash_pause_until} UTC")

    def check_flash_crash_pause(self):
        if self.flash_crash_pause_until and datetime.datetime.utcnow() < self.flash_crash_pause_until:
            return True
        self.flash_crash_pause_until = None
        return False

    def is_trading_allowed(self):
        if self.check_daily_drawdown(): return False
        if self.check_cooldown(): return False
        if self.check_flash_crash_pause(): return False
        return True

    def calculate_position_size(self, capital, entry_price, sl_price):
        risk_amount = capital * MAX_RISK_PER_TRADE_PCT
        sl_distance = abs(entry_price - sl_price)
        if sl_distance == 0:
            return 0

        position_size = risk_amount / sl_distance

        # Check max leverage constraint
        notional_value = position_size * entry_price
        if notional_value > capital * MAX_LEVERAGE:
            position_size = (capital * MAX_LEVERAGE) / entry_price

        return position_size
