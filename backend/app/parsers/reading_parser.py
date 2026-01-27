import re
import json
import os
from datetime import datetime, timedelta
from app.domain import Intent, IntentType


class ReadingParser:
    def __init__(self):
        self.patterns = self._load_patterns()

    def _load_patterns(self) -> dict:
        config_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "config",
            "data",
            "parsing_patterns.json",
        )
        with open(config_path, "r") as f:
            return json.load(f)

    def parse_add_reading(self, message: str) -> Intent:
        normalized = message.lower().strip()

        for pattern_str in self.patterns["reading_patterns"]["date_specific"]:
            match = re.search(pattern_str, normalized, re.IGNORECASE)
            if match:
                return self._extract_reading_with_date(match, pattern_str)

        for pattern_str in self.patterns["reading_patterns"]["basic"]:
            match = re.search(pattern_str, normalized, re.IGNORECASE)
            if match:
                return self._extract_reading_basic(match)

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})

    def _extract_reading_basic(self, match: re.Match) -> Intent:
        groups = [g for g in match.groups() if g is not None]

        pages = None
        title = None

        for group in groups:
            if group.strip().isdigit():
                pages = int(group.strip())
            else:
                title = self._clean_book_title(group.strip())

        if pages and title:
            return Intent(
                type=IntentType.ADD_READING,
                confidence=0.85,
                entities={
                    "pages": pages,
                    "book_title": title,
                    "date": datetime.utcnow().isoformat(),
                },
            )

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})

    def _extract_reading_with_date(self, match: re.Match, pattern: str) -> Intent:
        groups = [g for g in match.groups() if g is not None]

        pages = None
        title = None
        date_str = None

        for group in groups:
            group = group.strip()
            if group.isdigit():
                pages = int(group)
            elif group in ["today", "yesterday"] or re.match(
                r"\d{4}-\d{2}-\d{2}", group
            ):
                date_str = group
            else:
                title = self._clean_book_title(group)

        if pages and title:
            session_date = self._parse_date(date_str)
            return Intent(
                type=IntentType.ADD_READING,
                confidence=0.9,
                entities={
                    "pages": pages,
                    "book_title": title,
                    "date": session_date.isoformat(),
                },
            )

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})

    def parse_progress(self, message: str) -> Intent:
        normalized = message.lower().strip()

        for pattern_str in self.patterns["progress_patterns"]:
            match = re.search(pattern_str, normalized, re.IGNORECASE)
            if match:
                title = match.group(1).strip()
                title = self._clean_book_title(title)

                return Intent(
                    type=IntentType.SHOW_BOOK_PROGRESS,
                    confidence=0.85,
                    entities={"book_title": title},
                )

        return Intent(type=IntentType.UNKNOWN, confidence=0.0, entities={})

    def _clean_book_title(self, title: str) -> str:
        title = title.strip()
        for indicator in self.patterns["book_title_indicators"]:
            title = re.sub(rf"\b{indicator}\b", "", title, flags=re.IGNORECASE)
        title = re.sub(r"\s+", " ", title).strip()
        title = title.strip("'\".,!?")
        return title

    def _parse_date(self, date_str: str | None) -> datetime:
        if not date_str:
            return datetime.utcnow()

        date_keywords = self.patterns.get("date_keywords", {})

        if date_str in date_keywords:
            offset = date_keywords[date_str]
            return datetime.utcnow() + timedelta(days=offset)

        try:
            return datetime.fromisoformat(date_str)
        except (ValueError, TypeError):
            return datetime.utcnow()
