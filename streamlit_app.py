import os
import urllib.request
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

# ============================================================
# REEP FOOTBALL DATA LAB
# Complete replacement for streamlit_app.py
# ============================================================

st.set_page_config(
    page_title="Reep Football Data Lab",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---- Configuration ---------------------------------------------------------
DB_URL = (
    "https://github.com/vladojuve/reep-football-data-lab/"
    "releases/download/v1.0/reep-register.duckdb"
)
DB_PATH = Path("/tmp/reep-register.duckdb")
MIN_VALID_DB_SIZE = 250_000_000  # Reep database is approximately 300+ MB

# ---- Styling ---------------------------------------------------------------
st.markdown(
    """
    <style>
    .stApp { background: #08111f; color: #e8edf5; }
    [data-testid="stSidebar"] { background: #101b2c; }
    h1, h2, h3 { color: #f3f6fc !important; }
    [data-testid="stMetric"] {
        background: #132238;
        padding: 16px;
        border-radius: 12px;
        border: 1px solid #263b56;
    }
    [data-testid="stDataFrame"] {
        border: 1px solid #263b56;
        border-radius: 10px;
    }
    div[data-testid="stAlert"] { border-radius: 10px; }
    </style>
    """,
    unsafe_allow_html=True,
)


# ---- Database --------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def get_connection():
    """Download the database once per app instance and open it read-only."""
    if not DB_PATH.exists() or DB_PATH.stat().st_size < MIN_VALID_DB_SIZE:
        partial_path = Path(str(DB_PATH) + ".download")
        if partial_path.exists():
            partial_path.unlink()

        try:
            request = urllib.request.Request(
                DB_URL,
                headers={"User-Agent": "Reep-Football-Data-Lab"},
            )
            with urllib.request.urlopen(request, timeout=600) as response:
                total_size = int(response.headers.get("Content-Length", 0))
                downloaded = 0
                with open(partial_path, "wb") as output:
                    progress = st.progress(0, text="Downloading Reep database...")
                    while True:
                        chunk = response.read(1024 * 1024)
                        if not chunk:
                            break
                        output.write(chunk)
                        downloaded += len(chunk)
                        if total_size:
                            progress.progress(
                                min(downloaded / total_size, 1.0),
                                text=(
                                    "Downloading Reep database: "
                                    f"{downloaded / 1_000_000:.0f} / "
                                    f"{total_size / 1_000_000:.0f} MB"
                                ),
                            )
                    progress.empty()
            if partial_path.stat().st_size < MIN_VALID_DB_SIZE:
                raise RuntimeError(
                    "The downloaded database is smaller than expected."
                )
            partial_path.replace(DB_PATH)
        except Exception:
            if partial_path.exists():
                partial_path.unlink()
            raise

    return duckdb.connect(str(DB_PATH), read_only=True)


try:
    with st.spinner("Connecting to Reep Register database..."):
        con = get_connection()
except Exception as exc:
    st.error(f"Could not load the Reep database: {exc}")
    st.info(
        "Check that the GitHub release URL is public and that the "
        "database file is available in release v1.0."
    )
    st.stop()


# ---- Schema-safe helpers ---------------------------------------------------
@st.cache_data(show_spinner=False)
def list_tables():
    result = con.execute("SHOW TABLES").fetchdf()
    return sorted(result["name"].astype(str).tolist())


def quote_identifier(identifier):
    """Quote a table/column identifier after validating it against schema data."""
    return '"' + str(identifier).replace('"', '""') + '"'


def table_exists(table_name):
    return table_name in list_tables()


@st.cache_data(show_spinner=False)
def get_columns(table_name):
    if table_name not in list_tables():
        return []
    query = f"DESCRIBE {quote_identifier(table_name)}"
    result = con.execute(query).fetchdf()
    return result["column_name"].astype(str).tolist()


@st.cache_data(show_spinner=False)
def get_row_count(table_name):
    if table_name not in list_tables():
        return 0
    return int(
        con.execute(
            f"SELECT COUNT(*) FROM {quote_identifier(table_name)}"
        ).fetchone()[0]
    )


def safe_df(query, params=None):
    try:
        return con.execute(query, params or []).fetchdf()
    except Exception:
        return pd.DataFrame()


def find_column(columns, candidates):
    lookup = {str(col).lower(): col for col in columns}
    for candidate in candidates:
        if candidate.lower() in lookup:
            return lookup[candidate.lower()]
    return None


def entity_table():
    # The published Reep database uses the entities table.
    return "entities" if table_exists("entities") else None


def bridge_table():
    return "bridges" if table_exists("bridges") else None


TABLES = list_tables()
ENTITIES = entity_table()
BRIDGES = bridge_table()

if not TABLES:
    st.error("No tables were found in the Reep database.")
    st.stop()


# ---- Sidebar navigation ---------------------------------------------------
st.sidebar.title("⚽ Reep Data Lab")
st.sidebar.caption("Football Identity & Data Explorer")
page = st.sidebar.radio(
    "Navigation",
    [
        "Dashboard",
        "Global Search",
        "Player Explorer",
        "Provider Coverage",
        "Database Explorer",
    ],
)
st.sidebar.divider()
st.sidebar.caption("Source: Reep Register database")
st.sidebar.caption(f"Tables detected: {len(TABLES)}")


# ---- Dashboard -------------------------------------------------------------
if page == "Dashboard":
    st.title("⚽ Reep Football Data Lab")
    st.caption(
        "Explore football identities and their connections across data providers."
    )

    counts = {}
    count_cols = st.columns(min(len(TABLES), 4))
    for index, table in enumerate(TABLES):
        try:
            counts[table] = get_row_count(table)
        except Exception:
            counts[table] = None
        with count_cols[index % len(count_cols)]:
            value = counts[table]
            st.metric(
                f"{table} rows",
                f"{value:,}" if value is not None else "Unavailable",
            )

    total_rows = sum(v for v in counts.values() if v is not None)
    st.divider()
    k1, k2, k3 = st.columns(3)
    k1.metric("Database tables", f"{len(TABLES):,}")
    k2.metric("Total rows across tables", f"{total_rows:,}")
    k3.metric(
        "Database file",
        f"{DB_PATH.stat().st_size / 1_000_000:.0f} MB"
        if DB_PATH.exists()
        else "Loaded",
    )

    if ENTITIES:
        entity_cols = get_columns(ENTITIES)
        type_col = find_column(entity_cols, ["entity_type", "type"])
        name_col = find_column(
            entity_cols, ["canonical_name", "name", "display_name"]
        )
        id_col = find_column(entity_cols, ["reep_id", "id"])

        st.subheader("Entity overview")
        if type_col:
            type_data = safe_df(
                f"""
                SELECT CAST({quote_identifier(type_col)} AS VARCHAR) AS entity_type,
                       COUNT(*) AS records
                FROM {quote_identifier(ENTITIES)}
                GROUP BY 1
                ORDER BY records DESC
                """
            )
            if not type_data.empty:
                left, right = st.columns([1, 1])
                with left:
                    st.dataframe(type_data, width="stretch", hide_index=True)
                with right:
                    fig = px.pie(
                        type_data,
                        names="entity_type",
                        values="records",
                        hole=0.48,
                        title="Entities by type",
                    )
                    fig.update_layout(
                        template="plotly_dark",
                        paper_bgcolor="#08111f",
                        plot_bgcolor="#08111f",
                    )
                    st.plotly_chart(fig, width="stretch")

        if name_col and id_col:
            st.subheader("Recently indexed entity sample")
            sample = safe_df(
                f"""
                SELECT {quote_identifier(id_col)} AS reep_id,
                       {quote_identifier(name_col)} AS canonical_name
                       {',' + quote_identifier(type_col) + ' AS entity_type' if type_col else ''}
                FROM {quote_identifier(ENTITIES)}
                LIMIT 12
                """
            )
            st.dataframe(sample, width="stretch", hide_index=True)

    if BRIDGES:
        bridge_cols = get_columns(BRIDGES)
        provider_col = find_column(bridge_cols, ["provider", "source"])
        namespace_col = find_column(bridge_cols, ["namespace"])
        if provider_col:
            st.subheader("Provider connections")
            provider_data = safe_df(
                f"""
                SELECT CAST({quote_identifier(provider_col)} AS VARCHAR) AS provider,
                       COUNT(*) AS connections
                FROM {quote_identifier(BRIDGES)}
                GROUP BY 1
                ORDER BY connections DESC
                LIMIT 25
                """
            )
            if not provider_data.empty:
                fig = px.bar(
                    provider_data,
                    x="connections",
                    y="provider",
                    orientation="h",
                    text="connections",
                    title="Connections by provider (top 25)",
                )
                fig.update_layout(
                    template="plotly_dark",
                    paper_bgcolor="#08111f",
                    plot_bgcolor="#08111f",
                    yaxis={"categoryorder": "total ascending"},
                )
                st.plotly_chart(fig, width="stretch")

        if namespace_col:
            ns_data = safe_df(
                f"""
                SELECT CAST({quote_identifier(namespace_col)} AS VARCHAR) AS namespace,
                       COUNT(*) AS connections
                FROM {quote_identifier(BRIDGES)}
                GROUP BY 1
                ORDER BY connections DESC
                LIMIT 30
                """
            )
            if not ns_data.empty:
                st.subheader("Connections by namespace")
                st.dataframe(ns_data, width="stretch", hide_index=True)


# ---- Global Search ---------------------------------------------------------
elif page == "Global Search":
    st.title("🔎 Global Search")
    st.caption("Search names and identifiers across Reep entities and provider links.")

    search_text = st.text_input(
        "Search term",
        placeholder="Enter a player, team, competition, Reep ID or external ID...",
    )
    if search_text:
        if ENTITIES:
            cols = get_columns(ENTITIES)
            name_col = find_column(
                cols, ["canonical_name", "name", "display_name"]
            )
            id_col = find_column(cols, ["reep_id", "id"])
            type_col = find_column(cols, ["entity_type", "type"])

            if name_col:
                entity_query = f"""
                    SELECT *
                    FROM {quote_identifier(ENTITIES)}
                    WHERE CAST({quote_identifier(name_col)} AS VARCHAR) ILIKE ?
                """
                entity_results = safe_df(
                    entity_query + " LIMIT 100", [f"%{search_text}%"]
                )
                st.subheader(f"Entity matches ({len(entity_results)})")
                if not entity_results.empty:
                    st.dataframe(
                        entity_results, width="stretch", hide_index=True
                    )
                else:
                    st.info("No matching entity names found.")

        if BRIDGES:
            cols = get_columns(BRIDGES)
            searchable = [
                c
                for c in [
                    find_column(cols, ["reep_id"]),
                    find_column(cols, ["provider"]),
                    find_column(cols, ["namespace"]),
                    find_column(cols, ["external_id"]),
                    find_column(cols, ["entity_type"]),
                ]
                if c
            ]
            if searchable:
                clauses = [
                    f"CAST({quote_identifier(col)} AS VARCHAR) ILIKE ?"
                    for col in searchable
                ]
                params = [f"%{search_text}%"] * len(clauses)
                link_results = safe_df(
                    f"""
                    SELECT *
                    FROM {quote_identifier(BRIDGES)}
                    WHERE {" OR ".join(clauses)}
                    LIMIT 200
                    """,
                    params,
                )
                st.subheader(f"Provider-link matches ({len(link_results)})")
                if not link_results.empty:
                    st.dataframe(link_results, width="stretch", hide_index=True)
                else:
                    st.info("No matching provider links found.")


# ---- Player Explorer -------------------------------------------------------
elif page == "Player Explorer":
    st.title("👤 Player Explorer")
    st.caption(
        "Search player identities and inspect their connections to external providers."
    )

    if not ENTITIES:
        st.error("The database does not contain an entities table.")
        st.stop()

    ecols = get_columns(ENTITIES)
    entity_type_col = find_column(ecols, ["entity_type", "type"])
    name_col = find_column(ecols, ["canonical_name", "name", "display_name"])
    reep_id_col = find_column(ecols, ["reep_id", "id"])

    if not entity_type_col or not name_col or not reep_id_col:
        st.error(
            "The entities table is missing one or more required columns: "
            "reep_id, entity_type, canonical_name."
        )
        st.write("Detected columns:", ecols)
        st.stop()

    # IMPORTANT: player records live in entities, not in a table named player.
    player_sql = f"""
        SELECT *
        FROM {quote_identifier(ENTITIES)}
        WHERE LOWER(CAST({quote_identifier(entity_type_col)} AS VARCHAR)) = 'player'
    """
    player_search = st.text_input(
        "Search player",
        placeholder="Enter player name, e.g. Dušan Vlahović...",
    )

    if player_search:
        players = safe_df(
            player_sql
            + f"""
              AND CAST({quote_identifier(name_col)} AS VARCHAR) ILIKE ?
              ORDER BY {quote_identifier(name_col)}
              LIMIT 200
            """,
            [f"%{player_search}%"],
        )
    else:
        players = pd.DataFrame()

    if player_search:
        st.write(f"Found **{len(players):,}** matching player record(s).")
        if not players.empty:
            display_cols = [
                c
                for c in [reep_id_col, name_col, entity_type_col]
                if c in players.columns
            ]
            st.dataframe(
                players[display_cols],
                width="stretch",
                hide_index=True,
            )

            # Select by Reep ID, not by player name, so duplicate names remain distinct.
            choices = players[reep_id_col].astype(str).tolist()
            labels = {
                str(row[reep_id_col]): (
                    f"{row[name_col]}  ·  {row[reep_id_col]}"
                )
                for _, row in players.iterrows()
            }
            selected_id = st.selectbox(
                "Select player record",
                choices,
                format_func=lambda value: labels.get(str(value), str(value)),
            )

            selected_player = players[
                players[reep_id_col].astype(str) == str(selected_id)
            ].iloc[0]

            st.divider()
            st.header(str(selected_player[name_col]))
            st.code(str(selected_id), language=None)

            info_cols = st.columns(3)
            info_cols[0].metric("Entity type", "Player")
            info_cols[1].metric("Reep ID", str(selected_id))
            info_cols[2].metric("Matching records", f"{len(players):,}")

            st.subheader("Player identity record")
            st.dataframe(
                pd.DataFrame([selected_player]),
                width="stretch",
                hide_index=True,
            )

            if BRIDGES:
                bcols = get_columns(BRIDGES)
                bridge_reep_col = find_column(bcols, ["reep_id"])
                if bridge_reep_col:
                    connections = safe_df(
                        f"""
                        SELECT *
                        FROM {quote_identifier(BRIDGES)}
                        WHERE CAST({quote_identifier(bridge_reep_col)} AS VARCHAR) = ?
                        ORDER BY provider, namespace
                        """,
                        [str(selected_id)],
                    )
                    st.subheader("Provider Connections")
                    if not connections.empty:
                        provider_col = find_column(
                            connections.columns, ["provider"]
                        )
                        external_col = find_column(
                            connections.columns, ["external_id"]
                        )
                        namespace_col = find_column(
                            connections.columns, ["namespace"]
                        )
                        metric_cols = st.columns(3)
                        metric_cols[0].metric(
                            "Provider connections", f"{len(connections):,}"
                        )
                        metric_cols[1].metric(
                            "Unique providers",
                            f"{connections[provider_col].nunique():,}"
                            if provider_col
                            else "—",
                        )
                        metric_cols[2].metric(
                            "External IDs",
                            f"{connections[external_col].nunique():,}"
                            if external_col
                            else "—",
                        )
                        st.dataframe(
                            connections,
                            width="stretch",
                            hide_index=True,
                        )
                        st.download_button(
                            "Download provider connections CSV",
                            data=connections.to_csv(index=False).encode("utf-8"),
                            file_name=f"player_{selected_id}_providers.csv",
                            mime="text/csv",
                        )

                        if provider_col:
                            distribution = (
                                connections.groupby(provider_col)
                                .size()
                                .reset_index(name="connections")
                                .sort_values("connections", ascending=True)
                            )
                            fig = px.bar(
                                distribution,
                                x="connections",
                                y=provider_col,
                                orientation="h",
                                text="connections",
                                title="Provider distribution",
                            )
                            fig.update_layout(
                                template="plotly_dark",
                                paper_bgcolor="#08111f",
                                plot_bgcolor="#08111f",
                            )
                            st.plotly_chart(fig, width="stretch")
                    else:
                        st.warning(
                            "No provider connections were found for this Reep ID."
                        )
                else:
                    st.warning("The bridges table has no reep_id column.")
            else:
                st.warning("The database does not contain a bridges table.")
        else:
            st.warning(
                "No players found. Try the spelling without diacritics, "
                "for example 'Dusan Vlahovic'."
            )
    else:
        st.info("Enter a player name to begin. For example: Dušan Vlahović.")


# ---- Provider Coverage -----------------------------------------------------
elif page == "Provider Coverage":
    st.title("🌐 Provider Coverage")
    st.caption("Analyze how Reep identities are connected to external data providers.")

    if not BRIDGES:
        st.error("The database does not contain a bridges table.")
        st.stop()

    bcols = get_columns(BRIDGES)
    provider_col = find_column(bcols, ["provider", "source"])
    namespace_col = find_column(bcols, ["namespace"])
    type_col = find_column(bcols, ["entity_type"])
    reep_col = find_column(bcols, ["reep_id"])
    external_col = find_column(bcols, ["external_id"])

    if not provider_col:
        st.error("No provider column was found in the bridges table.")
        st.write("Detected columns:", bcols)
        st.stop()

    total = get_row_count(BRIDGES)
    st.metric("Total provider connections", f"{total:,}")

    provider_summary = safe_df(
        f"""
        SELECT CAST({quote_identifier(provider_col)} AS VARCHAR) AS provider,
               COUNT(*) AS connections,
               COUNT(DISTINCT {quote_identifier(reep_col)}) AS reep_entities
        FROM {quote_identifier(BRIDGES)}
        GROUP BY 1
        ORDER BY connections DESC
        """
        if reep_col
        else f"""
        SELECT CAST({quote_identifier(provider_col)} AS VARCHAR) AS provider,
               COUNT(*) AS connections
        FROM {quote_identifier(BRIDGES)}
        GROUP BY 1
        ORDER BY connections DESC
        """
    )

    if not provider_summary.empty:
        st.subheader("Connections by provider")
        st.dataframe(
            provider_summary, width="stretch", hide_index=True
        )
        fig = px.bar(
            provider_summary.sort_values("connections", ascending=True),
            x="connections",
            y="provider",
            orientation="h",
            text="connections",
            title="Provider connection volume",
        )
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#08111f",
            plot_bgcolor="#08111f",
        )
        st.plotly_chart(fig, width="stretch")

        chosen_provider = st.selectbox(
            "Filter by provider",
            ["All providers"] + provider_summary["provider"].astype(str).tolist(),
        )
        if chosen_provider == "All providers":
            filtered = safe_df(
                f"SELECT * FROM {quote_identifier(BRIDGES)} LIMIT 1000"
            )
        else:
            filtered = safe_df(
                f"""
                SELECT *
                FROM {quote_identifier(BRIDGES)}
                WHERE CAST({quote_identifier(provider_col)} AS VARCHAR) = ?
                LIMIT 1000
                """,
                [chosen_provider],
            )
        st.subheader("Connection records")
        st.caption("Showing up to 1,000 records for the selected provider.")
        st.dataframe(filtered, width="stretch", hide_index=True)

    if namespace_col:
        namespace_summary = safe_df(
            f"""
            SELECT CAST({quote_identifier(namespace_col)} AS VARCHAR) AS namespace,
                   COUNT(*) AS connections
            FROM {quote_identifier(BRIDGES)}
            GROUP BY 1
            ORDER BY connections DESC
            """
        )
        st.subheader("Coverage by namespace")
        st.dataframe(
            namespace_summary, width="stretch", hide_index=True
        )

    if type_col:
        type_summary = safe_df(
            f"""
            SELECT CAST({quote_identifier(type_col)} AS VARCHAR) AS entity_type,
                   COUNT(*) AS connections
            FROM {quote_identifier(BRIDGES)}
            GROUP BY 1
            ORDER BY connections DESC
            """
        )
        st.subheader("Coverage by entity type")
        st.dataframe(type_summary, width="stretch", hide_index=True)

    if reep_col and external_col:
        st.subheader("Linking quality overview")
        quality = safe_df(
            f"""
            SELECT
                COUNT(*) AS total_rows,
                COUNT(DISTINCT {quote_identifier(reep_col)}) AS unique_reep_ids,
                COUNT(DISTINCT {quote_identifier(external_col)}) AS unique_external_ids,
                SUM(CASE WHEN {quote_identifier(reep_col)} IS NULL THEN 1 ELSE 0 END)
                    AS missing_reep_ids,
                SUM(CASE WHEN {quote_identifier(external_col)} IS NULL THEN 1 ELSE 0 END)
                    AS missing_external_ids
            FROM {quote_identifier(BRIDGES)}
            """
        )
        st.dataframe(quality, width="stretch", hide_index=True)


# ---- Database Explorer -----------------------------------------------------
elif page == "Database Explorer":
    st.title("🗄️ Database Explorer")
    st.caption("Inspect table schemas, row counts and sample data from Reep Register.")

    selected_table = st.selectbox("Select table", TABLES)
    columns = get_columns(selected_table)
    row_count = get_row_count(selected_table)

    st.subheader(f"Schema: {selected_table}")
    schema = safe_df(f"DESCRIBE {quote_identifier(selected_table)}")
    st.dataframe(schema, width="stretch", hide_index=True)

    st.metric("Rows", f"{row_count:,}")

    sample_size = st.slider(
        "Sample rows",
        min_value=5,
        max_value=100,
        value=20,
        step=5,
    )
    st.subheader("Sample data")
    preview = safe_df(
        f"SELECT * FROM {quote_identifier(selected_table)} LIMIT {sample_size}"
    )
    st.dataframe(preview, width="stretch", hide_index=True)

    st.download_button(
        "Download sample as CSV",
        data=preview.to_csv(index=False).encode("utf-8"),
        file_name=f"{selected_table}_sample.csv",
        mime="text/csv",
    )


# ---- Footer ----------------------------------------------------------------
st.divider()
st.caption(
    "Reep Football Data Lab  |  Connected to Reep Register database  |  "
    "Identity mapping and provider-link exploration"
)
