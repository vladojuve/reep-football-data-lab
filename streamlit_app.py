import os
import re
import unicodedata
import urllib.request
from urllib.parse import quote_plus
import duckdb
import pandas as pd
import streamlit as st
import plotly.express as px

# =========================================================
# REEP FOOTBALL DATA LAB — VERSION 2
# =========================================================

st.set_page_config(
    page_title="Reep Football Data Lab",
    page_icon="⚽",
    layout="wide",
)

DB_URL = (
    "https://github.com/vladojuve/"
    "reep-football-data-lab/releases/download/"
    "v1.0/reep-register.duckdb"
)

DB_PATH = "/tmp/reep-register.duckdb"

# =========================================================
# DESIGN
# =========================================================

st.markdown("""
<style>
.stApp {
    background: #08111f;
    color: #e8edf5;
}
[data-testid="stSidebar"] {
    background: #101b2c;
}
h1, h2, h3 {
    color: #f3f6fb !important;
}
.metric-card {
    background: linear-gradient(135deg,#14243a,#0d1727);
    border: 1px solid #263a55;
    padding: 18px;
    border-radius: 14px;
}
</style>
""", unsafe_allow_html=True)

# =========================================================
# DATABASE
# =========================================================

def load_database():

    if not os.path.exists(DB_PATH):

        st.info("Downloading Reep Register database...")

        request = urllib.request.Request(
            DB_URL,
            headers={"User-Agent": "Reep-Football-Data-Lab"}
        )

        with urllib.request.urlopen(request, timeout=300) as response:
            with open(DB_PATH, "wb") as file:
                file.write(response.read())

    con = duckdb.connect()

    con.execute(
        f"ATTACH '{DB_PATH}' AS reep (READ_ONLY)"
    )

    return con

try:
    con = load_database()

except Exception as error:

    st.error("Database connection failed.")
    st.exception(error)
    st.stop()


# =========================================================
# HELPERS
# =========================================================

def get_tables():

    return con.execute("""
        SELECT table_name
        FROM information_schema.tables
        WHERE table_catalog = 'reep'
    """).df()["table_name"].tolist()


def get_columns(table):

    return con.execute(f"""
        DESCRIBE reep.main.{table}
    """).df()["column_name"].tolist()


def table_exists(table):

    return table in get_tables()


def safe_count(table):

    if not table_exists(table):
        return 0

    return con.execute(
        f"SELECT COUNT(*) FROM reep.main.{table}"
    ).fetchone()[0]


def provider_url(provider, external_id, player_name="", namespace=""):
    """Return a known provider profile URL, or a targeted search if uncertain."""
    raw_provider = str(provider or "").strip()
    p = raw_provider.lower().replace("-", "_").replace(" ", "_")
    eid = str(external_id or "").strip()
    name = str(player_name or "").strip()

    # Build an ASCII-friendly player slug for providers that require one.
    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
    slug = "-".join(re.sub(r"[^A-Za-z0-9]+", " ", ascii_name).lower().split())
    fbref_slug = "-".join(part.capitalize() for part in slug.split("-"))
    search_query = quote_plus(f'"{name}" {raw_provider} {eid}'.strip())

    # Missing IDs cannot safely produce a provider profile URL.
    if not eid or eid.lower() in {"none", "nan", "null"}:
        return f"https://www.google.com/search?q={search_query}"

    # Direct profile URLs for providers with recognizable stable patterns.
    if p == "transfermarkt" and str(namespace).lower() in {"spieler", "player", ""}:
        return f"https://www.transfermarkt.com/-/profil/spieler/{eid}"

    if p in {"whoscored", "who_scored"}:
        return f"https://www.whoscored.com/Players/{eid}/Show"

    if p == "fbref":
        return f"https://fbref.com/en/players/{eid}/{fbref_slug}"

    if p == "sofascore":
        return f"https://www.sofascore.com/player/{quote_plus(slug)}/{eid}"

    if p == "fotmob":
        return f"https://www.fotmob.com/players/{eid}/{quote_plus(slug)}"

    if p in {"besoccer", "be_soccer"}:
        return f"https://www.besoccer.com/player/{quote_plus(slug)}/{eid}"

    if p == "soccerway":
        return f"https://int.soccerway.com/players/{quote_plus(slug)}/{eid}/"

    # Other providers may use private, changing, or undocumented URL schemes.
    # Search by the exact player name and Reep-linked external ID instead of
    # constructing a potentially broken profile URL.
    return f"https://www.google.com/search?q={search_query}"


# =========================================================
# SIDEBAR
# =========================================================

st.sidebar.title("⚽ Reep Data Lab")

page = st.sidebar.radio(
    "Navigation",
    [
        "🏠 Dashboard",
        "🔗 Provider Analysis",
        "👤 Player Explorer",
        "🗂 Entity Explorer",
        "🗄 Database Explorer",
    ]
)

st.sidebar.markdown("---")
st.sidebar.caption("Reep Football Data Lab v2.0")


# =========================================================
# DASHBOARD HOME
# =========================================================

if page == "🏠 Dashboard":

    st.title("⚽ Reep Football Data Lab")
    st.caption(
        "Football data intelligence • Identity mapping • Provider coverage"
    )

    entities_count = safe_count("entities")
    bridges_count = safe_count("bridges")

    if table_exists("entities"):

        entity_summary = con.execute("""
            SELECT entity_type, COUNT(*) AS total
            FROM reep.main.entities
            GROUP BY entity_type
            ORDER BY total DESC
        """).df()

    else:
        entity_summary = pd.DataFrame()

    # KPI ROW

    c1, c2, c3, c4 = st.columns(4)

    with c1:
        st.metric("Total Entities", f"{entities_count:,}")

    with c2:
        st.metric("Provider Connections", f"{bridges_count:,}")

    with c3:
        players = (
            entity_summary.loc[
                entity_summary["entity_type"] == "player",
                "total"
            ].sum()
            if not entity_summary.empty else 0
        )

        st.metric("Players", f"{players:,}")

    with c4:
        providers = 0

        if table_exists("bridges"):
            bridge_cols = get_columns("bridges")

            if "provider" in bridge_cols:
                providers = con.execute("""
                    SELECT COUNT(DISTINCT provider)
                    FROM reep.main.bridges
                """).fetchone()[0]

        st.metric("Data Providers", f"{providers:,}")

    st.markdown("---")

    left, right = st.columns(2)

    with left:

        st.subheader("Entity Distribution")

        if not entity_summary.empty:

            fig = px.pie(
                entity_summary,
                names="entity_type",
                values="total",
                hole=0.55,
                title="Entities by Type"
            )

            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="#08111f",
                plot_bgcolor="#08111f",
            )

            st.plotly_chart(fig, use_container_width=True)

    with right:

        st.subheader("Database Overview")

        overview = pd.DataFrame({
            "Database Component": [
                "Entities",
                "Provider Bridges",
            ],
            "Records": [
                entities_count,
                bridges_count,
            ]
        })

        st.dataframe(
            overview,
            use_container_width=True,
            hide_index=True
        )

    st.markdown("---")

    st.subheader("Entity Type Breakdown")

    if not entity_summary.empty:

        fig = px.bar(
            entity_summary,
            x="entity_type",
            y="total",
            color="entity_type",
            text="total",
            title="Number of Records by Entity Type"
        )

        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor="#08111f",
            plot_bgcolor="#08111f",
        )

        st.plotly_chart(fig, use_container_width=True)


# =========================================================
# PROVIDER ANALYSIS
# =========================================================

elif page == "🔗 Provider Analysis":

    st.title("🔗 Provider Analysis")

    if table_exists("bridges"):

        bridge_cols = get_columns("bridges")

        st.write("Bridge table columns:", bridge_cols)

        if "provider" in bridge_cols:

            provider_data = con.execute("""
                SELECT
                    provider,
                    COUNT(*) AS connections
                FROM reep.main.bridges
                GROUP BY provider
                ORDER BY connections DESC
            """).df()

            st.subheader("Provider Connection Ranking")

            fig = px.bar(
                provider_data,
                x="connections",
                y="provider",
                orientation="h",
                text="connections",
                color="connections",
                title="Provider Connections"
            )

            fig.update_layout(
                template="plotly_dark",
                paper_bgcolor="#08111f",
                plot_bgcolor="#08111f",
                yaxis={"categoryorder": "total ascending"}
            )

            st.plotly_chart(fig, use_container_width=True)

            st.subheader("Provider Data")

            st.dataframe(
                provider_data,
                use_container_width=True,
                hide_index=True
            )

            st.download_button(
                "⬇ Download Provider CSV",
                provider_data.to_csv(index=False),
                "provider_analysis.csv",
                "text/csv"
            )

    else:

        st.warning("Bridges table was not found.")


# =========================================================
# PLAYER EXPLORER
# =========================================================

elif page == "👤 Player Explorer":

    st.title("👤 Player Explorer")

    search = st.text_input(
        "Search player",
        placeholder="Enter player name..."
    )

    if search and table_exists("entities"):

        players = con.execute("""
            SELECT reep_id, canonical_name
            FROM reep.main.entities
            WHERE entity_type = 'player'
              AND canonical_name ILIKE ?
            ORDER BY canonical_name
            LIMIT 100
        """, [f"%{search}%"]).df()

        st.subheader("Search Results")

        st.dataframe(
            players,
            use_container_width=True,
            hide_index=True
        )

        if not players.empty:

            selected_name = st.selectbox(
                "Select player",
                players["canonical_name"].tolist()
            )

            selected_id = players.loc[
                players["canonical_name"] == selected_name,
                "reep_id"
            ].iloc[0]

            st.markdown("---")

            st.header(selected_name)

            st.code(selected_id)

            if table_exists("bridges"):

                links = con.execute("""
                    SELECT *
                    FROM reep.main.bridges
                    WHERE reep_id = ?
                """, [selected_id]).df()

                st.subheader("Provider Connections")
                st.caption(
                    "Open profile links are shown in the first column. "
                    "Direct profiles are used where the provider URL format is known; "
                    "other providers open a search using the player's exact name and external ID."
                )

                st.metric(
                    "Total Connections",
                    len(links)
                )

                # Keep the original provider fields and add a clickable
                # profile/search link for every connection.
                display_links = links.copy()
                if not display_links.empty:
                    display_links["Open profile"] = display_links.apply(
                        lambda row: provider_url(
                            row.get("provider", ""),
                            row.get("external_id", ""),
                            selected_name,
                            row.get("namespace", "")
                        ),
                        axis=1
                    )
                    # Put the clickable link first so it is visible on mobile
                    # without horizontal scrolling through every ID column.
                    display_links = display_links[
                        ["Open profile"] +
                        [column for column in display_links.columns if column != "Open profile"]
                    ]

                st.dataframe(
                    display_links,
                    column_config={
                        "Open profile": st.column_config.LinkColumn(
                            "Open profile",
                            help="Open the player's profile at the provider, or a targeted provider search",
                            display_text="Open"
                        )
                    },
                    use_container_width=True,
                    hide_index=True
                )

                if "provider" in links.columns:

                    provider_counts = (
                        links.groupby("provider")
                        .size()
                        .reset_index(name="connections")
                    )

                    fig = px.bar(
                        provider_counts,
                        x="provider",
                        y="connections",
                        color="provider",
                        title=f"Provider Connections — {selected_name}"
                    )

                    fig.update_layout(
                        template="plotly_dark",
                        paper_bgcolor="#08111f",
                        plot_bgcolor="#08111f"
                    )

                    st.plotly_chart(
                        fig,
                        use_container_width=True
                    )

                st.download_button(
                    "⬇ Download Player Connections",
                    links.to_csv(index=False),
                    f"{selected_name}_connections.csv",
                    "text/csv"
                )


# =========================================================
# ENTITY EXPLORER
# =========================================================

elif page == "🗂 Entity Explorer":

    st.title("🗂 Entity Explorer")

    if table_exists("entities"):

        entity_types = con.execute("""
            SELECT DISTINCT entity_type
            FROM reep.main.entities
            ORDER BY entity_type
        """).df()["entity_type"].tolist()

        selected_type = st.selectbox(
            "Select Entity Type",
            entity_types
        )

        limit = st.selectbox(
            "Number of Results",
            [50, 100, 250, 500, 1000]
        )

        data = con.execute("""
            SELECT *
            FROM reep.main.entities
            WHERE entity_type = ?
            LIMIT ?
        """, [selected_type, limit]).df()

        st.subheader(
            f"{len(data):,} records — {selected_type}"
        )

        st.dataframe(
            data,
            use_container_width=True,
            hide_index=True
        )

        st.download_button(
            "⬇ Download Entity CSV",
            data.to_csv(index=False),
            f"{selected_type}_entities.csv",
            "text/csv"
        )


# =========================================================
# DATABASE EXPLORER
# =========================================================

elif page == "🗄 Database Explorer":

    st.title("🗄 Database Explorer")

    tables = get_tables()

    selected_table = st.selectbox(
        "Select Table",
        tables
    )

    if selected_table:

        columns = get_columns(selected_table)

        st.subheader("Table Structure")

        st.dataframe(
            pd.DataFrame({"Column": columns}),
            use_container_width=True,
            hide_index=True
        )

        st.subheader("Table Preview")

        limit = st.slider(
            "Rows to display",
            min_value=10,
            max_value=500,
            value=100,
            step=10
        )

        preview = con.execute(f"""
            SELECT *
            FROM reep.main.{selected_table}
            LIMIT {limit}
        """).df()

        st.dataframe(
            preview,
            use_container_width=True,
            hide_index=True
        )

        st.download_button(
            "⬇ Download Table CSV",
            preview.to_csv(index=False),
            f"{selected_table}_preview.csv",
            "text/csv"
        )

# =========================================================
# FOOTER
# =========================================================

st.markdown("---")

st.caption(
    "⚽ Reep Football Data Lab v2.0 | "
    "Football Data Intelligence"
)
