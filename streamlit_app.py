import os
import re
import unicodedata
import urllib.request
import urllib.error
import json
from urllib.parse import quote_plus
import duckdb
import pandas as pd
import streamlit as st
import plotly.express as px

# =========================================================
# REEP FOOTBALL DATA LAB — VERSION 2.3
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


def normalize_provider(provider):
    """Normalize provider names so aliases use the same link rules."""
    value = str(provider or "").strip().lower()
    value = value.replace("-", "_").replace(" ", "_")
    aliases = {
        "who_scored": "whoscored",
        "be_soccer": "besoccer",
        "the_athletic": "athletic",
        "national_football": "national_football",
        "world_football": "worldfootball",
        "api football": "api_football",
    }
    return aliases.get(value, value)


def provider_link(provider, external_id, player_name="", namespace=""):
    """
    Return (URL, link_type, destination_label).

    Link types:
      - Direct profile: recognized public player-profile URL pattern.
      - Search: targeted search using player name, provider and external ID.
      - API / Data Source: provider's official platform/documentation where
        the source is primarily a data/API product and has no public profile.
    """
    raw_provider = str(provider or "").strip()
    p = normalize_provider(raw_provider)
    eid = str(external_id or "").strip()
    name = str(player_name or "").strip()
    ns = str(namespace or "").strip().lower()

    normalized = unicodedata.normalize("NFKD", name)
    ascii_name = normalized.encode("ascii", "ignore").decode("ascii")
    slug = "-".join(
        re.sub(r"[^A-Za-z0-9]+", " ", ascii_name).lower().split()
    )
    fbref_slug = "-".join(part.capitalize() for part in slug.split("-"))

    query_parts = [f'"{name}"' if name else "", raw_provider, eid]
    query = " ".join(part for part in query_parts if part).strip()
    search_url = "https://www.google.com/search?q=" + quote_plus(query)

    # Providers whose Reep IDs are primarily API/data identifiers, not
    # documented public player-profile IDs. These links lead to the official
    # provider platform, never pretending to be an individual player profile.
    data_sources = {
        "api_football": ("https://www.api-football.com/", "API-Football platform"),
        "opta": ("https://www.statsperform.com/opta/", "Opta data platform"),
        "statsbomb": ("https://statsbomb.com/", "StatsBomb data platform"),
        "second_spectrum": ("https://www.secondspectrum.com/", "Second Spectrum platform"),
        "skillcorner": ("https://skillcorner.com/", "SkillCorner data platform"),
        "sportradar": ("https://sportradar.com/", "Sportradar data platform"),
        "sportmonks": ("https://www.sportmonks.com/", "Sportmonks API platform"),
    }

    if p in data_sources:
        url, label = data_sources[p]
        return url, "API / Data Source", label

    if not eid or eid.lower() in {"none", "nan", "null", "0"}:
        return search_url, "Search", f"Search {raw_provider or 'provider'}"

    # Public profile patterns used only where the provider's URL structure
    # is recognizable. They are still subject to the provider's own redirects.
    if p == "transfermarkt" and ns in {"spieler", "player", ""}:
        return (
            f"https://www.transfermarkt.com/-/profil/spieler/{quote_plus(eid)}",
            "Direct profile",
            "Transfermarkt profile",
        )

    if p == "whoscored":
        return (
            f"https://www.whoscored.com/Players/{quote_plus(eid)}/Show",
            "Direct profile",
            "WhoScored profile",
        )

    if p == "fbref":
        return (
            f"https://fbref.com/en/players/{quote_plus(eid)}/{quote_plus(fbref_slug)}",
            "Direct profile",
            "FBref profile",
        )

    if p == "sofascore":
        return (
            f"https://www.sofascore.com/player/{quote_plus(slug)}/{quote_plus(eid)}",
            "Direct profile",
            "SofaScore profile",
        )

    if p == "fotmob":
        return (
            f"https://www.fotmob.com/players/{quote_plus(eid)}/{quote_plus(slug)}",
            "Direct profile",
            "FotMob profile",
        )

    if p == "besoccer":
        return (
            f"https://www.besoccer.com/player/{quote_plus(slug)}/{quote_plus(eid)}",
            "Direct profile",
            "BeSoccer profile",
        )

    if p == "soccerway":
        return (
            f"https://int.soccerway.com/players/{quote_plus(slug)}/{quote_plus(eid)}/",
            "Direct profile",
            "Soccerway profile",
        )

    return search_url, "Search", f"Search {raw_provider or 'provider'}"


def build_player_link_table(connections, player_name):
    """Add safe, clickable destinations and a clear direct/search indicator."""
    result = connections.copy()
    if result.empty:
        return result

    urls, link_types, destinations = [], [], []
    for _, row in result.iterrows():
        url, link_type, destination = provider_link(
            row.get("provider", ""),
            row.get("external_id", ""),
            player_name,
            row.get("namespace", ""),
        )
        urls.append(url)
        link_types.append(link_type)
        destinations.append(destination)

    result["Open destination"] = urls
    result["Link type"] = link_types
    result["Destination"] = destinations

    preferred = [
        "provider",
        "namespace",
        "external_id",
        "Link type",
        "Destination",
        "Open destination",
    ]
    ordered = [column for column in preferred if column in result.columns]
    ordered += [column for column in result.columns if column not in ordered]
    return result[ordered]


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
        "📊 Player Statistics",
        "🗂 Entity Explorer",
        "🗄 Database Explorer",
    ]
)

st.sidebar.markdown("---")
st.sidebar.caption("Reep Football Data Lab v2.5")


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
    st.caption(
        "Measure how external football data providers are connected "
        "to Reep identities."
    )

    if not table_exists("bridges"):

        st.warning("Bridges table was not found.")

    else:

        bridge_cols = get_columns("bridges")

        if "provider" not in bridge_cols or "reep_id" not in bridge_cols:

            st.error("The bridges table is missing required provider or reep_id columns.")

        else:

            # Filters
            filter_left, filter_right = st.columns(2)

            with filter_left:
                if "entity_type" in bridge_cols:
                    entity_types = con.execute("""
                        SELECT DISTINCT entity_type
                        FROM reep.main.bridges
                        WHERE entity_type IS NOT NULL
                        ORDER BY entity_type
                    """).df()["entity_type"].astype(str).tolist()

                    selected_types = st.multiselect(
                        "Entity type",
                        entity_types,
                        default=entity_types
                    )
                else:
                    selected_types = []

            with filter_right:
                provider_options = con.execute("""
                    SELECT DISTINCT provider
                    FROM reep.main.bridges
                    WHERE provider IS NOT NULL
                    ORDER BY provider
                """).df()["provider"].astype(str).tolist()

                selected_providers = st.multiselect(
                    "Providers",
                    provider_options,
                    default=provider_options
                )

            conditions = []
            params = []

            if "entity_type" in bridge_cols and selected_types:
                placeholders = ", ".join(["?"] * len(selected_types))
                conditions.append(f"entity_type IN ({placeholders})")
                params.extend(selected_types)
            elif "entity_type" in bridge_cols and not selected_types:
                conditions.append("1 = 0")

            if selected_providers:
                placeholders = ", ".join(["?"] * len(selected_providers))
                conditions.append(f"provider IN ({placeholders})")
                params.extend(selected_providers)
            else:
                conditions.append("1 = 0")

            where_sql = " WHERE " + " AND ".join(conditions) if conditions else ""

            # Main provider-level aggregation
            namespace_expr = (
                "COUNT(DISTINCT namespace)"
                if "namespace" in bridge_cols
                else "0"
            )

            provider_data = con.execute(f"""
                SELECT
                    provider,
                    COUNT(*) AS connections,
                    COUNT(DISTINCT reep_id) AS linked_reep_ids,
                    {namespace_expr} AS namespaces
                FROM reep.main.bridges
                {where_sql}
                GROUP BY provider
                ORDER BY connections DESC
            """, params).df()

            total_connections = int(provider_data["connections"].sum()) if not provider_data.empty else 0
            linked_entities = int(
                con.execute(f"""
                    SELECT COUNT(DISTINCT reep_id)
                    FROM reep.main.bridges
                    {where_sql}
                """, params).fetchone()[0]
            )

            provider_count = len(provider_data)

            metric1, metric2, metric3 = st.columns(3)
            metric1.metric("Connections in selection", f"{total_connections:,}")
            metric2.metric("Linked Reep IDs", f"{linked_entities:,}")
            metric3.metric("Providers selected", f"{provider_count:,}")

            st.markdown("---")

            if provider_data.empty:

                st.info("No records match the selected filters.")

            else:

                chart_col, table_col = st.columns([1.25, 1])

                with chart_col:
                    st.subheader("Provider Connection Ranking")

                    fig = px.bar(
                        provider_data.sort_values("connections", ascending=True),
                        x="connections",
                        y="provider",
                        orientation="h",
                        text="connections",
                        color="connections",
                        color_continuous_scale="Blues",
                        title="Total provider connections"
                    )

                    fig.update_layout(
                        template="plotly_dark",
                        paper_bgcolor="#08111f",
                        plot_bgcolor="#08111f",
                        yaxis_title="",
                        xaxis_title="Connections",
                        coloraxis_showscale=False
                    )

                    st.plotly_chart(fig, use_container_width=True)

                with table_col:
                    st.subheader("Provider Coverage")
                    coverage = provider_data.copy()
                    coverage["connections per Reep ID"] = (
                        coverage["connections"] /
                        coverage["linked_reep_ids"].replace(0, pd.NA)
                    ).round(2)
                    st.dataframe(
                        coverage,
                        use_container_width=True,
                        hide_index=True
                    )

                st.download_button(
                    "⬇ Download Provider Summary CSV",
                    provider_data.to_csv(index=False),
                    "reep_provider_summary.csv",
                    "text/csv"
                )

                # Breakdown by entity type
                if "entity_type" in bridge_cols:
                    st.markdown("---")
                    st.subheader("Provider Coverage by Entity Type")

                    type_data = con.execute(f"""
                        SELECT
                            provider,
                            entity_type,
                            COUNT(*) AS connections,
                            COUNT(DISTINCT reep_id) AS linked_reep_ids
                        FROM reep.main.bridges
                        {where_sql}
                        GROUP BY provider, entity_type
                        ORDER BY provider, connections DESC
                    """, params).df()

                    if not type_data.empty:
                        type_fig = px.bar(
                            type_data,
                            x="provider",
                            y="connections",
                            color="entity_type",
                            barmode="stack",
                            title="Connections by provider and entity type",
                            hover_data=["linked_reep_ids"]
                        )

                        type_fig.update_layout(
                            template="plotly_dark",
                            paper_bgcolor="#08111f",
                            plot_bgcolor="#08111f",
                            xaxis_title="Provider",
                            yaxis_title="Connections"
                        )

                        st.plotly_chart(type_fig, use_container_width=True)

                        st.dataframe(
                            type_data,
                            use_container_width=True,
                            hide_index=True
                        )

                        st.download_button(
                            "⬇ Download Entity Type Breakdown",
                            type_data.to_csv(index=False),
                            "reep_provider_by_entity_type.csv",
                            "text/csv"
                        )

                # Namespace breakdown
                if "namespace" in bridge_cols:
                    st.markdown("---")
                    st.subheader("Namespace Breakdown")

                    namespace_data = con.execute(f"""
                        SELECT
                            provider,
                            namespace,
                            COUNT(*) AS connections
                        FROM reep.main.bridges
                        {where_sql}
                        GROUP BY provider, namespace
                        ORDER BY connections DESC
                        LIMIT 100
                    """, params).df()

                    st.dataframe(
                        namespace_data,
                        use_container_width=True,
                        hide_index=True
                    )

                    st.download_button(
                        "⬇ Download Namespace Breakdown",
                        namespace_data.to_csv(index=False),
                        "reep_provider_namespaces.csv",
                        "text/csv"
                    )

# =========================================================
# PLAYER EXPLORER
# =========================================================

elif page == "👤 Player Explorer":

    st.title("👤 Player Identity Explorer")
    st.caption(
        "Find a player, inspect every Reep-linked provider ID, "
        "and distinguish direct profiles, targeted searches and API/data platforms."
    )

    if not table_exists("entities"):
        st.warning("The entities table was not found.")
    elif not table_exists("bridges"):
        st.warning("The bridges table was not found.")
    else:
        entity_cols = get_columns("entities")
        bridge_cols = get_columns("bridges")

        required_entity_cols = {"reep_id", "canonical_name", "entity_type"}
        required_bridge_cols = {"reep_id", "provider", "external_id"}

        if not required_entity_cols.issubset(set(entity_cols)):
            st.error(
                "The entities table does not contain the required columns: "
                "reep_id, canonical_name and entity_type."
            )
        elif not required_bridge_cols.issubset(set(bridge_cols)):
            st.error(
                "The bridges table does not contain the required columns: "
                "reep_id, provider and external_id."
            )
        else:
            search = st.text_input(
                "Search player",
                placeholder="Enter player name...",
                key="player_identity_search",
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
                    [f"%{search.strip()}%"],
                ).df()

                st.subheader("Search Results")
                st.caption(f"{len(players):,} matching player records (maximum 100).")

                if players.empty:
                    st.info("No player matched that search. Try another spelling.")
                else:
                    # Use Reep ID as the unique option, since names can repeat.
                    player_options = players["reep_id"].astype(str).tolist()
                    selected_id = st.selectbox(
                        "Select player",
                        player_options,
                        format_func=lambda rid: (
                            f"{players.loc[players['reep_id'].astype(str) == rid, 'canonical_name'].iloc[0]}"
                            f"  ·  {rid}"
                        ),
                        key="selected_player_reep_id",
                    )

                    selected_row = players[
                        players["reep_id"].astype(str) == str(selected_id)
                    ].iloc[0]
                    selected_name = str(selected_row["canonical_name"])

                    st.markdown("---")
                    st.header(selected_name)
                    st.code(selected_id, language=None)

                    links = con.execute(
                        """
                        SELECT *
                        FROM reep.main.bridges
                        WHERE reep_id = ?
                        ORDER BY provider, namespace, external_id
                        """,
                        [selected_id],
                    ).df()

                    if links.empty:
                        st.info("This player has no provider connections in the bridges table.")
                    else:
                        display_links = build_player_link_table(links, selected_name)

                        direct_count = int((display_links["Link type"] == "Direct profile").sum())
                        search_count = int((display_links["Link type"] == "Search").sum())
                        data_count = int((display_links["Link type"] == "API / Data Source").sum())
                        unique_providers = int(
                            display_links["provider"].nunique()
                            if "provider" in display_links.columns else 0
                        )

                        st.subheader("Provider Connections")
                        m1, m2, m3, m4 = st.columns(4)
                        m1.metric("Total connections", f"{len(display_links):,}")
                        m2.metric("Providers", f"{unique_providers:,}")
                        m3.metric("Direct profiles", f"{direct_count:,}")
                        m4.metric("API / Data Sources", f"{data_count:,}")

                        st.caption(
                            "Direct profile = recognized player-profile URL pattern. "
                            "Search = targeted web search, not a confirmed profile. "
                            "API / Data Source = official provider platform; it is not an individual player profile."
                        )

                        provider_filter = st.multiselect(
                            "Filter providers",
                            sorted(display_links["provider"].dropna().astype(str).unique()),
                            default=sorted(display_links["provider"].dropna().astype(str).unique()),
                            key="player_provider_filter",
                        )

                        filtered_links = display_links[
                            display_links["provider"].astype(str).isin(provider_filter)
                        ].copy()

                        link_type_options = [
                            value for value in
                            ["Direct profile", "Search", "API / Data Source"]
                            if value in filtered_links["Link type"].astype(str).unique()
                        ]
                        selected_link_types = st.multiselect(
                            "Filter link type",
                            link_type_options,
                            default=link_type_options,
                            key="player_link_type_filter",
                        )
                        filtered_links = filtered_links[
                            filtered_links["Link type"].isin(selected_link_types)
                        ].copy()

                        with st.expander("ℹ️ What do the link types mean?", expanded=False):
                            st.markdown(
                                "- **Direct profile:** opens a player profile using a recognized URL pattern.\\n"
                                "- **Search:** opens a targeted web search using the player name, provider and external ID.\\n"
                                "- **API / Data Source:** opens the provider's official platform, not an individual player profile."
                            )

                        st.dataframe(
                            filtered_links,
                            column_config={
                                "Open destination": st.column_config.LinkColumn(
                                    "Open",
                                    help="Open the provider profile or targeted search",
                                    display_text="Open",
                                ),
                            },
                            use_container_width=True,
                            hide_index=True,
                        )

                        st.download_button(
                            "⬇ Download Player Connections CSV",
                            filtered_links.to_csv(index=False),
                            f"{re.sub(r'[^A-Za-z0-9_-]+', '_', selected_name)}_connections.csv",
                            "text/csv",
                        )

                        st.markdown("---")
                        st.subheader("Quick links by provider")

                        # Compact mobile-friendly links, grouped by source.
                        for provider_name, provider_rows in filtered_links.groupby(
                            "provider", dropna=False, sort=True
                        ):
                            with st.expander(
                                f"{provider_name} · {len(provider_rows)} connection(s)"
                            ):
                                for _, link_row in provider_rows.iterrows():
                                    external_id = str(link_row.get("external_id", ""))
                                    namespace = str(link_row.get("namespace", ""))
                                    link_type = str(link_row.get("Link type", "Search"))
                                    destination = str(link_row.get("Destination", "Open source"))
                                    url = str(link_row.get("Open destination", ""))

                                    label = f"{destination} · ID: {external_id}"
                                    if namespace and namespace.lower() not in {"nan", "none"}:
                                        label += f" · {namespace}"

                                    st.markdown(f"**{label}**")
                                    st.caption(link_type)
                                    if url:
                                        button_label = (
                                            f"Open {provider_name} platform"
                                            if link_type == "API / Data Source"
                                            else f"Open {provider_name}"
                                        )
                                        st.link_button(
                                            button_label,
                                            url,
                                            key=f"player_link_{selected_id}_{provider_name}_{external_id}_{namespace}",
                                        )

                        if "provider" in links.columns:
                            provider_counts = (
                                links.groupby("provider")
                                .size()
                                .reset_index(name="connections")
                                .sort_values("connections", ascending=False)
                            )

                            st.markdown("---")
                            st.subheader(f"Provider Connections — {selected_name}")
                            fig = px.bar(
                                provider_counts.sort_values("connections", ascending=True),
                                x="connections",
                                y="provider",
                                orientation="h",
                                text="connections",
                                color="connections",
                                color_continuous_scale="Blues",
                            )
                            fig.update_layout(
                                template="plotly_dark",
                                paper_bgcolor="#08111f",
                                plot_bgcolor="#08111f",
                                xaxis_title="Connections",
                                yaxis_title="",
                                coloraxis_showscale=False,
                            )
                            st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Enter a player's name above to inspect their provider connections.")


# =========================================================
# PLAYER STATISTICS — API-FOOTBALL
# =========================================================

elif page == "📊 Player Statistics":

    st.title("📊 Player Statistics")
    st.caption(
        "Search a player and inspect season performance across selected competitions. "
        "Statistics are retrieved from API-Football, separately from Reep identity links."
    )

    COMPETITIONS = {
        "Premier League": 39,
        "La Liga": 140,
        "Serie A": 135,
        "Bundesliga": 78,
        "Ligue 1": 61,
        "Champions League": 2,
        "Europa League": 3,
    }

    with st.expander("🔑 API-Football connection", expanded=True):
        st.markdown(
            "Create a free API key at [API-Football](https://www.api-football.com/). "
            "Your key is used only for requests from this app. Do not paste it into GitHub code."
        )
        secret_key = ""
        try:
            secret_key = st.secrets.get("API_FOOTBALL_KEY", "")
        except Exception:
            secret_key = ""
        api_key = st.text_input(
            "API key",
            value=secret_key,
            type="password",
            placeholder="Paste your API-Football key",
            key="api_football_key_input",
        )
        st.caption("Free plan: 100 requests per day. Searches across several leagues use one request per selected competition.")

    c1, c2 = st.columns([1, 1])
    with c1:
        season = st.selectbox("Season", [2026, 2025, 2024, 2023, 2022], index=0)
    with c2:
        selected_competitions = st.multiselect(
            "Competitions",
            list(COMPETITIONS.keys()) + ["Other leagues (global search)"],
            default=list(COMPETITIONS.keys()),
        )

    player_query = st.text_input(
        "Player name",
        placeholder="e.g. Dušan Vlahović, Erling Haaland, Lamine Yamal",
        key="api_player_search",
    )

    @st.cache_data(ttl=21600, show_spinner=False)
    def api_football_search(api_token, query, selected_leagues, selected_season):
        all_rows = []
        errors = []
        request_targets = []
        for league_name in selected_leagues:
            if league_name == "Other leagues (global search)":
                request_targets.append((league_name, None))
            else:
                request_targets.append((league_name, COMPETITIONS.get(league_name)))

        for league_name, league_id in request_targets:
            params = {"search": query, "season": int(selected_season)}
            if league_id is not None:
                params["league"] = league_id
            query_string = "&".join(
                f"{key}={quote_plus(str(value))}" for key, value in params.items()
            )
            url = "https://v3.football.api-sports.io/players?" + query_string
            request = urllib.request.Request(
                url,
                headers={"x-apisports-key": api_token, "User-Agent": "Reep-Football-Data-Lab"},
            )
            try:
                with urllib.request.urlopen(request, timeout=25) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                if payload.get("errors"):
                    errors.append(f"{league_name}: {payload['errors']}")
                    continue
                for item in payload.get("response", []):
                    player = item.get("player", {}) or {}
                    for stat in item.get("statistics", []) or [{}]:
                        league = stat.get("league", {}) or {}
                        games = stat.get("games", {}) or {}
                        goals = stat.get("goals", {}) or {}
                        shots = stat.get("shots", {}) or {}
                        passes = stat.get("passes", {}) or {}
                        tackles = stat.get("tackles", {}) or {}
                        duels = stat.get("duels", {}) or {}
                        dribbles = stat.get("dribbles", {}) or {}
                        fouls = stat.get("fouls", {}) or {}
                        cards = stat.get("cards", {}) or {}
                        row = {
                            "player_id": player.get("id"),
                            "Player": player.get("name"),
                            "Age": player.get("age"),
                            "Nationality": player.get("nationality"),
                            "Position": games.get("position"),
                            "Team": (stat.get("team", {}) or {}).get("name"),
                            "Competition": league.get("name") or league_name,
                            "Season": league.get("season") or selected_season,
                            "Appearances": games.get("appearences"),
                            "Minutes": games.get("minutes"),
                            "Rating": games.get("rating"),
                            "Goals": goals.get("total"),
                            "Assists": goals.get("assists"),
                            "Shots": shots.get("total"),
                            "Shots on target": shots.get("on"),
                            "Key passes": passes.get("key"),
                            "Pass accuracy": passes.get("accuracy"),
                            "Tackles": tackles.get("total"),
                            "Interceptions": tackles.get("interceptions"),
                            "Duels won": duels.get("won"),
                            "Dribbles successful": dribbles.get("success"),
                            "Fouls committed": fouls.get("committed"),
                            "Yellow cards": cards.get("yellow"),
                            "Red cards": cards.get("red"),
                            "API competition query": league_name,
                        }
                        all_rows.append(row)
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:250]
                errors.append(f"{league_name}: HTTP {exc.code} — {detail}")
            except Exception as exc:
                errors.append(f"{league_name}: {type(exc).__name__}: {exc}")
        return all_rows, errors

    if st.button("🔎 Search player statistics", type="primary", disabled=not (api_key and player_query.strip() and selected_competitions)):
        with st.spinner("Searching selected competitions..."):
            rows, errors = api_football_search(
                api_key.strip(), player_query.strip(), selected_competitions, season
            )
        st.session_state["api_player_rows"] = rows
        st.session_state["api_player_errors"] = errors
        st.session_state["api_player_query_done"] = player_query.strip()

    if not api_key:
        st.info("Enter your API-Football key to activate player-statistics search. The existing Reep pages continue to work without it.")

    rows = st.session_state.get("api_player_rows", [])
    errors = st.session_state.get("api_player_errors", [])

    if errors:
        with st.expander(f"⚠️ Source messages ({len(errors)})", expanded=True):
            for message in errors:
                st.write(message)

    if rows:
        stats_df = pd.DataFrame(rows)
        stats_df = stats_df.drop_duplicates(
            subset=["player_id", "Competition", "Team", "Season"], keep="first"
        )
        st.success(f"Found {len(stats_df):,} player/competition record(s) for “{st.session_state.get('api_player_query_done', '')}”.")

        player_labels = stats_df.apply(
            lambda row: f"{row['Player']} · {row['Team']} · {row['Competition']} · ID {row['player_id']}",
            axis=1,
        ).tolist()
        selected_label = st.selectbox("Select player record", player_labels)
        selected_index = player_labels.index(selected_label)
        selected = stats_df.iloc[selected_index]

        st.markdown("---")
        st.header(str(selected["Player"]))
        st.caption(
            f"{selected.get('Team', '—')}  |  {selected.get('Competition', '—')}  |  "
            f"{selected.get('Position', '—')}  |  Season {selected.get('Season', season)}"
        )

        metric_columns = st.columns(4)
        metric_values = [
            ("Appearances", selected.get("Appearances")),
            ("Minutes", selected.get("Minutes")),
            ("Goals", selected.get("Goals")),
            ("Assists", selected.get("Assists")),
        ]
        for column, (label, value) in zip(metric_columns, metric_values):
            column.metric(label, "—" if pd.isna(value) else str(value))

        metric_columns2 = st.columns(4)
        for column, (label, value) in zip(metric_columns2, [
            ("Average rating", selected.get("Rating")),
            ("Shots on target", selected.get("Shots on target")),
            ("Key passes", selected.get("Key passes")),
            ("Pass accuracy", selected.get("Pass accuracy")),
        ]):
            column.metric(label, "—" if pd.isna(value) else str(value))

        st.subheader("Season statistics")
        selected_stats = pd.DataFrame([selected.drop(labels=["API competition query"])])
        st.dataframe(selected_stats, use_container_width=True, hide_index=True)

        if len(stats_df) > 1:
            st.subheader("Player records across competitions")
            display_cols = [
                "Player", "Team", "Competition", "Position", "Appearances",
                "Minutes", "Rating", "Goals", "Assists", "Shots on target",
                "Key passes", "Pass accuracy", "Tackles", "Interceptions",
            ]
            display_cols = [col for col in display_cols if col in stats_df.columns]
            st.dataframe(stats_df[display_cols], use_container_width=True, hide_index=True)
            if "Competition" in stats_df.columns:
                chart_df = stats_df.dropna(subset=["Competition"]).copy()
                if not chart_df.empty:
                    fig = px.bar(
                        chart_df, x="Competition", y="Goals", color="Team",
                        title="Goals by competition", text_auto=True,
                    )
                    fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f", plot_bgcolor="#08111f")
                    st.plotly_chart(fig, use_container_width=True)

        st.download_button(
            "⬇ Download player statistics CSV",
            stats_df.to_csv(index=False),
            f"player_statistics_{re.sub(r'[^A-Za-z0-9_-]+', '_', str(selected['Player']))}.csv",
            "text/csv",
        )
        st.caption("Source: API-Football. Blank values mean the provider did not return that statistic; they are not zero.")
    elif st.session_state.get("api_player_query_done") and not errors:
        st.warning("No records found. Try a shorter spelling, another season, or a different competition selection.")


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
    "⚽ Reep Football Data Lab v2.5 | "
    "Football Data Intelligence"
)
