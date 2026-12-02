import os
import re
import json
import unicodedata
import urllib.request
import urllib.error
from urllib.parse import urlencode, quote_plus

import duckdb
import pandas as pd
import streamlit as st
import plotly.express as px

# =========================================================
# REEP FOOTBALL DATA LAB — VERSION 2.5.1
# Based on the supplied v2.5 source; keeps the Reep database
# explorers and repairs API-Football player search handling.
# =========================================================

st.set_page_config(
    page_title="Reep Football Data Lab",
    page_icon="⚽",
    layout="wide",
)

DB_URL = (
    "https://github.com/vladojuve/reep-football-data-lab/"
    "releases/download/v1.0/reep-register.duckdb"
)
DB_PATH = "/tmp/reep-register.duckdb"

st.markdown("""
<style>
.stApp { background: #08111f; color: #e8edf5; }
[data-testid="stSidebar"] { background: #101b2c; }
h1, h2, h3 { color: #f3f6fb !important; }
.metric-card {
  background: linear-gradient(135deg,#14243a,#0d1727);
  border: 1px solid #263a55; padding: 18px; border-radius: 14px;
}
div[data-testid="stMetric"] {
  background: linear-gradient(135deg,#14243a,#0d1727);
  border: 1px solid #263a55; padding: 12px; border-radius: 12px;
}
</style>
""", unsafe_allow_html=True)


# ------------------------- DATABASE -------------------------

@st.cache_resource(show_spinner="Loading Reep Register database...")
def load_database():
    if not os.path.exists(DB_PATH):
        request = urllib.request.Request(
            DB_URL, headers={"User-Agent": "Reep-Football-Data-Lab"}
        )
        with urllib.request.urlopen(request, timeout=300) as response:
            with open(DB_PATH, "wb") as file:
                file.write(response.read())
    connection = duckdb.connect()
    connection.execute(f"ATTACH '{DB_PATH}' AS reep (READ_ONLY)")
    return connection


try:
    con = load_database()
except Exception as error:
    st.error("Database connection failed. Check the Reep Register release URL.")
    st.exception(error)
    st.stop()


def get_tables():
    return con.execute("""
        SELECT table_name
        FROM information_schema.tables
        WHERE table_catalog = 'reep'
        ORDER BY table_name
    """).df()["table_name"].tolist()


def get_columns(table):
    # Table names come only from the database's own table listing.
    return con.execute(f"DESCRIBE reep.main.{table}").df()["column_name"].tolist()


def table_exists(table):
    return table in get_tables()


def safe_count(table):
    if not table_exists(table):
        return 0
    return int(con.execute(f"SELECT COUNT(*) FROM reep.main.{table}").fetchone()[0])


def clean_ascii_search(value):
    """API-Football search accepts only alphanumeric characters and spaces."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = value.encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^A-Za-z0-9 ]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def normalize_provider(provider):
    value = str(provider or "").strip().lower()
    value = value.replace("-", "_").replace(" ", "_")
    aliases = {
        "who_scored": "whoscored",
        "be_soccer": "besoccer",
        "world_football": "worldfootball",
    }
    return aliases.get(value, value)


def provider_link(provider, external_id, player_name="", namespace=""):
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
    search_query = " ".join(x for x in [name, raw_provider, eid] if x)
    search_url = "https://www.google.com/search?q=" + quote_plus(search_query)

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

    if p == "transfermarkt" and ns in {"spieler", "player", ""}:
        return f"https://www.transfermarkt.com/-/profil/spieler/{quote_plus(eid)}", "Direct profile", "Transfermarkt profile"
    if p == "whoscored":
        return f"https://www.whoscored.com/Players/{quote_plus(eid)}/Show", "Direct profile", "WhoScored profile"
    if p == "fbref":
        return f"https://fbref.com/en/players/{quote_plus(eid)}/{quote_plus(fbref_slug)}", "Direct profile", "FBref profile"
    if p == "sofascore":
        return f"https://www.sofascore.com/player/{quote_plus(slug)}/{quote_plus(eid)}", "Direct profile", "SofaScore profile"
    if p == "fotmob":
        return f"https://www.fotmob.com/players/{quote_plus(eid)}/{quote_plus(slug)}", "Direct profile", "FotMob profile"
    if p == "besoccer":
        return f"https://www.besoccer.com/player/{quote_plus(slug)}/{quote_plus(eid)}", "Direct profile", "BeSoccer profile"
    if p == "soccerway":
        return f"https://int.soccerway.com/players/{quote_plus(slug)}/{quote_plus(eid)}/", "Direct profile", "Soccerway profile"
    return search_url, "Search", f"Search {raw_provider or 'provider'}"


def build_player_link_table(connections, player_name):
    result = connections.copy()
    if result.empty:
        return result
    urls, types, destinations = [], [], []
    for _, row in result.iterrows():
        url, link_type, destination = provider_link(
            row.get("provider", ""), row.get("external_id", ""),
            player_name, row.get("namespace", "")
        )
        urls.append(url)
        types.append(link_type)
        destinations.append(destination)
    result["Open destination"] = urls
    result["Link type"] = types
    result["Destination"] = destinations
    preferred = [
        "provider", "namespace", "external_id",
        "Link type", "Destination", "Open destination"
    ]
    ordered = [c for c in preferred if c in result.columns]
    ordered += [c for c in result.columns if c not in ordered]
    return result[ordered]


# ------------------------- NAVIGATION -------------------------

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
    ],
)
st.sidebar.markdown("---")
st.sidebar.caption("Reep Football Data Lab v2.6")


# ------------------------- DASHBOARD -------------------------

if page == "🏠 Dashboard":
    st.title("⚽ Reep Football Data Lab")
    st.caption("Football data intelligence • Identity mapping • Provider coverage")

    entities_count = safe_count("entities")
    bridges_count = safe_count("bridges")
    entity_summary = pd.DataFrame()
    if table_exists("entities"):
        entity_summary = con.execute("""
            SELECT entity_type, COUNT(*) AS total
            FROM reep.main.entities
            GROUP BY entity_type ORDER BY total DESC
        """).df()

    player_count = 0
    if not entity_summary.empty and "player" in entity_summary["entity_type"].values:
        player_count = int(entity_summary.loc[
            entity_summary["entity_type"] == "player", "total"
        ].sum())

    provider_count = 0
    if table_exists("bridges") and "provider" in get_columns("bridges"):
        provider_count = int(con.execute("""
            SELECT COUNT(DISTINCT provider) FROM reep.main.bridges
        """).fetchone()[0])

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Entities", f"{entities_count:,}")
    c2.metric("Provider Connections", f"{bridges_count:,}")
    c3.metric("Players", f"{player_count:,}")
    c4.metric("Data Providers", f"{provider_count:,}")

    left, right = st.columns(2)
    with left:
        st.subheader("Entity Distribution")
        if not entity_summary.empty:
            fig = px.pie(entity_summary, names="entity_type", values="total", hole=0.55)
            fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f", plot_bgcolor="#08111f")
            st.plotly_chart(fig, use_container_width=True)
    with right:
        st.subheader("Database Overview")
        st.dataframe(pd.DataFrame({
            "Database Component": ["Entities", "Provider Bridges"],
            "Records": [entities_count, bridges_count],
        }), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.subheader("Entity Type Breakdown")
    if not entity_summary.empty:
        fig = px.bar(entity_summary, x="entity_type", y="total", color="entity_type", text="total")
        fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f", plot_bgcolor="#08111f")
        st.plotly_chart(fig, use_container_width=True)


# ------------------------- PROVIDER ANALYSIS -------------------------

elif page == "🔗 Provider Analysis":
    st.title("🔗 Provider Analysis")
    st.caption("Measure how external football data providers are connected to Reep identities.")

    if not table_exists("bridges"):
        st.warning("Bridges table was not found.")
    else:
        bridge_cols = get_columns("bridges")
        if not {"provider", "reep_id"}.issubset(bridge_cols):
            st.error("The bridges table is missing provider or reep_id.")
        else:
            left, right = st.columns(2)
            with left:
                entity_types = []
                if "entity_type" in bridge_cols:
                    entity_types = con.execute("""
                        SELECT DISTINCT entity_type FROM reep.main.bridges
                        WHERE entity_type IS NOT NULL ORDER BY entity_type
                    """).df()["entity_type"].astype(str).tolist()
                selected_types = st.multiselect("Entity type", entity_types, default=entity_types)
            with right:
                providers = con.execute("""
                    SELECT DISTINCT provider FROM reep.main.bridges
                    WHERE provider IS NOT NULL ORDER BY provider
                """).df()["provider"].astype(str).tolist()
                selected_providers = st.multiselect("Providers", providers, default=providers)

            conditions, params = [], []
            if "entity_type" in bridge_cols:
                if selected_types:
                    conditions.append("entity_type IN (" + ",".join(["?"] * len(selected_types)) + ")")
                    params.extend(selected_types)
                else:
                    conditions.append("1=0")
            if selected_providers:
                conditions.append("provider IN (" + ",".join(["?"] * len(selected_providers)) + ")")
                params.extend(selected_providers)
            else:
                conditions.append("1=0")
            where_sql = " WHERE " + " AND ".join(conditions) if conditions else ""
            namespace_expr = "COUNT(DISTINCT namespace)" if "namespace" in bridge_cols else "0"

            provider_data = con.execute(f"""
                SELECT provider, COUNT(*) AS connections,
                       COUNT(DISTINCT reep_id) AS linked_reep_ids,
                       {namespace_expr} AS namespaces
                FROM reep.main.bridges {where_sql}
                GROUP BY provider ORDER BY connections DESC
            """, params).df()
            linked_ids = int(con.execute(
                f"SELECT COUNT(DISTINCT reep_id) FROM reep.main.bridges {where_sql}",
                params
            ).fetchone()[0])
            total = int(provider_data["connections"].sum()) if not provider_data.empty else 0
            m1, m2, m3 = st.columns(3)
            m1.metric("Connections in selection", f"{total:,}")
            m2.metric("Linked Reep IDs", f"{linked_ids:,}")
            m3.metric("Providers selected", f"{len(provider_data):,}")

            if provider_data.empty:
                st.info("No records match the selected filters.")
            else:
                chart_col, table_col = st.columns([1.2, 1])
                with chart_col:
                    st.subheader("Provider Connection Ranking")
                    fig = px.bar(
                        provider_data.sort_values("connections"),
                        x="connections", y="provider", orientation="h",
                        text="connections", color="connections",
                        color_continuous_scale="Blues",
                    )
                    fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f",
                                      plot_bgcolor="#08111f", yaxis_title="",
                                      coloraxis_showscale=False)
                    st.plotly_chart(fig, use_container_width=True)
                with table_col:
                    st.subheader("Provider Coverage")
                    coverage = provider_data.copy()
                    coverage["connections per Reep ID"] = (
                        coverage["connections"] /
                        coverage["linked_reep_ids"].replace(0, pd.NA)
                    ).round(2)
                    st.dataframe(coverage, use_container_width=True, hide_index=True)
                st.download_button(
                    "⬇ Download Provider Summary CSV",
                    provider_data.to_csv(index=False),
                    "reep_provider_summary.csv", "text/csv"
                )

                if "entity_type" in bridge_cols:
                    st.markdown("---")
                    st.subheader("Provider Coverage by Entity Type")
                    type_data = con.execute(f"""
                        SELECT provider, entity_type, COUNT(*) AS connections,
                               COUNT(DISTINCT reep_id) AS linked_reep_ids
                        FROM reep.main.bridges {where_sql}
                        GROUP BY provider, entity_type
                        ORDER BY provider, connections DESC
                    """, params).df()
                    if not type_data.empty:
                        fig = px.bar(type_data, x="provider", y="connections",
                                     color="entity_type", barmode="stack",
                                     hover_data=["linked_reep_ids"])
                        fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f",
                                          plot_bgcolor="#08111f")
                        st.plotly_chart(fig, use_container_width=True)
                        st.dataframe(type_data, use_container_width=True, hide_index=True)
                        st.download_button(
                            "⬇ Download Entity Type Breakdown",
                            type_data.to_csv(index=False),
                            "reep_provider_by_entity_type.csv", "text/csv"
                        )

                if "namespace" in bridge_cols:
                    st.markdown("---")
                    st.subheader("Namespace Breakdown")
                    namespace_data = con.execute(f"""
                        SELECT provider, namespace, COUNT(*) AS connections
                        FROM reep.main.bridges {where_sql}
                        GROUP BY provider, namespace
                        ORDER BY connections DESC LIMIT 100
                    """, params).df()
                    st.dataframe(namespace_data, use_container_width=True, hide_index=True)
                    st.download_button(
                        "⬇ Download Namespace Breakdown",
                        namespace_data.to_csv(index=False),
                        "reep_provider_namespaces.csv", "text/csv"
                    )


# ------------------------- PLAYER EXPLORER -------------------------

elif page == "👤 Player Explorer":
    st.title("👤 Player Identity Explorer")
    st.caption("Find a player and inspect every Reep-linked provider ID and destination.")

    if not table_exists("entities") or not table_exists("bridges"):
        st.warning("The entities or bridges table was not found.")
    else:
        entity_cols, bridge_cols = get_columns("entities"), get_columns("bridges")
        if not {"reep_id", "canonical_name", "entity_type"}.issubset(entity_cols):
            st.error("The entities table must contain reep_id, canonical_name and entity_type.")
        elif not {"reep_id", "provider", "external_id"}.issubset(bridge_cols):
            st.error("The bridges table must contain reep_id, provider and external_id.")
        else:
            search = st.text_input("Search player", placeholder="Enter player name...")
            if search.strip():
                players = con.execute("""
                    SELECT reep_id, canonical_name
                    FROM reep.main.entities
                    WHERE entity_type = 'player' AND canonical_name ILIKE ?
                    ORDER BY canonical_name LIMIT 100
                """, [f"%{search.strip()}%"]).df()
                st.subheader("Search Results")
                st.caption(f"{len(players):,} matching player records (maximum 100).")
                if players.empty:
                    st.info("No player matched that search. Try another spelling.")
                else:
                    ids = players["reep_id"].astype(str).tolist()
                    selected_id = st.selectbox(
                        "Select player", ids,
                        format_func=lambda rid: (
                            f"{players.loc[players['reep_id'].astype(str) == rid, 'canonical_name'].iloc[0]} · {rid}"
                        ),
                    )
                    selected_name = str(players.loc[
                        players["reep_id"].astype(str) == selected_id, "canonical_name"
                    ].iloc[0])
                    st.markdown("---")
                    st.header(selected_name)
                    st.code(selected_id)
                    links = con.execute("""
                        SELECT * FROM reep.main.bridges
                        WHERE reep_id = ?
                        ORDER BY provider, namespace, external_id
                    """, [selected_id]).df()

                    if links.empty:
                        st.info("This player has no provider connections in the bridges table.")
                    else:
                        display_links = build_player_link_table(links, selected_name)
                        direct_count = int((display_links["Link type"] == "Direct profile").sum())
                        search_count = int((display_links["Link type"] == "Search").sum())
                        data_count = int((display_links["Link type"] == "API / Data Source").sum())
                        m1, m2, m3, m4 = st.columns(4)
                        m1.metric("Total connections", f"{len(display_links):,}")
                        m2.metric("Providers", f"{display_links['provider'].nunique():,}")
                        m3.metric("Direct profiles", f"{direct_count:,}")
                        m4.metric("API / Data Sources", f"{data_count:,}")
                        st.caption(
                            "Direct profile = recognized URL pattern. Search = targeted web search, "
                            "not a confirmed profile. API / Data Source = provider platform."
                        )
                        provider_options = sorted(display_links["provider"].dropna().astype(str).unique())
                        provider_filter = st.multiselect("Filter providers", provider_options, default=provider_options)
                        filtered = display_links[display_links["provider"].astype(str).isin(provider_filter)].copy()
                        link_options = [x for x in ["Direct profile", "Search", "API / Data Source"]
                                        if x in filtered["Link type"].astype(str).unique()]
                        link_filter = st.multiselect("Filter link type", link_options, default=link_options)
                        filtered = filtered[filtered["Link type"].isin(link_filter)].copy()

                        st.dataframe(
                            filtered,
                            column_config={
                                "Open destination": st.column_config.LinkColumn(
                                    "Open", display_text="Open",
                                    help="Open the provider profile or targeted search"
                                )
                            },
                            use_container_width=True, hide_index=True
                        )
                        st.download_button(
                            "⬇ Download Player Connections CSV",
                            filtered.to_csv(index=False),
                            f"{re.sub(r'[^A-Za-z0-9_-]+', '_', selected_name)}_connections.csv",
                            "text/csv"
                        )
                        st.markdown("---")
                        st.subheader("Quick links by provider")
                        for provider_name, group in filtered.groupby("provider", dropna=False, sort=True):
                            with st.expander(f"{provider_name} · {len(group)} connection(s)"):
                                for _, row in group.iterrows():
                                    label = f"{row.get('Destination', 'Source')} · ID: {row.get('external_id', '')}"
                                    ns = str(row.get("namespace", "") or "")
                                    if ns and ns.lower() not in {"nan", "none"}:
                                        label += f" · {ns}"
                                    st.markdown(f"**{label}**")
                                    st.caption(str(row.get("Link type", "")))
                                    url = str(row.get("Open destination", ""))
                                    if url:
                                        st.link_button(
                                            f"Open {provider_name}",
                                            url,
                                            key=f"plink_{selected_id}_{provider_name}_{row.get('external_id')}_{row.get('namespace')}"
                                        )
                        if "provider" in links.columns:
                            counts = links.groupby("provider").size().reset_index(name="connections")
                            fig = px.bar(counts.sort_values("connections"), x="connections",
                                         y="provider", orientation="h", text="connections",
                                         color="connections", color_continuous_scale="Blues")
                            fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f",
                                              plot_bgcolor="#08111f", yaxis_title="",
                                              coloraxis_showscale=False)
                            st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("Enter a player's name above to inspect their provider connections.")


# ------------------------- PLAYER STATISTICS / API-FOOTBALL -------------------------

elif page == "📊 Player Statistics":
    st.title("📊 Player Statistics")
    st.caption(
        "Player performance analysis powered by API-Football. Reep identity links "
        "remain available in Player Explorer; performance figures are sourced separately."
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
    SEASONS = [2026, 2025, 2024, 2023, 2022]

    with st.expander("🔑 API-Football connection", expanded=False):
        st.markdown(
            "Enter your API-Football key or save it in Streamlit secrets as "
            "`API_FOOTBALL_KEY`. Never paste the key into your GitHub source code."
        )
        saved_key = ""
        try:
            saved_key = st.secrets.get("API_FOOTBALL_KEY", "")
        except Exception:
            pass
        api_key = st.text_input(
            "API key", value=saved_key, type="password",
            placeholder="Paste your API-Football key", key="v26_api_key"
        )
        st.caption("API usage depends on your API-Football plan. Each selected competition and season can trigger a separate request for each player search; selecting multiple leagues and seasons increases usage.")

    if "v26_api_key" not in st.session_state:
        st.session_state["v26_api_key"] = saved_key if 'saved_key' in locals() else ""

    col1, col2 = st.columns(2)
    with col1:
        selected_seasons = st.multiselect(
            "Seasons to analyse", SEASONS, default=[2026],
            help="Choose multiple seasons to compare a player's performance over time. 2026 represents the 2026/27 season where supported by API-Football."
        )
    with col2:
        selected_competitions = st.multiselect(
            "Competitions",
            list(COMPETITIONS.keys()) + ["Other leagues (global search)"],
            default=["Premier League", "La Liga", "Serie A", "Bundesliga", "Ligue 1"],
        )

    player_query = st.text_input(
        "Player name", placeholder="e.g. Dusan Vlahovic, Erling Haaland, Lamine Yamal",
        key="v26_player_query"
    )
    compare_query = st.text_input(
        "Compare with another player (optional)",
        placeholder="e.g. Lautaro Martinez", key="v26_compare_query"
    )
    normalized_query = clean_ascii_search(player_query)
    normalized_compare = clean_ascii_search(compare_query)
    if player_query.strip() and normalized_query != player_query.strip():
        st.caption(f"API search text: **{normalized_query}** (normalized for API-Football search rules)")

    @st.cache_data(ttl=21600, show_spinner=False)
    def api_football_search_v26(api_token, query, selected_leagues, selected_seasons_arg):
        rows, errors = [], []
        safe_query = clean_ascii_search(query)
        if not safe_query:
            return rows, ["Enter a player name using letters and numbers."]
        targets = [
            (name, None if name == "Other leagues (global search)" else COMPETITIONS.get(name))
            for name in selected_leagues
        ]
        for season_value in selected_seasons_arg:
            for league_name, league_id in targets:
                params = {"search": safe_query, "season": int(season_value)}
                if league_id is not None:
                    params["league"] = int(league_id)
                url = "https://v3.football.api-sports.io/players?" + urlencode(params)
                request = urllib.request.Request(
                    url,
                    headers={
                        "x-apisports-key": api_token,
                        "User-Agent": "Reep-Football-Data-Lab/2.6",
                    },
                )
                try:
                    with urllib.request.urlopen(request, timeout=30) as response:
                        payload = json.loads(response.read().decode("utf-8"))
                    api_errors = payload.get("errors") or {}
                    if api_errors:
                        if isinstance(api_errors, dict):
                            detail = "; ".join(f"{k}: {v}" for k, v in api_errors.items())
                        else:
                            detail = str(api_errors)
                        errors.append(f"{league_name} ({season_value}): {detail}")
                        continue
                    for item in payload.get("response", []) or []:
                        player = item.get("player") or {}
                        for stat in item.get("statistics", []) or [{}]:
                            league = stat.get("league") or {}
                            games = stat.get("games") or {}
                            goals = stat.get("goals") or {}
                            shots = stat.get("shots") or {}
                            passes = stat.get("passes") or {}
                            tackles = stat.get("tackles") or {}
                            duels = stat.get("duels") or {}
                            dribbles = stat.get("dribbles") or {}
                            fouls = stat.get("fouls") or {}
                            cards = stat.get("cards") or {}
                            rows.append({
                                "player_id": player.get("id"),
                                "Search query": safe_query,
                                "Player": player.get("name"),
                                "Age": player.get("age"),
                                "Nationality": player.get("nationality"),
                                "Position": games.get("position"),
                                "Team": (stat.get("team") or {}).get("name"),
                                "Competition": league.get("name") or league_name,
                                "League ID": league.get("id") or league_id,
                                "Season": league.get("season") or season_value,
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
                            })
                except urllib.error.HTTPError as exc:
                    detail = exc.read().decode("utf-8", errors="replace")[:250]
                    errors.append(f"{league_name} ({season_value}): HTTP {exc.code} — {detail}")
                except Exception as exc:
                    errors.append(f"{league_name} ({season_value}): {type(exc).__name__}: {exc}")
        return rows, errors

    def add_advanced_metrics(frame):
        frame = frame.copy()
        numeric = ["Minutes", "Goals", "Assists", "Shots", "Shots on target",
                   "Key passes", "Tackles", "Interceptions", "Dribbles successful"]
        for col in numeric:
            if col in frame.columns:
                frame[col] = pd.to_numeric(frame[col], errors="coerce")
        mins = frame["Minutes"].replace({0: pd.NA}) if "Minutes" in frame.columns else pd.Series(pd.NA, index=frame.index)
        for source, target in [
            ("Goals", "Goals / 90"), ("Assists", "Assists / 90"),
            ("Shots", "Shots / 90"), ("Shots on target", "Shots on target / 90"),
            ("Key passes", "Key passes / 90"), ("Tackles", "Tackles / 90"),
        ]:
            if source in frame.columns:
                frame[target] = (frame[source] * 90 / mins).round(2)
        if "Goals" in frame.columns and "Shots" in frame.columns:
            frame["Goals per shot"] = (frame["Goals"] / frame["Shots"].replace({0: pd.NA})).round(3)
        if "Shots on target" in frame.columns and "Shots" in frame.columns:
            frame["Shot accuracy %"] = (100 * frame["Shots on target"] / frame["Shots"].replace({0: pd.NA})).round(1)
        return frame

    if st.button(
        "🔎 Search player statistics", type="primary",
        disabled=not (st.session_state.get("v26_api_key", "").strip()
                      and normalized_query and selected_competitions and selected_seasons),
        key="v26_search_button"
    ):
        token = st.session_state.get("v26_api_key", "").strip()
        all_rows, all_errors = [], []
        with st.spinner("Searching API-Football... this may take a moment."):
            rows_a, errors_a = api_football_search_v26(
                token, normalized_query, selected_competitions, selected_seasons
            )
            all_rows.extend(rows_a)
            all_errors.extend(errors_a)
            if normalized_compare:
                rows_b, errors_b = api_football_search_v26(
                    token, normalized_compare, selected_competitions, selected_seasons
                )
                all_rows.extend(rows_b)
                all_errors.extend([f"Comparison player — {e}" for e in errors_b])
        st.session_state["v26_rows"] = all_rows
        st.session_state["v26_errors"] = all_errors
        st.session_state["v26_query_done"] = player_query.strip()
        st.session_state["v26_compare_done"] = compare_query.strip()

    rows = st.session_state.get("v26_rows", [])
    errors = st.session_state.get("v26_errors", [])
    if errors:
        with st.expander(f"⚠️ API messages ({len(errors)})", expanded=False):
            for message in errors:
                st.write(message)

    if rows:
        stats_df = pd.DataFrame(rows)
        stats_df = stats_df.drop_duplicates(
            subset=["player_id", "Competition", "Team", "Season"], keep="first"
        )
        stats_df = add_advanced_metrics(stats_df)
        main_name = st.session_state.get("v26_query_done", "")
        compare_name = st.session_state.get("v26_compare_done", "")
        main_search_key = clean_ascii_search(main_name).casefold()
        main_df = stats_df[stats_df["Search query"].astype(str).str.casefold() == main_search_key] if main_name else stats_df
        if main_df.empty:
            main_df = stats_df
        st.success(
            f"Loaded {len(stats_df):,} player/competition/season record(s). "
            f"Main search: {main_name or '—'}."
        )

        labels = main_df.apply(
            lambda r: f"{r['Player']} · {r['Team']} · {r['Competition']} · {int(r['Season'])}",
            axis=1,
        ).tolist()
        selected_label = st.selectbox("Select player record", labels, key="v26_selected_record")
        selected = main_df.iloc[labels.index(selected_label)]
        st.markdown("---")
        st.header(str(selected["Player"]))
        st.caption(
            f"{selected.get('Team', '—')} | {selected.get('Competition', '—')} | "
            f"{selected.get('Position', '—')} | Season {selected.get('Season', '—')}"
        )

        def metric_value(value, digits=1):
            if pd.isna(value):
                return "—"
            if isinstance(value, (float,)):
                return f"{value:.{digits}f}"
            return f"{value:,}" if isinstance(value, (int,)) else str(value)

        metric_groups = [
            [("Appearances", "Appearances"), ("Minutes", "Minutes"),
             ("Goals", "Goals"), ("Assists", "Assists")],
            [("Average rating", "Rating"), ("Shots on target", "Shots on target"),
             ("Key passes", "Key passes"), ("Pass accuracy %", "Pass accuracy")],
        ]
        for group in metric_groups:
            cols = st.columns(4)
            for col, (label, key) in zip(cols, group):
                col.metric(label, metric_value(selected.get(key)))

        st.subheader("⚡ Advanced metrics")
        advanced_keys = ["Goals / 90", "Assists / 90", "Shots / 90",
                         "Shots on target / 90", "Key passes / 90", "Tackles / 90",
                         "Goals per shot", "Shot accuracy %"]
        available_advanced = [key for key in advanced_keys if key in selected.index]
        adv_cols = st.columns(4)
        for i, key in enumerate(available_advanced):
            adv_cols[i % 4].metric(key, metric_value(selected.get(key), 2))
        st.caption("Per-90 values are calculated from the returned totals and minutes. "
                   "Missing provider values remain blank; they are not treated as zero.")

        st.subheader("Season statistics")
        display_cols = [c for c in [
            "Competition", "Season", "Team", "Position", "Appearances", "Minutes", "Rating",
            "Goals", "Assists", "Shots", "Shots on target", "Key passes", "Pass accuracy",
            "Tackles", "Interceptions", "Duels won", "Dribbles successful", "Fouls committed",
            "Yellow cards", "Red cards", "Goals / 90", "Assists / 90", "Shots / 90",
            "Key passes / 90", "Goals per shot", "Shot accuracy %"
        ] if c in main_df.columns]
        st.dataframe(main_df[display_cols], use_container_width=True, hide_index=True)

        st.subheader("📈 Performance charts")
        chart_df = main_df.copy()
        if len(chart_df) > 1:
            chart_df["Season label"] = chart_df["Season"].astype(str) + " · " + chart_df["Competition"].astype(str)
            chart_metric = st.selectbox(
                "Choose metric for chart",
                [c for c in ["Goals", "Assists", "Minutes", "Rating", "Shots on target",
                             "Key passes", "Goals / 90", "Assists / 90"] if c in chart_df.columns],
                key="v26_chart_metric"
            )
            fig = px.bar(chart_df, x="Season label", y=chart_metric, color="Competition",
                         title=f"{chart_metric} by season and competition", text_auto=True)
            fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f",
                              plot_bgcolor="#08111f", xaxis_title="Season / competition")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Select more than one season or competition to unlock trend charts.")

        if compare_name:
            compare_search_key = clean_ascii_search(compare_name).casefold()
            compare_df = stats_df[stats_df["Search query"].astype(str).str.casefold() == compare_search_key]
            if not compare_df.empty:
                st.subheader("⚔️ Player comparison")
                compare_metrics = ["Appearances", "Minutes", "Goals", "Assists", "Rating",
                                   "Shots on target", "Key passes", "Goals / 90", "Assists / 90",
                                   "Shots / 90", "Tackles / 90"]
                compare_metrics = [m for m in compare_metrics if m in stats_df.columns]
                compare_main = main_df.groupby("Season", as_index=False)[compare_metrics].mean(numeric_only=True)
                compare_other = compare_df.groupby("Season", as_index=False)[compare_metrics].mean(numeric_only=True)
                st.caption(f"{main_name} vs {compare_name} · averages across the selected competitions")
                for metric in compare_metrics:
                    left = compare_main[metric].mean() if not compare_main.empty else None
                    right = compare_other[metric].mean() if not compare_other.empty else None
                    a, b = st.columns(2)
                    a.metric(f"{main_name} · {metric}", metric_value(left, 2))
                    b.metric(f"{compare_name} · {metric}", metric_value(right, 2))
                comparison_chart = pd.concat([
                    compare_main.assign(Player=main_name),
                    compare_other.assign(Player=compare_name)
                ], ignore_index=True)
                metric_for_compare = st.selectbox(
                    "Comparison chart metric", compare_metrics, key="v26_compare_metric"
                )
                fig = px.bar(comparison_chart, x="Season", y=metric_for_compare,
                             color="Player", barmode="group",
                             title=f"{metric_for_compare}: player comparison", text_auto=True)
                fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f",
                                  plot_bgcolor="#08111f")
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.warning(f"No comparison records were returned for {compare_name}.")

        st.download_button(
            "⬇ Download player statistics CSV", stats_df.to_csv(index=False),
            f"player_statistics_{re.sub(r'[^A-Za-z0-9_-]+', '_', str(selected['Player']))}.csv",
            "text/csv", key="v26_download_csv"
        )
        st.caption("Source: API-Football. Figures are provider-reported season totals unless marked /90, "
                   "which is calculated by this app. API coverage depends on plan and competition access.")
    elif st.session_state.get("v26_query_done") and not errors:
        st.warning("No records found. Try a shorter spelling, another season, or fewer competitions.")
    else:
        st.info("Enter a player name and choose competitions/seasons. Add a second name if you want a comparison.")


# ------------------------- ENTITY EXPLORER -------------------------

elif page == "🗂 Entity Explorer":
    st.title("🗂 Entity Explorer")
    if table_exists("entities"):
        entity_types = con.execute("""
            SELECT DISTINCT entity_type FROM reep.main.entities
            ORDER BY entity_type
        """).df()["entity_type"].astype(str).tolist()
        selected_type = st.selectbox("Select Entity Type", entity_types)
        limit = st.selectbox("Number of Results", [50, 100, 250, 500, 1000], index=1)
        data = con.execute("""
            SELECT * FROM reep.main.entities
            WHERE entity_type = ? LIMIT ?
        """, [selected_type, int(limit)]).df()
        st.subheader(f"{len(data):,} records — {selected_type}")
        st.dataframe(data, use_container_width=True, hide_index=True)
        st.download_button(
            "⬇ Download Entity CSV", data.to_csv(index=False),
            f"{selected_type}_entities.csv", "text/csv"
        )
    else:
        st.warning("The entities table was not found.")


# ------------------------- DATABASE EXPLORER -------------------------

elif page == "🗄 Database Explorer":
    st.title("🗄 Database Explorer")
    tables = get_tables()
    if not tables:
        st.warning("No tables were found in the Reep database.")
    else:
        selected_table = st.selectbox("Select Table", tables)
        if selected_table:
            columns = get_columns(selected_table)
            st.subheader("Table Structure")
            st.dataframe(pd.DataFrame({"Column": columns}),
                         use_container_width=True, hide_index=True)
            st.subheader("Table Preview")
            limit = st.slider("Rows to display", 10, 500, 100, 10)
            preview = con.execute(
                f"SELECT * FROM reep.main.{selected_table} LIMIT ?",
                [int(limit)]
            ).df()
            st.dataframe(preview, use_container_width=True, hide_index=True)
            st.download_button(
                "⬇ Download Table CSV", preview.to_csv(index=False),
                f"{selected_table}_preview.csv", "text/csv"
            )


# ------------------------- FOOTER -------------------------

st.markdown("---")
st.caption("⚽ Reep Football Data Lab v2.6 | Football Data Intelligence")
