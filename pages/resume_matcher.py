import json
from pathlib import Path

import streamlit as st
from frontend.account_ui import require_account
from src.reporting import formatting as archive
from requests import RequestException

from frontend.api_client import request, request_rows, submit_batch


st.set_page_config(
    page_title="Resume JD Matcher",
    layout="wide",
)


token = require_account()
st.header("Resume JD Matcher")

with st.container():
    st.title("AI Career Compass")
    st.caption("Compare one or more resumes against the same job description.")

st.divider()

st.subheader("Inputs")

left_column, right_column = st.columns(2, gap="large")

with left_column:
    resume_files = st.file_uploader(
        "Resumes",
        accept_multiple_files=True,
        type=["pdf", "docx"],
        help="Upload a text-based PDF or DOCX resume.",
    )

with right_column:
    job_description = st.text_area(
        "Job Description",
        placeholder="Paste the raw job description text here...",
        height=250,
        max_chars=8000,
    )

analyze_clicked = st.button("Analyze Match", type="primary")

st.caption("Up to 25 files, 16,000 extracted characters per résumé and 8,000 job characters. Default limits are 10 MiB per file, 40 MiB total and 20 PDF pages.")
st.caption("Reports and job descriptions are saved to your account.")

if analyze_clicked:
    if not resume_files or not job_description.strip():
        st.error("Upload at least one resume and enter a job description.")
    else:
        try:
            with st.spinner("Analyzing resumes..."):
                st.session_state["selected_batch"] = submit_batch(resume_files, job_description, token)["id"]
        except RequestException as exc:
            st.error(str(exc))

st.subheader("Saved analysis history")
try:
    batches = {row["id"]: row for row in request_rows("/batches", token)}
except RequestException as exc:
    st.error(str(exc))
    st.stop()
if not batches:
    st.info("Completed reports will appear here.")
    st.stop()

def batch_label(batch_id):
    batch = batches[batch_id]
    return f"{batch['created']} | {batch['job'][:65]} | {batch_id[:8]}"

if "next_batch" in st.session_state:
    st.session_state["selected_batch"] = st.session_state.pop("next_batch")
batch_id = st.selectbox("Analysis batch", list(batches), format_func=batch_label, key="selected_batch")
batch = batches[batch_id]
with st.expander("Saved job description"):
    st.text(batch["job"])
try:
    if st.button("Delete selected batch", key=f"delete_{batch_id}", disabled=not st.checkbox("Confirm permanent deletion", key=f"confirm_{batch_id}")):
        request("DELETE", f"/batches/{batch_id}", token)
        st.rerun()
    entries = request_rows(f"/batches/{batch_id}", token)
except RequestException as exc:
    st.error(str(exc))
    st.stop()
for entry in entries:
    if entry["report"] is None:
        status = entry["error"] or ("Processing. Refresh to check progress." if entry.get("status") == "processing"
                                    else "Interrupted. Re-upload this file with the saved job description to retry.")
        st.warning(f"Upload {entry['position'] + 1} ({entry['filename']}): {status}")
if any(entry.get("status") == "processing" for entry in entries):
    st.button("Refresh progress")
if any(entry.get("status") in ("interrupted", "failed") for entry in entries):
    with st.expander("Retry uploads with this job description"):
        retry = st.file_uploader("Upload files to retry in a new batch", type=["pdf", "docx"],
                                 accept_multiple_files=True, key=f"retry_{batch_id}")
        if st.button("Retry in new batch", disabled=not retry):
            try:
                st.session_state["next_batch"] = submit_batch(retry, batch["job"], token)["id"]
                st.rerun()
            except RequestException as exc:
                st.error(str(exc))
rows = archive.ranking(entries)
uploads = {entry["position"] + 1: entry for entry in entries if entry["report"] is not None}
if not uploads:
    st.stop()
with st.expander("Match against another job"):
    st.caption("Creates a new batch from successful reports with saved resume text. Original reports stay unchanged.")
    with st.form(f"rematch_{batch_id}"):
        new_job = st.text_area("New job description", max_chars=8000)
        if st.form_submit_button("Match saved resumes"):
            try:
                with st.spinner("Matching saved resumes..."):
                    result = request("POST", f"/batches/{batch_id}/rematch", token,
                                     data={"job_description": new_job})
                st.session_state["next_batch"] = result.json()["id"]
                st.rerun()
            except RequestException as exc:
                st.error(str(exc))
st.subheader("Candidate ranking")
if rows:
    current = any(entry["report"].get("versions") for entry in uploads.values())
    st.caption("Ranked by weighted evidence coverage. Equal percentages share a rank. Small differences need human review." if current else "Historical model-generated scores. Equal scores share a rank.")
    st.dataframe(rows, hide_index=True)
    st.download_button("Export ranking (CSV)", archive.ranking_csv(rows), "candidate-ranking.csv", "text/csv")
for n, item in uploads.items():
    if item["report"].get("review_reasons"):
        st.warning(f"Upload {n} ({item['filename']}) withheld from ranking pending review.")
selected = st.selectbox("Candidate report", list(uploads),
                        format_func=lambda n: f"{n}. {uploads[n]['filename']}", key=f"candidate_{batch_id}")
entry = uploads[selected]
response = entry["report"]
export = {"resume": entry["filename"], "created": batch["created"], "job_description": batch["job"],
          "analysis": response}
st.download_button("Export full report (JSON)", json.dumps(export, ensure_ascii=False, indent=2),
                   f"{Path(entry['filename']).stem}-report.json", "application/json")

if response:
    st.divider()
    st.subheader("Analysis & Results")

    score = response.get("match_score", 0)
    summary = response.get("summary", "")
    matched_skills = response.get("matched_skills") or []
    missing_skills = response.get("missing_skills") or []
    rewrite_suggestions = response.get("rewrite_suggestions") or []

    st.metric("Evidence coverage" if response.get("versions") else "Match Score", f"{score}%")
    st.progress(max(0, min(int(score), 100)) / 100)

    if response.get("versions"):
        for warning in response.get("warnings", []):
            st.warning(warning)
        for reason in response.get("review_reasons", []):
            st.warning(reason)
        st.caption("Required requirements carry two points and preferred requirements one. Only demonstrated evidence earns points. Review source passages before making a hiring decision.")
        st.dataframe(response.get("evidence", []), hide_index=True)
        with st.expander("Job description lines without a scored requirement"):
            st.text("\n".join(response.get("uncovered_job_lines", [])) or "None")
        with st.expander("Extraction details and source text"):
            st.json(response["extraction"])
            st.text(response["extracted_text"])
            st.json(response["versions"])
    st.subheader("Summary")
    st.write(summary or "No summary was returned.")

    layout = response.get("structural_metadata")
    if layout:
        st.subheader("Resume layout estimate")
        st.write(f"Layout: {layout['layout_type']}  |  Section density: {layout['section_density']}")
        st.write(f"Tables: {'Yes' if layout['has_tables'] else 'No'}  |  Bullets: {'Yes' if layout['has_bullet_points'] else 'No'}")
        st.write(f"Estimated parsing confidence: {layout['parsing_confidence']}")
        if layout["parsing_confidence"] == "low":
            st.warning("Text may have been extracted out of order. Check the skill lists and quoted passages against your resume.")

    skills_left, skills_right = st.columns(2, gap="large")

    with skills_left:
        st.subheader("Matched Skills")
        if matched_skills:
            for skill in matched_skills:
                st.success(skill)
        else:
            st.info("No matched skills were returned.")

    with skills_right:
        st.subheader("Missing Skills")
        if missing_skills:
            for skill in missing_skills:
                st.warning(skill)
        else:
            st.success("No missing skills were returned.")

    st.subheader("Rewrite Suggestions")
    if response.get("rewrites_pending"):
        if st.button("Generate rewrite suggestions", key=f"rewrites_{batch_id}_{selected}"):
            try:
                with st.spinner("Checking wording against the original resume..."):
                    request("POST", f"/batches/{batch_id}/candidates/{entry['position']}/rewrites", token)
                st.rerun()
            except RequestException as exc:
                st.error(str(exc))
    elif rewrite_suggestions:
        for index, suggestion in enumerate(rewrite_suggestions, start=1):
            if isinstance(suggestion, dict):
                section = suggestion.get("section", f"Suggestion {index}")
                with st.expander(section, expanded=index == 1):
                    st.markdown("**Original text**")
                    st.write(suggestion.get("original_text", "Not provided."))
                    st.markdown("**Suggested text**")
                    st.write(suggestion.get("suggested_text", "Not provided."))
                    st.markdown("**Rationale**")
                    st.write(suggestion.get("rationale", "Not provided."))
            else:
                st.write(f"{index}. {suggestion}")
    else:
        st.info("No rewrite suggestions were returned." if not response.get("rejected_rewrites") else "All proposed edits failed source validation.")
    if rewrite_suggestions and response.get("rejected_rewrites"):
        st.caption(f"{response['rejected_rewrites']} additional proposed edits failed source validation.")
