"""Run from the project root with python -m evaluation.match_quality."""

import asyncio
import io
import json
import statistics
from xml.sax.saxutils import escape
from zipfile import ZipFile
from langsmith import tracing_context
from src.ingestion.loader import DOCX_CONTENT_TYPE
from src.pipeline.workflow import BatchRequirements, run_matcher_graph

JOB = "Required: Kubernetes\nPreferred: PostgreSQL"
CASES = [
    ("Built and maintained production Kubernetes clusters.\nTuned PostgreSQL indexes for reporting.", 100),
    ("No production experience with Kubernetes.\nTuned PostgreSQL indexes for reporting.", 33),
]


def document(text):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as archive:
        paragraphs = "".join("<w:p><w:r><w:t>"+escape(line)+"</w:t></w:r></w:p>" for line in text.splitlines())
        archive.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'+paragraphs+"</w:body></w:document>")
    return buf.getvalue()


async def evaluate():
    scores = [[], []]
    agreement = []
    for trial in range(2):
        batch = BatchRequirements(JOB)
        for i,(text,expected) in enumerate(CASES):
            report = await run_matcher_graph(document(text), batch, DOCX_CONTENT_TYPE)
            scores[i].append(report.match_score)
            for term, status in [("Kubernetes", "demonstrated" if i == 0 else "negated"), ("PostgreSQL","demonstrated")]:
                agreement.append(any(row.term.lower()==term.lower() and row.status==status for row in report.evidence))
            print(json.dumps({"trial":trial,"case":i,"expected":expected,"actual":report.match_score,
                              "statuses":[r.status for r in report.evidence],"held":report.review_reasons}),flush=True)
    print(json.dumps({"score_ranges":[max(x)-min(x) for x in scores],
                      "fixture_label_agreement":statistics.mean(agreement),
                      "expected_order":[a>b for a,b in zip(*scores)]}))


if __name__ == "__main__":
    with tracing_context(enabled=False):
        asyncio.run(evaluate())
