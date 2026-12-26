"""Relatórios locais do BateNota (Excel e HTML autocontido).
Local reports for BateNota (Excel and self-contained HTML).
"""

from .excel_reporter import ExcelReporter
from .html_reporter import HtmlReporter

__all__ = [
    "ExcelReporter",
    "HtmlReporter",
]
