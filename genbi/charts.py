"""Plotly/Streamlit renderers for Gen BI panels."""
from __future__ import annotations

from typing import Any

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from .engine import PanelResult


def format_value(value: Any, panel: dict) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)

    fmt = panel.get("options", {}).get("format", "number")
    if fmt == "currency":
        return f"Rp {number:,.0f}"
    if fmt == "percent":
        return f"{number:,.2f}%"
    if abs(number - round(number)) < 1e-9:
        return f"{round(number):,}"
    return f"{number:,.2f}"


def _axis_format(fig: go.Figure, panel: dict, axis: str = "y") -> None:
    fmt = panel.get("options", {}).get("format", "number")
    if fmt == "currency":
        fig.update_layout(
            **{f"{axis}axis": {"tickprefix": "Rp ", "tickformat": ",.0f"}}
        )
    elif fmt == "percent":
        fig.update_layout(
            **{f"{axis}axis": {"ticksuffix": "%", "tickformat": ",.2f"}}
        )
    else:
        fig.update_layout(**{f"{axis}axis": {"tickformat": ",.0f"}})


def render_panel(panel: dict, result: PanelResult) -> None:
    ptype = panel["type"]
    title = panel.get("title", "")

    if ptype == "metric":
        st.metric(title, format_value(result.value, panel))
        return

    if ptype == "table":
        if result.frame is None or result.frame.empty:
            st.info("No data for this panel.")
        else:
            st.dataframe(result.frame, width="stretch", hide_index=True)
        return

    if ptype == "heatmap":
        if result.frame is None or result.frame.empty:
            st.info("No data for this panel.")
            return
        pivot = result.frame
        figure = go.Figure(
            data=go.Heatmap(
                z=pivot.values,
                x=[str(column) for column in pivot.columns],
                y=[str(index) for index in pivot.index],
                colorscale="Blues",
            )
        )
        figure.update_layout(
            title=title,
            xaxis_title=panel.get("series"),
            yaxis_title=panel.get("dimension"),
            margin={"l": 10, "r": 10, "t": 40, "b": 10},
        )
        st.plotly_chart(figure, width="stretch")
        return

    frame = result.frame
    if frame is None or frame.empty:
        st.info("No data for this panel.")
        return

    has_series = "series" in frame.columns and frame["series"].notna().any()

    if ptype in ("line", "area"):
        figure = px.line(
            frame,
            x="dimension",
            y="value",
            color="series" if has_series else None,
            markers=True,
            title=title,
        )
        if ptype == "area":
            figure.update_traces(fill="tozeroy")
            if has_series:
                figure.update_traces(stackgroup="one")
        _axis_format(figure, panel, "y")

    elif ptype == "bar":
        horizontal = bool(panel.get("options", {}).get("horizontal"))
        stacked = bool(panel.get("options", {}).get("stacked"))
        if horizontal:
            figure = px.bar(
                frame,
                x="value",
                y="dimension",
                color="series" if has_series else None,
                orientation="h",
                title=title,
                barmode="stack" if stacked else "group",
            )
            _axis_format(figure, panel, "x")
        else:
            figure = px.bar(
                frame,
                x="dimension",
                y="value",
                color="series" if has_series else None,
                title=title,
                barmode="stack" if stacked else "group",
            )
            _axis_format(figure, panel, "y")

    elif ptype == "pie":
        figure = px.pie(
            frame,
            names="dimension",
            values="value",
            title=title,
            hole=0.4 if panel.get("options", {}).get("donut") else 0,
        )

    elif ptype == "scatter":
        figure = px.scatter(
            frame,
            x="dimension",
            y="value",
            color="series" if has_series else None,
            title=title,
        )
        _axis_format(figure, panel, "y")

    else:
        st.info(f"Panel type '{ptype}' is not supported yet.")
        return

    figure.update_layout(
        margin={"l": 10, "r": 10, "t": 40, "b": 10},
        legend_title_text="",
        showlegend=panel.get("options", {}).get("show_legend", True),
    )
    st.plotly_chart(figure, width="stretch")
