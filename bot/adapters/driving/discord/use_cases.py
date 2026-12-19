"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.conversation import ReactToTopicUseCase, SparkConversationUseCase
from bot.core.ports.driving.commands.curation import ReviewTopicUseCase, SubmitTopicUseCase
from bot.core.ports.driving.queries.conversation import GetTopicCardUseCase
from bot.core.ports.driving.queries.curation import GetReviewCardUseCase


@dataclass(frozen=True)
class DiscordUseCases:
    # --- Commands ---
    spark_conversation: SparkConversationUseCase  # /sparkconversation and the New topic button
    react_to_topic: ReactToTopicUseCase  # the Like and Dislike buttons
    submit_topic: SubmitTopicUseCase  # /addtopic's Submit Topic (main.py adds the review card)
    review_topic: ReviewTopicUseCase  # the review card's Accept and Reject buttons

    # --- Queries ---
    get_topic_card: GetTopicCardUseCase  # what a topic card shows
    get_review_card: GetReviewCardUseCase  # what a review card shows, and where it goes
