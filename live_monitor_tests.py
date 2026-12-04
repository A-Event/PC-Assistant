"""Stable load-context tracking with confirmation and stale-data handling."""

import math
import time


KNOWN_CONTEXTS = ("low_load", "moderate_load", "high_load")


class LoadContextTracker:
    """Prevent rapid context changes without reusing stale labels for baselines."""

    def __init__(
        self,
        confirmations=2,
        minimum_dwell_seconds=45.0,
        stale_after_seconds=90.0,
    ):
        try:
            self.confirmations = max(1, int(confirmations))
            self.minimum_dwell_seconds = float(minimum_dwell_seconds)
            self.stale_after_seconds = float(stale_after_seconds)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("invalid load-context tracker configuration")

        if self.minimum_dwell_seconds < 0 or self.stale_after_seconds <= 0:
            raise ValueError("tracker durations must be valid non-negative values")

        self.current_context = "unknown"
        self.current_confidence = "none"
        self.candidate_context = None
        self.candidate_count = 0
        self.last_transition_time = None
        self.last_valid_time = None

    def _result(self, context, status, confidence="none"):
        return {
            "context": context,
            "status": status,
            "confidence": confidence,
            "candidate_context": self.candidate_context,
            "candidate_count": self.candidate_count,
        }

    def update(self, classification, now=None):
        """Consume a classifier result using monotonic time for dwell checks."""
        if now is None:
            now = time.monotonic()
        try:
            now = float(now)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("now must be a finite monotonic timestamp")
        if not math.isfinite(now):
            raise ValueError("now must be a finite monotonic timestamp")

        classification = classification if isinstance(classification, dict) else {}
        candidate = classification.get("context")
        usable = (
            classification.get("status") == "classified"
            and candidate in KNOWN_CONTEXTS
            and classification.get("confidence") in ("low", "medium", "high")
        )

        if not usable:
            self.candidate_context = None
            self.candidate_count = 0
            if (
                self.last_valid_time is not None
                and now - self.last_valid_time > self.stale_after_seconds
            ):
                self.current_context = "unknown"
                self.current_confidence = "none"
            return self._result("unknown", "unclassified")

        self.last_valid_time = now
        confidence = classification["confidence"]

        if candidate == self.current_context:
            self.candidate_context = None
            self.candidate_count = 0
            self.current_confidence = confidence
            return self._result(self.current_context, "stable", confidence)

        if candidate == self.candidate_context:
            self.candidate_count += 1
        else:
            self.candidate_context = candidate
            self.candidate_count = 1

        if self.candidate_count < self.confirmations:
            return self._result("unknown", "transition_pending")

        if (
            self.current_context != "unknown"
            and self.last_transition_time is not None
            and now - self.last_transition_time < self.minimum_dwell_seconds
        ):
            return self._result("unknown", "transition_wait")

        self.current_context = candidate
        self.current_confidence = confidence
        self.last_transition_time = now
        self.candidate_context = None
        self.candidate_count = 0
        return self._result(self.current_context, "stable", confidence)

    def reset(self):
        """Reset state between monitor sessions."""
        self.current_context = "unknown"
        self.current_confidence = "none"
        self.candidate_context = None
        self.candidate_count = 0
        self.last_transition_time = None
        self.last_valid_time = None
