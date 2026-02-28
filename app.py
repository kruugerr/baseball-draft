import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import os

st.set_page_config(page_title="Fantasy Draft Aid", layout="wide")

# --- Constants ---
HIT_CATS = ["mAVG", "mRBI", "mR", "mSB", "mHR"]
PIT_CATS = ["mW", "mERA", "mWHIP", "mSO", "mSVHLD"]
ALL_CATS = HIT_CATS + PIT_CATS
CAT_LABELS = {c: c[1:] for c in ALL_CATS}  # strip leading 'm'
NUM_TEAMS = 10

PROJ_SYSTEMS = {
    "Steamer": ("steamer-hitter.csv", "steamer-pitcher.csv"),
    "ATC": ("atc-hitter.csv", "atc-pitcher.csv"),
    "Bat-X": ("bat-x-hitter.csv", "bat-x-pitcher.csv"),
    "Oopsy": ("oopsy-hitter.csv", "oopsy-pitcher.csv"),
}

BASE = os.path.dirname(__file__)


# --- Data Loading ---
@st.cache_data
def load_data(system: str):
    h_file, p_file = PROJ_SYSTEMS[system]
    hit = pd.read_csv(os.path.join(BASE, "projections", "hitting", h_file))
    pit = pd.read_csv(os.path.join(BASE, "projections", "pitching", p_file))
    # Clean names
    hit["Name"] = hit["Name"].str.strip()
    pit["Name"] = pit["Name"].str.strip()
    hit["NameASCII"] = hit["NameASCII"].str.strip()
    pit["NameASCII"] = pit["NameASCII"].str.strip()
    hit["player_type"] = "hitter"
    pit["player_type"] = "pitcher"
    return hit, pit


# --- Session State Init ---
for key, default in [
    ("my_picks", []),       # list of (PlayerId, player_type)
    ("taken_ids", []),      # list of (PlayerId, player_type)
    ("history", []),        # list of ("my"|"taken", PlayerId, player_type) for undo
]:
    if key not in st.session_state:
        st.session_state[key] = default


# --- Sidebar ---
with st.sidebar:
    st.header("Draft Controls")
    system = st.selectbox("Projection System", list(PROJ_SYSTEMS.keys()))
    hit_df, pit_df = load_data(system)

    # Build combined pool for searching
    all_players = pd.concat([
        hit_df[["Name", "NameASCII", "PlayerId", "Team", "POS", "ADP", "Dollars", "PTS", "player_type"]],
        pit_df[["Name", "NameASCII", "PlayerId", "Team", "POS", "ADP", "Dollars", "PTS", "player_type"]],
    ], ignore_index=True)

    taken_set = set(st.session_state.taken_ids)
    available = all_players[~all_players.apply(lambda r: (r["PlayerId"], r["player_type"]) in taken_set, axis=1)]

    st.subheader("Search & Draft")
    query = st.text_input("Search player", "")
    if query:
        mask = available["NameASCII"].str.contains(query, case=False, na=False)
        results = available[mask].head(10)
        if results.empty:
            st.info("No matching players found.")
        for _, row in results.iterrows():
            pid = row["PlayerId"]
            ptype = row["player_type"]
            label = f"{row['Name']} ({row['Team']}, {row['POS']})"
            col1, col2 = st.columns(2)
            with col1:
                if st.button(f"My Pick", key=f"my_{pid}_{ptype}"):
                    entry = (pid, ptype)
                    st.session_state.my_picks.append(entry)
                    st.session_state.taken_ids.append(entry)
                    st.session_state.history.append(("my", pid, ptype))
                    st.rerun()
            with col2:
                if st.button(f"Taken", key=f"taken_{pid}_{ptype}"):
                    entry = (pid, ptype)
                    st.session_state.taken_ids.append(entry)
                    st.session_state.history.append(("taken", pid, ptype))
                    st.rerun()
            st.caption(label)

    st.divider()
    if st.session_state.history:
        if st.button("Undo Last Action"):
            action, pid, ptype = st.session_state.history.pop()
            entry = (pid, ptype)
            if action == "my":
                st.session_state.my_picks.remove(entry)
                st.session_state.taken_ids.remove(entry)
            else:
                st.session_state.taken_ids.remove(entry)
            st.rerun()

    # Current roster display
    st.subheader("My Roster")
    if st.session_state.my_picks:
        for i, (pid, ptype) in enumerate(st.session_state.my_picks):
            src = hit_df if ptype == "hitter" else pit_df
            row = src[src["PlayerId"] == pid]
            if row.empty:
                continue
            row = row.iloc[0]
            col1, col2 = st.columns([3, 1])
            with col1:
                st.text(f"{row['Name']} ({row['POS']})")
            with col2:
                if st.button("X", key=f"rm_{pid}_{ptype}_{i}"):
                    entry = (pid, ptype)
                    st.session_state.my_picks.remove(entry)
                    st.session_state.taken_ids.remove(entry)
                    # Also remove from history
                    for j in range(len(st.session_state.history) - 1, -1, -1):
                        if st.session_state.history[j][1] == pid and st.session_state.history[j][2] == ptype:
                            st.session_state.history.pop(j)
                            break
                    st.rerun()
    else:
        st.caption("No players drafted yet.")


# --- Helper Functions ---
def get_my_team_totals():
    """Sum marginal values for my drafted players across all categories."""
    totals = {c: 0.0 for c in ALL_CATS}
    for pid, ptype in st.session_state.my_picks:
        src = hit_df if ptype == "hitter" else pit_df
        row = src[src["PlayerId"] == pid]
        if row.empty:
            continue
        row = row.iloc[0]
        cats = HIT_CATS if ptype == "hitter" else PIT_CATS
        for c in cats:
            if c in row.index:
                totals[c] += row[c]
    return totals


def get_league_avg():
    """League average = total positive pool value / NUM_TEAMS per category."""
    avgs = {}
    for c in HIT_CATS:
        avgs[c] = hit_df[c][hit_df[c] > 0].sum() / NUM_TEAMS
    for c in PIT_CATS:
        avgs[c] = pit_df[c][pit_df[c] > 0].sum() / NUM_TEAMS
    return avgs


def compute_fit_weights(totals):
    """Weights inversely proportional to team's current category totals."""
    weights = {}
    for c in ALL_CATS:
        t = totals[c]
        weights[c] = 1.0 / (1.0 + max(t, 0)) + max(-t * 0.5, 0)
    return weights


def compute_fit_score(player_row, ptype, weights):
    """Weighted sum of player's marginal values using fit weights."""
    cats = HIT_CATS if ptype == "hitter" else PIT_CATS
    score = 0.0
    for c in cats:
        if c in player_row.index:
            score += player_row[c] * weights.get(c, 0)
    return score


EXPECTED_HITTERS = 13
EXPECTED_PITCHERS = 5


def get_next_targets(hit_df, pit_df, n=3):
    """Return top n recommended players based on team needs."""
    my_picks = st.session_state.my_picks
    num_hitters = sum(1 for _, pt in my_picks if pt == "hitter")
    num_pitchers = sum(1 for _, pt in my_picks if pt == "pitcher")
    total_drafted = len(my_picks)

    # Early draft: fall back to pure value ranking
    if total_drafted < 3:
        taken_set = set(st.session_state.taken_ids)
        avail = pd.concat([
            hit_df[~hit_df.apply(lambda r: (r["PlayerId"], "hitter") in taken_set, axis=1)]
                .assign(player_type="hitter"),
            pit_df[~pit_df.apply(lambda r: (r["PlayerId"], "pitcher") in taken_set, axis=1)]
                .assign(player_type="pitcher"),
        ], ignore_index=True)
        avail = avail.sort_values("Dollars", ascending=False).head(n)
        results = []
        for _, r in avail.iterrows():
            results.append({
                "name": r["Name"], "team": r["Team"], "pos": r["POS"],
                "adp": r["ADP"], "score": r["Dollars"],
                "helps": [], "early": True,
            })
        return results

    totals = get_my_team_totals()
    league_avg = get_league_avg()

    # Compute pace and fair-share pcts per category
    pcts = {}
    pace = {}
    for c in HIT_CATS:
        avg = league_avg[c]
        pcts[c] = (totals[c] / avg * 100) if avg else 0
        pace[c] = (num_hitters / EXPECTED_HITTERS) * 100
    for c in PIT_CATS:
        avg = league_avg[c]
        pcts[c] = (totals[c] / avg * 100) if avg else 0
        pace[c] = (num_pitchers / EXPECTED_PITCHERS) * 100

    # Identify "bad" categories (below pace - 25%)
    bad_cats = {c for c in ALL_CATS if pcts[c] < pace[c] - 25}
    bad_hit = bad_cats & set(HIT_CATS)
    bad_pit = bad_cats & set(PIT_CATS)

    # Identify punt (lowest category per type, excluded from "bad" concern)
    def lowest_cat(cats_list):
        return min(cats_list, key=lambda c: pcts[c])

    hit_punt = lowest_cat(HIT_CATS) if num_hitters > 0 else None
    pit_punt = lowest_cat(PIT_CATS) if num_pitchers > 0 else None

    # Urgency: if 2+ bad in a type (excluding punt), double the need boost
    hit_urgency = 2.0 if len(bad_hit - {hit_punt}) >= 2 else 1.0
    pit_urgency = 2.0 if len(bad_pit - {pit_punt}) >= 2 else 1.0

    taken_set = set(st.session_state.taken_ids)

    def score_player(row, ptype):
        cats = HIT_CATS if ptype == "hitter" else PIT_CATS
        urgency = hit_urgency if ptype == "hitter" else pit_urgency
        base = row["Dollars"] if "Dollars" in row.index else 0
        need_boost = 0.0
        helps = []
        for c in cats:
            if c in bad_cats and c in row.index and row[c] > 0:
                gap = pace[c] - pcts[c]
                need_boost += row[c] * (gap / 100)
                helps.append(CAT_LABELS[c])
        return base + need_boost * urgency, helps

    # Score all available players
    scored = []
    for df, ptype in [(hit_df, "hitter"), (pit_df, "pitcher")]:
        avail = df[~df.apply(lambda r: (r["PlayerId"], ptype) in taken_set, axis=1)]
        for _, r in avail.iterrows():
            s, helps = score_player(r, ptype)
            scored.append({
                "name": r["Name"], "team": r["Team"], "pos": r["POS"],
                "adp": r["ADP"], "score": s, "helps": helps, "early": False,
            })

    scored.sort(key=lambda x: x["score"], reverse=True)
    return scored[:n]


# --- Main Area ---
tab1, tab2, tab3, tab4 = st.tabs(["My Team", "Player Explorer", "Compare Players", "Draft Log"])

# === TAB 1: MY TEAM ===
with tab1:
    st.header("Team Overview")
    totals = get_my_team_totals()
    league_avg = get_league_avg()

    if st.session_state.my_picks:
        # Determine which player types have been drafted
        has_hitters = any(pt == "hitter" for _, pt in st.session_state.my_picks)
        has_pitchers = any(pt == "pitcher" for _, pt in st.session_state.my_picks)
        active_cats = []
        if has_hitters:
            active_cats += HIT_CATS
        if has_pitchers:
            active_cats += PIT_CATS

        # Compute pct of fair share
        pcts = {}
        for c in active_cats:
            avg = league_avg[c]
            pcts[c] = (totals[c] / avg * 100) if avg != 0 else 0

        # Category heatmap
        labels = [CAT_LABELS[c] for c in active_cats]
        values = [pcts[c] for c in active_cats]

        fig = go.Figure(data=go.Heatmap(
            z=[values],
            x=labels,
            y=["My Team"],
            colorscale=[
                [0, "rgb(215,48,39)"],
                [0.5, "rgb(255,255,191)"],
                [1, "rgb(26,152,80)"],
            ],
            zmin=0,
            zmax=200,
            text=[[f"{v:.0f}%" for v in values]],
            texttemplate="%{text}",
            textfont={"size": 16},
            hovertemplate="Category: %{x}<br>Fair Share: %{text}<extra></extra>",
            showscale=False,
        ))
        fig.update_layout(height=120, margin=dict(l=0, r=0, t=10, b=0))
        fig.update_yaxes(visible=False)
        st.plotly_chart(fig, use_container_width=True)

        # Strongest / Weakest callouts
        sorted_cats = sorted(active_cats, key=lambda c: pcts[c], reverse=True)
        strongest = ", ".join(CAT_LABELS[c] for c in sorted_cats[:2])
        weakest = ", ".join(CAT_LABELS[c] for c in sorted_cats[-2:])
        col1, col2 = st.columns(2)
        col1.success(f"Strongest: {strongest}")
        col2.error(f"Weakest: {weakest}")

        # Next Target recommendation
        st.subheader("Next Target")
        targets = get_next_targets(hit_df, pit_df, n=3)
        if targets:
            top = targets[0]
            if top.get("early"):
                st.caption("Best available — too early for need-based targeting.")
            reason = f"Boosts {', '.join(top['helps'])}" if top["helps"] else "Best available"
            c1, c2, c3, c4 = st.columns([3, 1, 1, 3])
            c1.metric("Player", f"{top['name']}")
            c2.metric("POS", f"{top['pos']}")
            c3.metric("ADP", f"{top['adp']:.0f}")
            c4.metric("Why", reason)
            if len(targets) > 1:
                alts = "  |  ".join(
                    f"{t['name']} ({t['pos']}, ADP {t['adp']:.0f})"
                    for t in targets[1:]
                )
                st.caption(f"Also consider: {alts}")

        # Roster table
        st.subheader("Roster")
        roster_rows = []
        for pid, ptype in st.session_state.my_picks:
            src = hit_df if ptype == "hitter" else pit_df
            row = src[src["PlayerId"] == pid]
            if row.empty:
                continue
            row = row.iloc[0]
            roster_rows.append({
                "Name": row["Name"],
                "Team": row["Team"],
                "POS": row["POS"],
                "Type": ptype.title(),
                "ADP": row["ADP"],
                "Dollars": round(row["Dollars"], 1),
                "PTS": round(row["PTS"], 1),
            })
        if roster_rows:
            rdf = pd.DataFrame(roster_rows)
            hitters = rdf[rdf["Type"] == "Hitter"]
            pitchers = rdf[rdf["Type"] == "Pitcher"]
            if not hitters.empty:
                st.caption("Hitters")
                st.dataframe(hitters.drop(columns=["Type"]), use_container_width=True, hide_index=True)
            if not pitchers.empty:
                st.caption("Pitchers")
                st.dataframe(pitchers.drop(columns=["Type"]), use_container_width=True, hide_index=True)
    else:
        st.info("Draft some players to see your team overview.")
        st.subheader("Next Target")
        st.caption("Draft a few players first to get recommendations.")

# === TAB 2: PLAYER EXPLORER ===
with tab2:
    st.header("Player Explorer")

    # Recommended player callout
    if st.session_state.my_picks:
        rec_targets = get_next_targets(hit_df, pit_df, n=1)
        if rec_targets:
            rec = rec_targets[0]
            reason = f"Boosts {', '.join(rec['helps'])}" if rec["helps"] else "Best available"
            if rec.get("early"):
                st.info(f"**Recommended:** {rec['name']} ({rec['pos']}, {rec['team']}) — ADP {rec['adp']:.0f} — Best available (too early for need-based targeting)")
            else:
                st.success(f"**Recommended:** {rec['name']} ({rec['pos']}, {rec['team']}) — ADP {rec['adp']:.0f} — {reason}")

    totals = get_my_team_totals()
    weights = compute_fit_weights(totals)

    col1, col2, col3 = st.columns(3)
    with col1:
        player_filter = st.radio("Player Type", ["Both", "Hitters", "Pitchers"], horizontal=True)
    with col2:
        adp_range = st.slider("ADP Range", 0, 500, (0, 250))
    with col3:
        pos_options = sorted(set(hit_df["POS"].dropna().unique()) | set(pit_df["POS"].dropna().unique()))
        pos_filter = st.multiselect("Position", pos_options)

    # Build explorer dataframe
    taken_set = set(st.session_state.taken_ids)
    frames = []
    if player_filter in ("Both", "Hitters"):
        h = hit_df.copy()
        h = h[~h.apply(lambda r: (r["PlayerId"], "hitter") in taken_set, axis=1)]
        h["Fit Score"] = h.apply(lambda r: compute_fit_score(r, "hitter", weights), axis=1)
        h["player_type"] = "hitter"
        frames.append(h)
    if player_filter in ("Both", "Pitchers"):
        p = pit_df.copy()
        p = p[~p.apply(lambda r: (r["PlayerId"], "pitcher") in taken_set, axis=1)]
        p["Fit Score"] = p.apply(lambda r: compute_fit_score(r, "pitcher", weights), axis=1)
        p["player_type"] = "pitcher"
        frames.append(p)

    if frames:
        explorer = pd.concat(frames, ignore_index=True)

        # Apply filters
        explorer = explorer[(explorer["ADP"] >= adp_range[0]) & (explorer["ADP"] <= adp_range[1])]
        if pos_filter:
            # Match any position in the player's POS field
            explorer = explorer[explorer["POS"].apply(
                lambda x: any(p in str(x) for p in pos_filter) if pd.notna(x) else False
            )]

        # Display columns
        display_cols = ["Name", "Team", "POS", "ADP", "Dollars", "PTS", "Fit Score", "PlayerId", "player_type"]
        available_cols = [c for c in display_cols if c in explorer.columns]
        explorer_display = explorer[available_cols].sort_values("Fit Score", ascending=False).head(100)

        # Format
        show_df = explorer_display[["Name", "Team", "POS", "ADP", "Dollars", "PTS", "Fit Score"]].copy()
        show_df["Dollars"] = show_df["Dollars"].round(1)
        show_df["PTS"] = show_df["PTS"].round(1)
        show_df["Fit Score"] = show_df["Fit Score"].round(2)

        st.dataframe(
            show_df,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Fit Score": st.column_config.ProgressColumn(
                    "Fit Score",
                    min_value=0,
                    max_value=float(show_df["Fit Score"].max()) if not show_df.empty and show_df["Fit Score"].max() > 0 else 1.0,
                    format="%.1f",
                ),
            },
        )

        # Player detail expander
        st.subheader("Player Detail")
        player_names = explorer_display["Name"].tolist()
        if player_names:
            selected_name = st.selectbox("Select player for detail", player_names, key="detail_select")
            sel_row = explorer_display[explorer_display["Name"] == selected_name].iloc[0]
            sel_ptype = sel_row["player_type"]
            cats = HIT_CATS if sel_ptype == "hitter" else PIT_CATS
            src = hit_df if sel_ptype == "hitter" else pit_df
            full_row = src[src["PlayerId"] == sel_row["PlayerId"]].iloc[0]

            with st.expander(f"{selected_name} — Category Breakdown", expanded=True):
                cat_vals = [full_row[c] for c in cats]
                cat_labels = [CAT_LABELS[c] for c in cats]

                fig = go.Figure(go.Bar(
                    x=cat_labels, y=cat_vals,
                    marker_color=["#2196F3" if v >= 0 else "#f44336" for v in cat_vals],
                ))
                fig.update_layout(
                    title="Marginal Value by Category",
                    height=300,
                    margin=dict(l=0, r=0, t=40, b=0),
                )
                st.plotly_chart(fig, use_container_width=True)

                # Show how heatmap would shift
                new_totals = get_my_team_totals()
                for c in cats:
                    new_totals[c] += full_row[c]
                new_pcts = {c: (new_totals[c] / league_avg[c] * 100) if league_avg[c] != 0 else 0 for c in ALL_CATS}
                old_pcts = {c: (totals[c] / league_avg[c] * 100) if league_avg[c] != 0 else 0 for c in ALL_CATS}

                delta_data = []
                for c in ALL_CATS:
                    delta_data.append({
                        "Category": CAT_LABELS[c],
                        "Current %": f"{old_pcts[c]:.0f}%",
                        "With Player %": f"{new_pcts[c]:.0f}%",
                        "Change": f"+{new_pcts[c] - old_pcts[c]:.0f}%" if new_pcts[c] >= old_pcts[c] else f"{new_pcts[c] - old_pcts[c]:.0f}%",
                    })
                st.dataframe(pd.DataFrame(delta_data), use_container_width=True, hide_index=True)

# === TAB 3: COMPARE PLAYERS ===
with tab3:
    st.header("Compare Players")

    taken_set = set(st.session_state.taken_ids)
    # Build available pool
    avail_hit = hit_df[~hit_df.apply(lambda r: (r["PlayerId"], "hitter") in taken_set, axis=1)]
    avail_pit = pit_df[~pit_df.apply(lambda r: (r["PlayerId"], "pitcher") in taken_set, axis=1)]

    all_avail = pd.concat([
        avail_hit[["Name", "PlayerId", "player_type"]],
        avail_pit[["Name", "PlayerId", "player_type"]],
    ], ignore_index=True)

    names = all_avail["Name"].tolist()
    if len(names) >= 2:
        col1, col2 = st.columns(2)
        with col1:
            p1_name = st.selectbox("Player 1", names, index=0, key="cmp1")
        with col2:
            p2_name = st.selectbox("Player 2", names, index=min(1, len(names) - 1), key="cmp2")

        def get_player_data(name):
            row_info = all_avail[all_avail["Name"] == name].iloc[0]
            ptype = row_info["player_type"]
            src = hit_df if ptype == "hitter" else pit_df
            full = src[src["PlayerId"] == row_info["PlayerId"]].iloc[0]
            return full, ptype

        p1_data, p1_type = get_player_data(p1_name)
        p2_data, p2_type = get_player_data(p2_name)

        # Use all categories for comparison (missing cats = 0)
        labels = [CAT_LABELS[c] for c in ALL_CATS]
        p1_vals = [p1_data[c] if c in p1_data.index else 0 for c in ALL_CATS]
        p2_vals = [p2_data[c] if c in p2_data.index else 0 for c in ALL_CATS]

        fig = go.Figure()
        fig.add_trace(go.Bar(name=p1_name, x=labels, y=p1_vals, marker_color="#2196F3"))
        fig.add_trace(go.Bar(name=p2_name, x=labels, y=p2_vals, marker_color="#FF9800"))
        fig.update_layout(barmode="group", height=400, margin=dict(l=0, r=0, t=40, b=0))
        st.plotly_chart(fig, use_container_width=True)

        # Delta table — how each would change team totals
        totals = get_my_team_totals()
        league_avg = get_league_avg()

        delta_rows = []
        for c in ALL_CATS:
            avg = league_avg[c]
            current_pct = (totals[c] / avg * 100) if avg else 0
            with_p1 = ((totals[c] + (p1_data[c] if c in p1_data.index else 0)) / avg * 100) if avg else 0
            with_p2 = ((totals[c] + (p2_data[c] if c in p2_data.index else 0)) / avg * 100) if avg else 0
            delta_rows.append({
                "Category": CAT_LABELS[c],
                "Current": f"{current_pct:.0f}%",
                f"+ {p1_name}": f"{with_p1:.0f}% ({with_p1 - current_pct:+.0f})",
                f"+ {p2_name}": f"{with_p2:.0f}% ({with_p2 - current_pct:+.0f})",
            })
        st.dataframe(pd.DataFrame(delta_rows), use_container_width=True, hide_index=True)
    else:
        st.info("Not enough available players to compare.")

# === TAB 4: DRAFT LOG ===
with tab4:
    st.header("Draft Log")

    if st.session_state.history:
        my_set = set(st.session_state.my_picks)
        log_rows = []
        for i, (action, pid, ptype) in enumerate(st.session_state.history, start=1):
            src = hit_df if ptype == "hitter" else pit_df
            row = src[src["PlayerId"] == pid]
            if row.empty:
                continue
            row = row.iloc[0]
            log_rows.append({
                "Pick": i,
                "Name": row["Name"],
                "Team": row["Team"],
                "POS": row["POS"],
                "Type": ptype.title(),
                "ADP": row["ADP"],
                "Dollars": round(row["Dollars"], 1),
                "Mine": "MY PICK" if action == "my" else "",
            })

        if log_rows:
            log_df = pd.DataFrame(log_rows)

            def highlight_my_picks(row):
                if row["Mine"] == "MY PICK":
                    return ["background-color: #d4edda; font-weight: bold"] * len(row)
                return [""] * len(row)

            styled = log_df.style.apply(highlight_my_picks, axis=1)
            st.dataframe(styled, use_container_width=True, hide_index=True)

            total = len(log_rows)
            mine = sum(1 for r in log_rows if r["Mine"] == "MY PICK")
            st.caption(f"{total} players drafted — {mine} mine, {total - mine} taken by others")
    else:
        st.info("No players drafted yet. Use the sidebar to search and draft players.")
