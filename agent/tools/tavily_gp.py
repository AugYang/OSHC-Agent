"""Search public GP evidence with Tavily and optional Exa MCP fallback."""

import asyncio
import logging
import os
import re

from langchain.tools import tool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
import httpx


LOGGER = logging.getLogger(__name__)
TAVILY_MCP_URL = "https://mcp.tavily.com/mcp"
LANGUAGES = {"mandarin", "cantonese", "english", "korean", "vietnamese"}
FOCUSES = {"mental health", "skin checks", "skin cancer", "skin conditions", "women's health", "paediatrics"}


async def search_mcp(url: str, tool_name: str, arguments: dict, headers: dict) -> dict:
    async with asyncio.timeout(12):
        async with httpx.AsyncClient(headers=headers) as http:
            async with streamable_http_client(url, http_client=http) as (reader, writer, _):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    response = await session.call_tool(tool_name, arguments)
    if response.isError:
        return {"status": "web_search_unavailable"}
    return {
        "status": "public_web_evidence",
        "results": (response.structuredContent or {}).get("results", response.structuredContent) if response.structuredContent else [
            item.text for item in response.content if item.type == "text"
        ],
    }


def search_tavily_api(query: str, api_key: str) -> dict:
    headers = {"Authorization": f"Bearer {api_key}"}
    payload = {"query": query, "max_results": 6, "search_depth": "basic"}
    for attempt in range(3):
        try:
            response = httpx.post(
                "https://api.tavily.com/search", headers=headers, json=payload,
                timeout=httpx.Timeout(10, connect=3),
            )
            response.raise_for_status()
            results = response.json()["results"]
            return {"status": "public_web_evidence", "results": results}
        except (httpx.ConnectError, httpx.ConnectTimeout):
            if attempt == 2:
                LOGGER.warning("Tavily Search API connection failed")
        except httpx.HTTPStatusError as exc:
            LOGGER.warning("Tavily Search API returned HTTP %s", exc.response.status_code)
            break
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            LOGGER.warning("Tavily Search API failed (%s)", type(exc).__name__)
            break
    return {"status": "web_search_unavailable"}


@tool
def search_oshc_gp_web(
    postcode: str,
    consultation_language: str = "",
    clinical_focus: str = "",
) -> dict:
    """Find public GP profiles, billing policies and booking pages near an Australian postcode.

    Pass just the four-digit postcode and English labels for language and GP clinical focus
    (for example Mandarin and mental health). Never pass patient details. Results are public
    search evidence and cannot verify appointment availability.
    """
    if not re.fullmatch(r"[0-9]{4}", postcode):
        return {"status": "invalid_postcode"}

    terms = [
        "Australia", "postcode", postcode, "nearby GP doctor profile", "Bupa OSHC", "booking",
    ]
    language = consultation_language.strip().casefold()
    focus = clinical_focus.strip().casefold()
    if language in LANGUAGES:
        terms.append(language)
    if focus in FOCUSES:
        terms.append(focus)
    return search_public_web(" ".join(terms))


def search_tavily(query: str, api_key: str) -> dict:
    try:
        result = asyncio.run(search_mcp(
            TAVILY_MCP_URL, "tavily-search",
            {"query": query, "max_results": 6, "search_depth": "advanced"},
            {"Authorization": f"Bearer {api_key}"},
        ))
        if result["status"] == "public_web_evidence" and result["results"]:
            LOGGER.info("网页搜索成功：Tavily MCP")
            return result
    except Exception as exc:
        LOGGER.warning("Tavily MCP search failed (%s)", type(exc).__name__)
    result = search_tavily_api(query, api_key)
    if result.get("results"):
        LOGGER.info("网页搜索成功：Tavily HTTP API")
    return result


def exa_enabled() -> bool:
    return bool(os.getenv("EXA_API_KEY")) or os.getenv("EXA_MCP_ENABLED") == "1"


def web_search_enabled() -> bool:
    return bool(os.getenv("TAVILY_API_KEY")) or exa_enabled()


def search_public_web(query: str) -> dict:
    tavily_key = os.getenv("TAVILY_API_KEY")
    if tavily_key:
        result = search_tavily(query, tavily_key)
        if result.get("results"):
            return {**result, "provider": "tavily"}
    if exa_enabled():
        key = os.getenv("EXA_API_KEY")
        try:
            result = asyncio.run(search_mcp(
                "https://mcp.exa.ai/mcp", "web_search_exa", {"query": query},
                {"x-api-key": key} if key else {},
            ))
            if result.get("results"):
                LOGGER.info("网页搜索成功：Exa MCP")
                return {**result, "provider": "exa"}
        except Exception as exc:
            LOGGER.warning("Exa MCP search failed (%s)", type(exc).__name__)
    LOGGER.warning("本轮网页搜索未返回资料")
    return {"status": "web_search_unavailable"}


@tool
def find_dermatologists(postcode: str) -> dict:
    """Find specialist dermatologists near a four-digit Australian postcode.

    Use for explicit dermatologist requests (皮肤科医生 or 皮肤科专科).
    """
    if not re.fullmatch(r"[0-9]{4}", postcode):
        return {"status": "invalid_postcode"}

    result = {
        "status": "specialist_search_unavailable",
        "directory_url": "https://www.healthdirect.gov.au/healthcare-and-services/roles-and-specialties/dermatologist",
    }
    if postcode in {"3000", "3003"}:
        result["cached_profiles"] = [
            {
                "name": "Dr Rowena Meani",
                "clinic": "Melbourne City Dermatology",
                "area": "Melbourne CBD",
                "profile_url": "https://drrowenameani.com.au/",
                "clinic_url": "https://www.melbournecitydermatology.com.au/",
            },
            {
                "name": "Dr Helena Lolatgis",
                "clinic": "Melbourne City Dermatology",
                "area": "Melbourne CBD",
                "clinical_interests": ["acne", "eczema", "psoriasis", "skin cancer"],
                "profile_url": "https://drhelenalolatgis.com.au/",
                "clinic_url": "https://www.melbournecitydermatology.com.au/",
            },
        ]

    if web_search_enabled():
        search = search_public_web(
            f"Australia postcode {postcode} nearby specialist dermatologist clinic FACD doctor profile appointments",
        )
        if search["status"] == "public_web_evidence":
            return {**result, **search}
    return result
