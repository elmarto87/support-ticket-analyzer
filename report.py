import os
from datetime import datetime
from typing import Optional

import matplotlib.pyplot as plt
import pandas as pd

CATEGORY_COLORS = [
    "#e74c3c", "#e67e22", "#f1c40f", "#2ecc71", "#1abc9c",
    "#3498db", "#9b59b6", "#34495e", "#95a5a6", "#e91e63",
]

SEVERITY_COLORS = {
    "high": "#e74c3c",
    "medium": "#f39c12",
    "low": "#2ecc71",
}


class ReportGenerator:
    """Generates charts and a markdown PM report from classified ticket data."""

    def __init__(self, output_dir: str = "output"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def category_chart(self, df: pd.DataFrame) -> str:
        counts = df["category"].value_counts()
        colors = CATEGORY_COLORS[:len(counts)]

        fig, ax = plt.subplots(figsize=(10, 5))
        bars = ax.barh(counts.index, counts.values, color=colors, edgecolor="white")
        ax.set_title("Tickets by Category", fontsize=13, pad=12)
        ax.set_xlabel("Number of Tickets")
        for bar, val in zip(bars, counts.values):
            ax.text(bar.get_width() + 0.1, bar.get_y() + bar.get_height() / 2,
                    str(val), va="center", fontsize=10)
        plt.tight_layout()
        path = os.path.join(self.output_dir, "category_breakdown.png")
        plt.savefig(path, dpi=150)
        plt.close()
        return path

    def severity_chart(self, df: pd.DataFrame) -> str:
        counts = df["ai_severity"].value_counts().reindex(
            ["high", "medium", "low"], fill_value=0
        )
        colors = [SEVERITY_COLORS[s] for s in counts.index]

        fig, ax = plt.subplots(figsize=(7, 5))
        bars = ax.bar(counts.index, counts.values, color=colors, edgecolor="white", linewidth=1.5)
        ax.set_title("Tickets by Severity", fontsize=13, pad=12)
        ax.set_ylabel("Number of Tickets")
        for bar, val in zip(bars, counts.values):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.2,
                    str(val), ha="center", va="bottom", fontsize=11)
        plt.tight_layout()
        path = os.path.join(self.output_dir, "severity_breakdown.png")
        plt.savefig(path, dpi=150)
        plt.close()
        return path

    def volume_trend_chart(self, df: pd.DataFrame) -> Optional[str]:
        if "date" not in df.columns or df["date"].isna().all():
            return None
        df = df.copy()
        df["date"] = pd.to_datetime(df["date"], errors="coerce")
        df = df.dropna(subset=["date"])
        if df.empty:
            return None

        weekly = df.set_index("date").resample("W").size()
        fig, ax = plt.subplots(figsize=(10, 4))
        weekly.plot(ax=ax, marker="o", color="#3498db", linewidth=2)
        ax.set_title("Ticket Volume by Week", fontsize=13, pad=12)
        ax.set_ylabel("Number of Tickets")
        ax.set_xlabel("")
        plt.tight_layout()
        path = os.path.join(self.output_dir, "volume_trend.png")
        plt.savefig(path, dpi=150)
        plt.close()
        return path

    def generate_report(self, df: pd.DataFrame, pm_report: dict) -> str:
        """Generate charts and a markdown PM report. Returns the markdown as a string."""
        total = len(df)
        cat_counts = df["category"].value_counts()
        sev_counts = df["ai_severity"].value_counts()

        self.category_chart(df)
        self.severity_chart(df)
        self.volume_trend_chart(df)

        lines = [
            "# Support Ticket Analysis — PM Report",
            f"*Generated {datetime.now().strftime('%Y-%m-%d')} | {total} tickets analyzed*",
            "",
            "## Summary",
            "",
            "| Metric | Value |",
            "|---|---|",
            f"| Total tickets | {total} |",
            f"| High severity | {sev_counts.get('high', 0)} "
            f"({sev_counts.get('high', 0)/total*100:.0f}%) |",
            f"| Medium severity | {sev_counts.get('medium', 0)} "
            f"({sev_counts.get('medium', 0)/total*100:.0f}%) |",
            f"| Low severity | {sev_counts.get('low', 0)} "
            f"({sev_counts.get('low', 0)/total*100:.0f}%) |",
            f"| Top category | {cat_counts.index[0]} ({cat_counts.iloc[0]} tickets) |",
            "",
            "![Category Breakdown](category_breakdown.png)",
            "",
            "![Severity Breakdown](severity_breakdown.png)",
            "",
        ]

        if os.path.exists(os.path.join(self.output_dir, "volume_trend.png")):
            lines += ["![Volume Trend](volume_trend.png)", ""]

        if pm_report.get("themes"):
            lines += ["## Top Themes", ""]
            for t in pm_report["themes"]:
                lines.append(
                    f"**{t.get('theme', '')}** "
                    f"| {t.get('category', '')} "
                    f"| ~{t.get('ticket_count', '?')} tickets "
                    f"| {t.get('severity_skew', '')}"
                )
                lines.append(f"{t.get('summary', '')}")
                lines.append("")

        for section, header in [
            ("fix_now", "🔴 Fix Now"),
            ("next_sprint", "🟡 Next Sprint"),
            ("backlog", "🟢 Backlog"),
        ]:
            items = pm_report.get(section, [])
            if items:
                lines += [f"## {header}", ""]
                for item in items:
                    lines.append(f"- {item}")
                lines.append("")

        if pm_report.get("pm_insights"):
            lines += ["## PM Insights for Leadership", ""]
            for i, insight in enumerate(pm_report["pm_insights"], 1):
                lines.append(f"**{i}.** {insight}")
                lines.append("")

        report = "\n".join(lines)
        report_path = os.path.join(self.output_dir, "pm_report.md")
        with open(report_path, "w") as f:
            f.write(report)

        print(f"\nReport  → {report_path}")
        print(f"Charts  → {self.output_dir}/")
        return report
