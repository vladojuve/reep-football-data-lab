import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(
    page_title="Reep Football Data Lab",
    page_icon="⚽",
    layout="wide",
    initial_sidebar_state="expanded"
)

# =========================
# THEME / CSS
# =========================

st.markdown("""
<style>
    .stApp {
        background: #0b1120;
        color: #e8edf5;
    }

    [data-testid="stSidebar"] {
        background: #111827;
        border-right: 1px solid #263244;
    }

    [data-testid="stSidebar"] * {
        color: #e8edf5 !important;
    }

    .block-container {
        padding-top: 2rem;
        padding-bottom: 2rem;
        max-width: 1500px;
    }

    h1, h2, h3 {
        color: #f8fafc !important;
    }

    .subtitle {
        color: #94a3b8;
        font-size: 16px;
        margin-bottom: 25px;
    }

    .metric-card {
        background: linear-gradient(135deg, #172235, #111827);
        border: 1px solid #26364d;
        padding: 20px;
        border-radius: 16px;
        min-height: 135px;
        margin-bottom: 10px;
    }

    .metric-label {
        color: #94a3b8;
        font-size: 14px;
        margin-bottom: 12px;
    }

    .metric-value {
        color: #f8fafc;
        font-size: 32px;
        font-weight: 700;
    }

    .metric-description {
        color: #64748b;
        font-size: 12px;
        margin-top: 8px;
    }

    .section-card {
        background: #111827;
        border: 1px solid #263244;
        padding: 20px;
        border-radius: 16px;
    }

    .demo-banner {
        background: #172554;
        border: 1px solid #3b82f6;
        color: #bfdbfe;
        padding: 14px 18px;
        border-radius: 12px;
        margin-bottom: 25px;
    }

    div[data-testid="stMetric"] {
        background: #172235;
        border: 1px solid #26364d;
        padding: 18px;
        border-radius: 14px;
    }

    div[data-testid="stMetricLabel"] {
        color: #94a3b8 !important;
    }

    div[data-testid="stMetricValue"] {
        color: #f8fafc !important;
    }

    .stButton button {
        border-radius: 10px;
    }

    hr {
        border-color: #263244;
    }
</style>
""", unsafe_allow_html=True)

# =========================
# DEMO DATA
# =========================

providers = pd.DataFrame({
    "Provider": [
        "Wyscout",
        "API-Football",
        "BeSoccer",
        "WorldFootball",
        "Driblab",
        "SciSports",
        "SkillCorner",
        "Transfermarkt"
    ],
    "Players": [370, 220, 310, 280, 180, 240, 260, 420],
    "Teams": [80, 120, 90, 100, 70, 60, 75, 140],
    "Matches": [520, 800, 450, 300, 240, 180, 260, 390]
})

# IMPORTANT: This is illustrative demo data only.
# Actual Reep Register counts will replace it later.

# =========================
# SIDEBAR
# =========================

st.sidebar.markdown("## ⚽ Reep Football Lab")
st.sidebar.caption("DATA INTELLIGENCE PLATFORM")
st.sidebar.markdown("---")

page = st.sidebar.radio(
    "NAVIGATION",
    [
        "Overview",
        "Provider Coverage",
        "Player Explorer",
        "Team Explorer",
        "Match Explorer",
        "Data Connections"
    ]
)

st.sidebar.markdown("---")
st.sidebar.markdown("### DATA STATUS")
st.sidebar.warning("Demo mode")
st.sidebar.caption("Real Reep database connection: pending")

# =========================
# HEADER
# =========================

st.markdown("# ⚽ Reep Football Data Lab")
st.markdown(
    '<div class="subtitle">Football data intelligence · Identity mapping · Provider coverage</div>',
    unsafe_allow_html=True
)

st.markdown("""
<div class="demo-banner">
<b>DEMO MODE</b> — Visual prototype.
All figures and charts currently shown are illustrative.
Real Reep Register data will be connected next.
</div>
""", unsafe_allow_html=True)

# =========================
# OVERVIEW
# =========================

if page == "Overview":

    st.markdown("## Dashboard Overview")

    # KPI ROW
    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Providers", "8", "Sources tracked")

    with col2:
        st.metric("Player records", "Demo", "Illustrative data")

    with col3:
        st.metric("Team records", "Demo", "Illustrative data")

    with col4:
        st.metric("Match records", "Demo", "Illustrative data")

    st.markdown("---")

    left, right = st.columns([1.2, 1])

    # PLAYER COVERAGE
    with left:
        st.markdown("### Player Coverage")

        fig = px.bar(
            providers,
            x="Provider",
            y="Players",
            color="Players",
            color_continuous_scale=["#2563eb", "#06b6d4", "#34d399"],
            template="plotly_dark"
        )

        fig.update_layout(
            paper_bgcolor="#111827",
            plot_bgcolor="#111827",
            font_color="#e8edf5",
            showlegend=False,
            coloraxis_showscale=False,
            margin=dict(l=10, r=10, t=30, b=10)
        )

        fig.update_xaxes(tickangle=-35)

        st.plotly_chart(fig, use_container_width=True)

    # PROVIDER COMPARISON
    with right:
        st.markdown("### Provider Comparison")

        comparison = providers.melt(
            id_vars="Provider",
            value_vars=["Players", "Teams", "Matches"],
            var_name="Entity",
            value_name="Records"
        )

        fig2 = px.bar(
            comparison,
            x="Provider",
            y="Records",
            color="Entity",
            barmode="group",
            color_discrete_map={
                "Players": "#38bdf8",
                "Teams": "#a78bfa",
                "Matches": "#34d399"
            },
            template="plotly_dark"
        )

        fig2.update_layout(
            paper_bgcolor="#111827",
            plot_bgcolor="#111827",
            font_color="#e8edf5",
            margin=dict(l=10, r=10, t=30, b=10)
        )

        fig2.update_xaxes(tickangle=-35)

        st.plotly_chart(fig2, use_container_width=True)

    st.markdown("---")
    st.markdown("### Provider Directory")

    st.dataframe(
        providers,
        use_container_width=True,
        hide_index=True
    )

# =========================
# PROVIDER COVERAGE
# =========================

elif page == "Provider Coverage":

    st.markdown("## Provider Coverage Analysis")
    st.caption("Compare the illustrative coverage of data providers.")

    selected_providers = st.multiselect(
        "Select providers",
        providers["Provider"].tolist(),
        default=providers["Provider"].tolist()
    )

    filtered = providers[
        providers["Provider"].isin(selected_providers)
    ]

    entity = st.selectbox(
        "Entity type",
        ["Players", "Teams", "Matches"]
    )

    fig = px.bar(
        filtered,
        x="Provider",
        y=entity,
        color=entity,
        color_continuous_scale=["#2563eb", "#06b6d4", "#34d399"],
        template="plotly_dark"
    )

    fig.update_layout(
        paper_bgcolor="#111827",
        plot_bgcolor="#111827",
        font_color="#e8edf5",
        coloraxis_showscale=False
    )

    st.plotly_chart(fig, use_container_width=True)

    st.dataframe(
        filtered,
        use_container_width=True,
        hide_index=True
    )

# =========================
# PLAYER EXPLORER
# =========================

elif page == "Player Explorer":

    st.markdown("## 🔎 Player Explorer")

    st.info("The real player search will be connected to the Reep database.")

    search = st.text_input(
        "Search player",
        placeholder="Enter player name..."
    )

    st.markdown("### Planned player profile")

    st.markdown("""
    - Player name
    - Reep ID
    - Identity confidence
    - Transfermarkt ID
    - Wyscout ID
    - BeSoccer ID
    - SciSports ID
    - SkillCorner ID
    - Other provider links
    """)

# =========================
# TEAM EXPLORER
# =========================

elif page == "Team Explorer":

    st.markdown("## 🏟️ Team Explorer")

    st.info("Team identity mapping will be connected to Reep Register.")

    st.markdown("""
    Planned features:

    - Team search
    - Reep team ID
    - Provider identifiers
    - Country
    - Competition
    - Cross-provider mapping
    """)

# =========================
# MATCH EXPLORER
# =========================

elif page == "Match Explorer":

    st.markdown("## 🗓️ Match Explorer")

    st.info("Match search and cross-provider matching will be added.")

    st.markdown("""
    Planned features:

    - Match search
    - Date
    - Home team
    - Away team
    - Competition
    - Provider match IDs
    - Cross-provider match links
    """)

# =========================
# DATA CONNECTIONS
# =========================

elif page == "Data Connections":

    st.markdown("## 🔗 Data Connections")

    st.markdown("### Providers")

    connection_data = pd.DataFrame({
        "Provider": [
            "Wyscout",
            "API-Football",
            "BeSoccer",
            "WorldFootball",
            "Driblab",
            "SciSports",
            "SkillCorner",
            "Transfermarkt"
        ],
        "Status": [
            "Pending",
            "Pending",
            "Pending",
            "Pending",
            "Pending",
            "Pending",
            "Pending",
            "Pending"
        ]
    })

    st.dataframe(
        connection_data,
        use_container_width=True,
        hide_index=True
    )

    st.markdown("---")

    st.markdown("### Architecture")

    st.code("""
    Reep Register Database
            ↓
        DuckDB Engine
            ↓
    Data Processing Layer
            ↓
    Streamlit Dashboard
            ↓
    Interactive Analytics
    """, language="text")

# =========================
# FOOTER
# =========================

st.markdown("---")

st.caption(
    "Reep Football Data Lab | Prototype | "
    "Real database integration is the next development stage"
)
