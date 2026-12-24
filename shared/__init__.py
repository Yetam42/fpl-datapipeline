"""Gemeinsamer Python-Core fuer Desktop- und Android- (Chaquopy) Nutzung.

Der mobilen Pfad haelt sich bewusst an `requests` + Stdlib — keine
databricks-sdk, kein openai, kein pandas, kein streamlit, kein playwright.
"""

from shared.databricks_rest import (
    DatabricksApiError,
    DatabricksRestClient,
    LLMRequestError,
    chat_completions,
    statement_rows,
)

__all__ = [
    "DatabricksApiError",
    "DatabricksRestClient",
    "LLMRequestError",
    "chat_completions",
    "statement_rows",
]
