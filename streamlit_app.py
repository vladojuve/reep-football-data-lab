import os
import urllib.request
from urllib.parse import quote_plus

import streamlit as st
import pandas as pd
import plotly.express as px
import duckdb

# ==========================================
# PAGE CONFIG
# ==========================================
st.set_page_config(
    page_title="Reep Football Data Lab",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ==========================================
# DESIGN
# ==========================================
st.markdown("""
<style>
.stApp { background: #0b1120; color: #e8edf5; }
[data-testid="stSidebar"] { background: #111827; border-right: 1px solid #263244; }
h1, h2, h3 { color: #f8fafc !important; }
div[data-testid="stMetric"] { background: #111827; border: 1px solid #263244; padding: 15px; border-radius: 12px; }
</style>
""", unsafe_allow_html=True)

# ==========================================
# DATABASE DOWNLOAD
# ==========================================
DB_URL = (
    "https://github.com/vladojuve/"
    "reep-football-data-lab/releases/download/"
    "v1.0/reep-register.duckdb"
)
DB_PATH = "/tmp/reep-register.duckdb"


def download_database():
    expected_size = 300_000_000

    if os.path.exists(DB_PATH) and os.path.getsize(DB_PATH) > expected_size:
        return True

    st.info("First launch: downloading the Reep database. This may take several minutes.")
    temporary_path = DB_PATH + ".download"

    try:
        request = urllib.request.Request(
            DB_URL,
            headers={"User-Agent": "Reep-Football-Data-Lab"},
        )

        with urllib.request.urlopen(request, timeout=300) as response:
            total = int(response.headers.get("Content-Length", 0))
            downloaded = 0
            progress = st.progress(0)
            status = st.empty()

            with open(temporary_path, "wb") as file:
                while True:
                    chunk = response.read(1024 * 1024)

                    if not chunk:
                        break

                    file.write(chunk)
                    downloaded += len(chunk)

                    if total > 0:
                        progress.progress(min(downloaded / total, 1.0))

                    status.text(
                        f"Downloaded {downloaded / 1024 / 1024:.1f} MB"
                    )

        os.replace(temporary_path, DB_PATH)
        status.success("Database downloaded successfully!")
        return True

    except Exception as error:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)

        st.error(f"Database download failed: {error}")
        return False


# ==========================================
# DATABASE CONNECTION / HELPERS
# ==========================================
@st.cache_resource
def connect_database(path):
    connection = duckdb.connect(database=":memory:")
    connection.execute(f"ATTACH '{path}' AS reep (READ_ONLY)")
    return connection


def get_columns(connection, table):
    try:
        result = connection.execute(
            f"DESCRIBE reep.main.{table}"
        ).fetchall()

        return [row[0] for row in result]

    except Exception:
        return []


def table_exists(connection, table):
    try:
        connection.execute(
            f"SELECT * FROM reep.main.{table} LIMIT 1"
        )
        return True

    except Exception:
        return False


# ==========================================
# START APPLICATION
# ==========================================
st.sidebar.title("⚽ Reep Football Data Lab")
st.sidebar.caption("Football Data Intelligence Platform")
st.sidebar.divider()

if not download_database():
    st.stop()

try:
    con = connect_database(DB_PATH)

    entity_columns = get_columns(con, "entities")
    bridge_columns = get_columns(con, "bridges")
    alias_columns = get_columns(con, "provider_aliases")

except Exception as error:
    st.error(f"Database connection error: {error}")
    st.stop()


# ==========================================
# DATABASE COUNTS
# ==========================================
entity_count = con.execute(
    "SELECT COUNT(*) FROM reep.main.entities"
).fetchone()[0]

bridge_count = con.execute(
    "SELECT COUNT(*) FROM reep.main.bridges"
).fetchone()[0]

alias_count = 0

if table_exists(con, "provider_aliases"):
    alias_count = con.execute(
        "SELECT COUNT(*) FROM reep.main.provider_aliases"
    ).fetchone()[0]

entity_types = con.execute("""
    SELECT entity_type, COUNT(*) AS records
    FROM reep.main.entities
    GROUP BY entity_type
    ORDER BY records DESC
""").fetchdf()


# ==========================================
# NAVIGATION
# ==========================================
page = st.sidebar.radio(
    "NAVIGATION",
    [
        "Overview",
        "Provider Coverage",
        "Entity Explorer",
        "Player Explorer",
        "Database Structure",
    ],
)

st.sidebar.divider()
st.sidebar.success("LIVE DATABASE CONNECTED")
st.sidebar.caption("Source: Reep Register v1.0")


# ==========================================
# HEADER
# ==========================================
st.title("⚽ Reep Football Data Lab")

st.markdown(
    "Football data intelligence | Identity mapping | Provider coverage"
)

st.divider()


# ==========================================
# OVERVIEW
# ==========================================
if page == "Overview":

    st.header("Dashboard Overview")

    c1, c2, c3 = st.columns(3)

    c1.metric("Entities", f"{entity_count:,}")
    c2.metric("Provider Connections", f"{bridge_count:,}")
    c3.metric("Provider Aliases", f"{alias_count:,}")

    st.divider()

    left, right = st.columns(2)

    with left:

        st.subheader("Entity Distribution")

        fig = px.bar(
            entity_types,
            x="entity_type",
            y="records",
            color="records",
            template="plotly_dark",
            color_continuous_scale="Blues",
        )

        fig.update_layout(
            paper_bgcolor="#0b1120",
            plot_bgcolor="#0b1120",
            font_color="#e8edf5",
            xaxis_title="Entity Type",
            yaxis_title="Records",
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

    with right:

        st.subheader("Entity Type Breakdown")

        fig = px.pie(
            entity_types,
            names="entity_type",
            values="records",
            hole=0.55,
            template="plotly_dark",
        )

        fig.update_layout(
            paper_bgcolor="#0b1120",
            font_color="#e8edf5",
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

    st.subheader("Entity Records")

    st.dataframe(
        entity_types,
        use_container_width=True,
        hide_index=True,
    )


# ==========================================
# PROVIDER COVERAGE
# ==========================================
elif page == "Provider Coverage":

    st.header("Provider Coverage Analysis")

    if "provider" not in bridge_columns:

        st.warning(
            "The provider column was not found in the bridges table."
        )

    else:

        select_parts = [
            "provider",
            "COUNT(*) AS connections",
        ]

        if "external_id" in bridge_columns:
            select_parts.append(
                "COUNT(DISTINCT external_id) AS unique_external_ids"
            )

        if "entity_type" in bridge_columns:
            select_parts.append("entity_type")

        provider_sql = (
            "SELECT "
            + ", ".join(select_parts)
            + " FROM reep.main.bridges GROUP BY provider"
        )

        if "entity_type" in bridge_columns:
            provider_sql += ", entity_type"

        provider_sql += " ORDER BY connections DESC"

        coverage = con.execute(
            provider_sql
        ).fetchdf()

        st.subheader("Provider Connections")

        if "entity_type" in coverage.columns:

            fig = px.bar(
                coverage,
                x="provider",
                y="connections",
                color="entity_type",
                barmode="group",
                template="plotly_dark",
            )

        else:

            fig = px.bar(
                coverage,
                x="provider",
                y="connections",
                template="plotly_dark",
            )

        fig.update_layout(
            paper_bgcolor="#0b1120",
            plot_bgcolor="#0b1120",
            font_color="#e8edf5",
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

        st.subheader("Provider Data Table")

        st.dataframe(
            coverage,
            use_container_width=True,
            hide_index=True,
        )

        st.download_button(
            "Download Provider Coverage CSV",
            data=coverage.to_csv(
                index=False
            ).encode("utf-8"),
            file_name="provider_coverage.csv",
            mime="text/csv",
        )


# ==========================================
# ENTITY EXPLORER
# ==========================================
elif page == "Entity Explorer":

    st.header("Entity Explorer")

    entity_type_list = (
        entity_types["entity_type"].tolist()
    )

    selected_type = st.selectbox(
        "Select entity type",
        entity_type_list,
    )

    limit = st.selectbox(
        "Number of results",
        [50, 100, 250, 500, 1000],
    )

    results = con.execute(
        """
        SELECT *
        FROM reep.main.entities
        WHERE entity_type = ?
        LIMIT ?
        """,
        [selected_type, limit],
    ).fetchdf()

    st.write(
        f"Showing {len(results):,} records for: {selected_type}"
    )

    st.dataframe(
        results,
        use_container_width=True,
        hide_index=True,
    )

    st.download_button(
        "Download Entity Data CSV",
        data=results.to_csv(
            index=False
        ).encode("utf-8"),
        file_name=f"{selected_type}_entities.csv",
        mime="text/csv",
    )


# ==========================================
# PLAYER EXPLORER
# ==========================================
elif page == "Player Explorer":

    st.header("Player Explorer")

    st.caption(
        "Search and explore player identities across data providers."
    )

    search = st.text_input(
        "Search player",
        placeholder="Enter player name...",
    )

    if search:

        players = con.execute(
            """
            SELECT reep_id, canonical_name
            FROM reep.main.entities
            WHERE entity_type = 'player'
              AND canonical_name ILIKE ?
            ORDER BY canonical_name
            LIMIT 100
            """,
            [f"%{search}%"],
        ).fetchdf()

        st.subheader("Search Results")

        if not players.empty:

            st.dataframe(
                players,
                use_container_width=True,
                hide_index=True,
            )

            player_names = {
                row["reep_id"]: row["canonical_name"]
                for _, row in players.iterrows()
            }

            selected_player = st.selectbox(
                "Select player",
                players["reep_id"].tolist(),
                format_func=lambda x: player_names.get(x, x),
            )

            player_info = con.execute(
                """
                SELECT *
                FROM reep.main.entities
                WHERE reep_id = ?
                """,
                [selected_player],
            ).fetchdf()

            links = con.execute(
                """
                SELECT *
                FROM reep.main.bridges
                WHERE reep_id = ?
                """,
                [selected_player],
            ).fetchdf()

            # PLAYER PROFILE
            st.divider()
            st.header("Player Identity Profile")

            if not player_info.empty:

                info = player_info.iloc[0]

                player_name = str(
                    info.get(
                        "canonical_name",
                        "Unknown player"
                    )
                )

                st.title(player_name)
                st.code(str(selected_player), language=None)

                m1, m2, m3 = st.columns(3)

                m1.metric(
                    "Provider Connections",
                    f"{len(links):,}",
                )

                provider_count = (
                    links["provider"].nunique()
                    if "provider" in links.columns
                    else 0
                )

                m2.metric(
                    "Unique Providers",
                    f"{provider_count:,}",
                )

                id_count = (
                    links["external_id"].nunique()
                    if "external_id" in links.columns
                    else 0
                )

                m3.metric(
                    "External IDs",
                    f"{id_count:,}",
                )

                st.subheader("Player Information")

                st.dataframe(
                    player_info,
                    use_container_width=True,
                    hide_index=True,
                )

                            # ==========================================
                # PROVIDER CONNECTIONS
                # ==========================================

                st.divider()
                st.subheader("Provider Connections")

                if not links.empty:

                    preferred_columns = [
                        "provider",
                        "external_id",
                        "namespace"
                    ]

                    display_columns = [
                        col for col in preferred_columns
                        if col in links.columns
                    ]

                    player_name = str(
                        player_info.iloc[0].get(
                            "canonical_name",
                            "Unknown player"
                        )
                    )

                    def provider_url(row):

                        provider = str(
                            row.get("provider", "")
                        ).lower().strip()

                        external_id = str(
                            row.get("external_id", "")
                        ).strip()

                        # TRANSFERMARKT
                        if (
                            provider == "transfermarkt"
                            and external_id.isdigit()
                        ):
                            return (
                                "https://www.transfermarkt.com/"
                                f"-/profil/spieler/{external_id}"
                            )

                        # WHOSCORED
                        if (
                            provider == "whoscored"
                            and external_id.isdigit()
                        ):
                            return (
                                "https://www.whoscored.com/Players/"
                                f"{external_id}/Show"
                            )

                        # FOTMOB
                        if (
                            provider == "fotmob"
                            and external_id.isdigit()
                        ):
                            query = quote_plus(
                                f"{player_name} FotMob {external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # SOFASCORE
                        if provider == "sofascore":
                            query = quote_plus(
                                f"{player_name} site:sofascore.com/player "
                                f"{external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # BESoccer
                        if provider in [
                            "besoccer",
                            "besoccer"
                        ]:
                            query = quote_plus(
                                f"{player_name} site:besoccer.com/player "
                                f"{external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # WYSCOUT
                        if provider == "wyscout":
                            query = quote_plus(
                                f"{player_name} Wyscout {external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # SPORTMONKS
                        if provider == "sportmonks":
                            query = quote_plus(
                                f"{player_name} Sportmonks {external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # CAPOLOGY
                        if provider == "capology":
                            query = quote_plus(
                                f"{player_name} Capology {external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # DRIBLAB
                        if provider in [
                            "driblab",
                            "driblab"
                        ]:
                            query = quote_plus(
                                f"{player_name} Driblab {external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # IMPACT
                        if provider == "impact":
                            query = quote_plus(
                                f"{player_name} Impact football "
                                f"{external_id}"
                            )

                            return (
                                "https://www.google.com/search?q="
                                f"{query}"
                            )

                        # GENERAL FALLBACK
                        query = quote_plus(
                            f"{player_name} {provider} {external_id}"
                        )

                        return (
                            "https://www.google.com/search?q="
                            f"{query}"
                        )

                    if display_columns:

                        display_data = (
                            links[display_columns].copy()
                        )

                        display_data["Open profile"] = (
                            links.apply(
                                provider_url,
                                axis=1
                            )
                        )

                        st.dataframe(
                            display_data,
                            use_container_width=True,
                            hide_index=True,
                            column_config={
                                "Open profile": (
                                    st.column_config.LinkColumn(
                                        "Open profile",
                                        display_text="Open"
                                    )
                                )
                            }
                        )

                        # CSV DOWNLOAD
                        st.download_button(
                            label="Download Provider Connections CSV",
                            data=links.to_csv(
                                index=False
                            ).encode("utf-8"),
                            file_name=(
                                f"player_{selected_player}_providers.csv"
                            ),
                            mime="text/csv"
                        )

                    else:

                        st.dataframe(
                            links,
                            use_container_width=True,
                            hide_index=True
                        )

                    # PROVIDER DISTRIBUTION
                    if "provider" in links.columns:

                        provider_summary = (
                            links.groupby("provider")
                            .size()
                            .reset_index(
                                name="connections"
                            )
                            .sort_values(
                                "connections",
                                ascending=True
                            )
                        )

                        st.subheader(
                            "Provider Distribution"
                        )

                        fig = px.bar(
                            provider_summary,
                            x="connections",
                            y="provider",
                            orientation="h",
                            color="connections",
                            template="plotly_dark",
                            color_continuous_scale="Blues",
                            text="connections"
                        )

                        fig.update_layout(
                            paper_bgcolor="#0b1120",
                            plot_bgcolor="#0b1120",
                            font_color="#e8edf5",
                            xaxis_title="Number of Connections",
                            yaxis_title="Provider",
                            showlegend=False
                        )

                        st.plotly_chart(
                            fig,
                            use_container_width=True
                        )

                else:

                    st.info(
                        "No provider connections found "
                        "for this player."
                    )

            else:

                st.warning(
                    "No players found. Try another name."
                )
                        
# ===============================
# DATABASE STRUCTURE
# ==========================================
elif page == "Database Structure":

    st.header("Database Structure")

    tables = [
        "entities",
        "bridges",
        "provider_aliases",
        "overlay_aliases",
        "overlay_links",
        "redirects",
        "release_metadata",
    ]

    available_tables = [
        table
        for table in tables
        if table_exists(con, table)
    ]

    selected_table = st.selectbox(
        "Select table",
        available_tables,
    )

    columns = get_columns(
        con,
        selected_table,
    )

    st.subheader(
        f"{selected_table} — Columns"
    )

    st.dataframe(
        pd.DataFrame({
            "Column": columns
        }),
        use_container_width=True,
        hide_index=True,
    )

    preview = con.execute(
        f"""
        SELECT *
        FROM reep.main.{selected_table}
        LIMIT 20
        """
    ).fetchdf()

    st.subheader("Table Preview")

    st.dataframe(
        preview,
        use_container_width=True,
        hide_index=True,
    )


# ==========================================
# FOOTER
# ==========================================
st.divider()

st.caption(
    "Reep Football Data Lab | "
    "Connected to Reep Register Database v1.0"
)
