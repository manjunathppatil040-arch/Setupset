from pathlib import Path
p = Path(r'C:\Users\Manjunath\Desktop\hackers\src\prediction\lifecycle_monitor.py')
s = p.read_text(encoding='utf-8')

old_bar = '''        # barriers - only for open trades (entry reached)
        if (not new_status or new_status == ACTIVE) and (is_open_trade or new_status == ACTIVE):
            if direction == "LONG":
                if current_low <= sl:
                    new_status = STOP_LOSS_HIT; notes = "Stop loss hit"
                elif current_high >= tp3:
                    new_status = TARGET_3_HIT; notes = "Target 3 hit"
                elif current_high >= tp2:
                    new_status = TARGET_2_HIT; notes = "Target 2 hit"
                elif current_high >= tp1:
                    new_status = TARGET_1_HIT; notes = "Target 1 hit"
            else:
                if current_high >= sl:
                    new_status = STOP_LOSS_HIT; notes = "Stop loss hit"
                elif current_low <= tp3:
                    new_status = TARGET_3_HIT; notes = "Target 3 hit"
                elif current_low <= tp2:
                    new_status = TARGET_2_HIT; notes = "Target 2 hit"
                elif current_low <= tp1:
                    new_status = TARGET_1_HIT; notes = "Target 1 hit"'''
new_bar = '''        # barriers - only for open trades (entry reached). Progress forward only; TP1/TP2 partial.
        if (not new_status or new_status == ACTIVE) and (is_open_trade or new_status == ACTIVE):
            cur = new_status or status
            rank = {ACTIVE:0, TRIGGERED:0, TARGET_1_HIT:1, TARGET_2_HIT:2, TARGET_3_HIT:3}.get(cur, 0)
            if direction == "LONG":
                if current_low <= sl:
                    new_status = STOP_LOSS_HIT; notes = "Stop loss hit"
                elif current_high >= tp3 and rank < 3:
                    new_status = TARGET_3_HIT; notes = "Target 3 hit"
                elif current_high >= tp2 and rank < 2:
                    new_status = TARGET_2_HIT; notes = "Target 2 hit"
                elif current_high >= tp1 and rank < 1:
                    new_status = TARGET_1_HIT; notes = "Target 1 hit"
            else:
                if current_high >= sl:
                    new_status = STOP_LOSS_HIT; notes = "Stop loss hit"
                elif current_low <= tp3 and rank < 3:
                    new_status = TARGET_3_HIT; notes = "Target 3 hit"
                elif current_low <= tp2 and rank < 2:
                    new_status = TARGET_2_HIT; notes = "Target 2 hit"
                elif current_low <= tp1 and rank < 1:
                    new_status = TARGET_1_HIT; notes = "Target 1 hit"'''
assert old_bar in s
s = s.replace(old_bar, new_bar)

old_exit = '''            if new_status in TERMINAL:
                # exact exit: barrier price for SL/TP, current for expiry/invalidation
                if new_status == STOP_LOSS_HIT:
                    exit_price = float(sl)
                elif new_status == TARGET_1_HIT:
                    exit_price = float(tp1)
                elif new_status == TARGET_2_HIT:
                    exit_price = float(tp2)
                elif new_status == TARGET_3_HIT:
                    exit_price = float(tp3)
                else:
                    exit_price = float(current_price)
                exit_time = now_ts
                if direction == "LONG":
                    realized_pnl_pct = ((exit_price - entry) / entry) * 100.0
                else:
                    realized_pnl_pct = ((entry - exit_price) / entry) * 100.0'''
new_exit = '''            if new_status in TERMINAL:
                # exact exit: barrier price for SL/TP3, current for expiry/invalidation/cancel
                if new_status == STOP_LOSS_HIT:
                    exit_price = float(sl)
                elif new_status == TARGET_3_HIT:
                    exit_price = float(tp3)
                else:
                    exit_price = float(current_price)
                exit_time = now_ts
                if direction == "LONG":
                    realized_pnl_pct = ((exit_price - entry) / entry) * 100.0
                else:
                    realized_pnl_pct = ((entry - exit_price) / entry) * 100.0
            elif new_status in PARTIAL_STATES:
                # partial hit: record event, keep setup open; do not finalize exit/pnl
                exit_price = float(tp1) if new_status == TARGET_1_HIT else float(tp2)
                exit_time = None
                realized_pnl_pct = None'''
if old_exit in s:
    s = s.replace(old_exit, new_exit)
else:
    print('exit block not found')

# SQL: TP1/TP2 should be OPEN now, not excluded as terminal in active queries
s = s.replace(
    "status NOT IN ('TARGET_1_HIT','TARGET_2_HIT','TARGET_3_HIT','STOP_LOSS_HIT','EXPIRED','INVALIDATED','CANCELLED')",
    "status NOT IN ('TARGET_3_HIT','STOP_LOSS_HIT','EXPIRED','INVALIDATED','CANCELLED')"
)

p.write_text(s, encoding='utf-8')
print('ok')
