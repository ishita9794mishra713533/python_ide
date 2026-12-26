"""Syntax highlighting configurations and styles for SmartIDE."""

from __future__ import annotations

from typing import Any
from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

try:
    from PyQt6.Qsci import QsciLexerPython
    from PyQt6.QtGui import QColor as PQColor, QFont as PQFont
    HAS_QSCI = True
except ImportError:
    HAS_QSCI = False

DARK_THEME_COLORS = {
    "background": "#1e1e1e",
    "foreground": "#d4d4d4",
    "caret": "#ffffff",
    "caret_line": "#282828",
    "selection": "#264f78",
    "line_number_fg": "#858585",
    "line_number_bg": "#252526",
    "fold_margin_bg": "#252526",
    "indent_guide": "#404040",
    "comment": "#6a9955",
    "keyword": "#569cd6",
    "control": "#c586c0",
    "string": "#ce9178",
    "number": "#b5cea8",
    "function": "#dcdcaa",
    "func_call": "#f2cc60",
    "class_name": "#4ec9b0",
    "builtin": "#3dc9b0",
    "self_cls": "#9cdcfe",
    "operator": "#d4d4d4",
    "decorator": "#c586c0",
    "unclosed_string": "#e06c75",
}


def configure_qsci_python_lexer(lexer: Any) -> None:
    """Configure QsciLexerPython with distinct colors for functions, classes, and comments."""
    if not HAS_QSCI or not isinstance(lexer, QsciLexerPython):
        return

    code_font = PQFont("Consolas", 11)
    code_font.setFixedPitch(True)
    lexer.setFont(code_font)
    lexer.setDefaultPaper(PQColor(DARK_THEME_COLORS["background"]))
    lexer.setDefaultColor(PQColor(DARK_THEME_COLORS["foreground"]))

    style_configs = {
        QsciLexerPython.Default: (DARK_THEME_COLORS["foreground"], False, False),
        QsciLexerPython.Comment: (DARK_THEME_COLORS["comment"], False, True),
        QsciLexerPython.CommentBlock: (DARK_THEME_COLORS["comment"], False, True),
        QsciLexerPython.Number: (DARK_THEME_COLORS["number"], False, False),
        QsciLexerPython.DoubleQuotedString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.SingleQuotedString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.DoubleQuotedFString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.SingleQuotedFString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.Keyword: (DARK_THEME_COLORS["keyword"], True, False),
        QsciLexerPython.TripleSingleQuotedString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.TripleDoubleQuotedString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.TripleSingleQuotedFString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.TripleDoubleQuotedFString: (DARK_THEME_COLORS["string"], False, False),
        QsciLexerPython.ClassName: (DARK_THEME_COLORS["class_name"], True, False),
        QsciLexerPython.FunctionMethodName: (DARK_THEME_COLORS["function"], True, False),
        QsciLexerPython.Operator: (DARK_THEME_COLORS["operator"], False, False),
        QsciLexerPython.Identifier: (DARK_THEME_COLORS["foreground"], False, False),
        QsciLexerPython.UnclosedString: (DARK_THEME_COLORS["unclosed_string"], False, False),
        QsciLexerPython.Decorator: (DARK_THEME_COLORS["decorator"], False, False),
    }

    for style_id, (hex_color, bold, italic) in style_configs.items():
        lexer.setColor(PQColor(hex_color), style_id)
        lexer.setPaper(PQColor(DARK_THEME_COLORS["background"]), style_id)
        f = PQFont("Consolas", 11)
        f.setFixedPitch(True)
        f.setBold(bold)
        f.setItalic(italic)
        lexer.setFont(f, style_id)


class PythonSyntaxHighlighter(QSyntaxHighlighter):
    """Native PySide6 syntax highlighter with distinct colors for functions, calls, classes & comments."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._highlighting_rules = []

        def _fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Weight.Bold)
            if italic:
                f.setFontItalic(True)
            return f

        # 1. Function calls (painted before keywords/defs so defs & keywords override)
        call_fmt = _fmt(DARK_THEME_COLORS["func_call"])
        self._highlighting_rules.append((QRegularExpression(r"\b([A-Za-z_][A-Za-z_0-9]*)\s*(?=\()"), call_fmt, 1))

        # 2. Declaration & logic keywords (blue bold)
        kw_fmt = _fmt(DARK_THEME_COLORS["keyword"], bold=True)
        keywords = [
            "and", "as", "assert", "class", "def", "del", "global", "in", "is",
            "lambda", "nonlocal", "not", "or", "pass", "True", "False", "None",
            "async", "await",
        ]
        for kw in keywords:
            self._highlighting_rules.append((QRegularExpression(rf"\b{kw}\b"), kw_fmt, 0))

        # 3. Control-flow keywords (pink-purple bold)
        ctrl_fmt = _fmt(DARK_THEME_COLORS["control"], bold=True)
        ctrl_words = [
            "break", "continue", "elif", "else", "except", "finally", "for", "from",
            "if", "import", "match", "case", "raise", "return", "try", "while", "with", "yield",
        ]
        for cw in ctrl_words:
            self._highlighting_rules.append((QRegularExpression(rf"\b{cw}\b"), ctrl_fmt, 0))

        # 4. Built-ins (bright teal)
        builtin_fmt = _fmt(DARK_THEME_COLORS["builtin"])
        builtins = [
            "print", "len", "range", "int", "str", "float", "list", "dict", "set",
            "tuple", "bool", "type", "isinstance", "enumerate", "zip", "open",
            "super", "input", "map", "filter", "sorted", "sum", "min", "max", "abs",
        ]
        for b in builtins:
            self._highlighting_rules.append((QRegularExpression(rf"\b{b}\b"), builtin_fmt, 0))

        # 5. self / cls (cyan italic)
        self._highlighting_rules.append((QRegularExpression(r"\b(self|cls)\b"), _fmt(DARK_THEME_COLORS["self_cls"], italic=True), 1))

        # 6. Function definitions (distinct golden bold)
        self._highlighting_rules.append((QRegularExpression(r"\bdef\s+([A-Za-z_][A-Za-z_0-9]*)"), _fmt(DARK_THEME_COLORS["function"], bold=True), 1))

        # 7. Class definitions (bright teal bold)
        self._highlighting_rules.append((QRegularExpression(r"\bclass\s+([A-Za-z_][A-Za-z_0-9]*)"), _fmt(DARK_THEME_COLORS["class_name"], bold=True), 1))

        # 8. Decorators (violet)
        self._highlighting_rules.append((QRegularExpression(r"@[A-Za-z_0-9.]+"), _fmt(DARK_THEME_COLORS["decorator"]), 0))

        # 9. Numbers (mint)
        self._highlighting_rules.append((QRegularExpression(r"\b[0-9]+(\.[0-9]+)?\b"), _fmt(DARK_THEME_COLORS["number"]), 0))

        # 10. Strings (peach — overrides keywords/calls inside strings)
        self.string_format = _fmt(DARK_THEME_COLORS["string"])
        self._highlighting_rules.append((QRegularExpression(r'"""[^"]*"""|\'\'\'[^\']*\'\'\'|"[^"\\]*(?:\\.[^"\\]*)*"|\'[^\'\\]*(?:\\.[^\'\\]*)*\''), self.string_format, 0))

        # 11. Comments (italic emerald green — MUST run last to override everything)
        self.comment_format = _fmt(DARK_THEME_COLORS["comment"], italic=True)
        self._highlighting_rules.append((QRegularExpression(r"#[^\n]*"), self.comment_format, 0))

    def highlightBlock(self, text: str) -> None:
        """Apply syntax highlighting rules in priority order."""
        for pattern, fmt, group in self._highlighting_rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(group), m.capturedLength(group), fmt)
