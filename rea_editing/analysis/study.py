"""A local study augments the existing timeline without changing upstream records."""

from bisect import bisect_right
from math import ceil

from ..style.facts import AREAS


class Study:
    def __init__(self, records, clock):
        self.records = records
        _, self.pts, self.times = clock
        self.duration = records["run"]["duration_s"]
        self.findings = []
        self.areas = {}
        self.metrics = {}

    def time(self, index):
        return self.times[index] if index < len(self.times) else self.duration

    def frame(self, t):
        return max(0, bisect_right(self.times, t) - 1)

    def add(
        self,
        area,
        kind,
        start,
        end,
        label,
        values,
        *,
        method,
        review=None,
        track="picture",
        status="measured",
    ):
        """Preserve audio precision. Frame anchors identify the containing presentation frame."""
        start = max(0.0, float(start))
        end = min(self.duration, float(end))
        if start >= end:
            return
        i = len(self.findings)
        key = f"{area}-{i + 1:04d}"
        f = self.frame(start)
        self.findings.append(
            {
                "id": key,
                "area": area,
                "kind": kind,
                "start_s": start,
                "end_s": end,
                "label": label,
                "metrics": values,
                "method": method,
                "status": status,
                "review": review,
            }
        )
        refs = []
        for field, value in values.items():
            if type(value) not in (str, int, float, bool):
                continue
            ref = f"{key}-{field}"
            refs.append(ref)
            self.records["evidence"].append(
                {
                    "id": ref,
                    "source": f"analysis.json#/findings/{i}/metrics/{field}",
                    "method": method,
                    "frame": f,
                    "pts": self.pts[f],
                    "time_s": start,
                    "unit": field,
                    "status": status,
                    "value": value,
                }
            )
        self.records["events"].append(
            {
                "id": key,
                "kind": kind,
                "track": track,
                "start_s": start,
                "end_s": end,
                "evidence_ids": refs,
            }
        )
        return key

    def cover(self, area, summary, limit, status=None):
        if status is None:
            status = (
                "observed"
                if any(f["area"] == area for f in self.findings)
                else "insufficient evidence"
            )
        self.areas[area] = {
            "name": AREAS[area],
            "status": status,
            "summary": summary,
            "limit": limit,
        }

    def finish(self):
        bins = [
            {
                "start_s": i,
                "end_s": min(i + 1, self.duration),
                "event_ids": [],
                "finding_ids": [],
            }
            for i in range(ceil(self.duration))
        ]
        for event in self.records["events"]:
            for i in range(int(event["start_s"]), ceil(event["end_s"])):
                bins[i]["event_ids"].append(event["id"])
        for item in self.findings:
            for i in range(int(item["start_s"]), ceil(item["end_s"])):
                bins[i]["finding_ids"].append(item["id"])
        return {
            "version": 1,
            "areas": {key: self.areas[key] for key in AREAS},
            "metrics": self.metrics,
            "findings": self.findings,
            "seconds": bins,
            "review": [
                {"id": f["id"], "question": f["review"]}
                for f in self.findings
                if f["review"]
            ],
        }
