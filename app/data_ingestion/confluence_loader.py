"""Confluence document loader.

Pulls every page from a configured Confluence space, strips HTML, and returns
LangChain `Document` objects ready for the splitter. All credentials are read
from the env-driven `settings` object — nothing is ever hard-coded here.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

from atlassian import Confluence
from bs4 import BeautifulSoup
from langchain.docstore.document import Document

from app.core.config import settings

logger = logging.getLogger(__name__)

_PAGE_LIMIT = 100


def _confluence_client() -> Confluence | None:
    """Build a Confluence client or return None if credentials are missing."""
    if not settings.confluence_url or not settings.confluence_space_key:
        return None

    if not settings.confluence_api_token:
        logger.warning(
            "CONFLUENCE_URL is set but CONFLUENCE_API_TOKEN is empty — skipping Confluence."
        )
        return None

    # Two auth styles depending on Cloud vs Server.
    # Cloud: username + api_token (basic auth). Server/DC: PAT only.
    if settings.confluence_username:
        return Confluence(
            url=settings.confluence_url,
            username=settings.confluence_username,
            password=settings.confluence_api_token,
            cloud=settings.confluence_cloud,
        )
    return Confluence(
        url=settings.confluence_url,
        token=settings.confluence_api_token,
    )


def _strip_html(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return soup.get_text(separator=" ", strip=True)


def _iter_space_pages(client: Confluence, space_key: str) -> Iterator[dict]:
    start = 0
    while True:
        page_infos = client.get_all_pages_from_space(
            space=space_key,
            start=start,
            limit=_PAGE_LIMIT,
            expand="body.view",
        )
        if not isinstance(page_infos, list) or not page_infos:
            return
        yield from page_infos
        start += _PAGE_LIMIT


def load_confluence_documents() -> list[Document]:
    """Load every page from the configured Confluence space.

    Returns an empty list (with a warning logged) if Confluence is not configured.
    """
    client = _confluence_client()
    if client is None:
        logger.info("Confluence not configured — skipping Confluence ingestion.")
        return []

    space_key = settings.confluence_space_key
    documents: list[Document] = []

    try:
        for page_info in _iter_space_pages(client, space_key):
            page_id = page_info.get("id")
            if not page_id:
                continue
            try:
                page = client.get_page_by_id(page_id, expand="body.view")
                title = page.get("title", "Untitled")
                html_content = page.get("body", {}).get("view", {}).get("value", "")
                text_content = _strip_html(html_content)
                if not text_content:
                    continue

                page_url = (
                    f"{settings.confluence_url.rstrip('/')}/pages/viewpage.action?pageId={page_id}"
                )
                documents.append(
                    Document(
                        page_content=text_content,
                        metadata={
                            "source": page_url,
                            "title": title,
                            "source_type": "confluence",
                            "page_id": page_id,
                        },
                    )
                )
                logger.debug("Loaded Confluence page: %s", title)
            except Exception as exc:
                logger.warning("Skipping Confluence page %s: %s", page_id, exc)
    except Exception as exc:
        logger.error("Failed to enumerate Confluence space %s: %s", space_key, exc)
        return documents

    logger.info("Loaded %d documents from Confluence space %s.", len(documents), space_key)
    return documents


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    docs = load_confluence_documents()
    print(f"Loaded {len(docs)} documents from Confluence.")
    if docs:
        print(f"First doc preview: {docs[0].page_content[:200]}...")
        print(f"Metadata: {docs[0].metadata}")
