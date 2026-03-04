import json
import math
import os
import re
from typing import Tuple

import pandas as pd
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

CATEGORIES = [
    "auth & access",
    "performance",
    "data & sync",
    "billing & payments",
    "missing feature",
    "bug",
    "ux & navigation",
    "api & integrations",
    "security & compliance",
    "other",
]

SEVERITIES = ["high", "medium", "low"]


class TicketAnalyzer:
    """
    Analyzes support tickets using Claude.

    Two-model strategy:
    - claude-haiku  → classify each ticket (fast, cheap, high volume)
    - claude-sonnet → theme synthesis + PM prioritization (better reasoning)
    """

    BATCH_SIZE = 20

    def __init__(self):
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise EnvironmentError(
                "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
            )
        self.client = Anthropic(api_key=api_key)

    def _parse_json(self, text: str):
        """Parse JSON that may be wrapped in a markdown code fence."""
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
            if match:
                return json.loads(match.group(1))
            return {}

    def _classify_batch(self, tickets: list) -> list:
        """Classify a batch of tickets by category, severity, and topic."""
        numbered = "\n\n".join(
            f"[{i+1}] Subject: {t.get('subject', '')}\n"
            f"Body: {t.get('body', '')[:300]}"
            for i, t in enumerate(tickets)
        )

        categories_str = ", ".join(f'"{c}"' for c in CATEGORIES)

        prompt = (
            f"Classify these {len(tickets)} support tickets. "
            f"Return a JSON array with exactly {len(tickets)} objects.\n\n"
            "Each object must have:\n"
            f'- "index": ticket number (1-based)\n'
            f'- "category": one of [{categories_str}]\n'
            f'- "severity": one of "high", "medium", "low" '
            "(based on user impact, not their stated priority)\n"
            '- "topic": 2-4 word label for the specific issue '
            '(e.g. "password reset flow", "CSV export columns", "Salesforce sync delay")\n'
            '- "one_liner": one sentence describing the core problem\n\n'
            "Return ONLY a valid JSON array, no other text.\n\n"
            f"Tickets:\n{numbered}"
        )

        message = self.client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=2500,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            result = self._parse_json(message.content[0].text)
            return result if isinstance(result, list) else []
        except Exception:
            return [
                {
                    "index": i + 1,
                    "category": "other",
                    "severity": "medium",
                    "topic": "unknown",
                    "one_liner": "",
                }
                for i in range(len(tickets))
            ]

    def classify_tickets(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add category, severity, topic, and one_liner columns to the DataFrame."""
        records = df.to_dict("records")
        all_tags = []
        total_batches = math.ceil(len(records) / self.BATCH_SIZE)

        for i in range(total_batches):
            batch = records[i * self.BATCH_SIZE:(i + 1) * self.BATCH_SIZE]
            print(f"  Classifying batch {i+1}/{total_batches} ({len(batch)} tickets)...")
            all_tags.extend(self._classify_batch(batch))

        tags_sorted = sorted(all_tags, key=lambda x: x.get("index", 0))
        df = df.copy()
        df["category"] = [t.get("category", "other") for t in tags_sorted][:len(df)]
        df["ai_severity"] = [t.get("severity", "medium") for t in tags_sorted][:len(df)]
        df["topic"] = [t.get("topic", "unknown") for t in tags_sorted][:len(df)]
        df["one_liner"] = [t.get("one_liner", "") for t in tags_sorted][:len(df)]
        return df

    def generate_pm_report(self, df: pd.DataFrame) -> dict:
        """Use Claude Sonnet to synthesize themes and produce a prioritized PM backlog."""
        category_counts = df["category"].value_counts().to_dict()
        severity_counts = df["ai_severity"].value_counts().to_dict()
        topic_counts = df["topic"].value_counts().head(20).to_dict()

        high_impact = (
            df[df["ai_severity"] == "high"]["one_liner"]
            .dropna()
            .head(15)
            .tolist()
        )

        prompt = (
            "You are a senior PM reviewing a support ticket dataset to build a prioritized backlog.\n\n"
            f"Total tickets: {len(df)}\n"
            f"By category: {json.dumps(category_counts)}\n"
            f"By severity: {json.dumps(severity_counts)}\n"
            f"Top topics by frequency: {json.dumps(topic_counts, indent=2)}\n\n"
            "Sample high-severity one-liners:\n"
            + "\n".join(f"- {p}" for p in high_impact)
            + "\n\nReturn a JSON object with:\n"
            '- "themes": list of 5 objects, each with:\n'
            '    "theme": descriptive name\n'
            '    "category": the primary category\n'
            '    "ticket_count": approximate number of tickets\n'
            '    "severity_skew": "mostly high", "mostly medium", or "mostly low"\n'
            '    "summary": one sentence describing the pattern\n'
            '- "fix_now": list of 3 issues to address immediately (bugs/blockers affecting multiple users)\n'
            '- "next_sprint": list of 3 issues for the next sprint (high-frequency friction)\n'
            '- "backlog": list of 3 issues to plan for later (feature requests, low severity)\n'
            '- "pm_insights": list of 3 strategic observations a PM should flag to leadership\n\n'
            "Return ONLY valid JSON, no other text."
        )

        message = self.client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1800,
            messages=[{"role": "user", "content": prompt}],
        )

        try:
            return self._parse_json(message.content[0].text)
        except Exception:
            return {}

    def analyze(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, dict]:
        """
        Full analysis pipeline.

        Args:
            df: DataFrame with at minimum 'subject' and 'body' columns.
                Optional: 'id', 'date', 'priority'

        Returns:
            classified_df: DataFrame with category, ai_severity, topic, one_liner added
            report:        Dict with themes, fix_now, next_sprint, backlog, pm_insights
        """
        print("Step 1/2: Classifying tickets (Haiku)...")
        classified_df = self.classify_tickets(df)
        print("Step 2/2: Generating PM report (Sonnet)...")
        report = self.generate_pm_report(classified_df)
        return classified_df, report
