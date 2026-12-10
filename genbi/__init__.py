"""Gen BI: natural-language to dashboard.

The package is intentionally light on import. Heavy dependencies (pandas,
plotly, streamlit, ollama, opensearch-py) are imported by the modules that
need them, so ``genbi.spec`` and ``genbi.fallback`` stay unit-testable.
"""

__all__ = []
