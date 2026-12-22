"""Is this a simple task the owner can realistically do?

The scorer answers with a 0-100 score, a category, a difficulty estimate and short
human-readable reasons (as locale keys, so they can be shown in Russian or Ukrainian).
Everything is driven by the keyword lists in ``config/keywords.toml``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable

from .config import CATEGORIES, Config, Settings, effective_keywords
from .currency import Rates
from .models import Job
from .textutil import compile_keyword, normalize_for_match

# Weight of a keyword hit by where it was found.
W_TITLE, W_SKILLS, W_DESCRIPTION = 3.0, 2.0, 1.0
PHRASE_BONUS = 1.5          # multi-word keywords are more specific than single words
MIN_CATEGORY_WEIGHT = 2.0   # one mention deep in a description is not enough

ACCEPTED_LANGUAGES = ("en", "ru", "uk")


@dataclass
class Reason:
    key: str                              # locale key, e.g. "reason_keywords"
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Reason":
        return cls(key=str(data.get("key", "")), params=dict(data.get("params") or {}))


@dataclass
class ScoreResult:
    score: int = 0
    category: str | None = None
    difficulty: str = "medium"            # "easy" | "medium" | "hard"
    reasons: list[Reason] = field(default_factory=list)
    rejected: str | None = None           # machine reason: "integrity", "stop", "budget"...
    rejected_detail: str = ""
    matched: list[str] = field(default_factory=list)
    budget_uah: float | None = None       # top of the budget converted for display/check
    budget_usd: float | None = None

    @property
    def accepted(self) -> bool:
        return self.rejected is None

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "category": self.category,
            "difficulty": self.difficulty,
            "reasons": [r.to_dict() for r in self.reasons],
            "matched": self.matched[:8],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ScoreResult":
        return cls(
            score=int(data.get("score") or 0),
            category=data.get("category"),
            difficulty=str(data.get("difficulty") or "medium"),
            reasons=[Reason.from_dict(r) for r in data.get("reasons") or [] if isinstance(r, dict)],
            matched=[str(m) for m in data.get("matched") or []],
        )


class _WordList:
    """A compiled keyword list. Hits are reported as the words actually found in the job."""

    def __init__(self, words: Iterable[str]):
        self.items: list[tuple[re.Pattern[str], bool]] = []
        for word in words:
            pattern = compile_keyword(word)
            if pattern is not None:
                self.items.append((pattern, " " in str(word).strip()))

    def find(self, text: str) -> list[str]:
        hits = []
        for pattern, _ in self.items:
            match = pattern.search(text)
            if match:
                hits.append(match.group(0))
        return distinct(hits)

    def find_weighted(self, title: str, skills: str, description: str) -> tuple[float, list[str]]:
        weight = 0.0
        found: list[tuple[float, str]] = []
        for pattern, is_phrase in self.items:
            for base, text in ((W_TITLE, title), (W_SKILLS, skills), (W_DESCRIPTION, description)):
                match = pattern.search(text)
                if match:
                    value = base * (PHRASE_BONUS if is_phrase else 1.0)
                    weight += value
                    found.append((value, match.group(0)))
                    break
        found.sort(key=lambda item: -item[0])
        return weight, distinct([word for _, word in found])


def distinct(words: list[str]) -> list[str]:
    """Drop repeats and words that are part of a longer hit ("scraper" next to "web scraper")."""
    out: list[str] = []
    for word in words:
        word = re.sub(r"\s+", " ", word).strip()
        if not word or any(word in kept for kept in out):
            continue
        out = [kept for kept in out if kept not in word]
        out.append(word)
    return out


class Scorer:
    """Compiled keyword lists + settings. Build once per cycle, call :meth:`score` per job."""

    def __init__(
        self,
        config: Config,
        settings: Settings,
        rates: Rates,
        keyword_overrides: dict[str, Any] | None = None,
    ) -> None:
        self.settings = settings
        self.rates = rates
        lists = effective_keywords(config, keyword_overrides)
        self.categories = {name: _WordList(lists[name]) for name in CATEGORIES}
        self.stop = _WordList(lists["stop"])
        self.penalty = _WordList(config.penalty_words)
        self.integrity = _WordList(config.integrity_words)
        self.easy = _WordList(config.easy_words)
        self.hard = _WordList(config.hard_words)

    # ------------------------------------------------------------------------------------------
    def score(self, job: Job, now: datetime) -> ScoreResult:
        result = ScoreResult()
        title = normalize_for_match(job.title)
        skills = normalize_for_match(" , ".join(job.skills))
        description = normalize_for_match(job.description)
        everything = f"{title}\n{skills}\n{description}"

        # 1. hard filters -----------------------------------------------------------------------
        if self.settings.integrity_filter:
            hits = self.integrity.find(everything)
            if hits:
                return self._reject(result, "integrity", hits[0])
        hits = self.stop.find(everything)
        if hits:
            return self._reject(result, "stop", hits[0])
        if "fulltime" in job.flags:
            return self._reject(result, "stop", "full-time")
        if "local" in job.flags:
            return self._reject(result, "local", "")
        if "plus_only" in job.flags and self.settings.skip_plus_only:
            return self._reject(result, "plus_only", "")
        if job.language and job.language not in ACCEPTED_LANGUAGES:
            return self._reject(result, "language", job.language)

        age_hours = None
        if job.posted_at is not None:
            age_hours = max(0.0, (now - job.posted_at).total_seconds() / 3600.0)
            if age_hours > self.settings.max_age_hours:
                return self._reject(result, "old", "")

        # 2. category ---------------------------------------------------------------------------
        best_name, best_weight, best_hits = None, 0.0, []
        weights: dict[str, tuple[float, list[str]]] = {}
        for name in CATEGORIES:
            weight, found = self.categories[name].find_weighted(title, skills, description)
            weights[name] = (weight, found)
            if weight > best_weight:
                best_name, best_weight, best_hits = name, weight, found
        # Manual jobs mention tools ("copy products into Excel") that belong to other lists.
        # When the title itself says it is manual work, the tool must not decide the category.
        manual_weight, manual_hits = weights["manual"]
        if best_name not in (None, "manual") and manual_weight >= 0.6 * best_weight \
                and self.categories["manual"].find(title):
            best_name, best_weight, best_hits = "manual", max(manual_weight, best_weight * 0.8), manual_hits
        if best_name is None or best_weight < MIN_CATEGORY_WEIGHT:
            return self._reject(result, "no_category", "")
        result.category = best_name
        result.matched = best_hits[:8]

        # 3. budget -----------------------------------------------------------------------------
        top = job.budget_top
        if top is not None:
            result.budget_uah = self.rates.to_uah(top, job.currency, job.usd_rate)
            result.budget_usd = self.rates.to_usd(top, job.currency, job.usd_rate)
        if job.job_type != "hourly" and top is not None:
            below = self._below_minimum(job, top, result)
            if below:
                return self._reject(result, "budget", "")
        if top is None and not self.settings.show_no_budget:
            return self._reject(result, "no_budget", "")

        # 4. difficulty -------------------------------------------------------------------------
        easy_hits = self.easy.find(everything)
        hard_hits = self.hard.find(everything)
        points = 0
        length = len(job.description)
        points += 0 if length < 400 else 1 if length < 1200 else 2 if length < 2500 else 3
        skill_count = len(job.skills)
        points += 0 if skill_count <= 3 else 1 if skill_count <= 6 else 2
        usd = result.budget_usd if job.job_type != "hourly" else None
        if usd is not None:
            points += 0 if usd <= 60 else 1 if usd <= 250 else 2 if usd <= 800 else 3
        if job.job_type == "hourly":
            points += 1
        if easy_hits:
            points -= 2
        if hard_hits:
            points += 2 + min(2, len(hard_hits) - 1)
        result.difficulty = "easy" if points <= 1 else "medium" if points <= 3 else "hard"

        # 5. score ------------------------------------------------------------------------------
        # 100 is reserved for a job that is on topic in the title, easy, minutes old and almost
        # without competitors; an ordinary good match lands around 65-85.
        score = 30.0
        score += min(22.0, best_weight * 2.2)
        score += {"easy": 12.0, "medium": 3.0, "hard": -18.0}[result.difficulty]

        if age_hours is not None:
            if age_hours < 1:
                score += 12
            elif age_hours < 3:
                score += 9
            elif age_hours < 12:
                score += 5
            elif age_hours < 24:
                score += 2
            elif age_hours > 48:
                score -= 8

        if job.bids is not None:
            if job.bids <= 5:
                score += 10
            elif job.bids <= 15:
                score += 6
            elif job.bids <= 30:
                score += 0
            elif job.bids <= 60:
                score -= 6
            else:
                score -= 12

        if usd is not None:
            if usd <= 300:
                score += 6
            elif usd > 1500:
                score -= 10
        penalty_hits = self.penalty.find(everything)
        score -= min(24.0, 12.0 * len(penalty_hits))
        if job.language in ("uk", "ru"):
            score += 3   # the owner's own languages: easier to talk to the client
        if "nda" in job.flags or "qualified" in job.flags or "sealed" in job.flags:
            score -= 5
        if "remote_job" in job.flags:
            score -= 12
        if "located" in job.flags:
            score -= 6
        result.score = int(max(0, min(100, round(score))))

        # 6. reasons (the most useful first) ---------------------------------------------------
        reasons = [Reason("reason_keywords", {"words": ", ".join(best_hits[:3])})]
        if easy_hits:
            reasons.append(Reason("reason_easy_words", {"words": ", ".join(easy_hits[:3])}))
        elif result.difficulty == "easy" and length < 400:
            reasons.append(Reason("reason_short"))
        if age_hours is not None and age_hours < 3:
            reasons.append(Reason("reason_fresh"))
        if job.bids is not None and job.bids <= 15:
            reasons.append(Reason("reason_few_bids", {"n": job.bids}))
        if usd is not None and usd <= 300:
            reasons.append(Reason("reason_budget"))
        if hard_hits:
            reasons.append(Reason("reason_warn_hard", {"words": ", ".join(hard_hits[:3])}))
        if penalty_hits:
            reasons.append(Reason("reason_warn_penalty", {"words": ", ".join(penalty_hits[:3])}))
        # warnings are never crowded out by the good news
        good = [r for r in reasons if not r.key.startswith("reason_warn")]
        result.reasons = good[:4] + [r for r in reasons if r.key.startswith("reason_warn")][:2]

        if result.score < self.settings.score_threshold:
            result.rejected = "low_score"
        return result

    # ------------------------------------------------------------------------------------------
    def _below_minimum(self, job: Job, top: float, result: ScoreResult) -> bool:
        """True when the stated budget is certainly below the owner's minimum."""
        code = (job.currency or "").upper()
        if code == "UAH":
            return top < self.settings.min_budget_uah
        if code == "USD":
            return top < self.settings.min_budget_usd
        if result.budget_usd is not None:
            return result.budget_usd < self.settings.min_budget_usd
        if result.budget_uah is not None:
            return result.budget_uah < self.settings.min_budget_uah
        return False  # unknown currency without a rate: do not guess, let it through

    @staticmethod
    def _reject(result: ScoreResult, reason: str, detail: str) -> ScoreResult:
        result.rejected = reason
        result.rejected_detail = detail
        result.score = 0
        return result
