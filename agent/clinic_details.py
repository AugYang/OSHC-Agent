"""Collect bounded, per-branch public evidence. Never use patient data in queries."""
import os
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from agent.guardrails import unsafe_directive
from agent.tools.tavily_gp import FOCUSES, LANGUAGES, search_tavily_api


def words(text):
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def branch(clinic):
    # Healthdirect may return a neighbouring suburb, even for a postcode search.
    match = re.search(r"/healthcare-service/([a-z-]+)-(\d{4})-[a-z]{2,3}/", clinic.get("source_url", ""))
    if match:
        return match[1].replace("-", " "), match[2]
    return clinic.get("suburb", ""), clinic.get("postcode", "")


def source(clinic, result, preferences):
    url = result.get("url", "")
    page = urlsplit(url)
    host = (page.hostname or "").removeprefix("www.")
    known_domain = (urlsplit(clinic.get("clinic_website") or "").hostname or "").removeprefix("www.")
    if (page.scheme != "https" or not re.fullmatch(r"[a-z0-9.-]+[.][a-z]+", host)
            or not (host.endswith(".au") or host == known_domain) or page.username is not None
            or re.search(r"[\s<>\[\]()]", url)):
        return
    title = " ".join(result.get("title", "").split())[:140]
    text = " ".join(result.get("content", "").split())[:1800]
    if not text or unsafe_directive(f"{title} {text} {url}"):
        return
    suburb, postcode = branch(clinic)
    name = words(clinic["name"])
    area = words(suburb)
    body = words(f"{title} {text} {page.path}")
    # A name or a brand alone does not identify a branch.
    if not any(f" {token} " in f" {body} " for token in (area, postcode) if token):
        return
    short = name.removesuffix(" " + area) if area else name
    if short in {"medical centre", "medical practice", "family clinic", "gp", "clinic", "medical clinic"}:
        short = name
    if not short or f" {short} " not in f" {body} ":
        return
    # Keep the original wording, including caveats and negatives, for the model.
    terms = [*preferences, "Bupa", "OSHC", "speaks", "languages", "Dr.", "Dr ", "new patients", "billing"]
    hits = [text.casefold().find(term.casefold()) for term in terms]
    start = max(0, next((pos for pos in hits if pos >= 0), 0) - 240)
    excerpt = text[start:start + 700]
    preferred = host == known_domain or host in {
        "hotdoc.com.au", "healthengine.com.au", "healthdirect.gov.au", "bupa.com.au"}
    score = sum(term in excerpt.casefold() for term in preferences) * 3 + int(preferred)
    return score, {"url": url, "title": title, "excerpt": excerpt}


def clinic_sources(clinic, preferences, key):
    suburb, postcode = branch(clinic)
    name = clinic["name"]
    if (not (suburb or postcode) or unsafe_directive(name) or len(name) > 120
            or not re.fullmatch(r"[a-zA-Z '.-]{0,60}", suburb)
            or not re.fullmatch(r"(?:[0-9]{4})?", postcode)):
        return []
    terms = " ".join(preferences)
    billing = "fees Bupa OSHC" if not preferences or "direct billing" in preferences else ""
    query = f'"{name}" {suburb} {postcode} Australia GP doctors {terms} languages {billing} HotDoc'
    try:
        response = search_tavily_api(query, key)
        matches = {}
        for hit in response.get("results") or []:
            try:
                item = source(clinic, hit, preferences)
            except (TypeError, AttributeError, ValueError):
                continue
            if item:
                matches[item[1]["url"]] = item
        return [data for _, data in sorted(matches.values(), key=lambda pair: -pair[0])[:3]]
    except (TypeError, ValueError, AttributeError, OSError, RuntimeError, KeyError):
        return []


def enrich_directory(directory, language, focus, review_fees):
    key = os.getenv("TAVILY_API_KEY")
    if not key or directory["status"] != "directory_candidates":
        return directory
    preferences = [value.casefold() for value, allowed in ((language, LANGUAGES), (focus, FOCUSES))
                   if value and value.casefold() in allowed]
    if review_fees:
        preferences.append("direct billing")
    clinics = directory["clinics"][:6]
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(clinic_sources, clinic, preferences, key) for clinic in clinics]
        results = [{**clinic, "sources": job.result()} for clinic, job in zip(clinics, jobs)]
    count = sum(bool(c["sources"]) for c in results)
    status = "public_web_evidence" if count else "no_matching_sources"
    return {**directory, "clinics": results,
            "web_evidence": {"status": status, "with_sources": count, "total": len(results)}}
