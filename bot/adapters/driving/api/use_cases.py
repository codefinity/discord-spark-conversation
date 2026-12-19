"""The use cases the API calls, each typed by its driving port.

main.py builds the implementations and hands them to create_app. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.curation import ReviewTopicUseCase, SubmitTopicUseCase
from bot.core.ports.driving.queries.conversation import ListConversationChannelsUseCase
from bot.core.ports.driving.queries.curation import ListChannelTopicsUseCase, ListMyTopicsUseCase


@dataclass(frozen=True)
class ApiUseCases:
    # --- Commands ---
    submit_topic: SubmitTopicUseCase  # POST /topics
    review_topic: ReviewTopicUseCase  # POST /topics/{id}/approve and /reject

    # --- Queries ---
    list_conversation_channels: ListConversationChannelsUseCase  # GET /channels
    list_channel_topics: ListChannelTopicsUseCase  # GET /channels/{id}/topics
    list_my_topics: ListMyTopicsUseCase  # GET /topics/mine
