"""Streamlit GUI for local SerpApi + Playwright contact scraping."""

from __future__ import annotations

import json
import os

import pandas as pd
import streamlit as st

from scraper import run_scrape, rows_from_results


st.set_page_config(page_title="Local Contact Scraper", page_icon="🔎", layout="wide")


@st.cache_data(show_spinner=False)
def _to_csv(rows: list[dict[str, str]]) -> str:
    return pd.DataFrame(rows).to_csv(index=False)


@st.cache_data(show_spinner=False)
def _to_json(rows: list[dict[str, str]]) -> str:
    return json.dumps(rows, indent=2, ensure_ascii=False)


def _render_downloads(rows: list[dict[str, str]]) -> None:
    csv_data = _to_csv(rows)
    json_data = _to_json(rows)
    col_csv, col_json = st.columns(2)
    with col_csv:
        st.download_button(
            "Download CSV",
            data=csv_data,
            file_name="scraped_contacts.csv",
            mime="text/csv",
            disabled=not rows,
            use_container_width=True,
        )
    with col_json:
        st.download_button(
            "Download JSON",
            data=json_data,
            file_name="scraped_contacts.json",
            mime="application/json",
            disabled=not rows,
            use_container_width=True,
        )


def main() -> None:
    st.title("🔎 Local Contact Scraper")
    st.caption("Search Google with SerpApi, render sites with Playwright, and extract e-mails/phones from home, header/footer, about, and contact pages.")

    with st.sidebar:
        st.header("Settings")
        env_key = os.getenv("SERPAPI_API_KEY", "")
        api_key = st.text_input(
            "SerpApi API key",
            value=env_key,
            type="password",
            help="Prefer setting SERPAPI_API_KEY in your environment. This box is useful for local one-off runs.",
        )
        max_results = st.slider("Maximum sites to process", min_value=1, max_value=100, value=25, step=1)
        default_region = st.text_input("Default phone region", value="US", max_chars=2, help="Used by phone number parsing when a number has no country code.")
        timeout_seconds = st.slider("Page timeout (seconds)", min_value=5, max_value=60, value=20, step=5)

    query = st.text_input("Search query", placeholder='Example: "plumbers in Austin contact email"')
    start = st.button("Start Scraping", type="primary", use_container_width=True)

    progress_bar = st.progress(0, text="Waiting to start...")
    status_placeholder = st.empty()
    error_placeholder = st.empty()
    table_placeholder = st.empty()

    if "results" not in st.session_state:
        st.session_state.results = []

    existing_rows = rows_from_results(st.session_state.results)
    table_placeholder.dataframe(pd.DataFrame(existing_rows), use_container_width=True, hide_index=True)

    if not start:
        _render_downloads(existing_rows)
        return

    if not query.strip():
        st.error("Please enter a search query.")
        return
    if not api_key.strip():
        st.error("Please enter a SerpApi API key or set SERPAPI_API_KEY in your environment.")
        return

    st.session_state.results = []
    errors: list[str] = []

    try:
        for event in run_scrape(
            query=query,
            api_key=api_key.strip(),
            max_results=max_results,
            default_region=default_region.strip() or "US",
            timeout_ms=timeout_seconds * 1000,
        ):
            if event.total:
                progress_bar.progress(event.current / event.total, text=event.message)
            else:
                progress_bar.progress(0, text=event.message)
            status_placeholder.info(event.message)

            if event.kind == "result" and event.result:
                st.session_state.results.append(event.result)
                if event.result.error:
                    errors.append(f"{event.result.domain}: {event.result.error}")
                    error_placeholder.warning("Some sites failed:\n\n" + "\n".join(f"- {err}" for err in errors[-8:]))

                rows = rows_from_results(st.session_state.results)
                table_placeholder.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

            if event.kind == "done":
                progress_bar.progress(1.0, text=event.message)
                status_placeholder.success(event.message)

    except Exception as exc:
        st.error(f"Scraping failed before completion: {exc}")

    rows = rows_from_results(st.session_state.results)
    _render_downloads(rows)


if __name__ == "__main__":
    main()
