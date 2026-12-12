import random
from bisect import bisect_left, insort
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def schedule(rows, c, fixed=()):
    tz = ZoneInfo(c["tz"])
    start, end = map(date.fromisoformat, (c["from"], c["to"]))
    a, b = map(time.fromisoformat, (c["begin"], c["end"]))
    if not 0 <= (end - start).days <= 36525:
        raise ValueError("Проверьте даты, максимум 100 лет")
    rng = random.Random(c["seed"] or None)
    windows = []
    for i in range((end - start).days + 1):
        day = start + timedelta(days=i)
        if day.weekday() in c["days"]:
            lo = datetime.combine(day, a, tz)
            hi = datetime.combine(day, b, tz) + timedelta(days=b < a)
            if hi.timestamp() >= lo.timestamp():
                windows.append((int(lo.timestamp()), int(hi.timestamp())))
    if not windows:
        raise ValueError("Нет разрешённых дней")
    gap = max(int(c["interval"]), int(c["unique"]))
    taken = sorted(int(datetime.fromisoformat(t).timestamp()) for t in fixed if t)

    def free(t):
        j = bisect_left(taken, t)
        return all(abs(t - u) >= gap for u in taken[max(0, j - 1) : j + 1])

    n = len(rows)
    mode = c["mode"]
    values = []
    if mode in ("date", "time"):
        for row in rows:
            if not row.get("old"):
                raise ValueError("Нет исходной даты у " + row["name"])
            orig = datetime.strptime(row["old"][:19], "%Y:%m:%d %H:%M:%S")
            for _ in range(2000):
                l, h = rng.choice(windows)
                if mode == "date":
                    dt = datetime.combine(
                        datetime.fromtimestamp(l, tz).date(), orig.time(), tz
                    )
                    if dt.time() < a and b < a:
                        dt += timedelta(days=1)
                else:
                    dt = datetime.combine(
                        orig.date(),
                        datetime.fromtimestamp(rng.randint(l, h), tz).time(),
                        tz,
                    )
                t = int(dt.timestamp())
                if free(t) and any(x <= t <= y for x, y in windows):
                    insort(taken, t)
                    values.append(t)
                    break
            else:
                raise ValueError("Исходные значения несовместимы с диапазоном")
    else:

        def fill(step):
            out = []
            for l, h in windows:
                t = max(l, out[-1] + step) if out else l
                while t <= h and len(out) < n:
                    if not free(t):
                        t = taken[bisect_left(taken, t - gap + 1)] + gap
                        continue
                    out.append(t)
                    t += step
                if len(out) == n:
                    break
            return out

        values = fill(gap)
        if len(values) < n:
            raise ValueError("Недостаточно времени для заданного интервала")
        if mode == "uniform" and n > 1:
            low, high = gap, (windows[-1][1] - windows[0][0]) // (n - 1)
            while low < high:
                mid = (low + high + 1) // 2
                trial = fill(mid)
                if len(trial) == n:
                    low, values = mid, trial
                else:
                    high = mid - 1
        if mode == "random":
            sample = []
            for _ in range(15 * n):
                if len(sample) == n:
                    break
                t = rng.randint(*rng.choice(windows))
                if free(t):
                    insort(taken, t)
                    sample.append(t)
            if len(sample) == n:
                values = sample
            rng.shuffle(values)
    return [datetime.fromtimestamp(t, tz).isoformat() for t in values]
