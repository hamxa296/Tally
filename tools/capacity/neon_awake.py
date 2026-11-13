"""Monte-Carlo estimate of Neon awake hours per month (scale-to-zero after 5 idle minutes).
Activity per daily-active user: 3 app sessions/day of 4 minutes, 4 bank alerts/day, all between
08:00 and 24:00 Pakistan time. Alerts only reach the DB when the poller runs (every P minutes)."""
import random, sys
def month(dau, poll_min, days=30, seed=1):
    rnd = random.Random(seed); awake = 0
    for _ in range(days):
        busy = [False] * 1440
        def touch(m):  # DB used at minute m -> awake m .. m+5
            for k in range(m, min(1440, m + 6)): busy[k] = True
        for _ in range(dau):
            for _ in range(3):
                s = rnd.randint(480, 1435)
                for k in range(s, min(1440, s + 4)): touch(k)
            for _ in range(4):
                a = rnd.randint(480, 1439); touch(min(1439, (a // poll_min + 1) * poll_min))
        awake += sum(busy)
    return awake / 60
print("DAU  poll=5min  poll=15min   (awake hours/month; free cap = 400 h at 0.25 CU)")
for dau in [10, 25, 50, 100, 150, 200, 300, 500]:
    print(f"{dau:>4}  {month(dau,5):>8.0f}   {month(dau,15):>8.0f}")
