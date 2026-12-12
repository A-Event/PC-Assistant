"""Stage 4: contextual recommendations and local feedback."""
from pc_assistant.stage4.recommendation_engine import build_recommendations
from pc_assistant.stage4.presentation import format_recommendations
from pc_assistant.stage4.feedback_store import RecommendationFeedbackStore

__all__ = [
    "build_recommendations",
    "format_recommendations",
    "RecommendationFeedbackStore",
]
