"""Connector registry — maps platform keys to connector classes."""

from app.connectors.base import BaseConnector
from app.connectors.bluesky import BlueskyConnector
from app.connectors.github import GitHubConnector
from app.connectors.gravatar import GravatarConnector
from app.connectors.hackernews import HackerNewsConnector
from app.connectors.keybase import KeybaseConnector
from app.connectors.mastodon import MastodonConnector
from app.connectors.npm import NpmConnector
from app.connectors.reddit import RedditConnector

CONNECTOR_CLASSES: dict[str, type[BaseConnector]] = {
    "github": GitHubConnector,
    "reddit": RedditConnector,
    "mastodon": MastodonConnector,
    "bluesky": BlueskyConnector,
    "hackernews": HackerNewsConnector,
    "npm": NpmConnector,
    "keybase": KeybaseConnector,
    "gravatar": GravatarConnector,
}
