import os
from typing import Any
import requests

API_URL = os.getenv("MATCHER_API_URL", "http://localhost:8000/api/match")
BASE_URL = API_URL.rsplit("/", 1)[0]


def request(method, path, token=None, **kwargs) -> requests.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    proxy_token = os.getenv("MATCHER_PROXY_TOKEN")
    if proxy_token and path.startswith("/accounts/"):
        import secrets
        import streamlit as st

        headers["X-Matcher-Proxy"] = proxy_token
        headers["X-Matcher-Session"] = st.session_state.setdefault("proxy_session", secrets.token_hex(16))
    response = requests.request(method, BASE_URL + path, headers=headers, timeout=(5, 1800), **kwargs)
    if not response.ok:
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        raise requests.HTTPError(detail if isinstance(detail, str) else "Request failed. Check the inputs or try again.", response=response)
    return response


def request_object(method, path, token=None, **kwargs) -> dict[str, Any]:
    data = request(method, path, token, **kwargs).json()
    if not isinstance(data, dict):
        raise requests.RequestException("Expected an object from the matcher API.")
    return data


def request_rows(path, token) -> list[dict[str, Any]]:
    data = request("GET", path, token).json()
    if not isinstance(data, list) or not all(isinstance(row, dict) for row in data):
        raise requests.RequestException("Expected a list of records from the matcher API.")
    return data


def file_part(upload, filename):
    upload.seek(0)
    mime = "application/pdf" if filename.lower().endswith(".pdf") else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return filename, upload, mime


def match_resume_api(file_obj, filename, job_description, token):
    return request_object("POST", "/match", token, files={"resume_file":file_part(file_obj,filename)}, data={"job_description":job_description})


def submit_batch(files, job, token):
    return request_object("POST", "/batches", token, files=[("files",file_part(f,f.name)) for f in files], data={"job_description":job})
