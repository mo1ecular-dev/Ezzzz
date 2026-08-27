"""
Roblox Short-Username Finder
-----------------------------
Checks 3-4 letter Roblox usernames against Roblox's public username
validation endpoint and reports which ones are currently available.

Run with:
    pip install streamlit requests
    streamlit run roblox_name_finder.py

Notes:
- Uses Roblox's official signup-validation API (auth.roblox.com), the same
  check the signup page itself makes. No account creation happens here.
- Roblox rate-limits/blocks IPs that query too fast, so this scans in
  small batches with a delay between requests rather than all at once.
- Full charset 4-letter space is huge (26^4 = 456,976 letters-only,
  36^4 = 1,679,616 with digits) — expect a long-running scan if you
  want full coverage. Use the batch/continue workflow below.
"""

import itertools
import time
import csv
import io
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
import streamlit as st

VALIDATE_URL = "https://auth.roblox.com/v1/usernames/validate"

st.set_page_config(page_title="Roblox Short Name Finder", page_icon="🔍")
st.title("🔍 Roblox Short Username Finder")
st.caption(
    "Scans short usernames for availability using Roblox's own signup "
    "validation endpoint. Please use responsibly — this does not create "
    "or reserve any accounts."
)

# ---------- Config ----------
col1, col2 = st.columns(2)
with col1:
    length = st.selectbox("Username length", [3, 4], index=0)
with col2:
    charset_choice = st.selectbox(
        "Character set", ["Letters only (a-z)", "Letters + digits (a-z, 0-9)"]
    )

col3, col4 = st.columns(2)
with col3:
    workers = st.slider(
        "Parallel requests", 1, 15, 8,
        help="Checks multiple usernames at once instead of one-by-one. "
             "Higher = faster, but raises the chance of Roblox rate-limiting you.",
    )
with col4:
    delay = st.slider(
        "Delay per request (seconds)",
        min_value=0.15, max_value=2.0, value=0.2, step=0.05,
        help="A small floor is kept here on purpose — going much lower "
             "tends to trigger Roblox's anti-bot throttling, which ends up "
             "slower overall than pacing requests.",
    )
batch_size = st.slider("Usernames to check per batch", 10, 500, 100, step=10)

charset = "abcdefghijklmnopqrstuvwxyz"
if charset_choice.startswith("Letters + digits"):
    charset += "0123456789"

total_combos = len(charset) ** length
st.write(f"Total possible combinations: **{total_combos:,}**")

# ---------- Session state ----------
if "combos" not in st.session_state or st.session_state.get("combo_key") != (length, charset):
    st.session_state.combos = list(itertools.product(charset, repeat=length))
    st.session_state.combo_key = (length, charset)
    st.session_state.pointer = 0
    st.session_state.available = []
    st.session_state.checked_count = 0

st.progress(min(st.session_state.pointer / total_combos, 1.0))
st.write(
    f"Checked so far: **{st.session_state.checked_count:,} / {total_combos:,}** "
    f"— Available found: **{len(st.session_state.available)}**"
)


def check_available(username: str):
    params = {"Username": username, "Birthday": "2000-01-01", "Context": "Signup"}
    try:
        r = requests.get(VALIDATE_URL, params=params, timeout=5)
        r.raise_for_status()
        data = r.json()
        # code 0 = valid/available per Roblox's signup validation response
        return data.get("code") == 0
    except Exception:
        return None  # treat errors as "unknown", not available


# ---------- Controls ----------
c1, c2, c3 = st.columns(3)
run_batch = c1.button("▶ Scan next batch")
reset = c2.button("🔄 Reset scan")
c3.write("")

if reset:
    st.session_state.pointer = 0
    st.session_state.available = []
    st.session_state.checked_count = 0
    st.rerun()

if run_batch:
    if st.session_state.pointer >= total_combos:
        st.warning("All combinations have already been checked for this config.")
    else:
        status = st.empty()
        end = min(st.session_state.pointer + batch_size, total_combos)
        batch = st.session_state.combos[st.session_state.pointer:end]
        usernames = ["".join(c) for c in batch]

        done_count = 0

        def worker(username):
            # small per-worker pacing so the pool as a whole doesn't fire
            # everything at once
            time.sleep(delay)
            return username, check_available(username)

        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(worker, u): u for u in usernames}
            for future in as_completed(futures):
                username, result = future.result()
                done_count += 1
                status.write(
                    f"Checked `{username}` "
                    f"({st.session_state.pointer + done_count}/{total_combos})..."
                )
                if result is True:
                    st.session_state.available.append(username)
                st.session_state.checked_count += 1

        st.session_state.pointer = end
        status.empty()
        st.rerun()

# ---------- Results ----------
st.subheader("✅ Available usernames found")
if st.session_state.available:
    st.write(st.session_state.available)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["username"])
    for name in st.session_state.available:
        writer.writerow([name])

    st.download_button(
        "Download as CSV",
        data=buf.getvalue(),
        file_name=f"available_roblox_names_{length}char.csv",
        mime="text/csv",
    )
else:
    st.write("None found yet — run a batch above.")

st.divider()
st.caption(
    "⚠️ Be respectful of Roblox's rate limits — aggressive scanning can get "
    "your IP temporarily blocked. This tool is for personal exploration; "
    "it does not register or reserve any names for you."
)
