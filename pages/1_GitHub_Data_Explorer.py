
import streamlit as st
import pandas as pd
import requests
import sqlite3
import tempfile
import os
import re
import json
from io import BytesIO
from urllib.parse import urlparse


# =========================================================
# PAGE SETTINGS
# =========================================================

st.set_page_config(
    page_title="GitHub Data Explorer",
    page_icon="🔎",
    layout="wide"
)

st.title("🔎 GitHub Data Explorer")
st.caption(
    "Universal public GitHub database explorer | "
    "CSV · JSON · Parquet · SQLite | Automatic ID relationships"
)

# Povećano sa 50 MB na 150 MB zbog velikih lookup fajlova.
MAX_FILE_SIZE = 150 * 1024 * 1024


# =========================================================
# FRIENDLY COLUMN NAMES
# =========================================================

COLUMN_NAMES = {
    "id": "ID",
    "player_id": "Player ID",
    "team_id": "Team ID",
    "match_id": "Match ID",
    "season_id": "Season ID",
    "league_id": "League ID",
    "country_id": "Country ID",
    "manager_id": "Manager ID",
    "venue_id": "Venue ID",
    "referee_id": "Referee ID",

    "name": "Name",
    "first_name": "First Name",
    "last_name": "Last Name",
    "short_name": "Short Name",
    "position": "Position",
    "date_of_birth": "Date of Birth",
    "nationality": "Nationality",
    "height_cm": "Height (cm)",
    "preferred_foot": "Preferred Foot",
    "shirt_number": "Shirt Number",

    "date": "Date",
    "start_date": "Start Date",
    "end_date": "End Date",
    "created_at": "Created At",
    "updated_at": "Updated At",

    "home_score": "Home Score",
    "away_score": "Away Score",
    "home_team_id": "Home Team ID",
    "away_team_id": "Away Team ID",

    "minutes_played": "Minutes Played",
    "rating": "Player Rating",
    "goals": "Goals",
    "assists": "Assists",
    "shots": "Shots",
    "shots_on_target": "Shots on Target",
    "key_passes": "Key Passes",
    "passes": "Total Passes",
    "total_passes": "Total Passes",
    "pass_accuracy": "Pass Accuracy",
    "tackles": "Tackles",
    "interceptions": "Interceptions",
    "duels_won": "Duels Won",
    "duels_lost": "Duels Lost",
    "fouls_committed": "Fouls Committed",
    "fouls_drawn": "Fouls Drawn",
    "yellow_cards": "Yellow Cards",
    "red_cards": "Red Cards",
    "saves": "Goalkeeper Saves",
    "goalkeeper_saves": "Goalkeeper Saves",
    "goals_conceded": "Goals Conceded",

    "home_team": "Home Team",
    "away_team": "Away Team",
    "current": "Current Season",
    "year": "Year",
    "status": "Status",
    "code": "Code",
    "type": "Type",
}


# =========================================================
# GITHUB REPOSITORY
# =========================================================

def parse_github_url(url):
    parsed = urlparse(url.strip())

    if parsed.netloc.lower() not in [
        "github.com",
        "www.github.com"
    ]:
        raise ValueError("Please enter a valid GitHub repository URL.")

    parts = [p for p in parsed.path.strip("/").split("/") if p]

    if len(parts) < 2:
        raise ValueError("URL must contain owner and repository name.")

    owner = parts[0]
    repo = parts[1].removesuffix(".git")

    return owner, repo


@st.cache_data(ttl=600, show_spinner=False)
def get_repository_files(owner, repo):

    api_url = f"https://api.github.com/repos/{owner}/{repo}"

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "GitHub-Data-Explorer"
    }

    response = requests.get(
        api_url,
        headers=headers,
        timeout=30
    )

    response.raise_for_status()

    metadata = response.json()
    branch = metadata.get("default_branch", "main")

    tree_url = (
        f"https://api.github.com/repos/{owner}/{repo}"
        f"/git/trees/{branch}?recursive=1"
    )

    tree_response = requests.get(
        tree_url,
        headers=headers,
        timeout=60
    )

    tree_response.raise_for_status()

    tree_data = tree_response.json()

    supported_extensions = (
        ".csv",
        ".json",
        ".parquet",
        ".db",
        ".sqlite",
        ".sqlite3"
    )

    files = []

    for item in tree_data.get("tree", []):

        if item.get("type") != "blob":
            continue

        path = item.get("path", "")

        if path.lower().endswith(supported_extensions):

            files.append({
                "path": path,
                "size": item.get("size", 0)
            })

    return metadata, branch, files


# =========================================================
# DOWNLOAD FILE
# =========================================================

@st.cache_data(ttl=600, show_spinner=False)
def download_file(owner, repo, branch, path):

    raw_url = (
        f"https://raw.githubusercontent.com/"
        f"{owner}/{repo}/{branch}/{path}"
    )

    response = requests.get(
        raw_url,
        headers={"User-Agent": "GitHub-Data-Explorer"},
        timeout=180
    )

    response.raise_for_status()

    content = response.content

    if len(content) > MAX_FILE_SIZE:
        raise ValueError(
            f"File is larger than the {MAX_FILE_SIZE // (1024 * 1024)} MB limit."
        )

    return content


# =========================================================
# FILE LOADING
# =========================================================

def load_data(content, file_type):

    if file_type == ".csv":
        return pd.read_csv(
            BytesIO(content),
            low_memory=False
        )

    if file_type == ".json":

        try:
            data = pd.read_json(BytesIO(content))

        except ValueError:
            # Fallback for newline-delimited JSON files.
            data = pd.read_json(BytesIO(content), lines=True)

        if isinstance(data, pd.DataFrame):
            return data

        return pd.DataFrame(data)

    if file_type == ".parquet":
        return pd.read_parquet(BytesIO(content))

    raise ValueError("Unsupported file format.")


def format_size(size):

    if size < 1024:
        return f"{size} B"

    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"

    return f"{size / (1024 * 1024):.1f} MB"


# =========================================================
# LOOKUP HELPERS
# =========================================================

def normalize_id(value):

    if pd.isna(value):
        return None

    value = str(value).strip()

    if not value:
        return None

    # 11812.0 becomes 11812
    if re.fullmatch(r"-?\d+\.0+", value):
        value = value.split(".")[0]

    return value


def find_file(files, filename):

    matches = [
        item["path"]
        for item in files
        if item["path"].split("/")[-1].lower() == filename.lower()
    ]

    if not matches:
        return None

    # Prefer the export folder if multiple files have the same name.
    export_matches = [
        path for path in matches
        if "/export/" in path.lower()
    ]

    if export_matches:
        return export_matches[0]

    return matches[0]


@st.cache_data(ttl=600, show_spinner=False)
def load_lookup_csv(owner, repo, branch, path, columns):

    if not path:
        return pd.DataFrame()

    content = download_file(
        owner,
        repo,
        branch,
        path
    )

    wanted = set(columns)

    df = pd.read_csv(
        BytesIO(content),
        usecols=lambda col: col in wanted,
        low_memory=False
    )

    return df


def make_simple_map(df, id_column, name_column):

    if df.empty:
        return {}

    if id_column not in df.columns or name_column not in df.columns:
        return {}

    result = {}

    for _, row in df[[id_column, name_column]].dropna().iterrows():

        key = normalize_id(row[id_column])
        value = str(row[name_column]).strip()

        if key and value:
            result[key] = value

    return result


# =========================================================
# CLEAN NESTED JSON VALUES
# =========================================================

def extract_display_value(value):
    """
    Convert nested JSON objects such as
    {"id": 16, "name": "Left Midfield"} into readable text.
    Keep the original dataframe unchanged for the technical view.
    """
    if isinstance(value, dict):
        preferred_keys = (
            "name", "full_name", "display_name", "short_name",
            "label", "title", "value", "description"
        )

        for key in preferred_keys:
            if key in value and value[key] not in (None, ""):
                return extract_display_value(value[key])

        # If there is no descriptive field, do not expose a raw JSON blob.
        if value.get("id") is not None:
            return f"Unknown (ID {value['id']})"
        return "—"

    if isinstance(value, (list, tuple)):
        parts = [extract_display_value(item) for item in value]
        parts = [str(item) for item in parts if item not in (None, "", "—")]
        return ", ".join(parts) if parts else "—"

    if value is None:
        return "—"

    try:
        if pd.isna(value):
            return "—"
    except (TypeError, ValueError):
        pass

    if isinstance(value, str):
        text = value.strip()

        if not text:
            return "—"

        # Some repositories store JSON objects as text inside CSV/JSON cells.
        if text.startswith("{") or text.startswith("["):
            try:
                parsed = json.loads(text)
                if isinstance(parsed, (dict, list)):
                    return extract_display_value(parsed)
            except (json.JSONDecodeError, TypeError):
                pass

        if text.lower() in ("none", "null", "nan", "nat"):
            return "—"

        return text

    return value


def clean_nested_dataframe(df):
    """Make every nested JSON/object cell readable."""
    cleaned = df.copy()

    for column in cleaned.columns:
        if (
            pd.api.types.is_object_dtype(cleaned[column])
            or pd.api.types.is_string_dtype(cleaned[column])
        ):
            cleaned[column] = cleaned[column].map(extract_display_value)

    return cleaned


# =========================================================
# EVENT UUID RELATIONSHIPS
# =========================================================

def make_event_relationships_readable(readable_df, original_df):
    """
    Resolve UUIDs in Related Events using event IDs from the same file.
    If a UUID cannot be resolved, show a short neutral label instead
    of exposing a long technical identifier.
    """
    result = readable_df.copy()

    if original_df.empty:
        return result

    # Find the event identifier column.
    id_column = next(
        (
            col for col in original_df.columns
            if str(col).strip().lower() in ("id", "event_id", "event_uuid", "uuid")
        ),
        None
    )

    related_columns = [
        col for col in original_df.columns
        if "related" in str(col).lower()
    ]

    if not related_columns:
        return result

    event_labels = {}

    if id_column:
        for _, row in original_df.iterrows():
            event_id = extract_display_value(row.get(id_column))
            if event_id in (None, "", "—"):
                continue

            parts = []

            for candidate in ("type", "player", "team", "minute", "second", "timestamp"):
                if candidate in original_df.columns:
                    value = extract_display_value(row.get(candidate))
                    if value not in (None, "", "—"):
                        # Avoid repeating generic or empty values.
                        parts.append(str(value))

            label = " | ".join(parts[:4]) if parts else "Event"
            event_labels[str(event_id)] = label

    uuid_pattern = re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-"
        r"[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
        r"[0-9a-fA-F]{12}\b"
    )

    for column in related_columns:
        if column not in result.columns:
            continue

        def replace_related(value):
            if value is None or value == "—":
                return "—"

            text_value = str(value).strip()
            if not text_value:
                return "—"

            # Decode JSON arrays/objects stored as text.
            try:
                parsed = json.loads(text_value)
                if isinstance(parsed, (list, dict)):
                    text_value = json.dumps(parsed)
            except (json.JSONDecodeError, TypeError):
                pass

            matches = uuid_pattern.findall(text_value)

            if matches:
                labels = []
                for event_id in matches:
                    label = event_labels.get(event_id)
                    labels.append(label if label else "Related event")
                return "; ".join(dict.fromkeys(labels))

            # For non-UUID related-event values, use the normal cleaner.
            return extract_display_value(value)

        result[column] = result[column].map(replace_related)

    return result


# =========================================================
# AUTOMATIC RELATIONSHIPS
# =========================================================

def make_readable(
    df,
    owner,
    repo,
    branch,
    files
):

    readable = clean_nested_dataframe(df)
    readable = make_event_relationships_readable(readable, df)

    lookup_messages = []

    # -----------------------------------------------------
    # PLAYER LOOKUP
    # -----------------------------------------------------

    player_map = {}

    if "player_id" in readable.columns:

        player_path = find_file(files, "player.csv")

        if player_path:

            try:
                player_df = load_lookup_csv(
                    owner,
                    repo,
                    branch,
                    player_path,
                    ("id", "name", "first_name", "last_name")
                )

                if "name" in player_df.columns:
                    player_map = make_simple_map(
                        player_df,
                        "id",
                        "name"
                    )

                elif (
                    "first_name" in player_df.columns
                    and "last_name" in player_df.columns
                ):
                    player_df["full_name"] = (
                        player_df["first_name"].fillna("").astype(str)
                        + " "
                        + player_df["last_name"].fillna("").astype(str)
                    ).str.strip()

                    player_map = make_simple_map(
                        player_df,
                        "id",
                        "full_name"
                    )

                if player_map:
                    readable["Player Name"] = (
                        readable["player_id"]
                        .map(lambda x: player_map.get(normalize_id(x)))
                    )

                    lookup_messages.append(
                        f"Players connected: {len(player_map):,}"
                    )

            except Exception as e:
                lookup_messages.append(
                    f"Player lookup unavailable: {e}"
                )

    # -----------------------------------------------------
    # TEAM LOOKUP
    # -----------------------------------------------------

    team_map = {}

    team_path = find_file(files, "team.csv")

    if team_path:

        try:
            team_df = load_lookup_csv(
                owner,
                repo,
                branch,
                team_path,
                ("id", "name", "short_name")
            )

            if "name" in team_df.columns:
                team_map = make_simple_map(
                    team_df,
                    "id",
                    "name"
                )

            if team_map:
                lookup_messages.append(
                    f"Teams connected: {len(team_map):,}"
                )

        except Exception as e:
            lookup_messages.append(
                f"Team lookup unavailable: {e}"
            )

    if "team_id" in readable.columns and team_map:

        readable["Team Name"] = (
            readable["team_id"]
            .map(lambda x: team_map.get(normalize_id(x)))
        )

    if "home_team_id" in readable.columns and team_map:

        readable["Home Team"] = (
            readable["home_team_id"]
            .map(lambda x: team_map.get(normalize_id(x)))
        )

    if "away_team_id" in readable.columns and team_map:

        readable["Away Team"] = (
            readable["away_team_id"]
            .map(lambda x: team_map.get(normalize_id(x)))
        )

    # -----------------------------------------------------
    # MATCH LOOKUP
    # -----------------------------------------------------

    if "match_id" in readable.columns:

        match_path = find_file(files, "match.csv")

        if match_path:

            try:
                match_columns = (
                    "id",
                    "date",
                    "home_team_id",
                    "away_team_id",
                    "home_score",
                    "away_score"
                )

                match_df = load_lookup_csv(
                    owner,
                    repo,
                    branch,
                    match_path,
                    match_columns
                )

                match_map = {}

                required = {
                    "id",
                    "home_team_id",
                    "away_team_id"
                }

                if required.issubset(match_df.columns):

                    for row in match_df.to_dict("records"):

                        match_id = normalize_id(row.get("id"))

                        if not match_id:
                            continue

                        home_id = normalize_id(
                            row.get("home_team_id")
                        )

                        away_id = normalize_id(
                            row.get("away_team_id")
                        )

                        home_name = team_map.get(
                            home_id,
                            f"Team {home_id}" if home_id else "Unknown"
                        )

                        away_name = team_map.get(
                            away_id,
                            f"Team {away_id}" if away_id else "Unknown"
                        )

                        date_value = row.get("date")

                        if pd.notna(date_value):
                            date_text = str(date_value)[:10]
                        else:
                            date_text = "Date unknown"

                        home_score = row.get("home_score")
                        away_score = row.get("away_score")

                        if (
                            pd.notna(home_score)
                            and pd.notna(away_score)
                        ):
                            score = (
                                f"{int(home_score)}-{int(away_score)}"
                            )
                        else:
                            score = "Score unknown"

                        match_map[match_id] = (
                            f"{date_text} | "
                            f"{home_name} – {away_name} | "
                            f"{score}"
                        )

                    if match_map:

                        readable["Match"] = (
                            readable["match_id"]
                            .map(
                                lambda x: match_map.get(
                                    normalize_id(x)
                                )
                            )
                        )

                        lookup_messages.append(
                            f"Matches connected: {len(match_map):,}"
                        )

            except Exception as e:
                lookup_messages.append(
                    f"Match lookup unavailable: {e}"
                )

    # -----------------------------------------------------
    # SEASON LOOKUP
    # -----------------------------------------------------

    if "season_id" in readable.columns:

        season_path = find_file(files, "season.csv")

        if season_path:

            try:
                season_df = load_lookup_csv(
                    owner,
                    repo,
                    branch,
                    season_path,
                    ("id", "name", "year", "league_id")
                )

                if "name" in season_df.columns:
                    season_map = make_simple_map(
                        season_df,
                        "id",
                        "name"
                    )

                elif "year" in season_df.columns:
                    season_map = make_simple_map(
                        season_df,
                        "id",
                        "year"
                    )
                else:
                    season_map = {}

                if season_map:
                    readable["Season"] = (
                        readable["season_id"]
                        .map(
                            lambda x: season_map.get(
                                normalize_id(x)
                            )
                        )
                    )

                    lookup_messages.append(
                        f"Seasons connected: {len(season_map):,}"
                    )

            except Exception as e:
                lookup_messages.append(
                    f"Season lookup unavailable: {e}"
                )

    # -----------------------------------------------------
    # LEAGUE LOOKUP
    # -----------------------------------------------------

    if "league_id" in readable.columns:

        league_path = find_file(files, "league.csv")

        if league_path:

            try:
                league_df = load_lookup_csv(
                    owner,
                    repo,
                    branch,
                    league_path,
                    ("id", "name")
                )

                league_map = make_simple_map(
                    league_df,
                    "id",
                    "name"
                )

                if league_map:
                    readable["League"] = (
                        readable["league_id"]
                        .map(
                            lambda x: league_map.get(
                                normalize_id(x)
                            )
                        )
                    )

                    lookup_messages.append(
                        f"Leagues connected: {len(league_map):,}"
                    )

            except Exception as e:
                lookup_messages.append(
                    f"League lookup unavailable: {e}"
                )

    # -----------------------------------------------------
    # COUNTRY LOOKUP
    # -----------------------------------------------------

    if "country_id" in readable.columns:

        country_path = find_file(files, "country.csv")

        if country_path:

            try:
                country_df = load_lookup_csv(
                    owner,
                    repo,
                    branch,
                    country_path,
                    ("id", "name")
                )

                country_map = make_simple_map(
                    country_df,
                    "id",
                    "name"
                )

                if country_map:
                    readable["Country"] = (
                        readable["country_id"]
                        .map(
                            lambda x: country_map.get(
                                normalize_id(x)
                            )
                        )
                    )

            except Exception as e:
                lookup_messages.append(
                    f"Country lookup unavailable: {e}"
                )

    # -----------------------------------------------------
    # MANAGER LOOKUP
    # -----------------------------------------------------

    if "manager_id" in readable.columns:

        manager_path = find_file(files, "manager.csv")

        if manager_path:

            try:
                manager_df = load_lookup_csv(
                    owner,
                    repo,
                    branch,
                    manager_path,
                    ("id", "name")
                )

                manager_map = make_simple_map(
                    manager_df,
                    "id",
                    "name"
                )

                if manager_map:
                    readable["Manager"] = (
                        readable["manager_id"]
                        .map(
                            lambda x: manager_map.get(
                                normalize_id(x)
                            )
                        )
                    )

            except Exception:
                pass

    # -----------------------------------------------------
    # VENUE LOOKUP
    # -----------------------------------------------------

    if "venue_id" in readable.columns:

        venue_path = find_file(files, "venue.csv")

        if venue_path:

            try:
                venue_df = load_lookup_csv(
                    owner,
                    repo,
                    branch,
                    venue_path,
                    ("id", "name")
                )

                venue_map = make_simple_map(
                    venue_df,
                    "id",
                    "name"
                )

                if venue_map:
                    readable["Venue"] = (
                        readable["venue_id"]
                        .map(
                            lambda x: venue_map.get(
                                normalize_id(x)
                            )
                        )
                    )

            except Exception:
                pass

    # -----------------------------------------------------
    # FRIENDLY COLUMN HEADINGS
    # -----------------------------------------------------

    renamed = {}

    for column in readable.columns:

        if column in COLUMN_NAMES:
            renamed[column] = COLUMN_NAMES[column]

        elif column not in [
            "Player Name",
            "Team Name",
            "Home Team",
            "Away Team",
            "Match",
            "Season",
            "League",
            "Country",
            "Manager",
            "Venue"
        ]:
            renamed[column] = column.replace("_", " ").title()

    readable = readable.rename(columns=renamed)

    # -----------------------------------------------------
    # REMOVE TECHNICAL ID COLUMNS FROM READABLE VIEW
    # Original data is preserved separately.
    # -----------------------------------------------------

    technical_columns = [
        col for col in readable.columns
        if (
            col == "ID"
            or col.endswith(" ID")
            or str(col).strip().lower() in (
                "uuid", "event_uuid", "event_id", "related_event_ids"
            )
        )
    ]

    readable = readable.drop(
        columns=technical_columns,
        errors="ignore"
    )

    # -----------------------------------------------------
    # PRIORITY COLUMN ORDER
    # -----------------------------------------------------

    priority = [
        "Player Name",
        "Team Name",
        "Match",
        "Home Team",
        "Away Team",
        "Season",
        "League",
        "Country",
        "Manager",
        "Venue",
        "Date",
        "Position",
        "Minutes Played",
        "Player Rating",
        "Goals",
        "Assists",
        "Shots",
        "Shots on Target",
        "Key Passes",
        "Tackles",
        "Interceptions",
        "Duels Won",
        "Duels Lost",
        "Total Passes",
        "Pass Accuracy"
    ]

    ordered = [
        col for col in priority
        if col in readable.columns
    ]

    remaining = [
        col for col in readable.columns
        if col not in ordered
    ]

    readable = readable[ordered + remaining]

    return readable, lookup_messages


# =========================================================
# SESSION STATE
# =========================================================

if "repo_metadata" not in st.session_state:
    st.session_state.repo_metadata = None

if "repo_branch" not in st.session_state:
    st.session_state.repo_branch = None

if "repo_files" not in st.session_state:
    st.session_state.repo_files = []

if "repo_owner" not in st.session_state:
    st.session_state.repo_owner = None

if "repo_name" not in st.session_state:
    st.session_state.repo_name = None

if "loaded_path" not in st.session_state:
    st.session_state.loaded_path = None

if "loaded_df" not in st.session_state:
    st.session_state.loaded_df = None

if "readable_df" not in st.session_state:
    st.session_state.readable_df = None

if "lookup_messages" not in st.session_state:
    st.session_state.lookup_messages = []


# =========================================================
# REPOSITORY INPUT
# =========================================================

st.subheader("GitHub repository")

repo_url = st.text_input(
    "GitHub repository URL",
    placeholder="https://github.com/owner/repository"
)

if st.button(
    "🔎 Analyze repository",
    type="primary",
    use_container_width=True
):

    try:

        owner, repo = parse_github_url(repo_url)

        with st.spinner("Analyzing GitHub repository..."):

            metadata, branch, files = get_repository_files(
                owner,
                repo
            )

        st.session_state.repo_metadata = metadata
        st.session_state.repo_branch = branch
        st.session_state.repo_files = files
        st.session_state.repo_owner = owner
        st.session_state.repo_name = repo

        st.session_state.loaded_path = None
        st.session_state.loaded_df = None
        st.session_state.readable_df = None
        st.session_state.lookup_messages = []

        st.success(
            f"Repository analyzed successfully: {len(files)} data files found."
        )

    except Exception as e:
        st.error(f"Repository error: {e}")


# =========================================================
# REPOSITORY OVERVIEW
# =========================================================

if st.session_state.repo_metadata:

    metadata = st.session_state.repo_metadata
    files = st.session_state.repo_files

    st.divider()
    st.subheader("📁 Repository overview")

    col1, col2, col3 = st.columns(3)

    col1.metric(
        "Repository",
        metadata.get("name", "Unknown")
    )

    col2.metric(
        "Data files",
        len(files)
    )

    col3.metric(
        "Default branch",
        st.session_state.repo_branch
    )

    st.caption(
        metadata.get("description")
        or "No repository description available."
    )

    # -----------------------------------------------------
    # FILE LIST
    # -----------------------------------------------------

    st.divider()
    st.subheader("📂 Choose a data file")

    if files:

        file_options = [
            item["path"]
            for item in files
        ]

        selected_path = st.selectbox(
            "Available CSV, JSON, Parquet and SQLite files",
            options=file_options,
            key="selected_file_path"
        )

        selected_info = next(
            (
                item for item in files
                if item["path"] == selected_path
            ),
            None
        )

        if selected_info:

            st.caption(
                f"File size: {format_size(selected_info['size'])}"
            )

        # -------------------------------------------------
        # RESTORED LOAD BUTTON
        # -------------------------------------------------

        if st.button(
            "📥 Load selected file",
            type="primary",
            use_container_width=True
        ):

            try:

                extension = os.path.splitext(
                    selected_path
                )[1].lower()

                with st.spinner(
                    "Downloading and loading selected file..."
                ):

                    content = download_file(
                        st.session_state.repo_owner,
                        st.session_state.repo_name,
                        st.session_state.repo_branch,
                        selected_path
                    )

                    if extension in [
                        ".csv",
                        ".json",
                        ".parquet"
                    ]:

                        df = load_data(
                            content,
                            extension
                        )

                        readable_df, messages = make_readable(
                            df,
                            st.session_state.repo_owner,
                            st.session_state.repo_name,
                            st.session_state.repo_branch,
                            files
                        )

                        st.session_state.loaded_df = df
                        st.session_state.readable_df = readable_df
                        st.session_state.lookup_messages = messages
                        st.session_state.loaded_path = selected_path

                    elif extension in [
                        ".db",
                        ".sqlite",
                        ".sqlite3"
                    ]:

                        st.session_state.loaded_df = None
                        st.session_state.readable_df = None
                        st.session_state.loaded_path = selected_path
                        st.session_state.sqlite_content = content

                st.success("Selected file loaded successfully.")

            except Exception as e:
                st.error(f"Could not load file: {e}")

        # -------------------------------------------------
        # SQLITE VIEW
        # -------------------------------------------------

        if (
            st.session_state.loaded_path == selected_path
            and selected_path.lower().endswith(
                (".db", ".sqlite", ".sqlite3")
            )
        ):

            st.divider()
            st.subheader("🗄️ SQLite database")

            try:

                with tempfile.NamedTemporaryFile(
                    suffix=".db",
                    delete=False
                ) as temp_file:

                    temp_file.write(
                        st.session_state.sqlite_content
                    )

                    temp_path = temp_file.name

                connection = sqlite3.connect(
                    f"file:{temp_path}?mode=ro",
                    uri=True
                )

                tables = pd.read_sql_query(
                    """
                    SELECT name
                    FROM sqlite_master
                    WHERE type='table'
                    ORDER BY name
                    """,
                    connection
                )

                if not tables.empty:

                    table_name = st.selectbox(
                        "Choose database table",
                        tables["name"].tolist()
                    )

                    preview = pd.read_sql_query(
                        f'SELECT * FROM "{table_name}" LIMIT 500',
                        connection
                    )

                    st.write(
                        f"Preview of table: {table_name}"
                    )

                    st.dataframe(
                        preview,
                        use_container_width=True,
                        height=450
                    )

                else:
                    st.info("No tables found in this database.")

                connection.close()
                os.unlink(temp_path)

            except Exception as e:
                st.error(f"SQLite error: {e}")

        # -------------------------------------------------
        # CSV / JSON / PARQUET VIEW
        # -------------------------------------------------

        elif (
            st.session_state.loaded_path == selected_path
            and st.session_state.readable_df is not None
        ):

            df = st.session_state.loaded_df
            readable = st.session_state.readable_df

            st.divider()
            st.subheader("📋 Readable data")

            # METRICS

            m1, m2, m3 = st.columns(3)

            m1.metric(
                "Records",
                f"{len(df):,}"
            )

            m2.metric(
                "Original columns",
                len(df.columns)
            )

            m3.metric(
                "Memory",
                f"{df.memory_usage(deep=True).sum() / (1024 * 1024):.1f} MB"
            )

            # LOOKUP STATUS

            if st.session_state.lookup_messages:

                with st.expander(
                    "🔗 Connected information",
                    expanded=True
                ):

                    for message in st.session_state.lookup_messages:
                        st.write("• " + message)

            # SEARCH

            search_text = st.text_input(
                "🔍 Search player, club, match or other information...",
                key="data_search"
            )

            filtered_df = readable

            if search_text:

                mask = readable.astype(str).apply(
                    lambda column: column.str.contains(
                        search_text,
                        case=False,
                        na=False,
                        regex=False
                    )
                ).any(axis=1)

                filtered_df = readable[mask]

            st.caption(
                f"Showing {len(filtered_df):,} of {len(readable):,} records"
            )

            # COLUMN SELECTOR

            st.subheader("Choose visible columns")

            all_columns = list(readable.columns)

            preferred_columns = [
                "Player Name",
                "Team Name",
                "Match",
                "Season",
                "League",
                "Position",
                "Minutes Played",
                "Player Rating",
                "Goals",
                "Assists",
                "Shots",
                "Key Passes",
                "Tackles",
                "Interceptions",
                "Duels Won",
                "Total Passes",
                "Pass Accuracy"
            ]

            default_columns = [
                col for col in preferred_columns
                if col in all_columns
            ]

            if not default_columns:
                default_columns = all_columns[:12]

            visible_columns = st.multiselect(
                "Columns to display",
                options=all_columns,
                default=default_columns
            )

            if visible_columns:

                st.dataframe(
                    filtered_df[visible_columns],
                    use_container_width=True,
                    height=520,
                    hide_index=True
                )

            else:
                st.warning("Choose at least one column.")

            # EXPORT READABLE DATA

            st.divider()
            st.subheader("📤 Export data")

            col_a, col_b = st.columns(2)

            with col_a:

                readable_csv = readable.to_csv(
                    index=False
                ).encode("utf-8-sig")

                st.download_button(
                    "⬇️ Download readable CSV",
                    data=readable_csv,
                    file_name="readable_data.csv",
                    mime="text/csv",
                    use_container_width=True
                )

            with col_b:

                original_csv = df.to_csv(
                    index=False
                ).encode("utf-8-sig")

                st.download_button(
                    "⬇️ Download original CSV",
                    data=original_csv,
                    file_name="original_data.csv",
                    mime="text/csv",
                    use_container_width=True
                )

            # ORIGINAL TECHNICAL DATA

            st.divider()

            with st.expander(
                "🛠️ Original technical data / IDs"
            ):

                st.caption(
                    "This is the original data exactly as stored in the repository."
                )

                st.dataframe(
                    df.head(500),
                    use_container_width=True,
                    height=450,
                    hide_index=True
                )

                st.write("Original column names:")

                st.code(
                    ", ".join(df.columns.astype(str))
                )

            # STATISTICAL SUMMARY

            with st.expander(
                "📊 Statistical summary"
            ):

                st.write(
                    readable.describe(include="all").T
                )

                numeric_columns = readable.select_dtypes(
                    include="number"
                ).columns.tolist()

                if numeric_columns:

                    chart_column = st.selectbox(
                        "Choose numeric column for chart",
                        numeric_columns
                    )

                    chart_data = (
                        readable[chart_column]
                        .dropna()
                        .value_counts()
                        .head(20)
                    )

                    st.bar_chart(chart_data)

    else:

        st.warning(
            "No supported data files were found in this repository."
        )


# =========================================================
# FOOTER
# =========================================================

st.divider()

st.caption(
    "GitHub Data Explorer | CSV · JSON · Parquet · SQLite | "
    "Automatic ID relationships"
)
