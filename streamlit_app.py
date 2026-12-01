import streamlit as st
import pandas as pd
import plotly.express as px

st.set_page_config(
    page_title="Reep Football Data Lab",
    page_icon="⚽",
    layout="wide"
)

# ---------- STYLE ----------
st.markdown("""
<style>
    .main {
        background-color: #0e1117;
    }
    h1, h2, h3 {
        color: #ffffff;
    }
    div[data-testid="stMetric"] {
        background: #1b2230;
        padding: 18px;
        border-radius: 12px;
        border: 1px solid #303846;
    }
</style>
""", unsafe_allow_html=True)

# ---------- HEADER ----------
st.title("⚽ Reep Football Data Lab")
st.caption("Football data intelligence • Identity mapping • Provider coverage")

st.info(
    "DEMO VERSION — Dashboard interface is being built. "
    "Real Reep Register data will be connected in the next stage."
)

# ---------- SIDEBAR ----------
st.sidebar.title("⚽ Reep Football Lab")

page = st.sidebar.radio(
    "Navigation",
    [
        "Overview",
        "Provider Coverage",
        "Players",
        "Teams",
        "Matches",
        "Data Connections"
    ]
)

st.sidebar.markdown("---")
st.sidebar.caption("Reep Football Data Lab")
st.sidebar.caption("Powered by Python & Streamlit")

# ---------- DEMO DATA ----------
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
    "Players": [
        372523, 16629, 200225, 208692,
        109651, 702643, 857891, 1051578
    ],
    "Teams": [
        23395, 17756, 12000, 15000,
        10000, 8000, 9000, 25000
    ],
    "Matches": [
        1130341, 587692, 300000, 183453,
        135521, 100000, 150000, 200000
    ]
})

# ---------- OVERVIEW ----------
if page == "Overview":

    st.header("Dashboard Overview")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Providers", "8")
    c2.metric("Player Records", "1.9M+")
    c3.metric("Team Records", "100K+")
    c4.metric("Match Records", "2.6M+")

    st.markdown("---")

    left, right = st.columns(2)

    with left:
        st.subheader("Player Coverage by Provider")

        fig = px.bar(
            providers,
            x="Provider",
            y="Players",
            color="Players",
            title="Player Records",
            template="plotly_dark"
        )

        fig.update_layout(
            showlegend=False,
            xaxis_title="Provider",
            yaxis_title="Players"
        )

        st.plotly_chart(fig, use_container_width=True)

    with right:
        st.subheader("Provider Database Coverage")

        fig2 = px.bar(
            providers,
            x="Provider",
            y=["Players", "Teams", "Matches"],
            barmode="group",
            template="plotly_dark",
            title="Data Records by Provider"
        )

        st.plotly_chart(fig2, use_container_width=True)

    st.markdown("---")

    st.subheader("Provider Summary")

    st.dataframe(
        providers,
        use_container_width=True,
        hide_index=True
    )

# ---------- PROVIDER COVERAGE ----------
elif page == "Provider Coverage":

    st.header("Provider Coverage Analysis")

    selected = st.multiselect(
        "Select providers",
        providers["Provider"].tolist(),
        default=providers["Provider"].tolist()
    )

    filtered = providers[providers["Provider"].isin(selected)]

    st.subheader("Coverage Comparison")

    fig = px.bar(
        filtered,
        x="Provider",
        y=["Players", "Teams", "Matches"],
        barmode="group",
        template="plotly_dark"
    )

    st.plotly_chart(fig, use_container_width=True)

    st.dataframe(
        filtered,
        use_container_width=True,
        hide_index=True
    )

# ---------- PLAYERS ----------
elif page == "Players":

    st.header("Player Database")

    st.info("Player search and cross-provider identity mapping will be connected here.")

    player_search = st.text_input("Search player")

    st.write("Example future features:")
    st.markdown("""
    - Player identity search
    - Reep ID
    - External provider IDs
    - Transfermarkt
    - Wyscout
    - BeSoccer
    - SciSports
    - SkillCorner
    """)

# ---------- TEAMS ----------
elif page == "Teams":

    st.header("Team Database")

    st.info("Team identity mapping and provider connections will be added here.")

# ---------- MATCHES ----------
elif page == "Matches":

    st.header("Match Database")

    st.info("Match search, provider coverage and match identity connections will be added here.")

# ---------- DATA CONNECTIONS ----------
elif page == "Data Connections":

    st.header("Data Connections")

    st.markdown("""
    ### Planned connections

    - Reep Register
    - DuckDB
    - Wyscout
    - API-Football
    - BeSoccer
    - WorldFootball
    - Driblab
    - SciSports
    - SkillCorner
    - Transfermarkt
    """)

    st.success("The application architecture is being prepared for real database connections.")

st.markdown("---")
st.caption("Reep Football Data Lab • Initial prototype")
