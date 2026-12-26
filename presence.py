"""Local observation windows, signal filtering and approximate indoor ranging."""
import math
from collections import deque
from statistics import median


class Track:
    def __init__(self, previous=None):
        self.previous = previous
        self.start = self.last = None
        self.samples = deque(maxlen=100)
        self.count = 0
        self.peak = -127
        self.in_range = 0
        self.strong = False
        self.candidate = None
        self.visits = previous["visits"] if previous else 0

    def sample(self, now, value, threshold):
        if self.last is None:
            self.start = now
            self.visits += 1
        if self.last is not None and self.strong:
            self.in_range += min(10, now - self.last)
        self.last = now
        if value is None:
            return
        self.count += 1
        self.peak = max(self.peak, value)
        if self.samples and now - self.samples[-1][0] < 1:
            return
        self.samples.append((now, value))
        recent = [v for t, v in list(self.samples)[-5:] if now-t <= 65]
        self.filtered = median(recent)
        if threshold is None:
            return
        if self.strong and self.filtered < threshold - 5:
            self.strong = False
        if self.filtered < threshold or len(recent) < 3:
            self.candidate = None
        elif self.candidate is None:
            self.candidate = now
        elif now - self.candidate >= 12:
            self.strong = True

    def summary(self, now, reference, calibrated, lan):
        silence = now - self.last
        readings = [(t,v) for t,v in self.samples if now-t <= (900 if lan else 180)]
        result = dict(since=self.start, age=round(silence), duration=int(self.last-self.start),
                      visits=self.visits, count=self.count, inRange=int(self.in_range),
                      peak=self.peak if readings else None, trail=readings, trend="Sampling",
                      fresh=self.visits == 1 and now-self.start < 120,
                      firstSeen=self.previous["first"] if self.previous else self.start)
        if not readings or silence > (75 if lan else 12):
            result.update(trend="Quiet", quality="No fresh signal")
            return result
        values = [v for _,v in readings[-9:]]
        level = median(values)
        deviation = median(abs(v-level) for v in values)
        result.update(level=round(level,1), quality="Calibrated" if calibrated else "Rough")
        if len(readings) >= 6:
            recent = readings[-12:]
            split = len(recent)//2
            delta = median(v for _,v in recent[split:])-median(v for _,v in recent[:split])
            if recent[-1][0]-recent[0][0] >= (75 if lan else 8):
                result["trend"] = ("Variable" if deviation > 6 else "Strengthening" if delta >= 5
                                   else "Weakening" if delta <= -5 else "Steady")
                result["delta"] = round(delta,1)
        if len(values) >= 3:
            # Log-distance path loss. The spread is a sensitivity band, not a confidence interval.
            margin = max(6 if calibrated else 12, 2*deviation)
            feet = 3.28084 * 10 ** ((reference-level)/27)
            factor = 10 ** (margin/27)
            result.update(feet=round(feet,1), low=round(feet/factor,1),
                          high=round(feet*factor,1), reference=round(reference,1))
        return result
