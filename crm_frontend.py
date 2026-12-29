"""Shared Streamlit read-only status panel. No writes or form state changes."""
import streamlit as st

from cloudswift_api import ApiError, get_sync_snapshot

REFRESH_SECONDS = 5


def render_sync_status(api_url: str) -> None:
    """Display the latest global sync state while a page is open.

    Only this panel reruns automatically. Do not wrap the ingestion form,
    a save button or other write workflow in this fragment.
    """
    def panel():
        try:
            snapshot = get_sync_snapshot(api_url)
        except (ApiError, ValueError) as exc:
            st.warning(f"Live synchronization status unavailable. {exc}")
            return
        status = snapshot["status"]
        if not snapshot["running"]:
            st.warning("API reachable · Backend synchronization worker is stopped.")
        elif snapshot["has_errors"] or status == "retrying":
            st.warning("API reachable · Background synchronization is retrying. Check the backend.")
        elif snapshot["stale"]:
            st.warning("API reachable · Last synchronization poll is not recent. Check the backend.")
        elif status == "ready":
            st.success("API connected · Global backend synchronization is up to date.")
        elif status == "catching_up":
            st.info("API connected · Backend synchronization is catching up.")
        else:
            st.info("API connected · Backend synchronization is starting.")
        latest = snapshot["latest_version"]
        checkpoints = snapshot["checkpoints"]
        if latest is not None:
            deals = checkpoints["deals"]
            memory = checkpoints["memory"]
            st.caption(f"Latest event: {latest} · Deals checkpoint: {deals if deals is not None else '—'}"
                       f" · Memory checkpoint: {memory if memory is not None else '—'}")
        if snapshot["last_poll"]:
            st.caption(f"Last completed poll: {snapshot['last_poll']}")

    fragment = getattr(st, "fragment", None)
    if callable(fragment):
        fragment(run_every=REFRESH_SECONDS)(panel)()
        st.caption("Global worker status refreshes every 5 seconds while this page is open.")
    else:
        panel()
        st.caption("Automatic refresh is unavailable in this Streamlit version.")
        st.button("Refresh connection", key="paste_sync_manual_refresh")

def render_live_read(read, render, *, key: str, interval: int = REFRESH_SECONDS) -> None:
    """Refresh only a read-only panel. The caller supplies a GET-only reader.

    All mutations and editable widgets must remain outside this fragment.
    """
    def panel():
        try:
            value = read()
            render(value)
        except (ApiError, ValueError, KeyError, TypeError) as exc:
            if isinstance(exc, ApiError):
                st.warning(f"Live data unavailable. {exc}")
            else:
                st.warning("Live data unavailable or invalid. Check the backend.")
    fragment = getattr(st, "fragment", None)
    if callable(fragment):
        fragment(run_every=interval)(panel)()
        st.caption(f"Read-only view refreshes every {interval} seconds while open.")
    else:
        panel()
        st.caption("This Streamlit version needs manual refresh.")
        st.button("Refresh live data", key=key)
