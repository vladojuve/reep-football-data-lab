
import streamlit as st
import pandas as pd
import requests
import sqlite3
import json
import re
from io import BytesIO, StringIO
from urllib.parse import urlparse
import plotly.express as px

st.set_page_config(
    page_title="GitHub Data Explorer",
    page_icon="🔎",
    layout="wide"
)

st.title("🔎 GitHub Data Explorer")
st.caption("Universal public GitHub data browser")

st.markdown("""
Paste a public GitHub repository URL.
The explorer will discover available data files automatically.
""")

# ---------------------------------------
# Repository URL
# ---------------------------------------

repo_url = st.text_input(
    "GitHub repository URL",
    placeholder="https://github.com/owner/repository"
)

MAX_FILE_SIZE = 50 * 1024 * 1024

@st.cache_data(ttl=1800, show_spinner=False)
def get_repository_files(owner, repo):
    api = f"https://api.github.com/repos/{owner}/{repo}"

    response = requests.get(api, timeout=30)
    response.raise_for_status()
    metadata = response.json()

    branch = metadata["default_branch"]

    tree_url = (
        f"https://api.github.com/repos/{owner}/{repo}"
        f"/git/trees/{branch}?recursive=1"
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

        extension = path.lower().split(".")[-1]

        if extension in ["csv", "json", "parquet", "sqlite", "db"]:
            files.append({
                "path": path,
                "size": size,
                "type": extension
            })

    return metadata, branch, files, tree_data.get("truncated", False)


@st.cache_data(ttl=1800, show_spinner=False)
def download_file(owner, repo, branch, path):
    from urllib.parse import quote

    url = (
        f"https://raw.githubusercontent.com/"
        f"{owner}/{repo}/{quote(branch, safe='')}/{quote(path, safe='/')}"
    )

    response = requests.get(url, timeout=120)
    response.raise_for_status()

    if len(response.content) > MAX_FILE_SIZE:
        raise ValueError("File exceeds the 50 MB preview limit.")

    return response.content


def load_data(content, file_type):
    if file_type == "csv":
        return pd.read_csv(BytesIO(content), low_memory=False)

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

    raise ValueError("Unsupported tabular file format.")


def format_size(size):
    if size < 1024:
        return f"{size} B"
    if size < 1024**2:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024**2:.1f} MB"


# ---------------------------------------
# Analyze repository
# ---------------------------------------

if st.button("🔍 Analyze repository", type="primary"):

    match = re.match(
        r"^https?://(?:www\.)?github\.com/([^/]+)/([^/#?]+)",
        repo_url.strip()
    )

    if not match:
        st.error("Enter a valid GitHub repository URL.")
        st.stop()

    owner, repo = match.groups()
    repo = repo.removesuffix(".git")

    try:
        with st.spinner("Scanning GitHub repository..."):
            metadata, branch, files, truncated = get_repository_files(
                owner, repo
            )

        st.session_state["repo_owner"] = owner
        st.session_state["repo_name"] = repo
        st.session_state["repo_branch"] = branch
        st.session_state["repo_files"] = files
        st.session_state["repo_metadata"] = metadata
        st.session_state["repo_truncated"] = truncated

    except Exception as e:
        st.error(f"Repository scan failed: {e}")
        st.stop()


# ---------------------------------------
# Repository overview
# ---------------------------------------

if "repo_files" in st.session_state:

    metadata = st.session_state["repo_metadata"]
    files = st.session_state["repo_files"]

    st.divider()
    st.subheader(f"📁 {metadata['full_name']}")

    c1, c2, c3 = st.columns(3)

    c1.metric("Stars", metadata.get("stargazers_count", 0))
    c2.metric("Forks", metadata.get("forks_count", 0))
    c3.metric("Data files found", len(files))

    if st.session_state.get("repo_truncated"):
        st.warning(
            "GitHub truncated the repository file listing. "
            "Some files may not be shown."
        )

    if not files:
        st.warning("No supported data files were detected.")

    else:
        file_table = pd.DataFrame(files)
        file_table["size_readable"] = file_table["size"].apply(format_size)

        st.subheader("📊 Available data files")
        st.dataframe(
            file_table[["path", "type", "size_readable"]],
            use_container_width=True,
            hide_index=True
        )

        # ---------------------------------------
        # File selector
        # ---------------------------------------

        st.divider()
        st.subheader("🗂️ Data Explorer")

        selected_path = st.selectbox(
            "Select a data file",
            [f["path"] for f in files]
        )

        selected_file = next(
            f for f in files if f["path"] == selected_path
        )

        if selected_file["size"] > MAX_FILE_SIZE:
            st.warning(
                "This file is larger than 50 MB. "
                "The preview is disabled in this version."
            )

        elif selected_file["type"] in ["sqlite", "db"]:
            st.info("SQLite database detected.")

            if st.button("Inspect SQLite database"):
                try:
                    content = download_file(
                        st.session_state["repo_owner"],
                        st.session_state["repo_name"],
                        st.session_state["repo_branch"],
                        selected_path
                    )

                    import tempfile
                    import os

                    with tempfile.NamedTemporaryFile(
                        suffix=".db", delete=False
                    ) as temp:
                        temp.write(content)
                        db_path = temp.name

                    db = sqlite3.connect(
                        f"file:{db_path}?mode=ro", uri=True
                    )

                    tables = pd.read_sql_query(
                        "SELECT name FROM sqlite_master "
                        "WHERE type='table' ORDER BY name",
                        db
                    )

                    st.write("Database tables")
                    st.dataframe(tables, use_container_width=True)

                    if not tables.empty:
                        table = st.selectbox(
                            "Choose SQLite table",
                            tables["name"].tolist()
                        )

                        safe_table = '"' + table.replace('"', '""') + '"'

                        count = pd.read_sql_query(
                            f"SELECT COUNT(*) AS n FROM {safe_table}",
                            db
                        ).iloc[0, 0]

                        st.metric("Table records", f"{count:,}")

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
                    os.unlink(db_path)

                except Exception as e:
                    st.error(f"SQLite inspection failed: {e}")

        else:
            if st.button("📥 Load selected data", type="primary"):
                try:
                    with st.spinner("Downloading and reading data..."):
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

        # ---------------------------------------
        # Display loaded data
        # ---------------------------------------

        if (
            "loaded_data" in st.session_state
            and st.session_state.get("loaded_path") == selected_path
        ):

            df = st.session_state["loaded_data"]

            st.divider()
            st.subheader("📈 Data preview")

            a, b, c = st.columns(3)

            a.metric("Rows", f"{len(df):,}")
            b.metric("Columns", len(df.columns))
            c.metric("Memory", format_size(int(df.memory_usage(deep=True).sum())))

            st.write("Column names")
            st.write(", ".join(map(str, df.columns)))

            st.dataframe(
                df.head(1000),
                use_container_width=True,
                hide_index=True
            )

            # Search
            st.subheader("🔎 Search data")

            search = st.text_input("Search across displayed data")

            if search:
                mask = df.astype(str).apply(
                    lambda col: col.str.contains(
                        search, case=False, na=False, regex=False
                    )
                ).any(axis=1)

                filtered = df[mask]

                st.write(f"Found {len(filtered):,} records")
                st.dataframe(
                    filtered.head(1000),
                    use_container_width=True,
                    hide_index=True
                )

            # Numeric visualization
            numeric_columns = df.select_dtypes(
                include="number"
            ).columns.tolist()

            if numeric_columns:
                st.divider()
                st.subheader("📊 Quick visualization")

                chart_column = st.selectbox(
                    "Choose numeric column",
                    numeric_columns
                )

                chart_data = (
                    df[chart_column]
                    .dropna()
                    .value_counts()
                    .head(30)
                    .reset_index()
                )

                chart_data.columns = ["Value", "Records"]

                fig = px.bar(
                    chart_data,
                    x="Value",
                    y="Records",
                    title=f"Distribution: {chart_column}"
                )

                st.plotly_chart(fig, use_container_width=True)

            st.download_button(
                "⬇️ Download loaded data as CSV",
                df.to_csv(index=False).encode("utf-8"),
                file_name="github_data_export.csv",
                mime="text/csv"
            )

st.divider()
st.caption(
    "GitHub Data Explorer | Public repositories | "
    "CSV · JSON · Parquet · SQLite"
)
