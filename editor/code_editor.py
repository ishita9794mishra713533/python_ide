"""
Code Editor component for SmartIDE using PySide6 QPlainTextEdit.
Features:
- Line number gutter margin
- Active line highlighting
- Python syntax highlighting
- Auto-indentation & 4-space tab handling
- Find & replace operations
- Live cursor position tracking
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional, Tuple

from PySide6.QtCore import Qt, Signal, QRect, QSize
from PySide6.QtWidgets import (
    QWidget,
    QPlainTextEdit,
    QTextEdit,
    QMessageBox,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QTextCursor,
    QTextDocument,
    QTextFormat,
)

from utils.logger import get_logger
from editor.minimap import CodeMinimap
from editor.syntax_highlighter import DARK_THEME_COLORS, PythonSyntaxHighlighter

logger = get_logger("code_editor")


class LineNumberArea(QWidget):
    """Left gutter displaying line numbers for CodeEditor."""

    def __init__(self, editor: CodeEditor):
        super().__init__(editor)
        self.code_editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.code_editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self.code_editor.line_number_area_paint_event(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.code_editor.toggle_breakpoint_at_y(event.position().y())
            return
        super().mousePressEvent(event)


class CodeEditor(QPlainTextEdit):
    """Professional, high-performance Python code editor widget."""

    modification_changed = Signal(bool)
    cursor_position_changed = Signal(int, int)
    file_saved = Signal(Path)
    breakpoints_changed = Signal(object)

    def __init__(self, file_path: Optional[Path] = None, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.file_path: Optional[Path] = file_path
        self._is_modified: bool = False
        self._using_qsci: bool = False  # Compatibility flag
        self.breakpoints: set[int] = set()
        self._debug_line: Optional[int] = None

        self._setup_editor()

        # Line number area & right minimap
        self.line_number_area = LineNumberArea(self)
        self.minimap = CodeMinimap(self, self)

        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._on_cursor_changed)
        self.textChanged.connect(self._on_text_changed)

        self._update_line_number_area_width(0)
        self._highlight_current_line()

        # Syntax highlighter
        self.highlighter = PythonSyntaxHighlighter(self.document())

        if file_path:
            self.file_path = None
            self.load_file(file_path)

    # -------------------------------------------------------------------------
    # Styling & Setup
    # -------------------------------------------------------------------------
    def _setup_editor(self) -> None:
        """Apply editor font, tab width, and palette."""
        font = QFont("Consolas", 12)
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setFixedPitch(True)
        self.setFont(font)

        # 4 spaces tab stop
        metrics = self.fontMetrics()
        self.setTabStopDistance(4 * metrics.horizontalAdvance(' '))

        self.setStyleSheet(
            f"QPlainTextEdit {{ "
            f"background-color: {DARK_THEME_COLORS['background']}; "
            f"color: {DARK_THEME_COLORS['foreground']}; "
            f"selection-background-color: {DARK_THEME_COLORS['selection']}; "
            f"selection-color: #ffffff; "
            f"border: none; "
            f"padding: 0px; "
            f"}}"
        )
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

    def apply_theme(self, theme_id: str) -> None:
        """Update editor background/foreground colors to match the selected IDE theme."""
        if theme_id == "light":
            bg, fg, sel, sel_fg = "#ffffff", "#0f172a", "#bae6fd", "#0f172a"
        elif theme_id == "vscode_dark":
            bg, fg, sel, sel_fg = "#181818", "#d4d4d4", "#264f78", "#ffffff"
        else:
            bg, fg, sel, sel_fg = DARK_THEME_COLORS["background"], DARK_THEME_COLORS["foreground"], DARK_THEME_COLORS["selection"], "#ffffff"
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {bg}; color: {fg}; "
            f"selection-background-color: {sel}; selection-color: {sel_fg}; border: none; padding: 0px; }}"
        )

    # -------------------------------------------------------------------------
    # Line Number Margin
    # -------------------------------------------------------------------------
    def line_number_area_width(self) -> int:
        digits = max(1, len(str(max(1, self.blockCount()))))
        space = 28 + self.fontMetrics().horizontalAdvance('9') * digits
        return space

    def _update_line_number_area_width(self, _) -> None:
        mm_w = self.minimap.width() if getattr(self, "minimap", None) and not self.minimap.isHidden() else 0
        self.setViewportMargins(self.line_number_area_width(), 0, mm_w, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if getattr(self, "minimap", None):
            self.minimap.update()

        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )
        if getattr(self, "minimap", None):
            mm_w = self.minimap.width()
            self.minimap.setGeometry(QRect(cr.right() - mm_w + 1, cr.top(), mm_w, cr.height()))

    def line_number_area_paint_event(self, event) -> None:
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor(DARK_THEME_COLORS["line_number_bg"]))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = int(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + int(self.blockBoundingRect(block).height())

        painter.setPen(QColor(DARK_THEME_COLORS["line_number_fg"]))
        font = self.font()
        font.setPointSize(max(8, self.font().pointSize() - 1))
        painter.setFont(font)

        current_line = self.textCursor().blockNumber()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                line_num = block_number + 1
                num_str = str(line_num)

                # Breakpoint indicator dot
                if line_num in self.breakpoints:
                    painter.save()
                    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                    painter.setBrush(QColor("#e51400"))
                    painter.setPen(Qt.PenStyle.NoPen)
                    dot_size = 9
                    dot_y = top + (self.fontMetrics().height() - dot_size) // 2
                    painter.drawEllipse(4, dot_y, dot_size, dot_size)
                    painter.restore()

                if block_number == current_line:
                    painter.setPen(QColor("#ffffff"))
                else:
                    painter.setPen(QColor(DARK_THEME_COLORS["line_number_fg"]))

                painter.drawText(
                    0,
                    top,
                    self.line_number_area.width() - 8,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    num_str,
                )

            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1

    # -------------------------------------------------------------------------
    # Active Line Highlight
    # -------------------------------------------------------------------------
    def _highlight_current_line(self) -> None:
        extra_selections = []
        if not self.isReadOnly():
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(DARK_THEME_COLORS["caret_line"]))
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
            extra_selections.append(selection)

        if self._debug_line is not None and self._debug_line >= 1:
            block = self.document().findBlockByNumber(self._debug_line - 1)
            if block.isValid():
                dbg_sel = QTextEdit.ExtraSelection()
                dbg_sel.format.setBackground(QColor("#4b461c"))
                dbg_sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
                dbg_cur = QTextCursor(block)
                dbg_cur.clearSelection()
                dbg_sel.cursor = dbg_cur
                extra_selections.append(dbg_sel)

        # Matching bracket highlight
        extra_selections.extend(self._matching_bracket_selections())
        self.setExtraSelections(extra_selections)

    def _matching_bracket_selections(self) -> list:
        pairs = {"(": ")", "[": "]", "{": "}"}
        rev = {v: k for k, v in pairs.items()}
        cur = self.textCursor()
        pos = cur.position()
        doc_text = self.toPlainText()
        if not doc_text:
            return []

        check_pos = None
        ch = None
        if pos < len(doc_text) and doc_text[pos] in (pairs.keys() | rev.keys()):
            check_pos, ch = pos, doc_text[pos]
        elif pos > 0 and doc_text[pos - 1] in (pairs.keys() | rev.keys()):
            check_pos, ch = pos - 1, doc_text[pos - 1]
        if check_pos is None or ch is None:
            return []

        if ch in pairs:
            target, step = pairs[ch], 1
        else:
            target, step = rev[ch], -1

        depth = 0
        i = check_pos
        match_pos = None
        while 0 <= i < len(doc_text):
            c = doc_text[i]
            if c == ch:
                depth += 1
            elif c == target:
                depth -= 1
                if depth == 0:
                    match_pos = i
                    break
            i += step

        if match_pos is None:
            return []
        sels = []
        for idx in (check_pos, match_pos):
            sel = QTextEdit.ExtraSelection()
            sel.format.setBackground(QColor("#3c5a7a"))
            sel.format.setForeground(QColor("#ffffff"))
            c = self.textCursor()
            c.setPosition(idx)
            c.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 1)
            sel.cursor = c
            sels.append(sel)
        return sels

    def toggle_breakpoint_at_y(self, y: float) -> None:
        """Toggle a breakpoint on the line rendered at gutter y coordinate."""
        block = self.firstVisibleBlock()
        top = self.blockBoundingGeometry(block).translated(self.contentOffset()).top()
        while block.isValid():
            bottom = top + self.blockBoundingRect(block).height()
            if top <= y <= bottom:
                self.toggle_breakpoint(block.blockNumber() + 1)
                return
            block = block.next()
            top = bottom

    def toggle_breakpoint(self, line: int) -> None:
        """Toggle a breakpoint at a 1-indexed line number."""
        if line in self.breakpoints:
            self.breakpoints.remove(line)
        else:
            self.breakpoints.add(line)
        self.line_number_area.update()
        self.breakpoints_changed.emit(sorted(self.breakpoints))

    def set_debug_line(self, line: Optional[int]) -> None:
        """Highlight the currently paused debugger line (1-indexed) or clear it."""
        self._debug_line = line
        self._highlight_current_line()
        if line is not None:
            self.goto_line(line)

    def goto_line(self, line: int, column: int = 1) -> None:
        """Move cursor to a 1-indexed line and column and center it."""
        target = max(1, min(line, max(1, self.blockCount())))
        block = self.document().findBlockByNumber(target - 1)
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        if column > 1:
            cursor.movePosition(
                QTextCursor.MoveOperation.Right,
                QTextCursor.MoveMode.MoveAnchor,
                min(column - 1, len(block.text())),
            )
        self.setTextCursor(cursor)
        self.centerCursor()
        self.setFocus()

    def get_selected_text(self) -> str:
        return self.textCursor().selectedText().replace("\u2029", "\n")

    def insert_text_at_cursor(self, text: str) -> None:
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.insertText(text)
        cursor.endEditBlock()
        self.setFocus()

    def _on_cursor_changed(self) -> None:
        self._highlight_current_line()
        self.line_number_area.update()
        line, col = self.get_cursor_position()
        self.cursor_position_changed.emit(line, col)

    def _on_text_changed(self) -> None:
        if not self._is_modified:
            self.set_modified(True)

    # -------------------------------------------------------------------------
    # Keyboard Handling (Auto-Close, Ctrl+/ Comment, Auto-Indent, 4 Spaces)
    # -------------------------------------------------------------------------
    _AUTO_PAIRS = {"(": ")", "[": "]", "{": "}", '"': '"', "'": "'"}
    _CLOSE_CHARS = {")", "]", "}", '"', "'"}

    def keyPressEvent(self, event) -> None:
        key = event.key()
        mods = event.modifiers()

        # Ctrl + / -> Toggle comment on current line or selection
        if key == Qt.Key.Key_Slash and (mods & Qt.KeyboardModifier.ControlModifier):
            self.toggle_comment()
            return

        # Tab -> 4 spaces
        if key == Qt.Key.Key_Tab:
            cursor = self.textCursor()
            if cursor.hasSelection():
                self._indent_selection(forward=True)
            else:
                self.insertPlainText("    ")
            return

        # Shift + Tab -> Unindent 4 spaces
        if key == Qt.Key.Key_Backtab:
            self._indent_selection(forward=False)
            return

        # Backspace between matching empty pair deletes both chars
        if key == Qt.Key.Key_Backspace and not self.textCursor().hasSelection():
            cur = self.textCursor()
            pos = cur.position()
            doc_text = self.toPlainText()
            if 0 < pos < len(doc_text) and self._AUTO_PAIRS.get(doc_text[pos - 1]) == doc_text[pos]:
                cur.beginEditBlock()
                cur.deleteChar()
                cur.deletePreviousChar()
                cur.endEditBlock()
                return

        ch = event.text()
        if ch and not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)):
            cur = self.textCursor()
            pos = cur.position()
            doc_text = self.toPlainText()

            # Skip over existing closing bracket/quote
            if ch in self._CLOSE_CHARS and not cur.hasSelection() and pos < len(doc_text) and doc_text[pos] == ch:
                cur.movePosition(QTextCursor.MoveOperation.Right)
                self.setTextCursor(cur)
                return

            # Auto-close opening bracket / quote (or wrap selected text)
            if ch in self._AUTO_PAIRS:
                closer = self._AUTO_PAIRS[ch]
                if cur.hasSelection():
                    selected = cur.selectedText().replace("\u2029", "\n")
                    cur.beginEditBlock()
                    cur.insertText(f"{ch}{selected}{closer}")
                    cur.endEditBlock()
                    return
                cur.beginEditBlock()
                cur.insertText(f"{ch}{closer}")
                cur.movePosition(QTextCursor.MoveOperation.Left)
                cur.endEditBlock()
                self.setTextCursor(cur)
                return

        # Return / Enter -> Auto-indentation
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cursor = self.textCursor()
            block = cursor.block()
            line_text = block.text()
            col_in_block = cursor.positionInBlock()
            text_before = line_text[:col_in_block]

            # Count leading whitespace
            match = re.match(r"^([ \t]*)", line_text)
            indent = match.group(1) if match else ""

            # If text before cursor (ignoring trailing comment) ends with ':', add 4 spaces
            code_before = text_before.split("#", 1)[0].rstrip()
            if code_before.endswith(":"):
                indent += "    "

            cursor.beginEditBlock()
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            cursor.endEditBlock()
            return

        super().keyPressEvent(event)

    def toggle_comment(self) -> None:
        """Toggle `# ` comment prefix on the current line or all selected lines (Ctrl+/)."""
        cursor = self.textCursor()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()

        cursor.setPosition(start)
        start_block = cursor.block().blockNumber()
        cursor.setPosition(end)
        end_block = cursor.block().blockNumber()
        if end > start and cursor.positionInBlock() == 0 and end_block > start_block:
            end_block -= 1

        blocks = [self.document().findBlockByNumber(i) for i in range(start_block, end_block + 1)]
        non_empty = [b.text().lstrip() for b in blocks if b.text().strip()]
        uncomment = bool(non_empty) and all(t.startswith("#") for t in non_empty)

        cursor.beginEditBlock()
        for block in blocks:
            text = block.text()
            if not text.strip():
                continue
            cur = QTextCursor(block)
            cur.movePosition(QTextCursor.MoveOperation.StartOfLine)
            if uncomment:
                lead = len(text) - len(text.lstrip())
                cur.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, lead)
                if text[lead:].startswith("# "):
                    cur.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 2)
                elif text[lead:].startswith("#"):
                    cur.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, 1)
                cur.removeSelectedText()
            else:
                cur.insertText("# ")
        cursor.endEditBlock()

    def get_stats(self) -> Tuple[int, int, int, int]:
        """Return (lines, words, chars, selected_chars) for live status bar statistics."""
        text = self.toPlainText()
        lines = max(1, self.blockCount())
        words = len(text.split())
        chars = len(text)
        sel = len(self.textCursor().selectedText().replace("\u2029", "\n"))
        return lines, words, chars, sel

    def select_line(self) -> None:
        cur = self.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.StartOfLine)
        cur.movePosition(QTextCursor.MoveOperation.EndOfLine, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cur)

    def select_word(self) -> None:
        cur = self.textCursor()
        cur.select(QTextCursor.SelectionType.WordUnderCursor)
        self.setTextCursor(cur)

    def duplicate_line(self) -> None:
        cur = self.textCursor()
        cur.beginEditBlock()
        text = cur.block().text()
        cur.movePosition(QTextCursor.MoveOperation.EndOfLine)
        cur.insertText("\n" + text)
        cur.endEditBlock()

    def move_line(self, delta: int) -> None:
        """Move current line up (-1) or down (+1)."""
        cur = self.textCursor()
        bn = cur.blockNumber()
        target = bn + delta
        if target < 0 or target >= self.blockCount():
            return
        b1 = self.document().findBlockByNumber(bn)
        b2 = self.document().findBlockByNumber(target)
        t1, t2 = b1.text(), b2.text()
        cur.beginEditBlock()
        for blk, new_txt in ((b1, t2), (b2, t1)):
            c = QTextCursor(blk)
            c.movePosition(QTextCursor.MoveOperation.StartOfLine)
            c.movePosition(QTextCursor.MoveOperation.EndOfLine, QTextCursor.MoveMode.KeepAnchor)
            c.insertText(new_txt)
        cur.endEditBlock()
        moved = QTextCursor(self.document().findBlockByNumber(target))
        self.setTextCursor(moved)

    def _indent_selection(self, forward: bool = True) -> None:
        cursor = self.textCursor()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()

        cursor.setPosition(start)
        start_block = cursor.block().blockNumber()
        cursor.setPosition(end)
        end_block = cursor.block().blockNumber()
        if end > start and cursor.positionInBlock() == 0 and end_block > start_block:
            end_block -= 1

        cursor.beginEditBlock()
        for b_idx in range(start_block, end_block + 1):
            block = self.document().findBlockByNumber(b_idx)
            cur = QTextCursor(block)
            cur.movePosition(QTextCursor.MoveOperation.StartOfLine)
            if forward:
                cur.insertText("    ")
            else:
                text = block.text()
                if text.startswith("    "):
                    for _ in range(4):
                        cur.deleteChar()
                elif text.startswith("\t") or text.startswith(" "):
                    cur.deleteChar()
        cursor.endEditBlock()

    # -------------------------------------------------------------------------
    # Public API & Text Operations
    # -------------------------------------------------------------------------
    @property
    def language(self) -> str:
        if self.file_path:
            ext = self.file_path.suffix.lower()
            if ext in (".py", ".pyw"):
                return "python"
            elif ext == ".sql":
                return "sql"
            elif ext == ".json":
                return "json"
            elif ext == ".md":
                return "markdown"
        return "python"

    def get_text(self) -> str:
        return self.toPlainText()

    def set_text(self, text: str, mark_modified: Optional[bool] = None) -> None:
        self.setPlainText(text)
        if mark_modified is not None:
            self.set_modified(mark_modified)
        else:
            self.set_modified(True)

    def load_file(self, path: Path | str) -> bool:
        p = Path(path).resolve()
        try:
            with open(p, "r", encoding="utf-8") as f:
                content = f.read()
            self.setPlainText(content)
            self.file_path = p
            self.document().clearUndoRedoStacks()
            self.set_modified(False)
            logger.info("Loaded file successfully: %s", p)
            return True
        except UnicodeDecodeError:
            try:
                with open(p, "r", encoding="latin-1") as f:
                    content = f.read()
                self.setPlainText(content)
                self.file_path = p
                self.document().clearUndoRedoStacks()
                self.set_modified(False)
                return True
            except Exception as e:
                logger.error("Failed to load file %s: %s", p, e)
                return False
        except Exception as e:
            logger.error("Error reading file %s: %s", p, e)
            return False

    def save_file(self, target_path: Optional[Path | str] = None) -> bool:
        dest = target_path or self.file_path
        if not dest:
            logger.warning("Attempted to save file without path.")
            return False

        dest = Path(dest).resolve()
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(self.toPlainText())

            self.file_path = dest
            self.set_modified(False)
            logger.info("Saved file successfully: %s", dest)
            self.file_saved.emit(dest)
            return True
        except Exception as e:
            logger.error("Error saving file to %s: %s", dest, e)
            QMessageBox.critical(self, "Save Error", f"Could not save file to:\n{dest}\n\nError: {e}")
            return False

    def is_modified(self) -> bool:
        return self._is_modified

    def set_modified(self, modified: bool) -> None:
        if self._is_modified != modified:
            self._is_modified = modified
            self.document().setModified(modified)
            self.modification_changed.emit(modified)

    def get_file_name(self) -> str:
        return self.file_path.name if self.file_path else "Untitled"

    def get_cursor_position(self) -> Tuple[int, int]:
        cursor = self.textCursor()
        return cursor.blockNumber() + 1, cursor.columnNumber() + 1

    def get_current_line(self) -> int:
        line, _ = self.get_cursor_position()
        return line

    def get_current_column(self) -> int:
        _, col = self.get_cursor_position()
        return col

    def select_all(self) -> None:
        self.selectAll()

    # -------------------------------------------------------------------------
    # Find & Replace
    # -------------------------------------------------------------------------
    def find_text(
        self,
        expr: str,
        forward: bool = True,
        case_sensitive: bool = False,
        whole_word: bool = False,
    ) -> bool:
        if not expr:
            return False

        flags = QTextDocument.FindFlag(0)
        if not forward:
            flags |= QTextDocument.FindFlag.FindBackward
        if case_sensitive:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if whole_word:
            flags |= QTextDocument.FindFlag.FindWholeWords

        found = self.find(expr, flags)
        if not found:
            # Wrap around search
            cursor = self.textCursor()
            if forward:
                cursor.movePosition(QTextCursor.MoveOperation.Start)
            else:
                cursor.movePosition(QTextCursor.MoveOperation.End)
            self.setTextCursor(cursor)
            found = self.find(expr, flags)

        return found

    def replace_text(
        self,
        expr: str,
        replacement: str,
        forward: bool = True,
        case_sensitive: bool = False,
        whole_word: bool = False,
    ) -> bool:
        cursor = self.textCursor()
        if cursor.hasSelection():
            selected = cursor.selectedText()
            matches = (selected == expr) if case_sensitive else (selected.lower() == expr.lower())
            if matches:
                cursor.insertText(replacement)
                self.find_text(expr, forward, case_sensitive, whole_word)
                return True

        if self.find_text(expr, forward, case_sensitive, whole_word):
            self.textCursor().insertText(replacement)
            return True

        return False

    def replace_all(
        self,
        expr: str,
        replacement: str,
        case_sensitive: bool = False,
        whole_word: bool = False,
    ) -> int:
        if not expr:
            return 0

        current_text = self.toPlainText()
        flags = 0 if case_sensitive else re.IGNORECASE
        pattern = re.escape(expr)
        if whole_word:
            pattern = rf"\b{pattern}\b"
        new_text, count = re.subn(pattern, lambda _: replacement, current_text, flags=flags)

        if count > 0:
            self.set_text(new_text)
            self.set_modified(True)

        return count
