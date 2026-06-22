# dashboard/app.py
#
# Rate Limiter Dashboard
# -----------------------
# Shows in real time:
# - How many requests were allowed vs blocked
# - Which clients are being throttled
# - Request volume over time
# - Live request feed

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
from datetime import datetime

API_URL = "http://localhost:8000"

st.set_page_config(
    page_title="Rate Limiter Dashboard",
    page_icon="🛡️",
    layout="wide"
)

st.markdown('<meta http-equiv="refresh" content="5">', unsafe_allow_html=True)

# ── Header ────────────────────────────────────────────────────────────────────

st.title("🛡️ Rate Limiter Dashboard")
st.caption(f"Updated: {datetime.now().strftime('%H:%M:%S')}  •  Limit: 10 requests / 60 seconds per client  •  Auto-refreshes every 5s")
st.divider()

# ── Fetch data ────────────────────────────────────────────────────────────────

def fetch_stats():
    try:
        resp = requests.get(f"{API_URL}/stats", timeout=3)
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.ConnectionError:
        return None

stats = fetch_stats()

if not stats:
    st.error("Cannot connect to the proxy. Run: `uvicorn proxy.main:app --port 8000`")
    st.stop()

total_allowed = stats.get("total_allowed", 0)
total_blocked = stats.get("total_blocked", 0)
total         = total_allowed + total_blocked
block_rate    = round(total_blocked / total * 100, 1) if total > 0 else 0

# ── Top metrics ───────────────────────────────────────────────────────────────

col1, col2, col3, col4 = st.columns(4)

col1.metric("Total Requests",  f"{total:,}")
col2.metric("Allowed",         f"{total_allowed:,}", delta=None)
col3.metric("Blocked (429)",   f"{total_blocked:,}", delta=None)
col4.metric("Block Rate",      f"{block_rate}%",
            delta="⚠ High" if block_rate > 30 else "✓ Normal",
            delta_color="inverse" if block_rate > 30 else "off")

st.divider()

# ── Charts row ────────────────────────────────────────────────────────────────

col_left, col_right = st.columns(2)

with col_left:
    st.subheader("Request Volume — Last 30 Minutes")
    vol = stats.get("volume_over_time", [])
    if vol:
        df_vol = pd.DataFrame(vol)
        fig = px.bar(
            df_vol, x="minute", y="count",
            color_discrete_sequence=["#3B82F6"]
        )
        fig.update_layout(
            height=260,
            margin=dict(l=0, r=0, t=10, b=0),
            xaxis_title="Time",
            yaxis_title="Requests",
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No data yet — run the simulator.")

with col_right:
    st.subheader("Allowed vs Blocked")

    if total > 0:
        fig2 = go.Figure(go.Pie(
            labels=["Allowed", "Blocked"],
            values=[total_allowed, total_blocked],
            hole=0.5,
            marker_colors=["#10B981", "#EF4444"],
        ))
        fig2.update_layout(
            height=260,
            margin=dict(l=0, r=0, t=10, b=0),
            showlegend=True,
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig2, use_container_width=True)
    else:
        st.info("No requests yet.")

st.divider()

# ── Client tables ─────────────────────────────────────────────────────────────

col_a, col_b = st.columns(2)

with col_a:
    st.subheader("Top Clients by Volume")
    top = stats.get("top_clients", [])
    if top:
        df_top = pd.DataFrame(top)
        df_top.columns = ["Client", "Requests"]
        st.dataframe(df_top, hide_index=True, use_container_width=True)
    else:
        st.info("No data yet.")

with col_b:
    st.subheader("Most Blocked Clients")
    blocked = stats.get("blocked_clients", [])
    if blocked:
        df_blocked = pd.DataFrame(blocked)
        df_blocked.columns = ["Client", "Blocked Requests"]

        def highlight_high(val):
            return "color: #EF4444; font-weight: bold" if val > 10 else ""

        st.dataframe(
            df_blocked.style.applymap(highlight_high, subset=["Blocked Requests"]),
            hide_index=True,
            use_container_width=True
        )
    else:
        st.info("No blocked requests yet.")

st.divider()

# ── Footer ────────────────────────────────────────────────────────────────────

col_f1, col_f2 = st.columns([1, 5])
with col_f1:
    if st.button("🗑️ Clear All Data"):
        requests.delete(f"{API_URL}/clear")
        st.rerun()
with col_f2:
    st.caption("Tip: Run `python simulator.py` to generate traffic across 3 clients with different behaviors.")
