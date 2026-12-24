"""Recommendation engine using user ratings and similarity scores.

Commands:

    rate USER ITEM SCORE         add or change a rating from 1 to 5
    forget USER ITEM             delete a rating
    tag ITEM TAG...              attach tags to an item
    metric cosine|pearson|jaccard
    neighbours K                 how many similar users to consult
    similar USER                 rank other users by similarity
    alike ITEM                   rank other items by similarity
    recommend USER [N] [tag=T]   predict unrated items
    explain USER ITEM            show how a prediction was built
    popular [N]                  best items by damped average
    show USER                    list a user's ratings
    evaluate                     leave-one-out prediction error
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from statistics import fmean

Vector = Mapping[str, float]
Metric = Callable[[Vector, Vector], float | None]

# A pair of vectors must share this many keys before a correlation means anything.
MIN_OVERLAP = 2
DAMPING = 3.0


class CommandError(Exception):
    pass


def cosine(a: Vector, b: Vector) -> float | None:
    shared = a.keys() & b.keys()
    if len(shared) < MIN_OVERLAP:
        return None
    dot = sum(a[k] * b[k] for k in shared)
    norm = math.hypot(*(a[k] for k in shared)) * math.hypot(*(b[k] for k in shared))
    return dot / norm if norm else None


def pearson(a: Vector, b: Vector) -> float | None:
    shared = sorted(a.keys() & b.keys())
    if len(shared) < MIN_OVERLAP:
        return None
    mean_a = fmean(a[k] for k in shared)
    mean_b = fmean(b[k] for k in shared)
    left = [a[k] - mean_a for k in shared]
    right = [b[k] - mean_b for k in shared]
    norm = math.hypot(*left) * math.hypot(*right)
    if not norm:
        return None
    return sum(x * y for x, y in zip(left, right)) / norm


def jaccard(a: Vector, b: Vector) -> float | None:
    union = a.keys() | b.keys()
    if not union:
        return None
    liked_a = {k for k, v in a.items() if v >= 3}
    liked_b = {k for k, v in b.items() if v >= 3}
    either = liked_a | liked_b
    return len(liked_a & liked_b) / len(either) if either else None


METRICS: dict[str, Metric] = {"cosine": cosine, "pearson": pearson, "jaccard": jaccard}


@dataclass(frozen=True)
class Contribution:
    neighbour: str
    similarity: float
    rating: float
    offset: float  # the neighbour's rating relative to their own mean


@dataclass(frozen=True)
class Prediction:
    item: str
    value: float
    baseline: float
    contributions: tuple[Contribution, ...]


class Ratings:
    """Ratings indexed both by user and by item."""

    def __init__(self) -> None:
        self.by_user: dict[str, dict[str, float]] = {}
        self.by_item: dict[str, dict[str, float]] = {}

    def set(self, user: str, item: str, score: float) -> None:
        self.by_user.setdefault(user, {})[item] = score
        self.by_item.setdefault(item, {})[user] = score

    def delete(self, user: str, item: str) -> float:
        try:
            score = self.by_user[user].pop(item)
        except KeyError:
            raise CommandError(f"{user} has not rated {item}") from None
        del self.by_item[item][user]
        for table, key in ((self.by_user, user), (self.by_item, item)):
            if not table[key]:
                del table[key]
        return score

    def user(self, name: str) -> dict[str, float]:
        if name not in self.by_user:
            raise CommandError(f"unknown user '{name}'")
        return self.by_user[name]

    def item(self, name: str) -> dict[str, float]:
        if name not in self.by_item:
            raise CommandError(f"unknown item '{name}'")
        return self.by_item[name]


def rank(
    target: str, table: Mapping[str, Vector], metric: Metric
) -> list[tuple[str, float]]:
    scored = [
        (name, score)
        for name, vector in table.items()
        if name != target and (score := metric(table[target], vector)) is not None
    ]
    return sorted(scored, key=lambda pair: (-pair[1], pair[0]))


class Engine:
    def __init__(self) -> None:
        self.ratings = Ratings()
        self.tags: dict[str, set[str]] = {}
        self.metric_name = "cosine"
        self.k = 3

    @property
    def metric(self) -> Metric:
        return METRICS[self.metric_name]

    def predict(self, user: str, item: str) -> Prediction | None:
        """Mean-centred weighted average over the k most similar raters."""
        own = {k: v for k, v in self.ratings.user(user).items() if k != item}
        if not own:
            return None
        baseline = fmean(own.values())
        candidates = []
        for other, rating in self.ratings.item(item).items():
            if other == user:
                continue
            vector = self.ratings.by_user[other]
            similarity = self.metric(own, vector)
            if similarity is not None and similarity > 0:
                offset = rating - fmean(vector.values())
                candidates.append(Contribution(other, similarity, rating, offset))
        if not candidates:
            return None
        chosen = sorted(candidates, key=lambda c: (-c.similarity, c.neighbour))[: self.k]
        weight = sum(c.similarity for c in chosen)
        value = baseline + sum(c.similarity * c.offset for c in chosen) / weight
        return Prediction(item, min(5.0, max(1.0, value)), baseline, tuple(chosen))

    def cmd_rate(self, user: str, item: str, score: str) -> str:
        value = float(score)
        if not 1 <= value <= 5:
            raise CommandError("score must be between 1 and 5")
        previous = self.ratings.by_user.get(user, {}).get(item)
        self.ratings.set(user, item, value)
        if previous is None:
            return f"{user} rated {item} {value:g}"
        return f"{user} changed {item} from {previous:g} to {value:g}"

    def cmd_forget(self, user: str, item: str) -> str:
        score = self.ratings.delete(user, item)
        return f"removed {user}'s {score:g} for {item}"

    def cmd_tag(self, item: str, *tags: str) -> str:
        if not tags:
            raise CommandError("tag needs at least one tag")
        self.tags.setdefault(item, set()).update(tags)
        return f"{item}: {', '.join(sorted(self.tags[item]))}"

    def cmd_metric(self, name: str) -> str:
        if name not in METRICS:
            raise CommandError(f"unknown metric '{name}'")
        self.metric_name = name
        return f"metric is now {name}"

    def cmd_neighbours(self, k: str) -> str:
        if int(k) < 1:
            raise CommandError("need at least one neighbour")
        self.k = int(k)
        return f"consulting up to {self.k} neighbour(s)"

    def similarity_listing(self, kind: str, name: str, table: Mapping[str, Vector]) -> str:
        ranked = rank(name, table, self.metric)
        if not ranked:
            return f"no {kind} comparable to {name}"
        lines = [f"{kind} like {name} ({self.metric_name}):"]
        lines += [f"  {other:<10} {score:+.3f}" for other, score in ranked[:5]]
        return "\n".join(lines)

    def cmd_similar(self, user: str) -> str:
        self.ratings.user(user)
        return self.similarity_listing("users", user, self.ratings.by_user)

    def cmd_alike(self, item: str) -> str:
        self.ratings.item(item)
        return self.similarity_listing("items", item, self.ratings.by_item)

    def cmd_recommend(self, user: str, *options: str) -> str:
        limit, wanted = 3, None
        for option in options:
            if option.startswith("tag="):
                wanted = option.removeprefix("tag=")
            elif option.isdigit() and int(option) > 0:
                limit = int(option)
            else:
                raise CommandError(f"bad option '{option}'")
        seen = self.ratings.user(user)
        predictions = [
            p
            for item in self.ratings.by_item
            if item not in seen
            and (wanted is None or wanted in self.tags.get(item, ()))
            and (p := self.predict(user, item))
        ]
        if not predictions:
            return f"nothing to recommend to {user}"
        predictions.sort(key=lambda p: (-p.value, -len(p.contributions), p.item))
        lines = [f"for {user}:"]
        for position, p in enumerate(predictions[:limit], start=1):
            lines.append(f"  {position}. {p.item:<10} {p.value:.2f} (from {len(p.contributions)})")
        return "\n".join(lines)

    def cmd_explain(self, user: str, item: str) -> str:
        actual = self.ratings.user(user).get(item)
        prediction = self.predict(user, item)
        if prediction is None:
            return f"not enough data to predict {item} for {user}"
        lines = [f"{user} / {item}: baseline {prediction.baseline:.2f}"]
        for c in prediction.contributions:
            lines.append(
                f"  {c.neighbour:<8} sim {c.similarity:+.3f} rated {c.rating:g} ({c.offset:+.2f})"
            )
        lines.append(f"  prediction {prediction.value:.2f}")
        if actual is not None:
            lines.append(f"  actual {actual:g}")
        return "\n".join(lines)

    def cmd_popular(self, limit: str = "3") -> str:
        if not self.ratings.by_item:
            return "no ratings yet"
        overall = fmean(v for scores in self.ratings.by_item.values() for v in scores.values())
        damped = {
            item: (sum(s.values()) + DAMPING * overall) / (len(s) + DAMPING)
            for item, s in self.ratings.by_item.items()
        }
        best = sorted(damped, key=lambda i: (-damped[i], i))[: int(limit)]
        return "\n".join(
            f"  {item:<10} {damped[item]:.2f} ({len(self.ratings.by_item[item])} ratings)"
            for item in best
        )

    def cmd_show(self, user: str) -> str:
        scores = self.ratings.user(user)
        ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return f"{user}: " + ", ".join(f"{item}={score:g}" for item, score in ordered)

    def cmd_evaluate(self) -> str:
        errors, skipped = [], 0
        for user, scores in self.ratings.by_user.items():
            for item, actual in scores.items():
                prediction = self.predict(user, item)
                if prediction is None:
                    skipped += 1
                else:
                    errors.append(prediction.value - actual)
        if not errors:
            return "nothing can be evaluated"
        mae = fmean(map(abs, errors))
        rmse = math.sqrt(fmean(e * e for e in errors))
        return (
            f"{self.metric_name}: {len(errors)} predicted, {skipped} skipped, "
            f"MAE {mae:.3f}, RMSE {rmse:.3f}"
        )


def main() -> None:
    engine = Engine()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        name, *args = words
        handler = getattr(engine, f"cmd_{name}", None)
        try:
            if handler is None:
                raise CommandError(f"unknown command '{name}'")
            print(handler(*args))
        except CommandError as exc:
            print(f"line {number}: error: {exc}")
        except TypeError:
            print(f"line {number}: error: wrong number of arguments for '{name}'")
        except ValueError:
            print(f"line {number}: error: expected a number")


if __name__ == "__main__":
    main()
