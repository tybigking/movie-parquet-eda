"""Streamlit entry point: python -m streamlit run app.py."""
import streamlit as st

st.set_page_config(page_title="MovieScope · 电影分析与推荐", page_icon=":material/movie:",
                   layout="wide", initial_sidebar_state="auto")
# Place feedback before the first heavy import, as well as subsequent page work.
with st.spinner("加载中 · 正在准备电影工作台…", show_time=True):
    from src.ui import main

    main()
