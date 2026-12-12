import unittest

from pc_assistant.stage3.context_tracker import LoadContextTracker


class LoadContextTrackerTests(unittest.TestCase):
    @staticmethod
    def classified(context, confidence="medium"):
        return {
            "context": context,
            "status": "classified",
            "confidence": confidence,
        }

    def test_requires_repeated_observations_before_setting_context(self):
        tracker = LoadContextTracker(confirmations=2, minimum_dwell_seconds=0)
        first = tracker.update(self.classified("low_load"), now=0)
        second = tracker.update(self.classified("low_load"), now=5)
        self.assertEqual(first["context"], "unknown")
        self.assertEqual(first["status"], "transition_pending")
        self.assertEqual(second["context"], "low_load")
        self.assertEqual(second["status"], "stable")

    def test_pending_transition_is_unknown_to_avoid_contaminating_baseline(self):
        tracker = LoadContextTracker(confirmations=2, minimum_dwell_seconds=0)
        tracker.update(self.classified("low_load"), now=0)
        tracker.update(self.classified("low_load"), now=5)
        pending = tracker.update(self.classified("high_load"), now=10)
        self.assertEqual(pending["context"], "unknown")
        self.assertEqual(pending["candidate_context"], "high_load")
        switched = tracker.update(self.classified("high_load"), now=15)
        self.assertEqual(switched["context"], "high_load")

    def test_minimum_dwell_prevents_rapid_context_switches(self):
        tracker = LoadContextTracker(confirmations=2, minimum_dwell_seconds=30)
        tracker.update(self.classified("low_load"), now=0)
        tracker.update(self.classified("low_load"), now=1)
        tracker.update(self.classified("high_load"), now=5)
        wait = tracker.update(self.classified("high_load"), now=10)
        self.assertEqual(wait["context"], "unknown")
        self.assertEqual(wait["status"], "transition_wait")
        switched = tracker.update(self.classified("high_load"), now=31)
        self.assertEqual(switched["context"], "high_load")

    def test_unclassified_observations_are_not_assigned_old_context(self):
        tracker = LoadContextTracker(confirmations=1, minimum_dwell_seconds=0)
        tracker.update(self.classified("low_load"), now=0)
        result = tracker.update({
            "context": "unknown",
            "status": "insufficient_coverage",
            "confidence": "none",
        }, now=5)
        self.assertEqual(result["context"], "unknown")
        self.assertEqual(tracker.current_context, "low_load")

    def test_stale_context_is_cleared_after_long_gap(self):
        tracker = LoadContextTracker(
            confirmations=1,
            minimum_dwell_seconds=0,
            stale_after_seconds=20,
        )
        tracker.update(self.classified("low_load"), now=0)
        tracker.update({"status": "insufficient_data"}, now=25)
        self.assertEqual(tracker.current_context, "unknown")

    def test_reset_clears_all_state(self):
        tracker = LoadContextTracker(confirmations=1, minimum_dwell_seconds=0)
        tracker.update(self.classified("low_load"), now=0)
        tracker.reset()
        self.assertEqual(tracker.current_context, "unknown")
        self.assertIsNone(tracker.last_valid_time)


if __name__ == "__main__":
    unittest.main()
