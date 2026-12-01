
import os
import urllib.request
import duckdb
import pandas as pd
import streamlit as st
import plotly.express as px

st.set_page_config(
    page_title="Reep Football Data Lab",
    page_icon="⚽",
    layout="wide"
)

DB_PATH = "/tmp/reep-register.duckdb"
DB_URL = "https://github.com/vladojuve/reep-football-data-lab/releases/download/v1.0/reep-register.duckdb"

st.markdown("""
<style>
.stApp { background-color: #08111f; color: #e8edf5; }
[data-testid="stSidebar"] { background-color: #101b2c; }
h1,h2,h3 { color: #e8edf5 !important; }
[data-testid="stMetric"] {
    background: #132238;
    padding: 18px;
    border-radius: 12px;
    border: 1px solid #263b56;
}
</style>
""", unsafe_allow_html=True)

@st.cache_resource
def load_database():
    if not os.path.exists(DB_PATH):
        with st.spinner("Downloading Reep Register database..."):
            urllib.request.urlretrieve(DB_URL, DB_PATH)
    return duckdb.connect(DB_PATH, read_only=True)

try:
    con = load_database()
except Exception as e:
    st.error(f"Database loading error: {e}")
    st.stop()

def get_tables():
    return con.execute("SHOW TABLES").df()["name"].tolist()

def get_columns(table):
    return con.execute(f"DESCRIBE {table}").df()["column_name"].tolist()

def table_exists(table):
    return table in get_tables()

def safe_df(query, params=None):
    try:
        return con.execute(query, params or []).df()
    except Exception:
        return pd.DataFrame()

tables = get_tables()

# SIDEBAR
st.sidebar.title("⚽ Reep Data Lab")
st.sidebar.caption("Football Identity & Data Explorer")

page = st.sidebar.radio(
    "Navigation",
    [
        "Dashboard",
        "Global Search",
        "Player Explorer",
        "Provider Coverage",
        "Database Explorer"
    ]
)

st.sidebar.divider()
st.sidebar.caption("Reep Register Database")
st.sidebar.caption("Identity linking & provider mapping")

# DASHBOARD
if page == "Dashboard":
    st.title("⚽ Reep Football Data Lab")
    st.caption("Explore football identities, providers and database connections.")

    st.success("Database connected successfully")

    if table_exists("entities"):
        entities = safe_df("SELECT * FROM entities")
        entity_count = len(entities)

        if "entity_type" in entities.columns:
            entity_types = entities["entity_type"].value_counts()
        else:
            entity_types = pd.Series(dtype=int)

        if "canonical_name" in entities.columns:
            named_entities = entities["canonical_name"].notna().sum()
        else:
            named_entities = entity_count
    else:
        entity_count = 0
        entity_types = pd.Series(dtype=int)
        named_entities = 0

    if table_exists("bridges"):
        bridges = safe_df("SELECT * FROM bridges")
        bridge_count = len(bridges)
        if "provider" in bridges.columns:
            provider_count = bridges["provider"].nunique()
        else:
            provider_count = 0
    else:
        bridge_count = 0
        provider_count = 0

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Entities", f"{entity_count:,}")
    c2.metric("Provider Connections", f"{bridge_count:,}")
    c3.metric("Providers", f"{provider_count:,}")
    c4.metric("Named Entities", f"{named_entities:,}")

    st.subheader("Entity Distribution")

    if not entity_types.empty:
        chart_df = entity_types.reset_index()
        chart_df.columns = ["Entity Type", "Count"]

        fig = px.bar(
            chart_df,
            x="Entity Type",
            y="Count",
            color="Entity Type",
            template="plotly_dark",
            title="Entities by Type"
        )
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("Database Tables")

    table_info = []
    for t in tables:
        try:
            count = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            table_info.append({"Table": t, "Rows": count})
        except Exception:
            pass

    if table_info:
        st.dataframe(
            pd.DataFrame(table_info),
            use_container_width=True,
            hide_index=True
        )

# GLOBAL SEARCH
elif page == "Global Search":
    st.title("🔎 Global Search")
    st.caption("Search names, IDs and records across the database.")

    search = st.text_input("Search player, team, ID or name")

    limit = st.slider("Maximum results", 10, 200, 50)

    if search:
        results = []

        for table in tables:
            try:
                cols = get_columns(table)
                text_cols = cols

                if not text_cols:
                    continue

                conditions = []
                params = []

                for col in text_cols:
                    conditions.append(f"CAST({col} AS VARCHAR) ILIKE ?")
                    params.append(f"%{search}%")

                query = f"""
                    SELECT *
                    FROM {table}
                    WHERE {" OR ".join(conditions)}
                    LIMIT {limit}
                """

                df = safe_df(query, params)

                if not df.empty:
                    results.append((table, df))

            except Exception:
                continue

        if results:
            st.success(f"Found results in {len(results)} tables")

            for table, df in results:
                with st.expander(f"{table} — {len(df)} results", expanded=True):
                    st.dataframe(df, use_container_width=True)
                    st.download_button(
                        f"Download {table} CSV",
                        df.to_csv(index=False),
                        file_name=f"{table}_search.csv",
                        mime="text/csv"
                    )
        else:
            st.warning("No results found.")

# PLAYER EXPLORER
elif page == "Player Explorer":
    st.title("👤 Player Explorer")
    st.caption("Search player identities and inspect their provider connections.")

    if not table_exists("entities"):
        st.error("Entities table was not found.")
        st.stop()

    entities = safe_df("SELECT * FROM entities")

    if "entity_type" not in entities.columns:
        st.error("The entity_type column was not found.")
        st.stop()

    players = entities[entities["entity_type"].astype(str).str.lower() == "player"]

    search = st.text_input("Search player", placeholder="Enter player name...")

    if search:
        if "canonical_name" in players.columns:
            players = players[
                players["canonical_name"].astype(str).str.contains(
                    search, case=False, na=False
                )
            ]

        st.write(f"Found {len(players)} players")

    if not players.empty:
        display_cols = [
            c for c in ["reeep_id", "reep_id", "canonical_name", "entity_type"]
            if c in players.columns
        ]

        if not display_cols:
            display_cols = players.columns.tolist()

        st.dataframe(
            players[display_cols],
            use_container_width=True,
            hide_index=True
        )

        if "reeep_id" in players.columns:
            id_col = "reeep_id"
        else:
            id_col = "reep_id"

        if id_col in players.columns:
            selected_id = st.selectbox(
                "Select player",
                players[id_col].tolist(),
                format_func=lambda x: (
                    players.loc[players[id_col] == x, "canonical_name"].iloc[0]
                    if "canonical_name" in players.columns
                    else str(x)
                )
            )

            selected = safe_df(
                "SELECT * FROM entities WHERE reep_id = ?",
                [selected_id]
            )

            st.subheader("Player Identity")
            st.dataframe(selected, use_container_width=True)

            if table_exists("bridges"):
                bridge_cols = get_columns("bridges")

                if "reeep_id" in bridge_cols:
                    bridge_id = "reeep_id"
                else:
                    bridge_id = "reep_id"

                if bridge_id in bridge_cols:
                    connections = safe_df(
                        f"SELECT * FROM bridges WHERE {bridge_id} = ?",
                        [selected_id]
                    )

                    st.subheader("Provider Connections")
                    st.metric("Connections", len(connections))

                    if not connections.empty:
                        st.dataframe(
                            connections,
                            use_container_width=True,
                            hide_index=True
                        )

                        st.download_button(
                            "Download provider connections CSV",
                            connections.to_csv(index=False),
                            file_name="player_provider_connections.csv",
                            mime="text/csv"
                        )

# PROVIDER COVERAGE
elif page == "Provider Coverage":
    st.title("🌐 Provider Coverage")
    st.caption("Analyze the distribution of external data providers.")

    if table_exists("bridges"):
        bridges = safe_df("SELECT * FROM bridges")

        st.metric("Total Connections", f"{len(bridges):,}")

        if "provider" in bridges.columns:
            summary = (
                bridges.groupby("provider")
                .size()
                .reset_index(name="Connections")
                .sort_values("Connections", ascending=False)
            )

            st.dataframe(summary, use_container_width=True, hide_index=True)

            fig = px.bar(
                summary,
                x="Connections",
                y="provider",
                orientation="h",
                color="Connections",
                template="plotly_dark",
                title="Provider Connections"
            )

            st.plotly_chart(fig, use_container_width=True)

            st.subheader("Provider Filter")
            selected_provider = st.selectbox(
                "Select provider",
                summary["provider"].tolist()
            )

            filtered = bridges[
                bridges["provider"] == selected_provider
            ]

            st.dataframe(filtered, use_container_width=True)

            st.download_button(
                "Download provider CSV",
                filtered.to_csv(index=False),
                file_name=f"{selected_provider}_connections.csv",
                mime="text/csv"
            )
        else:
            st.warning("Provider column was not found in bridges table.")
    else:
        st.error("Bridges table was not found.")

# DATABASE EXPLORER
elif page == "Database Explorer":
    st.title("🗄️ Database Explorer")
    st.caption("Explore the structure and contents of the database.")

    st.subheader("Available Tables")

    table_info = []

    for table in tables:
        try:
            count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            table_info.append({
                "Table": table,
                "Rows": count
            })
        except Exception:
            table_info.append({
                "Table": table,
                "Rows": "Unknown"
            })

    st.dataframe(
        pd.DataFrame(table_info),
        use_container_width=True,
        hide_index=True
    )

    selected_table = st.selectbox("Select table", tables)

    if selected_table:
        st.subheader(f"Structure: {selected_table}")

        columns = get_columns(selected_table)

        st.dataframe(
            pd.DataFrame({"Column": columns}),
            use_container_width=True,
            hide_index=True
        )

        st.subheader("Table Preview")

        limit = st.slider("Preview rows", 10, 500, 50)

        preview = safe_df(
            f"SELECT * FROM {selected_table} LIMIT {limit}"
        )

        st.dataframe(preview, use_container_width=True)

        st.download_button(
            f"Download {selected_table} CSV",
            preview.to_csv(index=False),
            file_name=f"{selected_table}_preview.csv",
            mime="text/csv"
        )

st.divider()
st.caption("Reep Football Data Lab • Powered by Reep Register")
