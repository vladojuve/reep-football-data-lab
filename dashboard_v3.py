import os
import urllib.request
import duckdb
import pandas as pd
import streamlit as st
import plotly.express as px

# ============================================================
# REEP FOOTBALL DATA LAB v3.0
# Interactive identity-mapping explorer for the Reep Register DB
# ============================================================

st.set_page_config(page_title="Reep Football Data Lab v3.0", page_icon="⚽", layout="wide")

DB_URL = "https://github.com/vladojuve/reep-football-data-lab/releases/download/v1.0/reep-register.duckdb"
DB_PATH = "/tmp/reep-register.duckdb"

st.markdown("""<style>
.stApp {background:#07111f;color:#e8edf5}
[data-testid='stSidebar'] {background:#101b2c}
[data-testid='stMetric'] {background:linear-gradient(135deg,#14243a,#0d1727);padding:16px;border:1px solid #263a55;border-radius:14px}
h1,h2,h3 {color:#f3f6fb}
</style>""", unsafe_allow_html=True)

@st.cache_resource(show_spinner=False)
def load_db():
    if not os.path.exists(DB_PATH):
        req = urllib.request.Request(DB_URL, headers={"User-Agent":"Reep-Football-Data-Lab"})
        with urllib.request.urlopen(req, timeout=300) as response, open(DB_PATH,"wb") as f:
            f.write(response.read())
    return duckdb.connect(f"{DB_PATH}", read_only=True)

try:
    con = load_db()
except Exception as e:
    st.error("Database download/connection failed. Please reload the app or check the database release.")
    st.exception(e)
    st.stop()

@st.cache_data(show_spinner=False)
def get_tables():
    return con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='reep' ORDER BY table_name").df()["table_name"].tolist()

def cols(table):
    try:
        return con.execute(f"DESCRIBE reep.{table}").df()["column_name"].tolist()
    except Exception:
        return []

def count_table(table):
    try:
        return int(con.execute(f"SELECT COUNT(*) FROM reep.{table}").fetchone()[0])
    except Exception:
        return 0

def first_existing(table, candidates):
    available = cols(table)
    for c in candidates:
        if c in available:
            return c
    return None

TABLES = get_tables()
ENTITY_TABLE = next((t for t in TABLES if t in ["entities", "entity"]), None)
BRIDGE_TABLE = next((t for t in TABLES if t in ["bridges", "provider_bridges", "bridge"]), None)

# Sidebar navigation
st.sidebar.markdown("# ⚽ Reep Data Lab")
page = st.sidebar.radio("Navigation", ["🏠 Dashboard", "🔗 Provider Analysis", "👤 Player Explorer", "🏟️ Entity Explorer", "🗄️ Database Explorer"])
st.sidebar.caption("Reep Football Data Lab v3.0")
st.sidebar.markdown("---")
st.sidebar.caption("Identity mapping & provider coverage — not a performance-stat database.")

# Discover core columns dynamically
entity_type_col = first_existing(ENTITY_TABLE, ["entity_type", "type"]) if ENTITY_TABLE else None
entity_id_col = first_existing(ENTITY_TABLE, ["reep_id", "id", "entity_id"]) if ENTITY_TABLE else None
entity_name_col = first_existing(ENTITY_TABLE, ["name", "entity_name", "display_name", "canonical_name"]) if ENTITY_TABLE else None
bridge_provider_col = first_existing(BRIDGE_TABLE, ["provider", "source", "provider_name"]) if BRIDGE_TABLE else None
bridge_id_col = first_existing(BRIDGE_TABLE, ["reep_id", "entity_id", "entity_reep_id"]) if BRIDGE_TABLE else None
bridge_external_col = first_existing(BRIDGE_TABLE, ["external_id", "provider_id", "id_external"]) if BRIDGE_TABLE else None
bridge_type_col = first_existing(BRIDGE_TABLE, ["entity_type", "type"]) if BRIDGE_TABLE else None

# Helpers for metrics
entity_total = count_table(ENTITY_TABLE) if ENTITY_TABLE else 0
bridge_total = count_table(BRIDGE_TABLE) if BRIDGE_TABLE else 0

if page == "🏠 Dashboard":
    st.title("⚽ Reep Football Data Lab")
    st.caption("Football data intelligence • Identity mapping • Provider coverage")
    m1,m2,m3,m4 = st.columns(4)
    m1.metric("Total Entities", f"{entity_total:,}")
    m2.metric("Provider Connections", f"{bridge_total:,}")
    player_count = 0
    if ENTITY_TABLE and entity_type_col:
        try: player_count = int(con.execute(f"SELECT COUNT(*) FROM reep.{ENTITY_TABLE} WHERE lower({entity_type_col})='player'").fetchone()[0])
        except: pass
    m3.metric("Players", f"{player_count:,}")
    m4.metric("Database Tables", len(TABLES))

    st.markdown("## Entity Distribution")
    if ENTITY_TABLE and entity_type_col:
        type_df = con.execute(f"SELECT {entity_type_col} AS entity_type, COUNT(*) AS records FROM reep.{ENTITY_TABLE} GROUP BY 1 ORDER BY records DESC").df()
        left,right = st.columns(2)
        with left:
            st.plotly_chart(px.pie(type_df, names="entity_type", values="records", hole=.58, title="Entities by type"), use_container_width=True)
        with right:
            st.plotly_chart(px.bar(type_df, x="entity_type", y="records", color="entity_type", title="Entity type breakdown", text_auto=True), use_container_width=True)
        st.dataframe(type_df, use_container_width=True, hide_index=True)
    else:
        st.warning("Could not automatically identify the entities table/type column. Open Database Explorer to inspect the schema.")

    st.markdown("## Database Overview")
    overview = pd.DataFrame({"Component":["Entities","Provider Bridges"],"Records":[entity_total,bridge_total]})
    st.dataframe(overview, use_container_width=True, hide_index=True)
    st.info("Reep Register is an identity-linking database. It connects entities and external provider IDs; it does not itself contain full player performance statistics.")

elif page == "🔗 Provider Analysis":
    st.title("🔗 Provider Analysis")
    if BRIDGE_TABLE and bridge_provider_col:
        provider_df = con.execute(f"SELECT {bridge_provider_col} AS provider, COUNT(*) AS connections FROM reep.{BRIDGE_TABLE} GROUP BY 1 ORDER BY connections DESC").df()
        st.metric("Providers detected", len(provider_df))
        st.plotly_chart(px.bar(provider_df.head(30), x="connections", y="provider", orientation="h", color="connections", title="Provider connection ranking"), use_container_width=True)
        st.dataframe(provider_df, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download Provider CSV", provider_df.to_csv(index=False), "reep_provider_connections.csv", "text/csv")
        st.markdown("### Provider filter")
        selected_provider = st.selectbox("Choose provider", provider_df["provider"].astype(str).tolist())
        if bridge_type_col:
            detail = con.execute(f"SELECT {bridge_type_col} AS entity_type, COUNT(*) AS connections FROM reep.{BRIDGE_TABLE} WHERE {bridge_provider_col}=? GROUP BY 1 ORDER BY connections DESC", [selected_provider]).df()
            st.plotly_chart(px.bar(detail, x="entity_type", y="connections", color="entity_type", title=f"{selected_provider}: connections by entity type"), use_container_width=True)
            st.dataframe(detail, use_container_width=True, hide_index=True)
    else:
        st.warning("Provider bridge table/column not detected automatically.")

elif page == "👤 Player Explorer":
    st.title("👤 Player Explorer")
    st.caption("Search Reep player identities and inspect their linked provider IDs.")
    if ENTITY_TABLE and entity_type_col and entity_id_col:
        search = st.text_input("Search player by name or Reep ID", placeholder="Type a name or ID…")
        if entity_name_col:
            base_query = f"SELECT * FROM reep.{ENTITY_TABLE} WHERE lower({entity_type_col})='player'"
            if search:
                base_query += f" AND (CAST({entity_name_col} AS VARCHAR) ILIKE ? OR CAST({entity_id_col} AS VARCHAR) ILIKE ?)"
                player_df = con.execute(base_query + " LIMIT 300", [f"%{search}%",f"%{search}%"]).df()
            else:
                player_df = con.execute(base_query + " LIMIT 100", []).df()
            st.dataframe(player_df, use_container_width=True, hide_index=True)
            if bridge_id_col and bridge_provider_col:
                ids = player_df[entity_id_col].astype(str).tolist()
                if ids:
                    chosen = st.selectbox("Select Reep ID to inspect", ids)
                    links = con.execute(f"SELECT * FROM reep.{BRIDGE_TABLE} WHERE CAST({bridge_id_col} AS VARCHAR)=? ORDER BY {bridge_provider_col}", [chosen]).df()
                    st.markdown("### Linked provider identities")
                    st.dataframe(links, use_container_width=True, hide_index=True)
                    st.download_button("⬇️ Download selected player's provider links", links.to_csv(index=False), "player_provider_links.csv", "text/csv")
        else:
            st.warning("The player name field was not identified. Use Entity Explorer/Database Explorer to inspect available columns.")
    else:
        st.warning("Entities table or key columns could not be detected.")

elif page == "🏟️ Entity Explorer":
    st.title("🏟️ Entity Explorer")
    if ENTITY_TABLE:
        entity_type_options = ["All"]
        if entity_type_col:
            entity_type_options += con.execute(f"SELECT DISTINCT {entity_type_col} FROM reep.{ENTITY_TABLE} ORDER BY 1").df().iloc[:,0].astype(str).tolist()
        chosen_type = st.selectbox("Entity type", entity_type_options)
        limit = st.slider("Maximum rows", 50, 1000, 200, 50)
        q = f"SELECT * FROM reep.{ENTITY_TABLE}"
        params=[]
        if chosen_type != "All" and entity_type_col:
            q += f" WHERE {entity_type_col}=?"; params.append(chosen_type)
        q += f" LIMIT {limit}"
        data = con.execute(q, params).df()
        st.dataframe(data, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download displayed entities CSV", data.to_csv(index=False), "reep_entities.csv", "text/csv")
    else:
        st.warning("Entities table not detected.")

elif page == "🗄️ Database Explorer":
    st.title("🗄️ Database Explorer")
    st.caption("Explore the available Reep database tables, columns, and sample records.")
    st.write("### Tables")
    table_summary = pd.DataFrame({"Table":TABLES,"Rows":[count_table(t) for t in TABLES]})
    st.dataframe(table_summary, use_container_width=True, hide_index=True)
    selected_table = st.selectbox("Select table", TABLES)
    if selected_table:
        st.write("### Schema")
        schema = con.execute(f"DESCRIBE reep.{selected_table}").df()
        st.dataframe(schema, use_container_width=True, hide_index=True)
        sample_limit = st.selectbox("Sample size", [25,50,100,250], index=1)
        sample = con.execute(f"SELECT * FROM reep.{selected_table} LIMIT {sample_limit}").df()
        st.write("### Sample records")
        st.dataframe(sample, use_container_width=True, hide_index=True)
        st.download_button("⬇️ Download sample CSV", sample.to_csv(index=False), f"{selected_table}_sample.csv", "text/csv")

st.markdown("---")
st.caption("Reep Football Data Lab v3.0 • Built with Streamlit, DuckDB, Pandas and Plotly")
