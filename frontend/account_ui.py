import streamlit as st
from requests import HTTPError, RequestException
from . import api_client


def show_code(result):
    st.success("Save this recovery code privately. It is displayed once.")
    st.code(result["recovery_code"])


def require_account():
    token = st.session_state.get("auth_token")
    try:
        if token:
            user = api_client.request_object("GET", "/accounts/me", token)
            st.sidebar.write(f"Signed in as {user['username']}")
            if st.sidebar.button("Sign out"):
                api_client.request("POST", "/accounts/logout", token)
                st.session_state.clear()
                st.rerun()
            with st.sidebar.expander("Change password"):
                with st.form("change", clear_on_submit=True):
                    current = st.text_input("Current password", type="password")
                    new = st.text_input("New password (12–256 characters)", type="password")
                    if st.form_submit_button("Update password"):
                        result = api_client.request_object("POST","/accounts/password",token,json={"proof":current,"new_password":new})
                        st.session_state.clear()
                        show_code(result)
                        st.stop()
            return token
        action = st.radio("Account", ["Sign in", "Create account", "Recover account"], horizontal=True)
        with st.form("credentials", clear_on_submit=True):
            username = st.text_input("Username", max_chars=64)
            password = st.text_input("New password" if action == "Recover account" else "Password", type="password", max_chars=256)
            recovery = st.text_input("Recovery code", type="password") if action == "Recover account" else None
            submitted = st.form_submit_button(action)
        if submitted:
            data = {"username":username, "password":password}
            if action == "Create account":
                show_code(api_client.request_object("POST","/accounts/register",json=data))
            elif action == "Recover account":
                show_code(api_client.request_object("POST","/accounts/recover",json={"username":username,"proof":recovery,"new_password":password}))
            else:
                st.session_state["auth_token"] = api_client.request_object("POST","/accounts/login",json=data)["access_token"]
                st.rerun()
    except HTTPError as exc:
        if token and exc.response is not None and exc.response.status_code == 401:
            st.session_state.clear()
            st.rerun()
        st.error(str(exc))
    except RequestException:
        st.error("Cannot reach the matcher API.")
    st.stop()
