import os, urllib.request, duckdb
import pandas as pd
import streamlit as st
import plotly.express as px

# ============================================================
# REEP FOOTBALL DATA LAB v4.0
# Mobile-friendly database explorer for Reep Register DuckDB
# ============================================================
st.set_page_config(page_title="Reep Football Data Lab v4.0", page_icon="⚽", layout="wide")

st.markdown("""
<style>
.stApp {background:#07111f;color:#e8edf5}
[data-testid="stSidebar"] {background:#101d2e;border-right:1px solid #26384f}
[data-testid="stMetric"] {background:linear-gradient(135deg,#14243a,#0d1727);padding:14px;border:1px solid #263a55;border-radius:12px}
h1,h2,h3 {color:#f3f7fc}
div[data-testid="stDataFrame"] {border:1px solid #263a55;border-radius:10px}
.stButton button {border-radius:9px}
</style>
""", unsafe_allow_html=True)

DB_URL = "https://github.com/vladojuve/reep-football-data-lab/releases/download/v1.0/reep-register.duckdb"
DB_PATH = "/tmp/reep-register-v4.duckdb"

@st.cache_resource(show_spinner=False)
def load_connection():
    if not os.path.exists(DB_PATH) or os.path.getsize(DB_PATH) < 300_000_000:
        temp = DB_PATH + ".download"
        req = urllib.request.Request(DB_URL, headers={"User-Agent":"Reep-Football-Data-Lab-v4"})
        with urllib.request.urlopen(req, timeout=300) as r, open(temp,"wb") as f:
            f.write(r.read())
        os.replace(temp, DB_PATH)
    con = duckdb.connect()
    con.execute(f"ATTACH '{DB_PATH}' AS reep (READ_ONLY)")
    return con

try:
    con = load_connection()
except Exception as e:
    st.error("Database loading/connection failed.")
    st.exception(e)
    st.stop()

@st.cache_data(show_spinner=False)
def get_table_names():
    return con.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_catalog='reep' ORDER BY table_name"
    ).df()["table_name"].tolist()
TABLES = get_table_names()

def cols(table):
    try:
        return con.execute(f"DESCRIBE reep.{table}").df()["column_name"].tolist()
    except Exception:
        return []

def count_table(table):
    try:
        return int(con.execute(f'SELECT COUNT(*) FROM reep."{table}"').fetchone()[0])
    except Exception:
        return None

def safe_df(sql, params=None):
    try:
        return con.execute(sql, params or []).df()
    except Exception as e:
        st.warning(f"Query unavailable: {e}")
        return pd.DataFrame()

def find_table(keywords):
    for t in TABLES:
        if any(k in t.lower() for k in keywords):
            return t
    return None

entities_table = find_table(["entities", "entity"])
bridges_table = find_table(["bridges", "bridge"])

# Sidebar navigation
st.sidebar.markdown("# ⚽ Reep Data Lab")
st.sidebar.caption("Football identity & provider intelligence")
page = st.sidebar.radio("Navigation", [
    "🏠 Dashboard", "🔎 Global Search", "👤 Player Explorer", "🏟️ Team Explorer",
    "🔗 Provider Mapping", "🗂️ Entity Explorer", "🗄️ Database Explorer"
])
st.sidebar.divider()
st.sidebar.caption("Reep Football Data Lab v4.0")

# Dashboard
if page == "🏠 Dashboard":
    st.title("⚽ Reep Football Data Lab")
    st.caption("Football data intelligence • Entity identity • Provider coverage")
    counts = {t: count_table(t) for t in TABLES}
    total_rows = sum(v for v in counts.values() if v is not None)
    ent_count = count_table(entities_table) if entities_table else None
    bridge_count = count_table(bridges_table) if bridges_table else None
    providers = None
    if bridges_table:
        bc = cols(bridges_table)
        pcol = next((c for c in bc if c.lower() in ["provider", "source", "data_provider"]), None)
        if pcol:
            providers = con.execute(f'SELECT COUNT(DISTINCT "{pcol}") FROM reep."{bridges_table}"').fetchone()[0]
    m1,m2,m3,m4 = st.columns(4)
    m1.metric("Database tables", len(TABLES))
    m2.metric("Total rows across tables", f"{total_rows:,}")
    m3.metric("Entities table rows", f"{ent_count:,}" if ent_count is not None else "N/A")
    m4.metric("Bridge/mapping rows", f"{bridge_count:,}" if bridge_count is not None else "N/A")
    st.subheader("Database overview")
    if counts:
        chartdf = pd.DataFrame([{"table":k,"rows":v or 0} for k,v in counts.items()]).sort_values("rows",ascending=False)
        st.plotly_chart(px.bar(chartdf.head(20), x="rows", y="table", orientation="h", title="Largest tables", color="rows"), use_container_width=True)
        st.dataframe(chartdf, use_container_width=True, hide_index=True)
    st.info("Use the navigation to search records, explore entities, inspect provider mappings, and export data.")

# Global search
elif page == "🔎 Global Search":
    st.title("🔎 Global Search")
    q = st.text_input("Search player, team, ID, or name", placeholder="Enter a name or provider ID…")
    search_limit = st.slider("Maximum rows per table", 10, 200, 50, 10)
    if q.strip():
        results=[]
        with st.spinner("Searching database tables…"):
            for t in TABLES:
                c=cols(t)
                searchable=[x for x in c if any(k in x.lower() for k in ["name","player","team","external_id","id","alias"])]
                if not searchable: continue
                for column in searchable[:12]:
                    try:
                        sql=f'SELECT * FROM reep."{t}" WHERE CAST("{column}" AS VARCHAR) ILIKE ? LIMIT {search_limit}'
                        df=con.execute(sql,[f"%{q}%"]).df()
                        if not df.empty:
                            results.append((t,column,df))
                    except Exception: pass
        if not results:
            st.warning("No matching records found in the searchable columns.")
        else:
            st.success(f"Matches found in {len(results)} table/column searches")
            for t,c,df in results:
                with st.expander(f"{t} • matched column: {c} • {len(df)} rows", expanded=len(results)<=3):
                    st.dataframe(df,use_container_width=True,hide_index=True)
                    st.download_button("Download results CSV",df.to_csv(index=False).encode(),f"{t}_search.csv", "text/csv", key=f"dl_{t}_{c}")

# Player explorer
elif page == "👤 Player Explorer":
    st.title("👤 Player Explorer")
    st.caption("Search player records and inspect identity/provider connections.")
    player_table = find_table(["player"])
    if player_table:
        st.write("Detected player-related table:", player_table)
        c=cols(player_table)
        st.write("Columns:", ", ".join(c))
        q=st.text_input("Player name or ID")
        if q:
            name_cols=[x for x in c if any(k in x.lower() for k in ["name","player","external_id","id"])]
            if name_cols:
                conditions=" OR ".join([f'CAST("{x}" AS VARCHAR) ILIKE ?' for x in name_cols[:10]])
                df=safe_df(f'SELECT * FROM reep."{player_table}" WHERE {conditions} LIMIT 100',[f"%{q}%"]*len(name_cols[:10]))
                st.dataframe(df,use_container_width=True,hide_index=True)
                if not df.empty:
                    st.download_button("Export player results CSV",df.to_csv(index=False).encode(),"player_search.csv","text/csv")
            else: st.info("Could not identify searchable name/ID columns automatically.")
    else:
        st.warning("No table with 'player' in its name was detected. Use Global Search or Entity Explorer.")

# Team explorer
elif page == "🏟️ Team Explorer":
    st.title("🏟️ Team Explorer")
    team_table=find_table(["team"])
    if team_table:
        c=cols(team_table)
        st.write(f"Detected table: **{team_table}**")
        st.write("Columns:", ", ".join(c))
        q=st.text_input("Team name or ID")
        if q:
            sc=[x for x in c if any(k in x.lower() for k in ["name","team","external_id","id"])]
            if sc:
                cond=" OR ".join([f'CAST("{x}" AS VARCHAR) ILIKE ?' for x in sc[:10]])
                df=safe_df(f'SELECT * FROM reep."{team_table}" WHERE {cond} LIMIT 100',[f"%{q}%"]*len(sc[:10]))
                st.dataframe(df,use_container_width=True,hide_index=True)
            else: st.info("No obvious searchable team columns detected.")
    else:
        st.warning("No team-named table detected. Try Global Search.")

# Provider mapping
elif page == "🔗 Provider Mapping":
    st.title("🔗 Provider Mapping Explorer")
    bridge=bridges_table
    if not bridge:
        st.warning("No bridge/mapping table detected.")
    else:
        c=cols(bridge)
        st.caption(f"Mapping table: {bridge}")
        st.write("Detected columns:", ", ".join(c))
        df=safe_df(f'SELECT * FROM reep."{bridge}" LIMIT 1')
        provider_col=next((x for x in c if x.lower() in ["provider","source","data_provider"]),None)
        if provider_col:
            summary=safe_df(f'SELECT "{provider_col}" AS provider, COUNT(*) AS connections FROM reep."{bridge}" GROUP BY 1 ORDER BY 2 DESC')
            st.subheader("Provider coverage")
            st.plotly_chart(px.bar(summary.head(30),x="connections",y="provider",orientation="h",color="connections"),use_container_width=True)
            st.dataframe(summary,use_container_width=True,hide_index=True)
        q=st.text_input("Find Reep ID, provider ID, or entity type")
        if q:
            sc=[x for x in c if any(k in x.lower() for k in ["reep_id","external_id","provider","namespace","entity_type","id"])]
            condition=" OR ".join([f'CAST("{x}" AS VARCHAR) ILIKE ?' for x in sc[:12]])
            found=safe_df(f'SELECT * FROM reep."{bridge}" WHERE {condition} LIMIT 300',[f"%{q}%"]*len(sc[:12]))
            st.dataframe(found,use_container_width=True,hide_index=True)
            if not found.empty:
                st.download_button("Export mapping results",found.to_csv(index=False).encode(),"provider_mapping.csv","text/csv")

# Entity explorer
elif page == "🗂️ Entity Explorer":
    st.title("🗂️ Entity Explorer")
    if entities_table:
        c=cols(entities_table)
        st.caption(f"Entity table detected: {entities_table}")
        st.write("Columns:", ", ".join(c))
        q=st.text_input("Search entity by name, ID, type")
        if q:
            sc=[x for x in c if any(k in x.lower() for k in ["name","id","type","entity","label"])]
            cond=" OR ".join([f'CAST("{x}" AS VARCHAR) ILIKE ?' for x in sc[:12]])
            df=safe_df(f'SELECT * FROM reep."{entities_table}" WHERE {cond} LIMIT 200',[f"%{q}%"]*len(sc[:12]))
            st.dataframe(df,use_container_width=True,hide_index=True)
            if not df.empty:
                st.download_button("Export entities CSV",df.to_csv(index=False).encode(),"entities_search.csv","text/csv")
    else:
        st.warning("Entities table was not detected automatically.")

# Database explorer
elif page == "🗄️ Database Explorer":
    st.title("🗄️ Database Explorer")
    st.caption("Inspect table schemas and sample data from the Reep database.")
    selected=st.selectbox("Select table",TABLES)
    if selected:
        st.subheader(f"Schema: {selected}")
        st.dataframe(con.execute(f'DESCRIBE reep."{selected}"').df(),use_container_width=True,hide_index=True)
        rowcount=count_table(selected)
        st.metric("Rows",f"{rowcount:,}" if rowcount is not None else "Unknown")
        limit=st.slider("Sample rows",5,100,20,5)
        sample=safe_df(f'SELECT * FROM reep."{selected}" LIMIT {limit}')
        st.subheader("Sample data")
        st.dataframe(sample,use_container_width=True,hide_index=True)
        if st.button("Export table sample CSV"):
            st.download_button("Download sample",sample.to_csv(index=False).encode(),f"{selected}_sample.csv","text/csv")

st.sidebar.divider()
st.sidebar.caption("v4.0 • Built for exploration")
                                                               
