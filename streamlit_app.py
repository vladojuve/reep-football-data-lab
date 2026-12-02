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
st.sidebar.caption("Reep Football Data Lab v2.5.1")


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
        "Search a player and inspect season performance across competitions. "
        "Statistics come from API-Football, separately from Reep identity links."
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
            "Use your API-Football key. Do not paste it into GitHub code. "
            "You can save it in Streamlit secrets as `API_FOOTBALL_KEY`."
        )
        saved_key = ""
        try:
            saved_key = st.secrets.get("API_FOOTBALL_KEY", "")
        except Exception:
            pass
        api_key = st.text_input(
            "API key", value=saved_key, type="password",
            placeholder="Paste your API-Football key"
        )
        st.caption(
            "Your account currently reports a Free plan limit of 100 requests/day. "
            "The seasons available depend on your API plan and endpoint access."
        )

    col1, col2 = st.columns(2)
    with col1:
        # Your Free-plan response indicated access to seasons 2022–2024.
        season = st.selectbox("Season", [2024, 2023, 2022, 2025, 2026], index=0)
    with col2:
        selected_competitions = st.multiselect(
            "Competitions",
            list(COMPETITIONS.keys()) + ["Other leagues (global search)"],
            default=["Premier League", "La Liga", "Serie A", "Bundesliga", "Ligue 1"],
        )

    player_query = st.text_input(
        "Player name",
        placeholder="e.g. Dušan Vlahović, Erling Haaland, Lamine Yamal",
    )
    normalized_query = clean_ascii_search(player_query)
    if player_query.strip() and normalized_query != player_query.strip():
        st.caption(f"API search text: **{normalized_query}** (normalized for API-Football search rules)")

    @st.cache_data(ttl=21600, show_spinner=False)
    def api_football_search(api_token, query, selected_leagues, selected_season):
        rows, errors = [], []
        # The API search field rejects diacritics and punctuation.
        safe_query = clean_ascii_search(query)
        if not safe_query:
            return rows, ["Enter a player name using letters and numbers."]
        targets = [
            (name, None if name == "Other leagues (global search)" else COMPETITIONS.get(name))
            for name in selected_leagues
        ]
        for league_name, league_id in targets:
            params = {"search": safe_query, "season": int(selected_season)}
            if league_id is not None:
                params["league"] = int(league_id)
            url = "https://v3.football.api-sports.io/players?" + urlencode(params)
            request = urllib.request.Request(
                url,
                headers={
                    "x-apisports-key": api_token,
                    "User-Agent": "Reep-Football-Data-Lab/2.5.1",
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
                    errors.append(f"{league_name}: {detail}")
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
                            "Player": player.get("name"),
                            "Age": player.get("age"),
                            "Nationality": player.get("nationality"),
                            "Position": games.get("position"),
                            "Team": (stat.get("team") or {}).get("name"),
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
                        })
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
                errors.append(f"{league_name}: HTTP {exc.code} — {detail}")
            except Exception as exc:
                errors.append(f"{league_name}: {type(exc).__name__}: {exc}")
        return rows, errors

    if st.button(
        "🔎 Search player statistics",
        type="primary",
        disabled=not (api_key.strip() and normalized_query and selected_competitions),
    ):
        with st.spinner("Searching selected competitions..."):
            result_rows, result_errors = api_football_search(
                api_key.strip(), normalized_query, selected_competitions, season
            )
        st.session_state["api_player_rows"] = result_rows
        st.session_state["api_player_errors"] = result_errors
        st.session_state["api_player_query_done"] = player_query.strip()

    if not api_key:
        st.info("Enter your API-Football key to activate player-statistics search. Other Reep pages work without it.")

    rows = st.session_state.get("api_player_rows", [])
    errors = st.session_state.get("api_player_errors", [])
    if errors:
        with st.expander(f"⚠️ Source messages ({len(errors)})", expanded=True):
            for message in errors:
                st.write(message)

    if rows:
        stats_df = pd.DataFrame(rows).drop_duplicates(
            subset=["player_id", "Competition", "Team", "Season"], keep="first"
        )
        st.success(
            f"Found {len(stats_df):,} player/competition record(s) for "
            f"“{st.session_state.get('api_player_query_done', '')}”."
        )
        labels = stats_df.apply(
            lambda r: f"{r['Player']} · {r['Team']} · {r['Competition']} · ID {r['player_id']}",
            axis=1,
        ).tolist()
        selected_label = st.selectbox("Select player record", labels)
        selected = stats_df.iloc[labels.index(selected_label)]
        st.markdown("---")
        st.header(str(selected["Player"]))
        st.caption(
            f"{selected.get('Team', '—')} | {selected.get('Competition', '—')} | "
            f"{selected.get('Position', '—')} | Season {selected.get('Season', season)}"
        )

        metric_sets = [
            [("Appearances", "Appearances"), ("Minutes", "Minutes"),
             ("Goals", "Goals"), ("Assists", "Assists")],
            [("Average rating", "Rating"), ("Shots on target", "Shots on target"),
             ("Key passes", "Key passes"), ("Pass accuracy", "Pass accuracy")],
        ]
        for metric_set in metric_sets:
            cols = st.columns(4)
            for col, (label, key) in zip(cols, metric_set):
                value = selected.get(key)
                col.metric(label, "—" if pd.isna(value) else str(value))

        st.subheader("Season statistics")
        st.dataframe(
            pd.DataFrame([selected.drop(labels=["API competition query"])]),
            use_container_width=True, hide_index=True
        )
        if len(stats_df) > 1:
            st.subheader("Player records across competitions")
            display_cols = [
                "Player", "Team", "Competition", "Position", "Appearances",
                "Minutes", "Rating", "Goals", "Assists", "Shots on target",
                "Key passes", "Pass accuracy", "Tackles", "Interceptions",
            ]
            display_cols = [c for c in display_cols if c in stats_df.columns]
            st.dataframe(stats_df[display_cols], use_container_width=True, hide_index=True)
            chart_df = stats_df.dropna(subset=["Competition"]).copy()
            if not chart_df.empty and "Goals" in chart_df.columns:
                fig = px.bar(chart_df, x="Competition", y="Goals", color="Team",
                             title="Goals by competition", text_auto=True)
                fig.update_layout(template="plotly_dark", paper_bgcolor="#08111f",
                                  plot_bgcolor="#08111f")
                st.plotly_chart(fig, use_container_width=True)

        st.download_button(
            "⬇ Download player statistics CSV",
            stats_df.to_csv(index=False),
            f"player_statistics_{re.sub(r'[^A-Za-z0-9_-]+', '_', str(selected['Player']))}.csv",
            "text/csv",
        )
        st.caption(
            "Source: API-Football. Blank values mean the provider did not return that statistic; "
            "they are not zero."
        )
    elif st.session_state.get("api_player_query_done") and not errors:
        st.warning("No records found. Try a shorter spelling, another season, or different competitions.")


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
st.caption("⚽ Reep Football Data Lab v2.5.1 | Football Data Intelligence")
