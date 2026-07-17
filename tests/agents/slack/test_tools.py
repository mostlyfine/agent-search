from unittest.mock import MagicMock

from agents.slack.tools import make_search_slack_messages


def test_search_slack_messages_maps_matches_to_result_dicts():
    client = MagicMock()
    client.search_messages.return_value = {
        "messages": {
            "matches": [
                {
                    "channel": {"name": "general"},
                    "permalink": "https://slack.example/1",
                    "text": "found the bug here",
                }
            ]
        }
    }
    search = make_search_slack_messages(client)

    results = search("bug")

    client.search_messages.assert_called_once_with(query="bug", count=10)
    assert results == [
        {"title": "general", "url": "https://slack.example/1", "snippet": "found the bug here"}
    ]


def test_search_slack_messages_returns_empty_list_when_no_matches():
    client = MagicMock()
    client.search_messages.return_value = {"messages": {"matches": []}}
    search = make_search_slack_messages(client)

    assert search("nothing") == []


def test_search_slack_messages_falls_back_when_channel_is_null():
    client = MagicMock()
    client.search_messages.return_value = {
        "messages": {
            "matches": [
                {"channel": None, "permalink": "https://slack.example/1", "text": "dm hit"}
            ]
        }
    }
    search = make_search_slack_messages(client)

    assert search("dm") == [
        {"title": "unknown-channel", "url": "https://slack.example/1", "snippet": "dm hit"}
    ]
