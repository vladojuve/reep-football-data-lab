
import streamlit as st
import pandas as pd
import requests
import sqlite3
import json
import re
import tempfile
import os
from io import BytesIO
from urllib.parse import quote
import plotly.express as px

st.set_page_config(
    page_title="GitHub Data Explorer",
    page_icon="🔎",
    layout="wide"
)

st.title("🔎 GitHub Data Explorer")
st.caption("Universal public GitHub database explorer")

MAX_FILE_SIZE = 50 * 1024 * 1024

# ==========================================
# GITHUB REPOSITORY
# ==========================================

repo_url = st.text_input(
    "GitHub repository URL",
    placeholder="https://github.com/owner/repository"
)

@st.cache_data(ttl=1800, show_spinner=False)
def get_repository_files(owner, repo):

    api = f"https://api.github.com/repos/{owner}/{repo}"
    response = requests.get(api, timeout=30)
    response.raise_for_status()

    metadata = response.json()
    branch = metadata["default_branch"]

    tree_url = (
        f"https://api.github.com/repos/{owner}/{repo}"
        f"/git/trees/{quote(branch, safe='')}?recursive=1"
    )

    tree_response = requests.get(tree_url, timeout=60)
    tree_response.raise_for_status()

    tree_data = tree_response.json()
    files = []

    for item in tree_data.get("tree", []):

        if item.get("type") != "blob":
            continue

        path = item["path"]
        size = item.get("size", 0)
        extension = path.lower().rsplit(".", 1)[-1]

        if extension in [
            "csv", "json", "parquet", "sqlite", "db"
        ]:
            files.append({
                "path": path,
                "size": size,
                "type": extension
            })

    return metadata, branch, files, tree_data.get("truncated", False)


@st.cache_data(ttl=1800, show_spinner=False)
def download_file(owner, repo, branch, path):

    url = (
        "https://raw.githubusercontent.com/"
        f"{owner}/{repo}/{quote(branch, safe='')}/"
        f"{quote(path, safe='/')}"
    )

    response = requests.get(url, timeout=120)
    response.raise_for_status()

    if len(response.content) > MAX_FILE_SIZE:
        raise ValueError("File exceeds the 50 MB preview limit.")

    return response.content


def format_size(size):

    if size < 1024:
        return f"{size} B"

    if size < 1024**2:
        return f"{size / 1024:.1f} KB"

    return f"{size / 1024**2:.1f} MB"


# ==========================================
# LOAD DATA
# ==========================================

def load_data(content, file_type):

    if file_type == "csv":
        return pd.read_csv(
            BytesIO(content),
            low_memory=False
        )

    if file_type == "json":

        data = json.loads(content.decode("utf-8"))

        if isinstance(data, list):
            return pd.json_normalize(data)

        if isinstance(data, dict):

            for key, value in data.items():

                if isinstance(value, list):
                    return pd.json_normalize(value)

            return pd.json_normalize(data)

    if file_type == "parquet":
        return pd.read_parquet(BytesIO(content))

    raise ValueError("Unsupported data format.")


# ==========================================
# AUTOMATIC LOOKUP TABLES
# ==========================================

@st.cache_data(ttl=1800, show_spinner=False)
def get_lookup_table(owner, repo, branch, files, filename):

    matches = [
        f for f in files
        if f["path"].split("/")[-1].lower() == filename.lower()
    ]

    if not matches:
        return pd.DataFrame()

    try:

        content = download_file(
            owner,
            repo,
            branch,
            matches[0]["path"]
        )

        return pd.read_csv(
            BytesIO(content),
            low_memory=False
        )

    except Exception:
        return pd.DataFrame()


def make_map(table, id_col, name_col):

    if table.empty:
        return {}

    if id_col not in table.columns:
        return {}

    if name_col not in table.columns:
        return {}

    temp = table[[id_col, name_col]].dropna(subset=[id_col])
    temp = temp.drop_duplicates(subset=[id_col])

    return temp.set_index(id_col)[name_col].to_dict()


def make_readable(df, owner, repo, branch, files):

    result = df.copy()

    # Load reference tables
    players = get_lookup_table(
        owner, repo, branch, files, "player.csv"
    )

    teams = get_lookup_table(
        owner, repo, branch, files, "team.csv"
    )

    matches = get_lookup_table(
        owner, repo, branch, files, "match.csv"
    )

    seasons = get_lookup_table(
        owner, repo, branch, files, "season.csv"
    )

    leagues = get_lookup_table(
        owner, repo, branch, files, "league.csv"
    )

    countries = get_lookup_table(
        owner, repo, branch, files, "country.csv"
    )

    managers = get_lookup_table(
        owner, repo, branch, files, "manager.csv"
    )

    # Build ID maps
    player_map = make_map(players, "id", "name")
    team_map = make_map(teams, "id", "name")
    season_map = make_map(seasons, "id", "name")
    league_map = make_map(leagues, "id", "name")
    country_map = make_map(countries, "id", "name")
    manager_map = make_map(managers, "id", "name")

    # Normalize numeric/string IDs for reliable matching
    def map_values(series, mapping):

        if not mapping:
            return pd.Series(
                [None] * len(series),
                index=series.index
            )

        normalized = {
            str(k): v for k, v in mapping.items()
        }

        return series.map(
            lambda x: normalized.get(str(x))
            if pd.notna(x) else None
        )

    # Match descriptions
    match_map = {}

    if not matches.empty and "id" in matches.columns:

        for _, row in matches.iterrows():

            home_id = row.get("home_team_id")
            away_id = row.get("away_team_id")

            home = team_map.get(home_id)
            away = team_map.get(away_id)

            if home is None or away is None:
                continue

            date = row.get("date", "")

            score = ""

            hs = row.get("home_score")
            aws = row.get("away_score")

            if pd.notna(hs) and pd.notna(aws):
                score = f" ({hs}-{aws})"

            match_map[str(row["id"])] = (
                f"{date} | {home} - {away}{score}"
            )

    # Player
    if "player_id" in result.columns:
        result["Player name"] = map_values(
            result["player_id"], player_map
        )

    # Team
    if "team_id" in result.columns:
        result["Team name"] = map_values(
            result["team_id"], team_map
        )

    # Home team
    if "home_team_id" in result.columns:
        result["Home team"] = map_values(
            result["home_team_id"], team_map
        )

    # Away team
    if "away_team_id" in result.columns:
        result["Away team"] = map_values(
            result["away_team_id"], team_map
        )

    # Match
    if "match_id" in result.columns:
        result["Match"] = map_values(
            result["match_id"], match_map
        )

    # Season
    if "season_id" in result.columns:
        result["Season"] = map_values(
            result["season_id"], season_map
        )

    # League through season
    if (
        "season_id" in result.columns
        and not seasons.empty
        and "league_id" in seasons.columns
    ):

        season_league_map = make_map(
            seasons, "id", "league_id"
        )

        result["League"] = map_values(
            result["season_id"],
            {
                str(k): league_map.get(v)
                for k, v in season_league_map.items()
            }
        )

    # Country
    if "country_id" in result.columns:
        result["Country"] = map_values(
            result["country_id"], country_map
        )

    # Manager
    if "manager_id" in result.columns:
        result["Manager name"] = map_values(
            result["manager_id"], manager_map
        )

    return result


# ==========================================
# FRIENDLY COLUMN NAMES
# ==========================================

COLUMN_NAMES = {

    "player_id": "Player ID",
    "team_id": "Team ID",
    "match_id": "Match ID",
    "season_id": "Season ID",
    "league_id": "League ID",

    "minutes_played": "Minutes played",
    "rating": "Player rating",

    "goals": "Goals",
    "assists": "Assists",
    "shots": "Shots",
    "shots_on_target": "Shots on target",

    "key_passes": "Key passes",
    "passes": "Total passes",
    "pass_accuracy": "Pass accuracy",

    "tackles": "Tackles",
    "interceptions": "Interceptions",

    "duels_won": "Duels won",
    "duels_lost": "Duels lost",

    "yellow_cards": "Yellow cards",
    "red_cards": "Red cards",

    "saves": "Goalkeeper saves",
    "goals_conceded": "Goals conceded",

    "home_team_id": "Home team ID",
    "away_team_id": "Away team ID",

    "home_score": "Home score",
    "away_score": "Away score",

    "date": "Match date",
    "name": "Name",
    "position": "Position",
    "nationality": "Nationality"
}


def friendly_columns(df):

    return df.rename(
        columns={
            c: COLUMN_NAMES.get(c, c.replace("_", " ").title())
            for c in df.columns
        }
    )


# ==========================================
# ANALYZE REPOSITORY
# ==========================================

if st.button("🔍 Analyze repository", type="primary"):

    match_url = re.match(
        r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+)",
        repo_url.strip()
    )

    if not match_url:

        st.error("Enter a valid GitHub repository URL.")
        st.stop()

    owner, repo = match_url.groups()
    repo = repo.removesuffix(".git")

    try:

        with st.spinner("Scanning GitHub repository..."):

            metadata, branch, files, truncated = (
                get_repository_files(owner, repo)
            )

        st.session_state["repo_owner"] = owner
        st.session_state["repo_name"] = repo
        st.session_state["repo_branch"] = branch
        st.session_state["repo_files"] = files
        st.session_state["repo_metadata"] = metadata
        st.session_state["repo_truncated"] = truncated

        st.session_state.pop("loaded_data", None)
        st.session_state.pop("loaded_path", None)

    except Exception as e:

        st.error(f"Repository scan failed: {e}")
        st.stop()


# ==========================================
# REPOSITORY OVERVIEW
# ==========================================

if "repo_files" in st.session_state:

    metadata = st.session_state["repo_metadata"]
    files = st.session_state["repo_files"]

    st.divider()
    st.subheader(f"📁 {metadata['full_name']}")

    c1, c2, c3 = st.columns(3)

    c1.metric(
        "Stars",
        metadata.get("stargazers_count", 0)
    )

    c2.metric(
        "Forks",
        metadata.get("forks_count", 0)
    )

    c3.metric(
        "Data files found",
        len(files)
    )

    if st.session_state.get("repo_truncated"):

        st.warning(
            "GitHub truncated the repository file listing. "
            "Some files may not be shown."
        )

    if not files:

        st.warning("No supported data files found.")

    else:

        file_table = pd.DataFrame(files)

        file_table["File size"] = (
            file_table["size"].apply(format_size)
        )

        st.subheader("📊 Available data files")

        st.dataframe(
            file_table[
                ["path", "type", "File size"]
            ],
            use_container_width=True,
            hide_index=True
        )

        st.divider()
        st.subheader("🗂️ Data Explorer")

        selected_path = st.selectbox(
            "Choose a data file",
            [f["path"] for f in files]
        )

        selected_file = next(
            f for f in files
            if f["path"] == selected_path
        )

        # ==================================
        # SQLITE
        # ==================================

        if selected_file["type"] in ["sqlite", "db"]:

            st.info("SQLite database detected.")

            if selected_file["size"] > MAX_FILE_SIZE:

                st.warning("Database exceeds 50 MB preview limit.")

            elif st.button("Inspect SQLite database"):

                db_path = None

                try:

                    content = download_file(
                        st.session_state["repo_owner"],
                        st.session_state["repo_name"],
                        st.session_state["repo_branch"],
                        selected_path
                    )

                    with tempfile.NamedTemporaryFile(
                        suffix=".db",
                        delete=False
                    ) as temp:

                        temp.write(content)
                        db_path = temp.name

                    db = sqlite3.connect(
                        f"file:{db_path}?mode=ro",
                        uri=True
                    )

                    tables = pd.read_sql_query(
                        "SELECT name FROM sqlite_master "
                        "WHERE type='table' ORDER BY name",
                        db
                    )

                    st.write("Database tables")

                    st.dataframe(
                        tables,
                        use_container_width=True
                    )

                    if not tables.empty:

                        table = st.selectbox(
                            "Choose database table",
                            tables["name"].tolist()
                        )

                        safe_table = (
                            '"' + table.replace('"', '""') + '"'
                        )

                        count = pd.read_sql_query(
                            f"SELECT COUNT(*) AS n FROM {safe_table}",
                            db
                        ).iloc[0, 0]

                        st.metric("Records", f"{count:,}")

                        sample = pd.read_sql_query(
                            f"SELECT * FROM {safe_table} LIMIT 1000",
                            db
                        )

                        st.dataframe(
                            sample,
                            use_container_width=True,
                            hide_index=True
                        )

                    db.close()

                except Exception as e:

                    st.error(f"SQLite error: {e}")

                finally:

                    if db_path and os.path.exists(db_path):
                        os.unlink(db_path)

        # ==================================
        # CSV / JSON / PARQUET
        # ==================================

        elif selected_file["size"] > MAX_FILE_SIZE:

            st.warning(
                "This file exceeds the 50 MB preview limit."
            )

        else:

            try:

                with st.spinner("Loading selected file..."):

                    content = download_file(
                        st.session_state["repo_owner"],
                        st.session_state["repo_name"],
                        st.session_state["repo_branch"],
                        selected_path
                    )

                    df = load_data(
                        content,
                        selected_file["type"]
                    )

                    st.session_state["loaded_data"] = df
                    st.session_state["loaded_path"] = selected_path

            except Exception as e:

                st.error(f"Could not load data: {e}")
                st.stop()

            # ==================================
            # READABLE DATA
            # ==================================

            df = st.session_state["loaded_data"]

            owner = st.session_state["repo_owner"]
            repo = st.session_state["repo_name"]
            branch = st.session_state["repo_branch"]
            files = st.session_state["repo_files"]

            with st.spinner("Connecting IDs to names..."):

                readable_df = make_readable(
                    df,
                    owner,
                    repo,
                    branch,
                    files
                )

            st.divider()
            st.subheader("📋 Readable data")

            a, b, c = st.columns(3)

            a.metric("Records", f"{len(df):,}")
            b.metric("Columns", len(df.columns))

            c.metric(
                "Memory",
                format_size(
                    int(df.memory_usage(deep=True).sum())
                )
            )

            # Show connection status
            readable_columns = [
                "Player name",
                "Team name",
                "Home team",
                "Away team",
                "Match",
                "Season",
                "League",
                "Country",
                "Manager name"
            ]

            found_columns = [
                col for col in readable_columns
                if col in readable_df.columns
            ]

            if found_columns:

                st.success(
                    "Connected information: "
                    + ", ".join(found_columns)
                )

            # Search
            search = st.text_input(
                "🔎 Search readable data",
                placeholder="Player, club, match or other information..."
            )

            display_df = readable_df.copy()

            if search:

                mask = display_df.astype(str).apply(
                    lambda col: col.str.contains(
                        search,
                        case=False,
                        na=False,
                        regex=False
                    )
                ).any(axis=1)

                display_df = display_df[mask]

                st.write(
                    f"Found {len(display_df):,} matching records"
                )

            st.dataframe(
                friendly_columns(display_df).head(1000),
                use_container_width=True,
                hide_index=True
            )

            # Original technical IDs
            with st.expander("🔧 Original technical data / IDs"):

                st.dataframe(
                    df.head(1000),
                    use_container_width=True,
                    hide_index=True
                )

            # ==================================
            # STATISTICAL SUMMARY
            # ==================================

            with st.expander("📊 Statistical summary"):

                numeric = df.select_dtypes(
                    include="number"
                )

                if not numeric.empty:

                    st.dataframe(
                        numeric.describe().T,
                        use_container_width=True
                    )

                else:

                    st.info("No numeric columns available.")

            # ==================================
            # VISUALIZATION
            # ==================================

            numeric_columns = df.select_dtypes(
                include="number"
            ).columns.tolist()

            if numeric_columns:

                st.divider()
                st.subheader("📈 Quick visualization")

                chart_column = st.selectbox(
                    "Choose statistic",
                    numeric_columns
                )

                chart_data = (
                    df[chart_column]
                    .dropna()
                    .value_counts()
                    .head(30)
                    .reset_index()
                )

                chart_data.columns = [
                    "Value",
                    "Records"
                ]

                fig = px.bar(
                    chart_data,
                    x="Value",
                    y="Records",
                    title=COLUMN_NAMES.get(
                        chart_column,
                        chart_column
                    )
                )

                st.plotly_chart(
                    fig,
                    use_container_width=True
                )

            # ==================================
            # EXPORT
            # ==================================

            st.download_button(
                "⬇️ Download readable CSV",
                readable_df.to_csv(
                    index=False
                ).encode("utf-8"),
                file_name="readable_data_export.csv",
                mime="text/csv"
            )

            st.download_button(
                "⬇️ Download original CSV",
                df.to_csv(
                    index=False
                ).encode("utf-8"),
                file_name="original_data_export.csv",
                mime="text/csv"
            )


st.divider()

st.caption(
    "GitHub Data Explorer | "
    "CSV · JSON · Parquet · SQLite | "
    "Automatic ID relationships"
)
