"""
Adapters for REAL official scholarship pages (live mode).

Two different page layouts are supported:

1. CheveningAdapter  - a *timeline* layout: a month heading ("October 2026")
   followed by a sub-heading ("Applications close"). The exact day is often NOT
   on this page (it says "refer to your country page"), so the deadline is
   stored as unknown (None) - never guessed.

2. CscUkAdapter      - a *prose* layout: a "How to apply" section containing a
   sentence such as "The closing date for applications was 16:00 BST on
   Tuesday 20 October." The year is not always printed, so it is inferred from
   the page's own last-modified date and that inference is written to `notes`.

Design rules (SRS section 07 and acceptance tests):
  - parsing works on heading/paragraph TEXT, not on CSS class names, so a
    cosmetic redesign of the website does not break it;
  - if the expected structure is missing the adapter RAISES (the collector then
    flags the source as FAILED instead of silently storing nothing);
  - a missing date is stored as None, a date is never invented;
  - one broken page never stops the other pages of the same source.
"""
import re
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional, Tuple

from bs4 import BeautifulSoup

import config
from .base_adapter import BaseAdapter

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTH_NAMES = "|".join(sorted(MONTHS, key=len, reverse=True))

DATE_RE = re.compile(
    rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_NAMES})\b(?:,?\s+(\d{{4}}))?", re.I)
MONTH_YEAR_RE = re.compile(rf"(?:\b(\d{{1,2}})\s+)?\b({_MONTH_NAMES})\s+(\d{{4}})\b", re.I)
TIME_RE = re.compile(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\s*(BST|GMT|UTC)?", re.I)
CLOSE_WORD_RE = re.compile(r"closing date|deadline|close[sd]?\b|submitted by|must be received", re.I)
CLOSED_STATE_RE = re.compile(
    r"\b(now closed|are closed|is closed|have closed|has closed|applications? (?:\w+ ){0,6}closed)\b", re.I)
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")

TZ_ABBREVIATIONS = {"BST": "Europe/London", "GMT": "Europe/London", "UTC": "UTC"}


# ---------------------------------------------------------------------------
# Small text helpers
# ---------------------------------------------------------------------------
def clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def shorten(text: str, width: int = 120) -> str:
    text = clean(text)
    if len(text) <= width:
        return text
    cut = text[:width].rsplit(" ", 1)[0].rstrip(",;:- ")
    return cut + "…"


def first_sentence(text: str, limit: int = 240) -> str:
    text = clean(text)
    parts = SENTENCE_SPLIT_RE.split(text)
    first = parts[0] if parts else text
    return first if len(first) <= limit else shorten(first, limit)


def section_blocks(soup: BeautifulSoup, heading_pattern: str, tags=("p", "li"), keep_lines: bool = False) -> List[str]:
    """Text blocks (<p>/<li>) that follow the first h1-h4 whose text matches
    `heading_pattern`, up to the next h1-h3. Line breaks inside a block are kept."""
    rx = re.compile(heading_pattern, re.I)
    for h in soup.find_all(["h1", "h2", "h3", "h4"]):
        if not rx.search(h.get_text(" ", strip=True)):
            continue
        blocks: List[str] = []
        for el in h.find_all_next(list(tags) + ["h1", "h2", "h3"]):
            if el.name in ("h1", "h2", "h3"):
                break
            if el.name == "p" and el.parent is not None and el.parent.name == "li":
                continue  # already covered by the <li>
            if keep_lines:                       # e.g. a country list separated by <br>
                txt = el.get_text("\n", strip=True)
            else:
                txt = re.sub(r"\s+([.,;:!?])", r"\1", clean(el.get_text(" ", strip=True)))
            if txt:
                blocks.append(txt)
        if blocks:
            return blocks
    return []


def meta_modified_time(soup: BeautifulSoup) -> Optional[datetime]:
    tag = soup.find("meta", attrs={"property": "article:modified_time"})
    if tag and tag.get("content"):
        try:
            from dateutil import parser as dp
            dt = dp.parse(tag["content"])
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except (ValueError, OverflowError):
            return None
    return None


def to_tz_name(abbr: Optional[str], default_tz: str) -> str:
    return TZ_ABBREVIATIONS.get((abbr or "").upper(), default_tz)


def infer_year(day: int, month: int, closed: bool, ref: datetime) -> int:
    """Pick the year for a date printed WITHOUT a year.
    closed page -> the latest such date that is not after the reference date
    open page   -> the first such date that is not more than a week before it."""
    ref_d = ref.date()
    candidates = []
    for y in (ref_d.year - 1, ref_d.year, ref_d.year + 1):
        try:
            candidates.append(datetime(y, month, day).date())
        except ValueError:
            continue
    if not candidates:
        return ref_d.year
    if closed:
        past = [c for c in candidates if c <= ref_d + timedelta(days=2)]
        return (max(past) if past else min(candidates)).year
    upcoming = [c for c in candidates if c >= ref_d - timedelta(days=7)]
    return (min(upcoming) if upcoming else max(candidates)).year


def find_closing_sentence(blocks: List[str]) -> Optional[str]:
    """First SENTENCE that mentions closing/deadline AND contains a day+month."""
    for block in blocks:
        for sentence in SENTENCE_SPLIT_RE.split(clean(block)):
            if CLOSE_WORD_RE.search(sentence) and DATE_RE.search(sentence):
                return sentence
    return None


def build_deadline(sentence: str, default_tz: str, closed: bool, ref: datetime) -> Tuple[Optional[str], str, str]:
    """-> (due_at ISO or None, timezone name, human note). Never invents a date."""
    d = DATE_RE.search(sentence)
    if not d:
        return None, default_tz, ""
    day, month_txt, year_txt = int(d.group(1)), d.group(2).lower(), d.group(3)
    month = MONTHS[month_txt]
    notes = []
    if year_txt:
        year = int(year_txt)
    else:
        year = infer_year(day, month, closed, ref)
        notes.append(f"Year not printed on the page; read as {year} from the page's last-modified date.")
    t = TIME_RE.search(sentence)
    if t:
        hour, minute = int(t.group(1)), int(t.group(2))
        tz_name = to_tz_name(t.group(3), default_tz)
    else:
        hour, minute, tz_name = 23, 59, default_tz
        notes.append("No closing time printed; end of day (23:59) shown.")
    try:
        due = datetime(year, month, day, hour, minute)
    except ValueError:
        return None, default_tz, "Date on the page could not be read safely; treated as unknown."
    return due.isoformat(), tz_name, " ".join(notes)


# ---------------------------------------------------------------------------
# Shared base for the two live adapters
# ---------------------------------------------------------------------------
class OfficialPagesAdapter(BaseAdapter):
    def __init__(self, source_id: str):
        super().__init__(source_id, config.LIVE_SOURCES[source_id])
        self.pages: List[Dict[str, Any]] = self.meta["pages"]
        self.warnings: List[str] = []          # non-fatal problems (collector marks source DEGRADED)

    def get_page(self, page: Dict[str, Any]) -> str:
        """HTTP GET with robots.txt check, rate limit, retries (all in BaseAdapter)."""
        status, html, _latency = self.fetch_page_content(page["url"])
        if status != 200 or not html:
            raise ConnectionError(f"HTTP {status} while fetching {page['url']}")
        return html

    def parse_html(self, html_text: str) -> List[Dict[str, Any]]:   # abstract in BaseAdapter
        return [self.parse_page(html_text, self.pages[0])]

    def parse_page(self, html_text: str, page: Dict[str, Any]) -> Dict[str, Any]:
        raise NotImplementedError


# ---------------------------------------------------------------------------
# Source 1 - Chevening (timeline layout)
# ---------------------------------------------------------------------------
class CheveningAdapter(OfficialPagesAdapter):
    PROVIDER = "Chevening (UK Government, FCDO)"
    TITLE = "Chevening Scholarships"
    NOTICE_ID = "chevening-scholarships"

    def __init__(self):
        super().__init__("chevening")

    def fetch(self) -> List[Dict[str, Any]]:
        self.warnings = []
        by_key = {p["key"]: p for p in self.pages}
        notice = self.parse_page(self.get_page(by_key["timeline"]), by_key["timeline"])
        try:
            self.enrich(notice, self.get_page(by_key["who_can_apply"]))
        except Exception as exc:                      # supplementary page: degrade, do not fail
            self.warnings.append(f"Eligibility page unavailable ({exc}); summary fields use defaults.")
        notice["last_status_code"] = 200
        return [notice]

    # -- timeline page ------------------------------------------------------
    def parse_page(self, html_text: str, page: Dict[str, Any]) -> Dict[str, Any]:
        soup = BeautifulSoup(html_text, "html.parser")
        close_h = next((h for h in soup.find_all(["h3", "h2"])
                        if re.search(r"applications?\s+close", h.get_text(" ", strip=True), re.I)), None)
        if close_h is None:
            raise ValueError("Chevening layout changed: no 'Applications close' heading found on the timeline page")

        month_h = close_h.find_previous("h2") if close_h.name == "h3" else close_h
        month_txt = clean(month_h.get_text(" ", strip=True)) if month_h else ""
        paragraph = " ".join(section_blocks(soup, r"applications?\s+close"))

        due_at, tz_name, notes = None, "UTC", ""
        m = MONTH_YEAR_RE.search(month_txt)
        t = TIME_RE.search(paragraph)
        tz_name = to_tz_name(t.group(3), "UTC") if t else "UTC"
        if m and m.group(1):                          # a full date is printed
            day, month, year = int(m.group(1)), MONTHS[m.group(2).lower()], int(m.group(3))
            hh, mm = (int(t.group(1)), int(t.group(2))) if t else (23, 59)
            due_at = datetime(year, month, day, hh, mm).isoformat()
            notes = f"Closing date read from the timeline heading '{month_txt}'."
        else:                                         # month only -> unknown, never guessed
            when = f" at {int(t.group(1)):02d}:{t.group(2)} {t.group(3) or 'UTC'}" if t else ""
            notes = (f"The official timeline only says applications close in {month_txt or 'an unspecified month'}"
                     f"{when}. The exact day is published on each country's page, so the deadline is shown as unknown.")

        return {
            "notice_id": self.NOTICE_ID,
            "source_id": self.source_id,
            "url": page["url"],
            "notice_type": "scholarship",
            "title": self.TITLE,
            "provider": self.PROVIDER,
            "education_level": "Postgraduate",
            "discipline": "All Disciplines",
            "funding_type": "Full Tuition",
            "region": "Citizens of Chevening-eligible countries",
            "benefit_text": "See the official page for what a Chevening award covers.",
            "eligibility_excerpt": "See the official eligibility criteria.",
            "due_at": due_at,
            "timezone": tz_name,
            "notice_status": "active",
            "notes": notes,
        }

    # -- "Who can apply" page ----------------------------------------------
    def enrich(self, notice: Dict[str, Any], html_text: str) -> None:
        soup = BeautifulSoup(html_text, "html.parser")
        paragraphs = [clean(p.get_text(" ", strip=True)) for p in soup.find_all("p")]
        summary = next((p for p in paragraphs if re.search(r"one-year master", p, re.I)), None)
        if summary:
            notice["benefit_text"] = shorten(summary, 160)
        elig = next((p for p in paragraphs if re.search(r"eligib", p, re.I) and len(p) > 60), None)
        if elig:
            notice["eligibility_excerpt"] = first_sentence(elig, 240)
        options = [clean(o.get_text()) for o in soup.find_all("option")]
        if options:
            home = config.HOME_COUNTRY
            listed = any(o.lower() == home.lower() for o in options)
            notice["region"] = ("Chevening-eligible countries "
                                f"({home} {'is listed' if listed else 'is not listed'})")


# ---------------------------------------------------------------------------
# Source 2 - Commonwealth Scholarship Commission (prose layout)
# ---------------------------------------------------------------------------
class CscUkAdapter(OfficialPagesAdapter):
    PROVIDER = "Commonwealth Scholarship Commission in the UK"

    def __init__(self):
        super().__init__("csc_uk")

    def fetch(self) -> List[Dict[str, Any]]:
        self.warnings = []
        notices, errors = [], []
        for page in self.pages:
            try:
                notice = self.parse_page(self.get_page(page), page)
                notice["last_status_code"] = 200
                notices.append(notice)
            except Exception as exc:                  # isolate: one bad page must not hide the others
                errors.append(f"{page['url']}: {exc}")
        if not notices:
            raise ConnectionError("; ".join(errors) or "no pages could be read")
        self.warnings = errors                         # surfaced as DEGRADED on the operator page
        return notices

    def parse_page(self, html_text: str, page: Dict[str, Any]) -> Dict[str, Any]:
        soup = BeautifulSoup(html_text, "html.parser")
        ref = meta_modified_time(soup) or datetime.now(timezone.utc)
        how = section_blocks(soup, r"^\s*how to apply")
        if not how:
            raise ValueError("CSC layout changed: no 'How to apply' section found")
        how_text = " ".join(how)

        closed = bool(CLOSED_STATE_RE.search(how_text))
        sentence = find_closing_sentence(how)
        due_at, tz_name, date_notes = None, "Europe/London", ""
        notes_parts: List[str] = []
        if sentence:
            due_at, tz_name, date_notes = build_deadline(sentence, "Europe/London", closed, ref)
            notes_parts.append(f"Read from the official page: \"{shorten(sentence, 160)}\"")
            if date_notes:
                notes_parts.append(date_notes)
        else:
            notes_parts.append("No closing date is printed on the page right now; shown as unknown.")

        status = "closed" if closed else "active"
        if closed:
            notes_parts.append("The page states that applications are closed.")

        elig_rx = r"^\s*applicant eligibility|^\s*eligibility"
        fund_rx = r"^\s*financial assistance|^\s*what.*(provid|cover)"
        eligibility = section_blocks(soup, elig_rx, tags=("li",)) or section_blocks(soup, elig_rx)
        benefits = section_blocks(soup, fund_rx, tags=("li",)) or section_blocks(soup, fund_rx)
        countries_blocks = section_blocks(soup, r"^\s*eligible countries", keep_lines=True)

        return {
            "notice_id": page["notice_id"],
            "source_id": self.source_id,
            "url": page["url"],
            "notice_type": "scholarship",
            "title": page["title"],
            "provider": self.PROVIDER,
            "education_level": page["education_level"],
            "discipline": "All Disciplines",
            "funding_type": page["funding_type"],
            "region": self._region(countries_blocks),
            "benefit_text": self._summarise(benefits, 3, 130) or "See the official page for funding details.",
            "eligibility_excerpt": self._summarise(eligibility, 2, 150) or "See the official eligibility criteria.",
            "due_at": due_at,
            "timezone": tz_name,
            "notice_status": status,
            "notes": " ".join(notes_parts),
        }

    @staticmethod
    def _summarise(blocks: List[str], count: int, width: int) -> str:
        items = []
        for b in blocks[:count]:
            b = re.sub(r"\([^)]*\)", "", clean(b))            # drop parenthetical asides
            head = b.split(":", 1)[0] if ":" in b[:60] else b   # "Approved tuition fees: ..." -> label only
            items.append(clean(head).rstrip("."))
        return "; ".join(shorten(i, width) for i in items if i)

    @staticmethod
    def _region(country_blocks: List[str]) -> str:
        if not country_blocks:
            return "Eligible Commonwealth countries"
        names = {clean(line).lower() for block in country_blocks for line in block.split("\n")}
        home = config.HOME_COUNTRY
        mark = f"{home} is listed" if home.lower() in names else f"{home} is not listed"
        return f"Eligible Commonwealth countries — {mark}"
