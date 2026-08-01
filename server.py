#!/usr/bin/env python3
"""
Art Institute of Chicago MCP Server

Provides access to the Art Institute of Chicago's public API for artworks,
artists, exhibitions, galleries, and more.

Built on the MCP Python SDK v2 (``mcp.server.MCPServer``).
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Annotated, Any

import httpx2
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.types import ToolAnnotations
from pydantic import Field

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("aic-mcp-server")

# API Configuration
BASE_URL = "https://api.artic.edu/api/v1"
DEFAULT_TIMEOUT = 30.0
MAX_RESULTS = 100
USER_AGENT = "art-institute-chicago-mcp-server (https://github.com/alexlin1234/chicago-art-museum-mcp-server)"

# Every tool here only reads from a public, third-party API.
READ_ONLY = ToolAnnotations(read_only_hint=True, idempotent_hint=True, open_world_hint=True)


class AICAPIError(Exception):
    """Custom exception for AIC API errors"""
    pass


@dataclass
class AppContext:
    """Resources shared across all tool calls for the lifetime of the server."""

    client: httpx2.AsyncClient


@asynccontextmanager
async def lifespan(server: MCPServer) -> AsyncIterator[AppContext]:
    """Open a single pooled HTTP client for the life of the server."""
    async with httpx2.AsyncClient(
        base_url=BASE_URL,
        timeout=DEFAULT_TIMEOUT,
        headers={"User-Agent": USER_AGENT, "AIC-User-Agent": USER_AGENT},
    ) as client:
        yield AppContext(client=client)


# Initialize MCP server
app = MCPServer(
    name="art-institute-chicago",
    title="Art Institute of Chicago",
    version="2.0.0",
    instructions=(
        "Search and retrieve artworks, artists, exhibitions, and galleries from the "
        "Art Institute of Chicago's public collection API. Use the search tools to find "
        "IDs, then the get_* tools for full detail on a single record."
    ),
    website_url="https://www.artic.edu/",
    lifespan=lifespan,
)


async def make_api_request(
    client: httpx2.AsyncClient,
    endpoint: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Make an async request to the AIC API.

    Args:
        client: HTTP client to issue the request with
        endpoint: API endpoint path (without base URL)
        params: Query parameters

    Returns:
        JSON response from API

    Raises:
        AICAPIError: If the API request fails
    """
    url = f"{BASE_URL}/{endpoint.lstrip('/')}"

    if params:
        # Filter out None values
        params = {k: v for k, v in params.items() if v is not None}

    try:
        logger.info(f"Making request to {url} with params: {params}")
        response = await client.get(url, params=params)
        response.raise_for_status()
        return response.json()
    except httpx2.HTTPStatusError as e:
        logger.error(f"HTTP error {e.response.status_code}: {e.response.text}")
        raise AICAPIError(
            f"API request failed: {e.response.status_code} - {e.response.text}"
        ) from e
    except httpx2.RequestError as e:
        logger.error(f"Request error: {str(e)}")
        raise AICAPIError(f"Failed to connect to API: {str(e)}") from e
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        raise AICAPIError(f"Unexpected error: {str(e)}") from e


async def request(
    endpoint: str,
    params: dict[str, Any] | None = None,
    *,
    ctx: Context,
) -> dict[str, Any]:
    """Issue an API request using the server's pooled client."""
    app_context: AppContext = ctx.request_context.lifespan_context
    return await make_api_request(app_context.client, endpoint, params)


def format_artwork_response(data: dict[str, Any]) -> str:
    """Format artwork data into readable text"""
    if "data" not in data:
        return "No artwork data found."

    # Handle single artwork vs list
    artworks = data["data"] if isinstance(data["data"], list) else [data["data"]]

    if not artworks:
        return "No artworks found."

    result = []
    for artwork in artworks[:10]:  # Limit to 10 results
        title = artwork.get("title", "Untitled")
        artist = artwork.get("artist_display", "Unknown artist")
        date = artwork.get("date_display", "Unknown date")
        medium = artwork.get("medium_display", "Unknown medium")
        place = artwork.get("place_of_origin", "Unknown origin")
        description = artwork.get("short_description") or artwork.get("description", "No description available")
        artwork_id = artwork.get("id", "Unknown")

        artwork_text = f"""
**{title}**
ID: {artwork_id}
Artist: {artist}
Date: {date}
Medium: {medium}
Origin: {place}
Description: {description[:300]}{'...' if len(description) > 300 else ''}
"""

        # Add image URL if available
        if artwork.get("image_id"):
            image_id = artwork["image_id"]
            # IIIF image URL - using medium size
            image_url = f"https://www.artic.edu/iiif/2/{image_id}/full/843,/0/default.jpg"
            artwork_text += f"Image: {image_url}\n"

        # Add web URL
        if artwork.get("id"):
            web_url = f"https://www.artic.edu/artworks/{artwork['id']}"
            artwork_text += f"View online: {web_url}\n"

        result.append(artwork_text)

    # Add pagination info if available
    if "pagination" in data:
        pagination = data["pagination"]
        total = pagination.get("total", 0)
        current_page = pagination.get("current_page", 1)
        total_pages = pagination.get("total_pages", 1)

        result.append(f"\nShowing {len(artworks)} of {total} total results (Page {current_page}/{total_pages})")

    return "\n---\n".join(result)


def format_agent_response(data: dict[str, Any]) -> str:
    """Format agent/artist data into readable text"""
    if "data" not in data:
        return "No agent data found."

    agents = data["data"] if isinstance(data["data"], list) else [data["data"]]

    if not agents:
        return "No agents found."

    result = []
    for agent in agents[:10]:
        title = agent.get("title", "Unknown")
        birth_date = agent.get("birth_date", "Unknown")
        death_date = agent.get("death_date", "Unknown")
        description = agent.get("description", "No description available")
        agent_id = agent.get("id", "Unknown")

        agent_text = f"""
**{title}**
ID: {agent_id}
Birth: {birth_date}
Death: {death_date}
Description: {description[:300]}{'...' if len(description) > 300 else ''}
"""
        result.append(agent_text)

    if "pagination" in data:
        pagination = data["pagination"]
        total = pagination.get("total", 0)
        result.append(f"\nShowing {len(agents)} of {total} total results")

    return "\n---\n".join(result)


def format_exhibition_response(data: dict[str, Any]) -> str:
    """Format exhibition data into readable text"""
    if "data" not in data:
        return "No exhibition data found."

    exhibitions = data["data"] if isinstance(data["data"], list) else [data["data"]]

    if not exhibitions:
        return "No exhibitions found."

    result = []
    for exhibition in exhibitions[:10]:
        title = exhibition.get("title", "Untitled Exhibition")
        description = exhibition.get("short_description", "No description available")
        start_date = exhibition.get("aic_start_at", "Unknown")
        end_date = exhibition.get("aic_end_at", "Unknown")
        status = exhibition.get("status", "Unknown")
        gallery = exhibition.get("gallery_title", "Unknown location")
        exhibition_id = exhibition.get("id", "Unknown")

        exhibition_text = f"""
**{title}**
ID: {exhibition_id}
Status: {status}
Dates: {start_date} to {end_date}
Location: {gallery}
Description: {description[:300]}{'...' if len(description) > 300 else ''}
"""

        if exhibition.get("web_url"):
            exhibition_text += f"More info: {exhibition['web_url']}\n"

        result.append(exhibition_text)

    if "pagination" in data:
        pagination = data["pagination"]
        total = pagination.get("total", 0)
        result.append(f"\nShowing {len(exhibitions)} of {total} total results")

    return "\n---\n".join(result)


def format_gallery_response(data: dict[str, Any]) -> str:
    """Format gallery data into readable text"""
    if "data" not in data:
        return "No gallery data found."

    galleries = data["data"] if isinstance(data["data"], list) else [data["data"]]

    if not galleries:
        return "No galleries found."

    result = []
    for gallery in galleries[:20]:
        title = gallery.get("title", "Unknown Gallery")
        number = gallery.get("number", "Unknown")
        floor = gallery.get("floor", "Unknown")
        is_closed = gallery.get("is_closed", False)
        gallery_id = gallery.get("id", "Unknown")

        status = "Closed" if is_closed else "Open"

        gallery_text = f"""
**{title}**
ID: {gallery_id}
Gallery Number: {number}
Floor: {floor}
Status: {status}
"""
        result.append(gallery_text)

    if "pagination" in data:
        pagination = data["pagination"]
        total = pagination.get("total", 0)
        result.append(f"\nShowing {len(galleries)} of {total} total results")

    return "\n---\n".join(result)


# Shared parameter types. Descriptions and constraints here become the tool's
# JSON Schema, so the SDK validates arguments before a tool body ever runs.
Limit = Annotated[
    int,
    Field(ge=1, le=MAX_RESULTS, description=f"Number of results to return (max: {MAX_RESULTS})"),
]
Page = Annotated[int, Field(ge=1, description="Page number for pagination")]
Fields = Annotated[
    str | None,
    Field(description="Comma-separated list of fields to return (e.g., 'title,artist_display,image_id')"),
]


@app.tool(structured_output=False, annotations=READ_ONLY)
async def search_artworks(
    ctx: Context,
    query: Annotated[str, Field(description="Search query (e.g., 'Monet', 'impressionism', 'landscape')")],
    limit: Limit = 10,
    page: Page = 1,
    fields: Fields = None,
) -> str:
    """
    Search for artworks in the Art Institute of Chicago collection.

    Returns artwork details including title, artist, date, medium, description, and images.
    Supports full-text search across all artwork metadata.
    """
    data = await request("artworks/search", {"q": query, "limit": limit, "page": page, "fields": fields}, ctx=ctx)
    return format_artwork_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def get_artwork(
    ctx: Context,
    artwork_id: Annotated[int, Field(description="The unique ID of the artwork")],
    fields: Fields = None,
) -> str:
    """
    Get detailed information about a specific artwork by its ID.

    Returns complete artwork metadata including dimensions, provenance, exhibition
    history, and high-resolution images.
    """
    data = await request(f"artworks/{artwork_id}", {"fields": fields} if fields else None, ctx=ctx)
    return format_artwork_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def search_agents(
    ctx: Context,
    query: Annotated[str, Field(description="Search query (e.g., artist name or cultural movement)")],
    limit: Limit = 10,
    page: Page = 1,
) -> str:
    """
    Search for artists, creators, and cultural agents.

    Returns biographical information including birth/death dates and descriptions.
    """
    data = await request("agents/search", {"q": query, "limit": limit, "page": page}, ctx=ctx)
    return format_agent_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def get_agent(
    ctx: Context,
    agent_id: Annotated[int, Field(description="The unique ID of the agent/artist")],
) -> str:
    """Get detailed information about a specific artist or cultural agent by ID."""
    data = await request(f"agents/{agent_id}", ctx=ctx)
    return format_agent_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def search_exhibitions(
    ctx: Context,
    query: Annotated[str, Field(description="Search query (e.g., exhibition theme or title)")],
    limit: Limit = 10,
    page: Page = 1,
) -> str:
    """
    Search for current, past, and upcoming exhibitions.

    Returns exhibition details including dates, locations, and descriptions.
    """
    data = await request("exhibitions/search", {"q": query, "limit": limit, "page": page}, ctx=ctx)
    return format_exhibition_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def get_exhibition(
    ctx: Context,
    exhibition_id: Annotated[int, Field(description="The unique ID of the exhibition")],
) -> str:
    """Get detailed information about a specific exhibition by ID."""
    data = await request(f"exhibitions/{exhibition_id}", ctx=ctx)
    return format_exhibition_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def list_galleries(
    ctx: Context,
    limit: Limit = 20,
    page: Page = 1,
) -> str:
    """
    List museum galleries with their locations and current status.

    Useful for finding where artworks are displayed.
    """
    data = await request("galleries", {"limit": limit, "page": page}, ctx=ctx)
    return format_gallery_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def get_gallery(
    ctx: Context,
    gallery_id: Annotated[int, Field(description="The unique ID of the gallery")],
) -> str:
    """Get detailed information about a specific gallery by ID."""
    data = await request(f"galleries/{gallery_id}", ctx=ctx)
    return format_gallery_response(data)


@app.tool(structured_output=False, annotations=READ_ONLY)
async def search_all(
    ctx: Context,
    query: Annotated[str, Field(description="Search query")],
    limit: Limit = 10,
) -> str:
    """
    Search across all content types in the museum collection
    (artworks, agents, exhibitions, galleries, and more).

    Best for broad exploratory searches.
    """
    data = await request("search", {"q": query, "limit": limit}, ctx=ctx)

    if "data" not in data or not data["data"]:
        return "No results found."

    results = []
    for item in data["data"][:limit]:
        api_model = item.get("api_model", "unknown")
        title = item.get("title", "Untitled")
        item_id = item.get("id", "Unknown")

        results.append(f"**{title}** (Type: {api_model}, ID: {item_id})")

    response_text = "\n".join(results)
    if "pagination" in data:
        total = data["pagination"].get("total", 0)
        response_text += f"\n\nShowing {len(results)} of {total} total results"

    return response_text


def main() -> None:
    """Run the MCP server over stdio."""
    app.run("stdio")


if __name__ == "__main__":
    main()
