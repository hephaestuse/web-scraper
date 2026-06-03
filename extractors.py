"""Utilities for extracting contact details from rendered web pages.

The functions in this module are intentionally framework-agnostic so they can be
unit tested independently from Streamlit and Playwright.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

try:
    import phonenumbers
    from phonenumbers import PhoneNumberType, number_type
except ImportError:  # pragma: no cover - dependency is listed in requirements.txt
    phonenumbers = None
    PhoneNumberType = None
    number_type = None

from bs4 import BeautifulSoup


EMAIL_RE = re.compile(
    r"(?<![\w.+-])([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})(?![\w.+-])",
    re.IGNORECASE,
)

# Broad candidate matcher; candidates are normalized/validated before returning.
PHONE_CANDIDATE_RE = re.compile(
    r"(?:(?:\+|00)\d{1,3}[\s().-]*)?(?:\(?\d{2,4}\)?[\s().-]*){2,5}\d{2,4}(?:\s*(?:x|ext\.?|extension)\s*\d{1,6})?",
    re.IGNORECASE,
)

CONTACT_LINK_HINTS = (
    "contact",
    "about",
    "team",
    "support",
    "customer-service",
    "customer_service",
    "impressum",
    "legal",
)


@dataclass(slots=True)
class ContactDetails:
    """Structured contact details extracted from one or more pages."""

    emails: set[str] = field(default_factory=set)
    phones: set[str] = field(default_factory=set)
    mobiles: set[str] = field(default_factory=set)

    def merge(self, other: "ContactDetails") -> None:
        self.emails.update(other.emails)
        self.phones.update(other.phones)
        self.mobiles.update(other.mobiles)

    def as_row(self, domain: str) -> dict[str, str]:
        return {
            "Domain": domain,
            "Phones": "; ".join(sorted(self.phones)),
            "Mobiles": "; ".join(sorted(self.mobiles)),
            "Emails": "; ".join(sorted(self.emails)),
        }


def clean_text(text: str) -> str:
    """Collapse repeated whitespace while preserving useful separators."""

    return re.sub(r"\s+", " ", text or " ").strip()


def extract_relevant_text(html: str) -> str:
    """Extract visible page text with emphasis on header/footer content.

    The scraper visits home/about/contact-style pages. This function keeps the
    regex layer focused on content likely to include business contact details:
    header, footer, nav, address, main, and body text.
    """

    soup = BeautifulSoup(html or "", "lxml")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    chunks: list[str] = []
    for selector in ("header", "footer", "nav", "address", "main", "body"):
        for node in soup.select(selector):
            text = clean_text(node.get_text(" "))
            if text:
                chunks.append(text)

    return clean_text(" ".join(chunks))


def extract_emails(text: str) -> set[str]:
    """Return normalized e-mail addresses found in text."""

    emails = {match.group(1).strip(".,;:()[]{}<>").lower() for match in EMAIL_RE.finditer(text or "")}
    return {email for email in emails if not email.endswith((".png", ".jpg", ".jpeg", ".gif", ".webp"))}


def _normalize_phone_candidate(candidate: str) -> str | None:
    candidate = clean_text(candidate)
    candidate = re.sub(r"(?i)\b(?:tel|phone|call|fax)\b[:\s]*", "", candidate).strip()
    digits = re.sub(r"\D", "", candidate)
    if len(digits) < 7 or len(digits) > 16:
        return None
    return candidate.strip(".,;:()[]{}<>")


def _format_with_phonenumbers(candidate: str, default_region: str) -> tuple[str, bool] | None:
    if phonenumbers is None:
        return None

    try:
        parsed = phonenumbers.parse(candidate, default_region.upper())
    except phonenumbers.NumberParseException:
        return None

    if not phonenumbers.is_possible_number(parsed) or not phonenumbers.is_valid_number(parsed):
        return None

    formatted = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL)
    is_mobile = number_type(parsed) in {
        PhoneNumberType.MOBILE,
        PhoneNumberType.FIXED_LINE_OR_MOBILE,
    }
    return formatted, is_mobile


def extract_phones(text: str, default_region: str = "US") -> tuple[set[str], set[str]]:
    """Return ``(phones, mobiles)`` extracted from text.

    All mobile numbers are also included in the broader ``phones`` set so the
    table can show a complete phone list and a mobile-specific subset.
    """

    phones: set[str] = set()
    mobiles: set[str] = set()

    for match in PHONE_CANDIDATE_RE.finditer(text or ""):
        candidate = _normalize_phone_candidate(match.group(0))
        if not candidate:
            continue

        formatted = _format_with_phonenumbers(candidate, default_region)
        if formatted:
            phone, is_mobile = formatted
        else:
            phone = candidate
            # Conservative fallback: mobile-ish only when explicitly marked near the candidate.
            start = max(match.start() - 25, 0)
            context = text[start : match.end() + 25].lower()
            is_mobile = any(label in context for label in ("mobile", "cell", "cellphone", "whatsapp"))

        phones.add(phone)
        if is_mobile:
            mobiles.add(phone)

    return phones, mobiles


def extract_contacts_from_html(html: str, default_region: str = "US") -> ContactDetails:
    """Extract e-mails, phone numbers, and mobile numbers from page HTML."""

    text = extract_relevant_text(html)
    phones, mobiles = extract_phones(text, default_region=default_region)
    return ContactDetails(emails=extract_emails(text), phones=phones, mobiles=mobiles)


def discover_contact_links(html: str, base_url: str, limit: int = 4) -> list[str]:
    """Find same-domain about/contact-style links to visit for more details."""

    soup = BeautifulSoup(html or "", "lxml")
    base_netloc = urlparse(base_url).netloc.lower().removeprefix("www.")
    links: list[str] = []

    for anchor in soup.find_all("a", href=True):
        href = anchor.get("href", "").strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue

        label = f"{anchor.get_text(' ')} {href}".lower()
        if not any(hint in label for hint in CONTACT_LINK_HINTS):
            continue

        absolute = urljoin(base_url, href).split("#", 1)[0]
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"}:
            continue
        if parsed.netloc.lower().removeprefix("www.") != base_netloc:
            continue
        if absolute not in links:
            links.append(absolute)
        if len(links) >= limit:
            break

    return links
