"""Host exclusions for the local Litora desk."""

from urllib.parse import urlsplit

_GITHUB = ("github.com", "github.io", "githubusercontent.com", "githubassets.com", "githubcopilot.com")


def is_github_url(url: object) -> bool:
    try:
        host = (urlsplit(str(url)).hostname or "").rstrip(".").lower()
        return any(host == domain or host.endswith("." + domain) for domain in _GITHUB)
    except ValueError:
        return False
