"""Streamlit UI for the inventory-transfer demo.

Left column: chat (input + history + 3 preset buttons).
Right column: dashboard rendering the charts returned by run_agent.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import config
from agent.agent import run_agent


PRESETS = [
    "下周哪些 SKU 可能滞销？",
    "怎么在各门店之间调货最划算？",
    "成都店的外套下周大概能卖多少？",
]


st.set_page_config(page_title="库存调拨智能助手", layout="wide")


def _render_chart(chart: dict) -> None:
    title = chart.get("title", "")
    data = chart.get("data", [])
    if not data:
        return
    df = pd.DataFrame(data).rename(columns={"label": "项目", "value": "数值"})
    st.markdown(f"**{title}**")
    df = df.set_index("项目")
    if chart["type"] == "bar":
        st.bar_chart(df, height=320)
    elif chart["type"] == "line":
        st.line_chart(df, height=320)
    else:
        st.dataframe(df)


def _process(message: str) -> None:
    st.session_state.messages.append({"role": "user", "content": message})
    history = st.session_state.messages[:-1]
    with st.spinner("助手正在思考…"):
        result = run_agent(message, history)
    st.session_state.messages.append({"role": "assistant", "content": result["text"]})
    st.session_state.charts = result.get("charts", [])


def main() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "charts" not in st.session_state:
        st.session_state.charts = []

    st.title("库存调拨智能助手")
    st.caption("自然语言提问 → 销量预测 → 门店间最优调拨 + 清仓建议")

    if not config.USE_LLM:
        st.warning(
            "当前未检测到 DEEPSEEK_API_KEY，已切换到规则降级模式。回答仍可用，但语言风格较固定。"
        )

    left, right = st.columns([1, 1], gap="large")

    with left:
        st.subheader("对话")
        for m in st.session_state.messages:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])

        st.markdown("**预设问题**")
        cols = st.columns(len(PRESETS))
        for i, preset in enumerate(PRESETS):
            if cols[i].button(preset, key=f"preset_{i}", use_container_width=True):
                _process(preset)
                st.rerun()

        user_input = st.chat_input("输入你的问题…")
        if user_input:
            _process(user_input)
            st.rerun()

    with right:
        st.subheader("看板")
        if not st.session_state.charts:
            st.info("发送一个问题后，相关图表会出现在这里。")
        else:
            for chart in st.session_state.charts:
                _render_chart(chart)


if __name__ == "__main__":
    main()
