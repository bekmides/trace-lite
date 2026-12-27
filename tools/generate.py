"""Генератор вымышленных переводов и независимой разметки для проверки TRACE."""

from __future__ import annotations

import argparse
import math
import sys
from datetime import datetime, timedelta
from pathlib import Path
from random import Random

import pandas as pd

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from trace.config import DEFAULT as CFG

CITIES = tuple(CFG.city_coords)
EPOCH = datetime(2032, 3, 1)


class Sample:
    """Набор переводов со стабильными городами и датами открытия счетов."""

    def __init__(self, seed: int) -> None:
        """Создаёт отдельный генератор случайных чисел для каждого запуска."""
        self.rng = Random(seed)
        self.rows: list[dict] = []
        self.labels: list[dict] = []
        self.accounts: dict[str, tuple[str, int]] = {}

    def account(self) -> str:
        """Выдаёт новый счёт и запоминает его исходные данные."""
        name = f"ACC{len(self.accounts) + 1:06d}"
        self.accounts[name] = self.rng.choice(CITIES), self.rng.randint(1, 365 * 7)
        return name

    def add(self, when: datetime, sender: str, receiver: str, amount: int,
            label: str, case: int = 0, city: str | None = None) -> None:
        """Записывает перевод и его метку в раздельные таблицы."""
        home, age = self.accounts[sender]
        tx = f"G{len(self.rows) + 1:07d}"
        self.rows.append(dict(
            transaction_id=tx, timestamp=when, sender_account=sender,
            receiver_account=receiver, amount=amount,
            channel=self.rng.choice(("mobile", "web", "card")), city=city or home,
            sender_account_age_days=age + (when - EPOCH).days,
        ))
        self.labels.append(dict(transaction_id=tx, label=label, case_id=case, chain_id=""))

    def start(self, hour: int = 10) -> datetime:
        """Выбирает день и случайную минуту начала группы платежей."""
        return EPOCH + timedelta(days=self.rng.randrange(28), hours=hour,
                                 seconds=self.rng.randrange(3600))

    def delay(self, window: timedelta) -> timedelta:
        """Чередует обычные паузы и паузы в нескольких секундах от границы."""
        end = int(window.total_seconds())
        seconds = self.rng.choice((self.rng.randint(end // 4, end), end - self.rng.randint(0, 5)))
        return timedelta(seconds=seconds)

    def times(self, n: int, window: timedelta, hour: int = 10) -> list[datetime]:
        """Распределяет события по окну без совпадений во времени."""
        start = self.start(hour)
        span = int(self.delay(window).total_seconds())
        offsets = sorted(self.rng.sample(range(1, span), n - 2))
        return [start + timedelta(seconds=s) for s in [0, *offsets, span]]

    def portion(self, amount: int, minimum: float) -> int:
        """Выбирает долю в диапазоне или у его нижней границы."""
        low = math.ceil(amount * minimum)
        return self.rng.choice((self.rng.randint(low, amount), low + self.rng.randrange(4)))


def mark_fast_segments(times: list[datetime], labels: list[dict]) -> None:
    """Отмечает отдельной меткой быстрые незамкнутые участки кольца."""
    cuts = [i for i in range(1, len(times)) if times[i] - times[i - 1] > CFG.chain_step]
    for start, stop in zip([0, *cuts], [*cuts, len(times)]):
        if stop - start >= CFG.chain_min_steps:
            for row in labels[start:stop]:
                row["chain_id"] = labels[start]["transaction_id"]


def route(data: Sample, case: int, loop: bool) -> None:
    """Строит открытый маршрут или возвращает деньги первому отправителю."""
    rng = data.rng
    if loop:
        n = rng.randint(CFG.cycle_min_steps, CFG.cycle_max_steps)
        times = data.times(n, CFG.cycle_window)
    else:
        n = CFG.chain_min_steps + rng.randrange(5)
        times = [data.start()]
        for _ in range(n - 1):
            times.append(times[-1] + data.delay(CFG.chain_step))
    first = sender = data.account()
    amount = rng.randint(110_000, 980_000)
    for i, when in enumerate(times):
        receiver = first if loop and i == n - 1 else data.account()
        data.add(when, sender, receiver, amount, "cycle" if loop else "chain", case)
        amount = data.portion(amount, CFG.pass_share_min)
        sender = receiver
    if loop:
        mark_fast_segments(times, data.labels[-n:])


def split(data: Sample, case: int) -> None:
    """Раздаёт разные доли поступления и собирает их у одного получателя."""
    n = CFG.split_min_accounts + data.rng.randrange(4)
    times = data.times(n + 1, CFG.split_window)
    hub, end = data.account(), data.account()
    amount = data.rng.randint(300_000, 990_000)
    data.add(times[0], data.account(), hub, amount, "split", case)
    remaining = data.portion(amount, CFG.pass_share_min)
    for left, when in zip(range(n, 0, -1), times[1:]):
        middle = data.account()
        mean = remaining // left
        part = remaining if left == 1 else data.rng.randint(mean // 2, mean * 3 // 2)
        remaining -= part
        data.add(when, hub, middle, part, "split", case)
        data.add(when + data.delay(CFG.split_window), middle, end,
                 data.portion(part, CFG.pass_share_min), "split", case)


def collection(data: Sample, case: int = 0, *, hard: bool = False) -> None:
    """Создаёт обычный сбор либо сбор с быстрым выводом денег."""
    n = CFG.collector_min_senders + data.rng.randrange(6)
    if hard and case:
        n = data.rng.randint(5, 7)
    times = data.times(n, CFG.collector_in_window)
    hub = data.account()
    total = 0
    for when in times:
        amount = 100 * data.rng.randint(15, 450)
        total += amount
        data.add(when, data.account(), hub, amount, "collector" if case else "collection", case)
    if case:
        pause = data.delay(CFG.collector_out_window)
        amount = data.portion(total, CFG.collector_out_share)
    elif hard:
        pause = timedelta(minutes=data.rng.randint(10, 120))
        amount = total
    else:
        # Общая покупка оплачена сразу за границей окна быстрого вывода.
        pause = CFG.collector_out_window + timedelta(seconds=data.rng.randint(1, 60))
        amount = total
    data.add(times[-1] + pause, hub, data.account(), amount,
             "collector" if case else "collection", case)


def series(data: Sample, case: int) -> None:
    """Выбирает суммы от нижнего края допустимой полосы до тенге под порогом."""
    limit = data.rng.choice(CFG.struct_limits)
    gap = int(limit * CFG.struct_gap)
    sender, receiver = data.account(), data.account()
    n = CFG.struct_min_count + data.rng.randrange(5)
    for when in data.times(n, CFG.struct_window):
        delta = data.rng.choice((1, gap, data.rng.randint(1, gap)))
        data.add(when, sender, receiver, limit - delta, "struct", case)


def payouts(data: Sample, case: int = 0, *, hard: bool = False) -> None:
    """Моделирует выплату зарплат или ночную рассылку."""
    sender = data.account()
    n = CFG.night_min_receivers + data.rng.randrange(6) if case else data.rng.randint(12, 30)
    hour = CFG.night_start_hour if case else (2 if hard else 12)
    for when in data.times(n, CFG.night_window, hour):
        amount = 100 * (data.rng.randint(30, 950) if case else data.rng.randint(1300, 5300))
        data.add(when, sender, data.account(), amount, "night" if case else "salary", case)


def travel(data: Sample, case: int) -> None:
    """Создаёт историю платежей и резкую смену города с ростом суммы."""
    sender = data.account()
    home, _ = data.accounts[sender]
    away = data.rng.choice([city for city in CITIES if city != home])
    a, b = map(math.radians, CFG.city_coords[home])
    c, d = map(math.radians, CFG.city_coords[away])
    angle = math.acos(math.sin(a) * math.sin(c) + math.cos(a) * math.cos(c) * math.cos(b - d))
    seconds = CFG.earth_radius_km * angle * 3600 / CFG.travel_speed_kmh
    when = data.start() + timedelta(days=7)
    usual = 10 * data.rng.randint(250, 3000)
    for i in range(data.rng.randint(2, 6)):
        data.add(when - timedelta(days=i), sender, data.account(), usual, "payment")
    pause = data.delay(timedelta(seconds=math.ceil(seconds) - 1))
    amount = math.ceil(usual * CFG.travel_amount_ratio) + data.rng.randint(0, usual)
    data.add(when + pause, sender, data.account(), amount, "travel", case, away)


def ordinary(data: Sample, count: int) -> None:
    """Добавляет повседневные платежи и крупные покупки постоянных клиентов."""
    customers = [data.account() for _ in range(count // 8)]
    shops = [data.account() for _ in range(count // 5)]
    for i in range(count):
        large = i >= count - count // 30
        amount = data.rng.randint(210_000, 920_000) if large else 10 * data.rng.randint(40, 1800)
        when = data.start(data.rng.randrange(7, 22))
        data.add(when, customers[i % len(customers)], data.rng.choice(shops),
                 amount, "purchase" if large else "payment")


def hard_route(data: Sample, case: int, scenario: str) -> None:
    """Задаёт маршрут по сценарию с одной особенностью на каждое дело."""
    rng = data.rng
    loop = scenario in ("slow_cycle", "debt")
    label = "debt" if not case else ("cycle" if loop else "chain")
    start = data.start()
    steps = 2 if scenario == "short" else 3
    gap = timedelta(minutes=rng.randint(10, 45))
    if scenario == "slow_cycle":
        gap = timedelta(hours=12 * rng.randint(3, 5))
    elif scenario == "debt":
        gap = timedelta(hours=rng.randint(2, 18))
    first = sender = data.account()
    amount = 100 * rng.randint(1100, 9800)
    for i in range(steps):
        receiver = first if loop and i == steps - 1 else data.account()
        data.add(start, sender, receiver, amount, label, case)
        if i == 0 and scenario == "fee":
            amount = amount * (100 - rng.randint(16, 25)) // 100
        start += timedelta(minutes=rng.randint(61, 180)) if i == 0 and scenario == "pause" else gap
        sender = receiver


def wrong_city(data: Sample) -> None:
    """Записывает ошибочный город для обычной покупки после мелких платежей."""
    sender = data.account()
    home, _ = data.accounts[sender]
    away = data.rng.choice([city for city in CITIES if city != home])
    when = data.start()
    for i in range(3):
        data.add(when - timedelta(days=i), sender, data.account(),
                 data.rng.randint(500, 5000), "payment")
    data.add(when + timedelta(minutes=2), sender, data.account(),
             data.rng.randint(15000, 30000), "wrong_city", city=away)


def hard_block(data: Sample, base: int) -> None:
    """Заменяет три типовые схемы обходами и добавляет обычные похожие случаи."""
    for offset, scenario in enumerate(("pause", "fee", "short", "slow_cycle"), 1):
        hard_route(data, base + offset, scenario)
    collection(data, base + 5, hard=True)
    split(data, base + 6)
    series(data, base + 7)
    payouts(data, base + 8)
    travel(data, base + 9)
    payouts(data, hard=True)
    collection(data, hard=True)
    hard_route(data, 0, "debt")
    wrong_city(data)


def generate(seed: int, rows: int = 1000, hard: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Возвращает переводы и метки. chain_id связывает части кольца, образующие цепочку."""
    if rows < 1000:
        raise ValueError("At least 1000 rows are required")
    data = Sample(seed)
    for block in range(rows // 1000):
        if hard:
            hard_block(data, block * 9)
            continue
        base = block * 7
        route(data, base + 1, False)
        route(data, base + 2, True)
        split(data, base + 3)
        collection(data, base + 4)
        series(data, base + 5)
        payouts(data, base + 6)
        travel(data, base + 7)
        payouts(data)
        collection(data)
    ordinary(data, rows - len(data.rows))
    data.rng.shuffle(data.rows)
    return pd.DataFrame(data.rows), pd.DataFrame(data.labels)


def write_csv(directory: Path, seed: int, rows: int = 1000, hard: bool = False) -> None:
    """Сохраняет два CSV без перезаписи существующих файлов."""
    transfers, labels = generate(seed, rows, hard)
    directory.mkdir(parents=True, exist_ok=True)
    paths = directory / "transactions.csv", directory / "labels.csv"
    for path in paths:
        if path.exists():
            raise FileExistsError(path)
    for table, path in zip((transfers, labels), paths):
        table.to_csv(path, index=False, mode="x")


def main() -> None:
    """Читает параметры командной строки и создаёт файлы."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--rows", type=int, default=1000)
    parser.add_argument("--out", type=Path, default=Path("generated"))
    parser.add_argument("--hard", action="store_true")
    args = parser.parse_args()
    write_csv(args.out, args.seed, args.rows, args.hard)


if __name__ == "__main__":
    main()
