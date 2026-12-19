"""Source-linked annotations for the same normalized lines used by retrieval."""
import re
from uuid import NAMESPACE_URL, uuid5

SECTIONS = {
    "education": ("education", "academic background", "academic qualifications", "academics"),
    "experience": ("experience", "work experience", "professional experience", "employment history"),
    "skills": ("skills", "technical skills", "core skills"),
    "projects": ("projects", "personal projects"),
    "summary": ("summary", "professional summary", "profile", "objective"),
    "certifications": ("certifications", "licenses and certifications"),
    "other": ("awards", "languages", "interests", "publications", "achievements", "references"),
}
HEADINGS = {label: section for section, labels in SECTIONS.items() for label in labels}
DEGREE = re.compile(
    r"\b(?:bachelor(?:['’]s)?|master(?:['’]s)?|doctorate|ph\.?d|[bm]\.?\s?(?:tech|sc|ca|ba|eng)|diploma)\b", re.I)
YEARS = re.compile(
    r"(?<![\d.])(?P<years>\d{1,2}(?:\.\d+)?)\s*(?P<plus>\+)?\s*(?:years?|yrs?)\b"
    r"(?:\s+of)?(?:\s+(?:professional|relevant|industry|work|hands-on|software|engineering|development)){0,4}"
    r"\s+experience\b", re.I)


def describe(owner, passages):
    # Content identity within one account, independent of the job and embedding model.
    resume_id = uuid5(NAMESPACE_URL, f"resume:{owner}:" + "\n".join(passages))
    section = None
    annotations = []
    for line in passages:
        label, separator, rest = line.strip(" #*|-").partition(":")
        heading = HEADINGS.get(label.strip().casefold())
        if heading:
            section = heading
        item = {"schema": 1, "section": section, "source_text": line}
        if (section == "education" and (not heading or (separator and rest.strip()))) or DEGREE.search(line):
            item["education_text"] = line
        # Preserve individual mentions, never sum skill durations or infer a career total.
        mentions = [{"years": float(m["years"]), "plus": bool(m["plus"]), "quote": m[0]}
                    for m in YEARS.finditer(line)]
        if mentions:
            item["experience_mentions"] = mentions
        annotations.append(item)
    return resume_id, annotations


DURATION = re.compile(r"\b(\d{1,2}(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b", re.I)


def intent(term):
    """A retrieval preference only. Minimums are never treated as career totals."""
    if DEGREE.search(term) or re.search(r"\b(?:degree|education|university|college)\b", term, re.I):
        return "education", None
    if re.search(r"\b(?:certified|certification|certificate|license|licence|PMP|CISSP|CKA)\b", term, re.I):
        return "certifications", None
    years = DURATION.search(term)
    if years:
        return "duration", float(years[1])
    return "applied", None
