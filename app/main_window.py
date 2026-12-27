"""
SmartIDE - Main Application Window
Coordinates all components: Menu bar, Toolbar, File Explorer, Editor Manager,
Database Explorer, SQL Console, and Status Bar.
"""

from __future__ import annotations

import datetime
import os
import platform
import shlex
import sys
import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QProcess, QProcessEnvironment, QEvent, QSize, QTimer, Slot, QByteArray
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QMainWindow, QDockWidget, QFileDialog, QMessageBox, QInputDialog,
    QStatusBar, QLabel, QWidget, QVBoxLayout, QTextEdit, QComboBox,
    QPushButton, QHBoxLayout, QTabWidget, QSplitter, QLineEdit,
    QStackedWidget, QToolButton, QButtonGroup, QCompleter, QMenu
)

from app.icons import get_icon

from app.settings import SettingsManager
from app.styles import DarkTheme, LightTheme, ThemeManager
from core.config import ConfigurationManager
from core.events import EventManager
from core.workspace import WorkspaceManager
from mcp_layer.server import APPROVED_TOOLS, record_terminal_output
from ai.gateway import AIToolGateway
from plugins.manager import PluginManager
from runtime.environment import explain_command, is_destructive_command
from utils.constants import APP_NAME, APP_VERSION
from utils.logger import get_logger
from explorer.file_explorer import FileExplorerWidget
from editor.editor_manager import EditorManager
from editor.lsp_client import LSPClient
from database.sqlite_manager import SQLiteManager
from database.db_setup_manager import DBSetupManager
from database.db_setup_templates import DatabaseSetupSpec, get_database_template
from database.database_explorer import DatabaseExplorer
from database.sql_console import SQLConsole
from database.table_viewer import TableViewerDialog
from dialogs.find_replace_dialog import FindReplaceDialog
from terminal.extension_manager import TerminalExtensionManager
from panels.search_panel import CodeSearchWidget
from panels.git_panel import GitPanelWidget
from panels.debug_panel import RunDebugWidget
from panels.testing_panel import TestingWidget
from panels.remote_panel import RemoteExplorerWidget
from panels.extensions_panel import ExtensionsPanelWidget
from panels.shield_panel import ShieldPanelWidget
from panels.deploy_panel import DeployPanelWidget
from panels.learning_panel import LearningPluginsPanelWidget
from panels.db_studio_panel import DatabaseStudioWidget
from panels.ai_panel import AIPanelWidget

logger = get_logger("MainWindow")


class MainWindow(QMainWindow):
    """The central application window for SmartIDE."""

    def __init__(self, initial_path: Optional[str] = None, open_terminal: bool = False):
        super().__init__()
        self._terminal_expanded: bool = False
        self._open_terminal_on_start: bool = open_terminal
        self.settings = SettingsManager()
        self.events = EventManager(self)
        self.config_mgr = ConfigurationManager(self.settings)
        self.workspace_mgr = WorkspaceManager(self.config_mgr, self.events)
        self.plugin_mgr = PluginManager(self.config_mgr, self.events)
        self.lsp_client = LSPClient(self)
        self.ai_gateway = AIToolGateway()
        for tname, (fn, desc, needs_ok) in APPROVED_TOOLS.items():
            self.ai_gateway.register(tname, desc, fn, requires_approval=needs_ok)
        self.db_manager = SQLiteManager()
        self.ext_manager = TerminalExtensionManager(self.settings)
        self.process: Optional[QProcess] = None
        self._active_task_mode: Optional[str] = None  # "run" or "pip_install"
        self._installing_packages: list[str] = []
        self._pending_setup_summary: str = ""
        self._find_replace_dialog: Optional[FindReplaceDialog] = None
        self._terminal_cwd: str = str(Path.cwd())
        self._command_history: list[str] = []
        self._history_index: int = -1
        self._activity_buttons: list[QToolButton] = []
        self._bp_connected_editors: set[int] = set()
        self._run_started_at: Optional[float] = None
        self._run_timer = QTimer(self)
        self._run_timer.setInterval(100)
        self._run_timer.timeout.connect(self._update_elapsed_timer)
        self._auto_save_timer = QTimer(self)
        self._auto_save_timer.setInterval(3000)
        self._auto_save_timer.timeout.connect(self._run_auto_save)

        self._init_ui()
        self._create_actions()
        self._create_menus()
        self._create_toolbars()
        self._create_status_bar()
        self._connect_signals()
        self._restore_state(initial_path)

        logger.info("MainWindow initialized successfully.")

    # -------------------------------------------------------------------------
    # UI Setup
    # -------------------------------------------------------------------------
    def _init_ui(self) -> None:
        self.setWindowTitle(f"{APP_NAME} v{APP_VERSION}")
        self.resize(1340, 820)

        # Central Widget: Editor Manager
        self.editor_manager = EditorManager(self)
        self.setCentralWidget(self.editor_manager)

        # Left Dock: VS Code-style Activity Bar + Stacked Sidebar Panels
        self.explorer_dock = QDockWidget("Sidebar", self)
        self.explorer_dock.setObjectName("SidebarDock")
        self.explorer_dock.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)

        sidebar_container = QWidget()
        sidebar_layout = QHBoxLayout(sidebar_container)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)

        # Slim Activity Bar
        rail = QWidget()
        rail.setFixedWidth(40)
        rail.setStyleSheet("background-color: #333333; border-right: 1px solid #252526;")
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(2, 6, 2, 6)
        rail_layout.setSpacing(4)
        self._activity_group = QButtonGroup(self)
        self._activity_group.setExclusive(True)

        # Sidebar Stacked Pages — 8 Clean Unified SmartIDE Domains
        self.sidebar_stack = QStackedWidget()
        self.file_explorer = FileExplorerWidget(self)
        self.search_panel = CodeSearchWidget(self)
        self.db_studio = DatabaseStudioWidget(self.db_manager, self)
        self.db_explorer = self.db_studio.db_explorer
        self.debug_panel = RunDebugWidget(self)
        self.testing_panel = TestingWidget(self)
        self.shield_panel = ShieldPanelWidget(self)
        self.git_panel = GitPanelWidget(self)
        self.deploy_panel = DeployPanelWidget(self)
        self.remote_panel = RemoteExplorerWidget(self.settings, self)
        self.extensions_panel = ExtensionsPanelWidget(self.ext_manager, self)
        self.learn_plugins_panel = LearningPluginsPanelWidget(self._get_editor_context, self.plugin_mgr, self)

        test_debug_page = QTabWidget()
        test_debug_page.addTab(self.debug_panel, "Debug")
        test_debug_page.addTab(self.testing_panel, "Testing")

        ecosystem_page = QTabWidget()
        ecosystem_page.addTab(self.learn_plugins_panel, "Learn/Plugins")
        ecosystem_page.addTab(self.remote_panel, "Remote")

        sidebar_pages = [
            ("explorer", "1. Editor & Workspace", self.file_explorer),
            ("search", "2. Code Search (Ctrl+Shift+F)", self.search_panel),
            ("database", "3. Database Studio (SQLite / ER / AI SQL / MySQL / PG)", self.db_studio),
            ("debug", "4. Testing & Debugging (Ctrl+Shift+D)", test_debug_page),
            ("shield", "5. Security Guardian (Bandit / Secrets / Trust)", self.shield_panel),
            ("git", "6. Git & Collaboration (Ctrl+Shift+G)", self.git_panel),
            ("deploy", "7. Deployment Center (11-Stage Pipeline)", self.deploy_panel),
            ("extensions", "8. Extensions Marketplace (Ctrl+Shift+X)", self.extensions_panel),
            ("learn", "9. Learning & Plugins", ecosystem_page),
        ]
        for idx, (icon_name, tooltip, widget) in enumerate(sidebar_pages):
            self.sidebar_stack.addWidget(widget)
            btn = QToolButton()
            btn.setIcon(get_icon(icon_name))
            btn.setIconSize(QSize(21, 21))
            btn.setToolTip(tooltip)
            btn.setCheckable(True)
            btn.setFixedSize(36, 36)
            btn.setStyleSheet(
                "QToolButton { background: transparent; border: none; border-left: 2px solid transparent; "
                "border-radius: 6px; margin: 1px; }"
                "QToolButton:hover { background-color: #2c3548; }"
                "QToolButton:checked { border-left: 3px solid #38bdf8; background-color: #1e293b; }"
            )
            btn.clicked.connect(lambda _=False, i=idx: self._show_sidebar_page(i))
            self._activity_group.addButton(btn, idx)
            self._activity_buttons.append(btn)
            rail_layout.addWidget(btn)
        rail_layout.addStretch()
        self._activity_buttons[0].setChecked(True)

        sidebar_layout.addWidget(rail)
        sidebar_layout.addWidget(self.sidebar_stack, 1)
        self.explorer_dock.setWidget(sidebar_container)
        self.explorer_dock.setMinimumWidth(260)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.explorer_dock)

        # Right Dock: Focused AI Assistant (AI Copilot + Insights)
        self.ai_dock = QDockWidget("AI Assistant", self)
        self.ai_dock.setObjectName("AIPanelDock")
        self.ai_dock.setAllowedAreas(Qt.DockWidgetArea.RightDockWidgetArea | Qt.DockWidgetArea.LeftDockWidgetArea)
        self.ai_panel = AIPanelWidget(self._get_editor_context, self)
        self.ai_dock.setWidget(self.ai_panel)
        self.ai_dock.setMinimumWidth(290)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.ai_dock)

        # Bottom Dock: SmartShell Unique Terminal & SQL Console (HIDDEN by default)
        self.bottom_dock = QDockWidget("SmartShell Terminal  (Ctrl+J)", self)
        self.bottom_dock.setObjectName("BottomOutputDock")
        self.bottom_dock.setAllowedAreas(Qt.DockWidgetArea.BottomDockWidgetArea | Qt.DockWidgetArea.TopDockWidgetArea)

        self.bottom_tabs = QTabWidget(self)
        self.bottom_tabs.setStyleSheet(
            "QTabBar::tab { background: #0f172a; color: #94a3b8; padding: 6px 14px; "
            "border-top-left-radius: 6px; border-top-right-radius: 6px; margin-right: 3px; }"
            "QTabBar::tab:selected { background: #0b0f19; color: #38bdf8; border-top: 2px solid #38bdf8; }"
        )

        # Unique SmartShell Panel
        self.output_widget = QWidget()
        self.output_widget.setStyleSheet("background-color: #0b0f19;")
        out_layout = QVBoxLayout(self.output_widget)
        out_layout.setContentsMargins(8, 6, 8, 8)
        out_layout.setSpacing(6)

        # Header Bar with brand mark, live status pill, elapsed timer & actions
        # Use objectName selector so styles NEVER cascade onto child buttons/labels!
        header_card = QWidget()
        header_card.setObjectName("SmartShellHeader")
        header_card.setFixedHeight(38)
        header_card.setStyleSheet(
            "QWidget#SmartShellHeader { background-color: #0f172a; border: 1px solid #1e293b; border-radius: 6px; }"
        )
        out_btn_bar = QHBoxLayout(header_card)
        out_btn_bar.setContentsMargins(10, 3, 8, 3)
        out_btn_bar.setSpacing(8)

        lbl_brand = QLabel("⚡ SMARTSHELL")
        lbl_brand.setStyleSheet(
            "color: #38bdf8; font-weight: 700; font-size: 11px; letter-spacing: 1px; background: transparent; border: none;"
        )
        self.lbl_process_status = QLabel("● READY")
        self.lbl_process_status.setStyleSheet(
            "background-color: #064e3b; color: #34d399; border: 1px solid #059669; "
            "border-radius: 9px; padding: 2px 9px; font-size: 10px; font-weight: 700;"
        )
        self.lbl_elapsed = QLabel("0.00s")
        self.lbl_elapsed.setStyleSheet(
            "color: #94a3b8; font-family: 'Consolas', monospace; font-size: 11px; background: transparent; border: none;"
        )
        self.lbl_python_info = QLabel(f"Py {platform.python_version()}")
        self.lbl_python_info.setToolTip(sys.executable)
        self.lbl_python_info.setStyleSheet(
            "background-color: #1e293b; color: #a78bfa; border: 1px solid #334155; "
            "border-radius: 8px; padding: 2px 8px; font-size: 10px; font-weight: 600;"
        )

        pill_btn_qss = (
            "QPushButton { background-color: #1e293b; color: #e2e8f0; border: 1px solid #334155; "
            "border-radius: 6px; padding: 3px 10px; font-size: 11px; font-weight: 600; min-height: 22px; }"
            "QPushButton:hover { background-color: #334155; border-color: #38bdf8; color: #ffffff; }"
            "QPushButton:pressed { background-color: #0284c7; color: #ffffff; }"
            "QPushButton:disabled { background-color: #0f172a; color: #475569; border-color: #1e293b; }"
        )
        self.btn_run_terminal = QPushButton("▶ Run (F5)")
        self.btn_run_terminal.setStyleSheet(
            "QPushButton { background-color: #0284c7; color: #ffffff; border: 1px solid #38bdf8; "
            "border-radius: 6px; padding: 3px 11px; font-size: 11px; font-weight: 700; min-height: 22px; }"
            "QPushButton:hover { background-color: #0369a1; }"
        )
        self.btn_stop_process = QPushButton("■ Stop")
        self.btn_stop_process.setEnabled(False)
        self.btn_stop_process.setStyleSheet(pill_btn_qss)
        self.btn_copy_output = QPushButton("Copy")
        self.btn_copy_output.setToolTip("Copy selected output (or entire terminal log if nothing selected)")
        self.btn_copy_output.setStyleSheet(pill_btn_qss)
        self.btn_copy_output.clicked.connect(self._copy_terminal_output)
        self.btn_clear_output = QPushButton("Clear")
        self.btn_clear_output.setStyleSheet(pill_btn_qss)
        self.btn_expand_terminal = QPushButton("▲ Expand")
        self.btn_expand_terminal.setToolTip("Toggle taller output view")
        self.btn_expand_terminal.setStyleSheet(pill_btn_qss)
        self.btn_expand_terminal.clicked.connect(self._toggle_terminal_height)

        out_btn_bar.addWidget(lbl_brand)
        out_btn_bar.addWidget(self.lbl_process_status)
        out_btn_bar.addWidget(self.lbl_elapsed)
        out_btn_bar.addStretch()
        out_btn_bar.addWidget(self.lbl_python_info)
        out_btn_bar.addWidget(self.btn_run_terminal)
        out_btn_bar.addWidget(self.btn_stop_process)
        out_btn_bar.addWidget(self.btn_copy_output)
        out_btn_bar.addWidget(self.btn_clear_output)
        out_btn_bar.addWidget(self.btn_expand_terminal)

        self.txt_output = QTextEdit()
        self.txt_output.setReadOnly(True)
        self.txt_output.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.txt_output.setMinimumHeight(90)
        self.txt_output.setFontFamily("Consolas, Courier New, monospace")
        self.txt_output.setPlaceholderText(
            "╭─ SmartShell Ready — press F5 to run or type a command below (pip install, python, git, sysinfo, tree, ext)"
        )
        self.txt_output.setStyleSheet(
            "QTextEdit { background-color: #0b0f19; color: #e2e8f0; "
            "font-family: 'Consolas', 'Courier New', monospace; font-size: 12px; "
            "border: 1px solid #1e293b; border-radius: 6px; padding: 6px; }"
        )

        # Input Bar — isolated objectName styling so line edit is crisp, visible & always focusable!
        input_card = QWidget()
        input_card.setObjectName("SmartShellInput")
        input_card.setFixedHeight(40)
        input_card.setStyleSheet(
            "QWidget#SmartShellInput { background-color: #0f172a; border: 1px solid #334155; border-radius: 6px; }"
        )
        input_bar = QHBoxLayout(input_card)
        input_bar.setContentsMargins(8, 4, 6, 4)
        input_bar.setSpacing(6)
        self.lbl_terminal_prompt = QLabel()
        self.lbl_terminal_prompt.setStyleSheet(
            "color: #38bdf8; font-family: 'Consolas', 'Courier New', monospace; "
            "font-size: 12px; font-weight: 700; background: transparent; border: none;"
        )
        self.terminal_input = QLineEdit()
        self.terminal_input.setEnabled(True)
        self.terminal_input.setReadOnly(False)
        self.terminal_input.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.terminal_input.setMinimumHeight(28)
        self.terminal_input.setPlaceholderText(
            "Type command here (e.g. pip install requests, python app.py, git status, cls) and press Enter"
        )
        self.terminal_input.setStyleSheet(
            "QLineEdit { background-color: #0b1220; color: #ffffff; "
            "font-family: 'Consolas', 'Courier New', monospace; font-size: 12px; "
            "border: 1px solid #334155; border-radius: 5px; padding: 3px 8px; }"
            "QLineEdit:focus { border: 1px solid #38bdf8; background-color: #0f172a; }"
        )
        completer_cmds = [
            "sysinfo", "tree", "jsonfmt", "venv", "pai", "ext",
            "cls", "clear", "cd", "git status", "git pull", "git push", "python", "pip install", "pip list",
        ]
        self._cmd_completer = QCompleter(completer_cmds, self.terminal_input)
        self._cmd_completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._cmd_completer.setCompletionMode(QCompleter.CompletionMode.InlineCompletion)
        self.terminal_input.setCompleter(self._cmd_completer)
        self.terminal_input.installEventFilter(self)

        self.btn_send_input = QPushButton("Run ↵")
        self.btn_send_input.setFixedHeight(28)
        self.btn_send_input.setStyleSheet(
            "QPushButton { background-color: #6366f1; color: #ffffff; border: 1px solid #818cf8; "
            "border-radius: 5px; padding: 3px 12px; font-size: 11px; font-weight: 700; }"
            "QPushButton:hover { background-color: #4f46e5; }"
        )

        input_bar.addWidget(self.lbl_terminal_prompt)
        input_bar.addWidget(self.terminal_input, stretch=1)
        input_bar.addWidget(self.btn_send_input)

        out_layout.addWidget(header_card)
        out_layout.addWidget(self.txt_output, 1)
        out_layout.addWidget(input_card)
        self._update_terminal_prompt()
        self.bottom_tabs.addTab(self.output_widget, get_icon("terminal"), "SmartShell")

        # SQL Console
        self.sql_console = SQLConsole(self.db_manager, self)
        self.bottom_tabs.addTab(self.sql_console, get_icon("database"), "SQL Console")

        self.bottom_dock.setWidget(self.bottom_tabs)
        self.bottom_dock.setMinimumHeight(180)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.bottom_dock)
        # Keep Run / Terminal hidden by default; show on Ctrl+J or clicking Run
        self.bottom_dock.hide()

    # -------------------------------------------------------------------------
    # Actions
    # -------------------------------------------------------------------------
    def _create_actions(self) -> None:
        # File Actions
        self.act_new_file = QAction("&New File", self)
        self.act_new_file.setShortcut(QKeySequence.StandardKey.New)
        self.act_new_file.setStatusTip("Create a new scratch file")
        self.act_new_file.triggered.connect(self._on_action_new_file)

        self.act_new_notebook = QAction("New &Jupyter Notebook (.ipynb)", self)
        self.act_new_notebook.triggered.connect(self.editor_manager.new_notebook)

        self.act_open_file = QAction("&Open File...", self)
        self.act_open_file.setShortcut(QKeySequence.StandardKey.Open)
        self.act_open_file.setStatusTip("Open a file from disk")
        self.act_open_file.triggered.connect(self._on_action_open_file)

        self.act_open_folder = QAction("Open &Folder...", self)
        self.act_open_folder.setShortcut(QKeySequence("Ctrl+K, Ctrl+O"))
        self.act_open_folder.setStatusTip("Open a folder in the File Explorer")
        self.act_open_folder.triggered.connect(self._on_action_open_folder)

        self.act_save_file = QAction("&Save", self)
        self.act_save_file.setShortcut(QKeySequence.StandardKey.Save)
        self.act_save_file.setStatusTip("Save the active document")
        self.act_save_file.triggered.connect(self.editor_manager.save_current)

        self.act_save_as = QAction("Save &As...", self)
        save_as_seq = QKeySequence(QKeySequence.StandardKey.SaveAs)
        if save_as_seq.isEmpty():
            save_as_seq = QKeySequence("Ctrl+Shift+A")
        self.act_save_as.setShortcut(save_as_seq)
        self.act_save_as.setStatusTip("Save the active document with a new name")
        self.act_save_as.triggered.connect(self.editor_manager.save_current_as)

        self.act_save_all = QAction("Save A&ll", self)
        self.act_save_all.setShortcut(QKeySequence("Ctrl+Alt+S"))
        self.act_save_all.setStatusTip("Save all open modified documents")
        self.act_save_all.triggered.connect(self.editor_manager.save_all)

        self.act_auto_save = QAction("Auto &Save", self)
        self.act_auto_save.setCheckable(True)
        self.act_auto_save.setChecked(self.config_mgr.config.auto_save)
        self.act_auto_save.setStatusTip("Automatically save modified files on disk every 3 seconds")
        self.act_auto_save.toggled.connect(self._on_auto_save_toggled)

        self.act_close_file = QAction("&Close File", self)
        self.act_close_file.setShortcut(QKeySequence.StandardKey.Close)
        self.act_close_file.setStatusTip("Close the active tab")
        self.act_close_file.triggered.connect(self.editor_manager.close_current_tab)

        self.act_exit = QAction("E&xit", self)
        self.act_exit.setShortcut(QKeySequence.StandardKey.Quit)
        self.act_exit.setStatusTip("Exit SmartIDE")
        self.act_exit.triggered.connect(self.close)

        # Edit Actions
        self.act_undo = QAction("&Undo", self)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_undo.triggered.connect(self._on_action_undo)

        self.act_redo = QAction("&Redo", self)
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self.act_redo.triggered.connect(self._on_action_redo)

        self.act_cut = QAction("Cu&t", self)
        self.act_cut.setShortcut(QKeySequence.StandardKey.Cut)
        self.act_cut.triggered.connect(self._on_action_cut)

        self.act_copy = QAction("&Copy", self)
        self.act_copy.setShortcut(QKeySequence.StandardKey.Copy)
        self.act_copy.triggered.connect(self._on_action_copy)

        self.act_paste = QAction("&Paste", self)
        self.act_paste.setShortcut(QKeySequence.StandardKey.Paste)
        self.act_paste.triggered.connect(self._on_action_paste)

        self.act_select_all = QAction("Select &All", self)
        self.act_select_all.setShortcut(QKeySequence.StandardKey.SelectAll)
        self.act_select_all.triggered.connect(self._on_action_select_all)

        self.act_find_replace = QAction("&Find and Replace...", self)
        self.act_find_replace.setShortcut(QKeySequence.StandardKey.Find)
        self.act_find_replace.triggered.connect(self._on_action_find_replace)

        self.act_toggle_comment = QAction("Toggle &Comment", self)
        self.act_toggle_comment.setShortcut(QKeySequence("Ctrl+/"))
        self.act_toggle_comment.triggered.connect(self._on_action_toggle_comment)

        # View Actions
        self.act_toggle_explorer = self.explorer_dock.toggleViewAction()
        self.act_toggle_explorer.setIcon(get_icon("explorer"))
        self.act_toggle_explorer.setText("Show &Sidebar")

        self.act_toggle_ai = self.ai_dock.toggleViewAction()
        self.act_toggle_ai.setIcon(get_icon("ai"))
        self.act_toggle_ai.setText("Toggle &AI Assistant")
        self.act_toggle_ai.setShortcut(QKeySequence("Ctrl+Shift+I"))

        self.act_toggle_output = QAction(get_icon("terminal"), "Toggle &SmartShell Terminal", self)
        self.act_toggle_output.setShortcut(QKeySequence("Ctrl+J"))
        self.act_toggle_output.setStatusTip("Show or hide SmartShell terminal (Ctrl+J)")
        self.act_toggle_output.triggered.connect(self.toggle_terminal_dock)

        self.act_show_search = QAction(get_icon("search"), "Code &Search", self)
        self.act_show_search.setShortcut(QKeySequence("Ctrl+Shift+F"))
        self.act_show_search.triggered.connect(lambda: (self._show_sidebar_page(1), self.search_panel.focus_input()))

        self.act_show_git = QAction(get_icon("git"), "&Git & Collaboration", self)
        self.act_show_git.setShortcut(QKeySequence("Ctrl+Shift+G"))
        self.act_show_git.triggered.connect(lambda: self._show_sidebar_page(5))

        self.act_show_debug = QAction(get_icon("debug"), "Testing & &Debugging", self)
        self.act_show_debug.setShortcut(QKeySequence("Ctrl+Shift+D"))
        self.act_show_debug.triggered.connect(lambda: self._show_sidebar_page(3))

        self.act_show_testing = QAction(get_icon("testing"), "&Testing", self)
        self.act_show_testing.triggered.connect(lambda: self._show_sidebar_page(3))

        self.act_show_remote = QAction(get_icon("remote"), "&Remote Explorer", self)
        self.act_show_remote.triggered.connect(lambda: self._show_sidebar_page(8))

        self.act_show_extensions = QAction(get_icon("extensions"), "&Extensions Marketplace", self)
        self.act_show_extensions.setShortcut(QKeySequence("Ctrl+Shift+X"))
        self.act_show_extensions.triggered.connect(lambda: self._show_sidebar_page(7))

        self.act_show_db = QAction(get_icon("database"), "Database &Studio", self)
        self.act_show_db.triggered.connect(lambda: self._show_sidebar_page(2))

        self.act_show_shield = QAction(get_icon("shield"), "Security &Guardian", self)
        self.act_show_shield.triggered.connect(lambda: self._show_sidebar_page(4))

        self.act_show_deploy = QAction(get_icon("deploy"), "&Deployment Center", self)
        self.act_show_deploy.triggered.connect(lambda: self._show_sidebar_page(6))

        self.act_toggle_mode = QAction("Mode: Beginner", self)
        self.act_toggle_mode.setToolTip("Switch between Beginner Mode (guided) and Professional Mode (direct)")
        self.act_toggle_mode.triggered.connect(self._toggle_user_mode)

        self.act_format_ruff = QAction("Format with &Ruff", self)
        self.act_format_ruff.setShortcut(QKeySequence("Ctrl+Shift+R"))
        self.act_format_ruff.triggered.connect(self._format_current_with_ruff)

        # Run Actions
        self.act_run = QAction(get_icon("debug", "#34d399"), "&Run Current File", self)
        self.act_run.setShortcut(QKeySequence("F5"))
        self.act_run.setStatusTip("Execute the current file with Python")
        self.act_run.triggered.connect(self.run_current_file)

        self.act_debug_current = QAction(get_icon("debug"), "&Debug Current File (pdb)", self)
        self.act_debug_current.setShortcut(QKeySequence("Ctrl+F5"))
        self.act_debug_current.triggered.connect(self.debug_current_file)

        # Database Actions
        self.act_db_setup_sqlalchemy = QAction("SQLAlchemy (SQLite ORM)", self)
        self.act_db_setup_sqlalchemy.setStatusTip(
            "Add SQLAlchemy setup code + dummy Student model and auto-install sqlalchemy"
        )
        self.act_db_setup_sqlalchemy.triggered.connect(
            lambda: self._setup_project_database("sqlalchemy")
        )

        self.act_db_setup_postgresql = QAction("PostgreSQL (SQLAlchemy + psycopg2)", self)
        self.act_db_setup_postgresql.setStatusTip(
            "Add PostgreSQL setup code + dummy Student model and auto-install sqlalchemy & psycopg2-binary"
        )
        self.act_db_setup_postgresql.triggered.connect(
            lambda: self._setup_project_database("postgresql")
        )

        self.act_db_connect = QAction(get_icon("database"), "&Open SQLite Database...", self)
        self.act_db_connect.triggered.connect(self._on_action_connect_db)

        self.act_db_new = QAction("&Create New SQLite DB...", self)
        self.act_db_new.triggered.connect(self._on_action_new_db)

        self.act_db_disconnect = QAction("&Disconnect Database", self)
        self.act_db_disconnect.triggered.connect(self._on_action_disconnect_db)

        # Shared dropdown menu for the toolbar "Connect Database" button
        self.connect_db_menu = QMenu(self)
        self.connect_db_menu.addAction(self.act_db_setup_sqlalchemy)
        self.connect_db_menu.addAction(self.act_db_setup_postgresql)
        self.connect_db_menu.addSeparator()
        self.connect_db_menu.addAction(self.act_db_connect)

        # Help Actions
        self.act_about = QAction("&About SmartIDE", self)
        self.act_about.triggered.connect(self._on_action_about)

    # -------------------------------------------------------------------------
    # Menus
    # -------------------------------------------------------------------------
    def _create_menus(self) -> None:
        mb = self.menuBar()

        # File Menu
        menu_file = mb.addMenu("&File")
        menu_file.addAction(self.act_new_file)
        menu_file.addAction(self.act_new_notebook)
        menu_file.addAction(self.act_open_file)
        menu_file.addAction(self.act_open_folder)
        menu_file.addSeparator()
        menu_file.addAction(self.act_save_file)
        menu_file.addAction(self.act_save_as)
        menu_file.addAction(self.act_save_all)
        menu_file.addAction(self.act_auto_save)
        menu_file.addSeparator()
        menu_file.addAction(self.act_close_file)
        menu_file.addSeparator()
        menu_file.addAction(self.act_exit)

        # Edit Menu
        menu_edit = mb.addMenu("&Edit")
        menu_edit.addAction(self.act_undo)
        menu_edit.addAction(self.act_redo)
        menu_edit.addSeparator()
        menu_edit.addAction(self.act_cut)
        menu_edit.addAction(self.act_copy)
        menu_edit.addAction(self.act_paste)
        menu_edit.addSeparator()
        menu_edit.addAction(self.act_select_all)
        menu_edit.addSeparator()
        menu_edit.addAction(self.act_find_replace)
        menu_edit.addAction(self.act_toggle_comment)

        # Selection Menu (like VS Code / Antigravity)
        menu_sel = mb.addMenu("&Selection")
        menu_sel.addAction(self.act_select_all)

        act_sel_line = QAction("Select &Line", self)
        act_sel_line.setShortcut(QKeySequence("Ctrl+L"))
        act_sel_line.triggered.connect(lambda: self._editor_call("select_line"))
        menu_sel.addAction(act_sel_line)

        act_sel_word = QAction("Select &Word", self)
        act_sel_word.triggered.connect(lambda: self._editor_call("select_word"))
        menu_sel.addAction(act_sel_word)

        menu_sel.addSeparator()
        act_dup_line = QAction("&Duplicate Line", self)
        act_dup_line.setShortcut(QKeySequence("Shift+Alt+Down"))
        act_dup_line.triggered.connect(lambda: self._editor_call("duplicate_line"))
        menu_sel.addAction(act_dup_line)

        act_move_up = QAction("Move Line &Up", self)
        act_move_up.setShortcut(QKeySequence("Alt+Up"))
        act_move_up.triggered.connect(lambda: self._editor_call("move_line", -1))
        menu_sel.addAction(act_move_up)

        act_move_dn = QAction("Move Line Do&wn", self)
        act_move_dn.setShortcut(QKeySequence("Alt+Down"))
        act_move_dn.triggered.connect(lambda: self._editor_call("move_line", 1))
        menu_sel.addAction(act_move_dn)

        menu_sel.addSeparator()
        menu_sel.addAction(self.act_toggle_comment)

        # View Menu
        menu_view = mb.addMenu("&View")
        menu_view.addAction(self.act_toggle_explorer)
        menu_view.addAction(self.act_toggle_output)
        menu_view.addAction(self.act_toggle_ai)
        menu_view.addSeparator()
        menu_view.addAction(self.act_show_search)
        menu_view.addAction(self.act_show_git)
        menu_view.addAction(self.act_show_debug)
        menu_view.addAction(self.act_show_testing)
        menu_view.addAction(self.act_show_remote)
        menu_view.addAction(self.act_show_extensions)
        menu_view.addAction(self.act_show_db)
        menu_view.addAction(self.act_show_shield)
        menu_view.addAction(self.act_show_deploy)
        menu_view.addSeparator()
        menu_view.addAction(self.act_toggle_mode)
        menu_view.addAction(self.act_format_ruff)
        menu_theme = menu_view.addMenu("Theme")
        for tid, (tlabel, _) in ThemeManager.THEMES.items():
            act_t = QAction(tlabel, self)
            act_t.triggered.connect(lambda _=False, t=tid: self._apply_theme(t))
            menu_theme.addAction(act_t)

        # Run Menu
        menu_run = mb.addMenu("&Run")
        menu_run.addAction(self.act_run)
        menu_run.addAction(self.act_debug_current)
        menu_run.addSeparator()
        menu_run.addAction(self.act_toggle_output)

        # Terminal Menu (like VS Code / Antigravity)
        menu_term = mb.addMenu("&Terminal")
        menu_term.addAction(self.act_toggle_output)

        act_term_run_sel = QAction("Run &Selected Code", self)
        act_term_run_sel.triggered.connect(self._run_selected_code)
        menu_term.addAction(act_term_run_sel)

        act_term_clear = QAction("&Clear Terminal", self)
        act_term_clear.triggered.connect(self._clear_terminal)
        menu_term.addAction(act_term_clear)

        act_term_stop = QAction("&Stop Running Process", self)
        act_term_stop.triggered.connect(self._stop_running_process)
        menu_term.addAction(act_term_stop)

        act_term_expand = QAction("&Expand / Restore Terminal", self)
        act_term_expand.triggered.connect(lambda: (self._open_terminal_panel(), self._toggle_terminal_height()))
        menu_term.addAction(act_term_expand)

        menu_term.addSeparator()
        menu_term.addAction(self.act_show_extensions)

        # Database Menu
        menu_db = mb.addMenu("&Database")
        menu_setup_db = menu_db.addMenu("&Connect Database")
        menu_setup_db.addAction(self.act_db_setup_sqlalchemy)
        menu_setup_db.addAction(self.act_db_setup_postgresql)
        menu_db.addSeparator()
        menu_db.addAction(self.act_db_connect)
        menu_db.addAction(self.act_db_new)
        menu_db.addAction(self.act_db_disconnect)

        # Help Menu
        menu_help = mb.addMenu("&Help")
        menu_help.addAction(self.act_about)

    # -------------------------------------------------------------------------
    # Toolbars
    # -------------------------------------------------------------------------
    def _create_toolbars(self) -> None:
        tb = self.addToolBar("Main Toolbar")
        tb.setObjectName("MainToolBar")
        tb.setMovable(False)

        tb.addAction(self.act_new_file)
        tb.addAction(self.act_open_file)
        tb.addAction(self.act_open_folder)
        tb.addAction(self.act_save_file)
        tb.addAction(self.act_save_as)
        tb.addAction(self.act_save_all)
        tb.addSeparator()
        tb.addAction(self.act_undo)
        tb.addAction(self.act_redo)
        tb.addAction(self.act_find_replace)
        tb.addSeparator()
        tb.addAction(self.act_run)
        tb.addAction(self.act_debug_current)
        tb.addAction(self.act_toggle_output)
        tb.addSeparator()

        # Connect Database button with dropdown menu (SQLAlchemy / PostgreSQL)
        self.btn_connect_db = QToolButton(self)
        self.btn_connect_db.setText("Connect Database")
        self.btn_connect_db.setIcon(get_icon("database"))
        self.btn_connect_db.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_connect_db.setToolTip(
            "Setup SQLAlchemy or PostgreSQL in your project's main server file"
        )
        self.btn_connect_db.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_connect_db.setMenu(self.connect_db_menu)
        tb.addWidget(self.btn_connect_db)

        tb.addAction(self.act_toggle_ai)
        tb.addSeparator()
        tb.addAction(self.act_toggle_mode)
        tb.addAction(self.act_auto_save)
        self.cmb_theme = QComboBox()
        self.cmb_theme.setToolTip("Switch IDE Theme")
        for tid, (tlabel, _) in ThemeManager.THEMES.items():
            self.cmb_theme.addItem(tlabel, tid)
        idx = self.cmb_theme.findData(self.config_mgr.config.theme)
        if idx >= 0:
            self.cmb_theme.setCurrentIndex(idx)
        self.cmb_theme.currentIndexChanged.connect(lambda: self._apply_theme(self.cmb_theme.currentData()))
        tb.addWidget(self.cmb_theme)

    # -------------------------------------------------------------------------
    # Status Bar
    # -------------------------------------------------------------------------
    def _create_status_bar(self) -> None:
        sb = QStatusBar(self)
        self.setStatusBar(sb)

        self.lbl_cursor_pos = QLabel("Ln 1, Col 1")
        self.lbl_stats = QLabel("Lines: 1 | Words: 0 | Chars: 0")
        self.lbl_auto_save = QLabel("AutoSave: ON" if self.config_mgr.config.auto_save else "AutoSave: OFF")
        self.lbl_file_info = QLabel("UTF-8")
        self.lbl_lang = QLabel("Python")
        self.lbl_db_status = QLabel("DB: Disconnected")

        sb.addPermanentWidget(self.lbl_stats)
        sb.addPermanentWidget(self.lbl_auto_save)
        sb.addPermanentWidget(self.lbl_db_status)
        sb.addPermanentWidget(self.lbl_cursor_pos)
        sb.addPermanentWidget(self.lbl_lang)
        sb.addPermanentWidget(self.lbl_file_info)

        sb.showMessage("Ready", 3000)

    # -------------------------------------------------------------------------
    # Signal Connections
    # -------------------------------------------------------------------------
    def _connect_signals(self) -> None:
        # File explorer double-click -> open file
        self.file_explorer.file_opened.connect(self._on_file_opened_from_explorer)

        # EditorManager tab changes & cursor position -> update status bar
        self.editor_manager.tab_changed.connect(self._on_tab_changed)
        self.editor_manager.cursor_position_changed.connect(self._on_cursor_moved)

        # Bottom terminal controls
        self.btn_run_terminal.clicked.connect(self.run_current_file)
        self.btn_clear_output.clicked.connect(self._clear_terminal)
        self.btn_stop_process.clicked.connect(self._stop_running_process)
        self.terminal_input.returnPressed.connect(self._on_terminal_input_submitted)
        self.btn_send_input.clicked.connect(self._on_terminal_input_submitted)

        # DB Explorer view table signal
        self.db_explorer.table_selected.connect(self._on_view_table)

        # New sidebar panels
        self.file_explorer.project_opened.connect(lambda p: self._on_project_path_changed(str(p)))
        self.search_panel.match_selected.connect(self.editor_manager.open_file_at_line)
        self.git_panel.file_open_requested.connect(self.editor_manager.open_file)
        self.git_panel.output_message.connect(self._show_terminal_message)

        self.debug_panel.set_start_callback(self.debug_current_file)
        self.debug_panel.run_with_args_requested.connect(self._run_current_file_with_args)
        self.debug_panel.debug_line_changed.connect(self._on_debug_line_changed)
        self.debug_panel.debug_stopped.connect(self.editor_manager.clear_all_debug_lines)
        self.debug_panel.jump_requested.connect(self.editor_manager.open_file_at_line)

        self.testing_panel.jump_requested.connect(self.editor_manager.open_file_at_line)
        self.testing_panel.output_message.connect(self._show_terminal_message)

        self.remote_panel.run_in_terminal.connect(self._execute_terminal_command)
        self.remote_panel.output_message.connect(self._show_terminal_message)

        self.extensions_panel.open_file_requested.connect(self.editor_manager.open_file)
        self.extensions_panel.run_command_requested.connect(self._execute_terminal_command)

        self.shield_panel.jump_requested.connect(self.editor_manager.open_file_at_line)
        self.shield_panel.new_tab_requested.connect(self.editor_manager.new_file_with_content)
        self.shield_panel.trust_changed.connect(self._on_workspace_trust_changed)

        self.deploy_panel.run_in_terminal.connect(self._execute_terminal_command)
        self.learn_plugins_panel.new_tab_requested.connect(self.editor_manager.new_file_with_content)
        self.learn_plugins_panel.project_created.connect(lambda p: (self.file_explorer.set_root_path(p), self._on_project_path_changed(p)))
        self.learn_plugins_panel.run_in_terminal.connect(self._execute_terminal_command)

        # AI & Pydantic AI panel
        self.ai_panel.insert_code_requested.connect(self._insert_ai_code)
        self.ai_panel.new_tab_requested.connect(self.editor_manager.new_file_with_content)
        self.ai_panel.new_tab_ext_requested.connect(self.editor_manager.new_file_with_content)
        self.ai_panel.jump_to_line_requested.connect(self._jump_active_editor_line)

    # -------------------------------------------------------------------------
    # State Persistence
    # -------------------------------------------------------------------------
    def _restore_state(self, initial_path: Optional[str] = None) -> None:
        # Restore window geometry
        geom = self.settings.get("window_geometry")
        if geom:
            try:
                self.restoreGeometry(QByteArray.fromHex(geom.encode()))
            except Exception:
                pass

        # Open target file or folder
        if initial_path and os.path.exists(initial_path):
            if os.path.isfile(initial_path):
                self.editor_manager.open_file(Path(initial_path))
                parent_dir = str(Path(initial_path).parent)
                self.file_explorer.set_root_path(parent_dir)
                self._on_project_path_changed(parent_dir)
            else:
                self.file_explorer.set_root_path(initial_path)
                self._on_project_path_changed(initial_path)
                self.settings.set("last_project", initial_path)
        else:
            # Check last project, otherwise default to current working directory so all panels work immediately
            last_proj = self.settings.get("last_project")
            if last_proj and os.path.exists(last_proj):
                self.file_explorer.set_root_path(last_proj)
                self._on_project_path_changed(last_proj)
            else:
                default_dir = str(Path.cwd().resolve())
                self.file_explorer.set_root_path(default_dir)
                self._on_project_path_changed(default_dir)

        # Ensure an active editor tab is immediately available to write code
        if self.editor_manager.count() == 0:
            self.editor_manager.new_file()

        # Keep terminal/run window hidden by default unless launched with --terminal
        if self._open_terminal_on_start:
            self._open_terminal_panel()
        else:
            self.bottom_dock.hide()
        # Keep code editor spacious by balancing side docks
        self.resizeDocks([self.explorer_dock, self.ai_dock], [260, 300], Qt.Orientation.Horizontal)
        # Restore persisted theme & auto-save state
        self._apply_theme(self.config_mgr.config.theme)
        if self.config_mgr.config.auto_save:
            self._auto_save_timer.start()

    def closeEvent(self, event) -> None:
        """Handle window close event with dirty file verification."""
        if not self.editor_manager.close_all_tabs():
            event.ignore()
            return

        # Save geometry
        geom_hex = self.saveGeometry().toHex().data().decode()
        self.settings.set("window_geometry", geom_hex)

        # Kill any running process
        self._stop_running_process()
        self.debug_panel.stop_debug()
        self.lsp_client.stop()

        # Disconnect DB
        self.db_manager.disconnect()

        event.accept()

    # -------------------------------------------------------------------------
    # Handlers & Slots
    # -------------------------------------------------------------------------
    @Slot(str)
    def _on_file_opened_from_explorer(self, file_path: str) -> None:
        self.editor_manager.open_file(file_path)

    @Slot(int)
    def _on_tab_changed(self, index: int) -> None:
        editor = self.editor_manager.current_editor()
        if editor:
            self.lbl_lang.setText(editor.language.capitalize())
            line = editor.get_current_line()
            col = editor.get_current_column()
            self.lbl_cursor_pos.setText(f"Line {line}, Col {col}")
            self.debug_panel.update_breakpoints(
                str(editor.file_path) if editor.file_path else None,
                sorted(editor.breakpoints),
            )
            ed_id = id(editor)
            if ed_id not in self._bp_connected_editors:
                self._bp_connected_editors.add(ed_id)
                editor.breakpoints_changed.connect(self._on_breakpoints_changed)
            self._update_status_stats()
        else:
            w = self.editor_manager.tab_widget.currentWidget()
            if w and hasattr(w, "get_stats"):
                self.lbl_lang.setText("Notebook (.ipynb)")
                self._update_status_stats()
            else:
                self.lbl_lang.setText("None")
                self.lbl_cursor_pos.setText("")
                self.lbl_stats.setText("")

    def _update_status_stats(self) -> None:
        """Update live Lines / Words / Chars / Selection statistics in the status bar."""
        w = self.editor_manager.current_editor() or self.editor_manager.tab_widget.currentWidget()
        if w and hasattr(w, "get_stats"):
            lines, words, chars, sel = w.get_stats()
            sel_part = f" | Sel: {sel}" if sel > 0 else ""
            self.lbl_stats.setText(f"Lines: {lines} | Words: {words} | Chars: {chars}{sel_part}")

    def _on_action_toggle_comment(self) -> None:
        ed = self.editor_manager.current_editor()
        if ed:
            ed.toggle_comment()

    def _editor_call(self, method: str, *args) -> None:
        ed = self.editor_manager.current_editor()
        if ed and hasattr(ed, method):
            getattr(ed, method)(*args)

    def _run_selected_code(self) -> None:
        ed = self.editor_manager.current_editor()
        if not ed:
            return
        code = ed.get_selected_text().strip()
        if not code:
            self.statusBar().showMessage("Select code in the editor first to run it.", 3000)
            return
        self._open_terminal_panel()
        self._append_card_header("Run Selected Code")
        import shlex
        self._start_process(sys.executable, ["-u", "-c", code], self._terminal_cwd)

    def _on_breakpoints_changed(self, lines: list[int]) -> None:
        ed = self.editor_manager.current_editor()
        fp = str(ed.file_path) if ed and ed.file_path else None
        self.debug_panel.update_breakpoints(fp, lines)

    def _show_sidebar_page(self, index: int) -> None:
        self.sidebar_stack.setCurrentIndex(index)
        if 0 <= index < len(self._activity_buttons):
            self._activity_buttons[index].setChecked(True)
        self.explorer_dock.show()
        self.explorer_dock.raise_()
        if index == 5:
            self.git_panel.refresh()
        elif index == 7:
            self.extensions_panel.refresh()
        elif index == 8:
            self.remote_panel.refresh()
            self.learn_plugins_panel.refresh_plugins(self.workspace_mgr.is_trusted())

    def _on_project_path_changed(self, path: str) -> None:
        self.workspace_mgr.open_workspace(path)
        trusted = self.workspace_mgr.is_trusted()
        self._set_terminal_cwd(path)
        self.search_panel.set_project_path(path)
        self.git_panel.set_project_path(path)
        self.testing_panel.set_project_path(path)
        self.ext_manager.set_project_path(path)
        self.extensions_panel.refresh()
        self.shield_panel.set_project_path(path, trusted=trusted)
        self.deploy_panel.set_project_path(path)
        self.learn_plugins_panel.set_project_path(path, trusted=trusted)
        self.ai_panel._refresh_status_badge()

    def _on_workspace_trust_changed(self, trusted: bool) -> None:
        self.workspace_mgr.set_trusted(trusted)
        self.learn_plugins_panel.refresh_plugins(trusted)

    def _toggle_user_mode(self) -> None:
        new_mode = "professional" if self.config_mgr.config.mode == "beginner" else "beginner"
        self.config_mgr.set_mode(new_mode)
        self.act_toggle_mode.setText(f"Mode: {new_mode.title()}")
        self.statusBar().showMessage(
            "Beginner Mode: guided hints & command explanations ON."
            if new_mode == "beginner"
            else "Professional Mode: direct execution & advanced tools ON.",
            4000,
        )
        self.events.mode_changed.emit(new_mode)

    def _on_auto_save_toggled(self, enabled: bool) -> None:
        self.config_mgr.set_auto_save(enabled)
        self.lbl_auto_save.setText("AutoSave: ON" if enabled else "AutoSave: OFF")
        if enabled:
            self._auto_save_timer.start()
            self.statusBar().showMessage("Auto Save enabled (saves disk-backed files every 3s).", 3000)
        else:
            self._auto_save_timer.stop()
            self.statusBar().showMessage("Auto Save disabled.", 3000)

    def _run_auto_save(self) -> None:
        saved_names = []
        for ed in self.editor_manager.get_all_editors():
            if ed.is_modified() and ed.file_path:
                if ed.save_file():
                    saved_names.append(ed.file_path.name)
        for idx in range(self.editor_manager.tab_widget.count()):
            w = self.editor_manager.tab_widget.widget(idx)
            if w not in self.editor_manager.get_all_editors() and hasattr(w, "is_modified") and w.is_modified() and getattr(w, "file_path", None):
                if w.save_file():
                    saved_names.append(w.get_file_name())
        if saved_names:
            self.statusBar().showMessage(f"Auto-saved: {', '.join(saved_names)}", 2000)

    def _apply_theme(self, theme_id: str) -> None:
        from PySide6.QtWidgets import QApplication

        if not theme_id:
            return
        self.config_mgr.set_theme(theme_id)
        app = QApplication.instance()
        if app:
            ThemeManager.apply(app, theme_id)
        for ed in self.editor_manager.get_all_editors():
            ed.apply_theme(theme_id)
        if hasattr(self, "cmb_theme"):
            idx = self.cmb_theme.findData(theme_id)
            if idx >= 0 and self.cmb_theme.currentIndex() != idx:
                self.cmb_theme.blockSignals(True)
                self.cmb_theme.setCurrentIndex(idx)
                self.cmb_theme.blockSignals(False)
        self.events.theme_changed.emit(theme_id)

    def _format_current_with_ruff(self) -> None:
        ed = self.editor_manager.current_editor()
        if not ed or not ed.file_path:
            self.statusBar().showMessage("Save a Python file first to format with Ruff.", 3000)
            return
        self.editor_manager.save_current()
        self._execute_terminal_command(f'ruff format "{ed.file_path}"')

    def _open_terminal_panel(self) -> None:
        """Show SmartShell at a proportional height so header, output AND input are always visible."""
        self.bottom_dock.show()
        self.bottom_dock.raise_()
        self.bottom_tabs.setCurrentWidget(self.output_widget)
        win_h = max(600, self.height())
        target_h = int(win_h * 0.58) if self._terminal_expanded else max(240, int(win_h * 0.34))
        self.resizeDocks([self.bottom_dock], [target_h], Qt.Orientation.Vertical)
        self.terminal_input.setEnabled(True)
        self.terminal_input.setFocus()

    def _toggle_terminal_height(self) -> None:
        self._terminal_expanded = not self._terminal_expanded
        self.btn_expand_terminal.setText("▼ Restore" if self._terminal_expanded else "▲ Expand")
        self.bottom_dock.show()
        self.bottom_dock.raise_()
        self.bottom_tabs.setCurrentWidget(self.output_widget)
        win_h = max(600, self.height())
        target_h = int(win_h * 0.58) if self._terminal_expanded else max(240, int(win_h * 0.34))
        self.bottom_dock.setMinimumHeight(target_h if self._terminal_expanded else 180)
        self.resizeDocks([self.bottom_dock], [target_h], Qt.Orientation.Vertical)
        # Allow user manual drag-resize after applying target height
        if self._terminal_expanded:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(50, lambda: self.bottom_dock.setMinimumHeight(180))
        self.terminal_input.setFocus()

    def toggle_terminal_dock(self) -> None:
        """Toggle visibility of the bottom terminal/output window (Ctrl+J)."""
        if not self.bottom_dock.isHidden():
            self.bottom_dock.hide()
        else:
            self._open_terminal_panel()

    def _show_terminal_message(self, text: str, color: str = "#d4d4d4") -> None:
        self._open_terminal_panel()
        self._append_terminal(text, color)

    def _execute_terminal_command(self, cmd: str) -> None:
        self._open_terminal_panel()
        self.terminal_input.setText(cmd)
        self._on_terminal_input_submitted()

    def _get_editor_context(self) -> dict:
        ed = self.editor_manager.current_editor()
        proj_path = self.file_explorer.get_root_path() or self._terminal_cwd
        term_out = self.txt_output.toPlainText() if hasattr(self, "txt_output") else ""
        # Fast pruned walk (never descends into .git/.venv/node_modules)
        tree_lines = []
        if proj_path and os.path.isdir(proj_path):
            skip = {".git", "__pycache__", ".venv", "venv", "node_modules", ".mypy_cache", "dist", "build"}
            for root_dir, dirnames, filenames in os.walk(proj_path):
                dirnames[:] = [d for d in sorted(dirnames) if d not in skip]
                for fn in sorted(filenames):
                    if fn.endswith(".py"):
                        rel = os.path.relpath(os.path.join(root_dir, fn), proj_path)
                        tree_lines.append(rel)
                        if len(tree_lines) >= 60:
                            break
                if len(tree_lines) >= 60:
                    break
        if not ed:
            return {
                "filename": "",
                "content": "",
                "selection": "",
                "project_path": proj_path,
                "terminal_output": term_out,
                "project_tree": "\n".join(tree_lines),
            }
        return {
            "filename": str(ed.file_path) if ed.file_path else "Untitled.py",
            "content": ed.get_text(),
            "selection": ed.get_selected_text(),
            "project_path": proj_path,
            "terminal_output": term_out,
            "project_tree": "\n".join(tree_lines),
        }

    def _insert_ai_code(self, text: str) -> None:
        ed = self.editor_manager.current_editor()
        if not ed:
            self.editor_manager.new_file_with_content("ai_snippet", text)
            return
        ed.insert_text_at_cursor(text)

    def _jump_active_editor_line(self, line: int) -> None:
        ed = self.editor_manager.current_editor()
        if ed:
            ed.goto_line(line)

    def _on_debug_line_changed(self, file_path: str, line: int) -> None:
        self.editor_manager.clear_all_debug_lines()
        ed = self.editor_manager.open_file_at_line(file_path, line)
        if ed:
            ed.set_debug_line(line)

    def debug_current_file(self) -> None:
        editor = self.editor_manager.current_editor()
        if not editor:
            QMessageBox.information(self, "Debug", "No file is open to debug.")
            return
        if editor.is_modified() or not editor.file_path:
            if not self.editor_manager.save_current():
                return
        if not editor.file_path:
            return
        extra_args = shlex.split(self.debug_panel.txt_args.text()) if self.debug_panel.txt_args.text().strip() else []
        self._show_sidebar_page(3)
        self.debug_panel.start_debug(str(editor.file_path), sorted(editor.breakpoints), extra_args)

    def _run_current_file_with_args(self, raw_args: str) -> None:
        extra = shlex.split(raw_args) if raw_args.strip() else []
        self.run_current_file(extra_args=extra)

    @Slot(int, int)
    def _on_cursor_moved(self, line: int, col: int) -> None:
        self.lbl_cursor_pos.setText(f"Ln {line}, Col {col}")
        self._update_status_stats()

    def _on_action_new_file(self) -> None:
        self.editor_manager.new_file()

    def _on_action_open_file(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Open File",
            "",
            "Python Files (*.py *.pyw);;SQL Files (*.sql);;Text Files (*.txt *.md);;All Files (*.*)"
        )
        for f in files:
            self.editor_manager.open_file(f)

    def _on_action_open_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Open Folder / Project")
        if folder:
            self.file_explorer.set_root_path(folder)
            self._on_project_path_changed(folder)
            self.settings.set("last_project", folder)
            self.statusBar().showMessage(f"Opened project: {folder}", 3000)

    def _focused_text_target(self):
        """Return whichever editable/selectable widget currently has focus (fixes Ctrl+C/V/A everywhere!)."""
        from PySide6.QtWidgets import QApplication, QPlainTextEdit

        fw = QApplication.focusWidget()
        if isinstance(fw, (QLineEdit, QTextEdit, QPlainTextEdit)):
            return fw
        return self.editor_manager.current_editor()

    def _on_action_undo(self) -> None:
        w = self._focused_text_target()
        if w and hasattr(w, "undo"):
            w.undo()

    def _on_action_redo(self) -> None:
        w = self._focused_text_target()
        if w and hasattr(w, "redo"):
            w.redo()

    def _on_action_cut(self) -> None:
        w = self._focused_text_target()
        if w and hasattr(w, "cut") and not (hasattr(w, "isReadOnly") and w.isReadOnly()):
            w.cut()

    def _on_action_copy(self) -> None:
        w = self._focused_text_target()
        if w and hasattr(w, "copy"):
            w.copy()

    def _on_action_paste(self) -> None:
        w = self._focused_text_target()
        if w and hasattr(w, "paste") and not (hasattr(w, "isReadOnly") and w.isReadOnly()):
            w.paste()

    def _on_action_select_all(self) -> None:
        w = self._focused_text_target()
        if not w:
            return
        if hasattr(w, "select_all"):
            w.select_all()
        elif hasattr(w, "selectAll"):
            w.selectAll()

    def _copy_terminal_output(self) -> None:
        from PySide6.QtWidgets import QApplication

        cursor = self.txt_output.textCursor()
        text = cursor.selectedText().replace("\u2029", "\n") if cursor.hasSelection() else self.txt_output.toPlainText()
        QApplication.clipboard().setText(text)
        self.statusBar().showMessage("Copied terminal output to clipboard.", 2500)

    def _on_action_find_replace(self) -> None:
        if self._find_replace_dialog is None:
            self._find_replace_dialog = FindReplaceDialog(self.editor_manager, self)
        self._find_replace_dialog.show()
        self._find_replace_dialog.raise_()
        self._find_replace_dialog.activateWindow()

    # -------------------------------------------------------------------------
    # Code Execution & Terminal
    # -------------------------------------------------------------------------
    def _set_terminal_cwd(self, path: str | Path) -> None:
        p = Path(path).resolve()
        if p.is_dir():
            self._terminal_cwd = str(p)
            self._update_terminal_prompt()

    def _update_terminal_prompt(self) -> None:
        p = Path(self._terminal_cwd)
        short = p.name if p.name else str(p)
        self.lbl_terminal_prompt.setText(f"SmartShell ❯ {short} ❯")
        self.lbl_terminal_prompt.setToolTip(self._terminal_cwd)

    def _set_status_pill(self, text: str, bg: str, fg: str, border: str) -> None:
        self.lbl_process_status.setText(text)
        self.lbl_process_status.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {border}; "
            "border-radius: 9px; padding: 2px 9px; font-size: 10px; font-weight: 700;"
        )

    def _update_elapsed_timer(self) -> None:
        if self._run_started_at is not None:
            elapsed = time.perf_counter() - self._run_started_at
            self.lbl_elapsed.setText(f"{elapsed:.2f}s")

    def _append_card_header(self, label: str) -> None:
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self._append_terminal(f"\n╭─ [{ts}] ▸ {label}\n", "#38bdf8")

    def _append_card_footer(self, label: str, ok: bool = True) -> None:
        color = "#34d399" if ok else "#f87171"
        self._append_terminal(f"╰─ {label}\n", color)

    def _append_terminal(self, text: str, color: str = "#d4d4d4") -> None:
        record_terminal_output(text)
        cursor = self.txt_output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        cursor.setCharFormat(fmt)
        cursor.insertText(text)
        self.txt_output.setTextCursor(cursor)
        self.txt_output.ensureCursorVisible()

    def _clear_terminal(self) -> None:
        self.txt_output.clear()
        if not self._is_process_running():
            self.lbl_elapsed.setText("0.00s")
            self._set_status_pill("● READY", "#064e3b", "#34d399", "#059669")
        self.terminal_input.setFocus()

    def _build_process_env(self) -> QProcessEnvironment:
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        # Ensure active Python / Miniconda + Scripts + Library/bin are first on PATH
        py_dir = Path(sys.executable).resolve().parent
        extra_paths = [
            str(py_dir),
            str(py_dir / "Scripts"),
            str(py_dir / "Library" / "bin"),
            str(py_dir / "bin"),
        ]
        existing_path = env.value("PATH", "")
        combined = os.pathsep.join([p for p in extra_paths if os.path.isdir(p)] + ([existing_path] if existing_path else []))
        env.insert("PATH", combined)
        return env

    def _start_process(self, program: str, arguments: list[str], cwd: str) -> None:
        self._stop_running_process(silent=True)

        proc = QProcess(self)
        proc.setProcessEnvironment(self._build_process_env())
        proc.setProgram(program)
        proc.setArguments(arguments)
        proc.setWorkingDirectory(cwd)

        proc.readyReadStandardOutput.connect(self._on_process_stdout)
        proc.readyReadStandardError.connect(self._on_process_stderr)
        proc.errorOccurred.connect(self._on_process_error)
        proc.finished.connect(self._on_process_finished)

        self.process = proc
        self.btn_stop_process.setEnabled(True)
        self._run_started_at = time.perf_counter()
        self.lbl_elapsed.setText("0.00s")
        self._run_timer.start()
        self._set_status_pill("● RUNNING", "#451a03", "#fbbf24", "#d97706")
        proc.start()

    def eventFilter(self, obj, event) -> bool:
        if obj is getattr(self, "terminal_input", None) and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Up and self._command_history:
                if self._history_index < len(self._command_history) - 1:
                    self._history_index += 1
                    self.terminal_input.setText(self._command_history[-(self._history_index + 1)])
                return True
            if key == Qt.Key.Key_Down and self._command_history:
                if self._history_index > 0:
                    self._history_index -= 1
                    self.terminal_input.setText(self._command_history[-(self._history_index + 1)])
                else:
                    self._history_index = -1
                    self.terminal_input.clear()
                return True
            if key == Qt.Key.Key_C and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
                if not self.terminal_input.hasSelectedText() and self._is_process_running():
                    self._stop_running_process()
                    return True
        return super().eventFilter(obj, event)

    def _is_process_running(self) -> bool:
        return self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning

    def _on_terminal_input_submitted(self) -> None:
        text = self.terminal_input.text()
        self.terminal_input.clear()

        if text.strip():
            if not self._command_history or self._command_history[-1] != text:
                self._command_history.append(text)
            self._history_index = -1

        # If a process is active, forward line directly to stdin (supports Python input())
        if self._is_process_running() and self.process is not None:
            self._append_terminal(f"{text}\n", "#dcdcaa")
            self.process.write((text + "\n").encode("utf-8"))
            return

        cmd = text.strip()
        if not cmd:
            return

        low = cmd.lower()
        if low in ("cls", "clear"):
            self._clear_terminal()
            return

        if low == "cd" or low.startswith("cd "):
            target = cmd[2:].strip().strip('"').strip("'")
            if not target:
                self._append_terminal(f"{self._terminal_cwd}\n", "#d4d4d4")
                return
            new_dir = (Path(self._terminal_cwd) / target).resolve()
            if new_dir.is_dir():
                self._set_terminal_cwd(new_dir)
                self._append_terminal(f"{self._terminal_cwd}> cd {target}\n", "#569cd6")
            else:
                self._append_terminal(f"Directory not found: {new_dir}\n", "#f14c4c")
            return

        self.bottom_dock.show()
        self.bottom_dock.raise_()
        self.bottom_tabs.setCurrentWidget(self.output_widget)
        if self.config_mgr.config.mode == "beginner":
            self._append_terminal(f"ℹ {explain_command(cmd)}\n", "#94a3b8")
        if is_destructive_command(cmd):
            reply = QMessageBox.warning(
                self,
                "Approve Command",
                f"Potentially destructive command:\n\n  {cmd}\n\n{explain_command(cmd)}\n\nRun anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self._append_terminal("Command cancelled by user.\n", "#fbbf24")
                return
        self._append_card_header(cmd)

        # Try terminal extensions first (sysinfo, tree, jsonfmt, venv, pai, ext, custom *.py)
        handled, ext_output = self.ext_manager.try_execute(cmd, self._terminal_cwd)
        if handled:
            if ext_output:
                self._append_terminal(ext_output.rstrip() + "\n", "#c4b5fd")
            self._append_card_footer("extension completed", ok=True)
            self._set_status_pill("● READY", "#064e3b", "#34d399", "#059669")
            return

        # Smart Python / package / tool routing (fixes "not recognized" & Windows quoting bugs)
        raw_tokens = shlex.split(cmd, posix=(os.name != "nt")) if cmd else []
        tokens = [t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in ('"', "'") else t for t in raw_tokens]
        head = tokens[0].lower() if tokens else ""
        head_name = Path(head).name.lower() if head else ""
        rest_args = tokens[1:]

        # Friendly shorthand: `install mcp` / `install Pydantic AI` / `pip install ...`
        if head_name in ("install", "pip", "pip.exe", "pip3", "pip3.exe"):
            pip_args = (["install"] + rest_args) if head_name == "install" else rest_args
            joined_low = " ".join(pip_args).lower()
            if "pydantic ai" in joined_low:
                pip_args = [a for a in pip_args if a.lower() not in ("pydantic", "ai")] + ["pydantic-ai"]
            self._start_process(sys.executable, ["-m", "pip"] + pip_args, self._terminal_cwd)
            return

        if head_name in ("python", "python.exe", "python3", "python3.exe"):
            self._start_process(sys.executable, rest_args, self._terminal_cwd)
            return

        _MODULE_ALIASES = {
            "streamlit": "streamlit",
            "pytest": "pytest",
            "ruff": "ruff",
            "bandit": "bandit",
            "pip-audit": "pip_audit",
            "coverage": "coverage",
            "uvicorn": "uvicorn",
            "debugpy": "debugpy",
        }
        if head in _MODULE_ALIASES:
            self._start_process(sys.executable, ["-m", _MODULE_ALIASES[head]] + rest_args, self._terminal_cwd)
            return

        if os.name == "nt":
            self._start_process("cmd.exe", ["/c", cmd], self._terminal_cwd)
        else:
            self._start_process("/bin/sh", ["-c", cmd], self._terminal_cwd)

    def run_current_file(self, checked: bool = False, extra_args: Optional[list[str]] = None) -> None:
        # Support pressing F5 / Run directly on Jupyter Notebook (.ipynb) tabs!
        current_tab = self.editor_manager.tab_widget.currentWidget()
        from editor.notebook_editor import NotebookEditorWidget

        if isinstance(current_tab, NotebookEditorWidget):
            current_tab.run_all_cells()
            self.statusBar().showMessage(f"Executed notebook: {current_tab.get_file_name()}", 3000)
            return

        editor = self.editor_manager.current_editor()
        if not editor:
            QMessageBox.information(self, "Run", "No file is open to run.")
            return

        if editor.is_modified() or not editor.file_path:
            # Prompt to save
            saved = self.editor_manager.save_current()
            if not saved:
                return

        file_path = editor.file_path
        if not file_path:
            QMessageBox.warning(self, "Run Error", "Cannot execute an unsaved file.")
            return

        str_path = str(Path(file_path).resolve())
        if not os.path.exists(str_path):
            QMessageBox.warning(self, "Run Error", f"Cannot execute file:\n{str_path}")
            return

        if self._is_process_running() and self._active_task_mode == "pip_install":
            QMessageBox.information(
                self,
                "Installation in Progress",
                "Please wait for the database package installation to finish before running a script.",
            )
            return

        parent_dir = str(Path(str_path).parent)
        self._set_terminal_cwd(parent_dir)

        self._clear_terminal()
        self._open_terminal_panel()

        # Auto-detect Streamlit apps and launch them properly with `python -m streamlit run`
        src_text = editor.get_text()
        is_streamlit = (
            Path(str_path).suffix.lower() == ".py"
            and ("import streamlit" in src_text or "from streamlit" in src_text)
        )
        if is_streamlit:
            self._append_card_header(f"streamlit run {Path(str_path).name}")
            self._append_terminal("ℹ Detected Streamlit app — starting server & opening browser...\n", "#38bdf8")
            args = ["-u", "-m", "streamlit", "run", str_path]
            if extra_args:
                args.extend(extra_args)
            self._start_process(sys.executable, args, parent_dir)
            return

        self._append_card_header(f"python {Path(str_path).name}")

        # Monkey-patch builtins.input via lightweight runner wrapper so SmartIDE pops up a crisp Input Box
        runner_code = (
            "import builtins, runpy, sys\n"
            "script = sys.argv[1]\n"
            "sys.argv = sys.argv[1:]\n"
            "def _smartide_input(prompt=''):\n"
            "    sys.stdout.write('\\x00SMARTIDE_INPUT:' + str(prompt) + '\\n')\n"
            "    sys.stdout.flush()\n"
            "    line = sys.stdin.readline()\n"
            "    return line.rstrip('\\r\\n')\n"
            "builtins.input = _smartide_input\n"
            "runpy.run_path(script, run_name='__main__')\n"
        )
        args = ["-u", "-c", runner_code, str_path]
        if extra_args:
            args.extend(extra_args)
        self._start_process(sys.executable, args, parent_dir)

    def _on_process_stdout(self) -> None:
        proc = self.process
        if not proc:
            return
        data = proc.readAllStandardOutput().data().decode("utf-8", errors="replace")
        if not data:
            return
        marker = "\x00SMARTIDE_INPUT:"
        if marker in data:
            parts = data.split(marker)
            if parts[0]:
                self._append_terminal(parts[0], "#d4d4d4")
            for seg in parts[1:]:
                prompt_text, _, rest = seg.partition("\n")
                self._append_terminal(prompt_text, "#38bdf8")
                user_val, ok = QInputDialog.getText(
                    self,
                    "Program Input Required",
                    prompt_text or "Enter input:",
                )
                reply = user_val if ok else ""
                self._append_terminal(f"{reply}\n", "#dcdcaa")
                if self.process is not None and self.process.state() != QProcess.ProcessState.NotRunning:
                    self.process.write((reply + "\n").encode("utf-8"))
                if rest:
                    self._append_terminal(rest, "#d4d4d4")
        else:
            self._append_terminal(data, "#d4d4d4")

    def _on_process_stderr(self) -> None:
        proc = self.process
        if proc:
            data = proc.readAllStandardError().data().decode("utf-8", errors="replace")
            if data:
                self._append_terminal(data, "#f14c4c")

    def _on_process_error(self, error: QProcess.ProcessError) -> None:
        proc = self.process
        if error == QProcess.ProcessError.FailedToStart:
            self._run_timer.stop()
            msg = proc.errorString() if proc else "Failed to start process."
            self._append_card_footer(f"failed to start: {msg}", ok=False)
            self.btn_stop_process.setEnabled(False)
            self._set_status_pill("● ERROR", "#450a0a", "#f87171", "#dc2626")
            self.process = None

    def _on_process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        self._run_timer.stop()
        elapsed = (time.perf_counter() - self._run_started_at) if self._run_started_at is not None else 0.0
        self.lbl_elapsed.setText(f"{elapsed:.2f}s")
        ok = exit_code == 0 and exit_status == QProcess.ExitStatus.NormalExit

        task_mode = self._active_task_mode
        installed_pkgs = list(self._installing_packages)
        setup_summary = self._pending_setup_summary
        self._active_task_mode = None
        self._installing_packages = []
        self._pending_setup_summary = ""

        self._append_card_footer(f"done in {elapsed:.2f}s  •  exit {exit_code}", ok=ok)
        self.btn_stop_process.setEnabled(False)
        if ok:
            self._set_status_pill("● EXIT 0", "#064e3b", "#34d399", "#059669")
        else:
            self._set_status_pill(f"● EXIT {exit_code}", "#450a0a", "#f87171", "#dc2626")
        self.process = None

        if task_mode == "pip_install":
            pkg_text = ", ".join(installed_pkgs)
            if ok:
                self._append_terminal(f"✔ Successfully installed: {pkg_text}\n", "#34d399")
                self.statusBar().showMessage(f"Installed packages: {pkg_text}", 5000)
                QMessageBox.information(
                    self,
                    "Database Setup Complete",
                    f"{setup_summary}\n\nAutomatically installed packages:\n{pkg_text}",
                )
            else:
                self._append_terminal(f"✖ Package installation failed for: {pkg_text}\n", "#f87171")
                QMessageBox.warning(
                    self,
                    "Package Installation Failed",
                    f"{setup_summary}\n\n"
                    f"Automatic installation failed for: {pkg_text}\n"
                    f"Check the SmartShell output panel for details.",
                )

    def _stop_running_process(self, silent: bool = False) -> None:
        self._run_timer.stop()
        self._active_task_mode = None
        self._installing_packages = []
        self._pending_setup_summary = ""
        proc = self.process
        self.process = None
        if proc and proc.state() != QProcess.ProcessState.NotRunning:
            pid = proc.processId()
            try:
                proc.finished.disconnect(self._on_process_finished)
            except (RuntimeError, TypeError):
                pass
            try:
                proc.errorOccurred.disconnect(self._on_process_error)
            except (RuntimeError, TypeError):
                pass
            if os.name == "nt" and pid:
                import subprocess
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, check=False)
            else:
                proc.kill()
            proc.waitForFinished(1000)
            self._set_status_pill("● STOPPED", "#450a0a", "#f87171", "#dc2626")
            self.btn_stop_process.setEnabled(False)
            if not silent:
                self._append_card_footer("terminated by user (^C)", ok=False)
        else:
            self.btn_stop_process.setEnabled(False)

    # -------------------------------------------------------------------------
    # Database Auto-Setup (SQLAlchemy / PostgreSQL)
    # -------------------------------------------------------------------------
    def _setup_project_database(self, db_key: str) -> None:
        """Inject DB setup code + dummy model into the main server file and auto-install packages."""
        if self._is_process_running() and self._active_task_mode == "pip_install":
            QMessageBox.information(
                self,
                "Installation in Progress",
                "Another package installation is currently running. Please wait for it to finish.",
            )
            return

        try:
            spec: DatabaseSetupSpec = get_database_template(db_key)
        except KeyError as exc:
            QMessageBox.critical(self, "Database Setup Error", str(exc))
            return

        # 1. Determine project folder (use open folder or prompt the user)
        project_dir = self.file_explorer.get_project_path()
        if not project_dir:
            chosen_folder = QFileDialog.getExistingDirectory(
                self,
                f"Select Project Folder for {spec.short_label} Setup",
            )
            if not chosen_folder:
                return
            project_dir = Path(chosen_folder).resolve()
            self.file_explorer.set_project_path(project_dir)
            self._on_project_path_changed(str(project_dir))
            self.settings.set("last_project", str(project_dir))

        # 2. Detect or choose the main server file
        server_file = self._resolve_target_server_file(project_dir)
        if not server_file:
            return

        # 3. If the target file is open with unsaved edits, save it before modifying on disk
        existing_editor = self.editor_manager.find_editor_by_path(server_file)
        if existing_editor and existing_editor.is_modified():
            reply = QMessageBox.question(
                self,
                "Unsaved Changes",
                f"'{server_file.name}' has unsaved changes.\n"
                f"Save it before adding {spec.short_label} setup code?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if reply != QMessageBox.StandardButton.Save:
                return
            if not existing_editor.save_file():
                return

        # 4. Inject database setup code + dummy Student model
        success, _status, message = DBSetupManager.inject_setup_code(
            server_file, spec, create_if_missing=True
        )
        if not success:
            QMessageBox.critical(self, "Database Setup Error", message)
            return

        # 5. Refresh explorer and open/reload the server file so user sees the code immediately
        self.file_explorer.refresh()
        self._reload_or_open_editor_file(server_file)
        self.lbl_db_status.setText(f"DB Setup: {spec.short_label}")
        self.statusBar().showMessage(message, 5000)

        # 6. Auto-install any missing packages without requiring manual commands
        missing_packages = DBSetupManager.get_missing_packages(spec.packages)
        if missing_packages:
            self._install_packages_async(missing_packages, message, str(project_dir))
        else:
            already_installed = ", ".join(spec.packages)
            self._open_terminal_panel()
            self._append_card_header(f"{spec.display_name}")
            self._append_terminal(f"{message}\n", "#34d399")
            self._append_terminal(
                f"Required packages already installed: {already_installed}\n", "#38bdf8"
            )
            self._append_card_footer("setup complete", ok=True)
            QMessageBox.information(
                self,
                "Database Setup Complete",
                f"{message}\n\nRequired packages already installed:\n{already_installed}",
            )

    def _resolve_target_server_file(self, project_dir: Path) -> Optional[Path]:
        """Find the main server file in project_dir or ask user to create/select one."""
        detected = DBSetupManager.detect_main_server_file(project_dir)
        if detected is not None:
            return detected

        default_file = project_dir / "app.py"
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle("Main Server File Not Found")
        msg_box.setIcon(QMessageBox.Icon.Question)
        msg_box.setText(
            f"No main server file (app.py, main.py, server.py, etc.) was found in:\n{project_dir}"
        )
        msg_box.setInformativeText("Would you like to create 'app.py' or choose an existing file?")
        btn_create = msg_box.addButton("Create app.py", QMessageBox.ButtonRole.AcceptRole)
        btn_browse = msg_box.addButton("Choose File...", QMessageBox.ButtonRole.ActionRole)
        msg_box.addButton(QMessageBox.StandardButton.Cancel)
        msg_box.exec()

        clicked = msg_box.clickedButton()
        if clicked == btn_create:
            return default_file
        if clicked == btn_browse:
            selected, _ = QFileDialog.getOpenFileName(
                self,
                "Select Main Server Python File",
                str(project_dir),
                "Python Files (*.py);;All Files (*.*)",
            )
            return Path(selected).resolve() if selected else None
        return None

    def _reload_or_open_editor_file(self, file_path: Path) -> None:
        """Open file_path in editor or reload it if it is already open."""
        existing_editor = self.editor_manager.find_editor_by_path(file_path)
        if existing_editor:
            existing_editor.load_file(file_path)
            idx = self.editor_manager.tab_widget.indexOf(existing_editor)
            if idx != -1:
                self.editor_manager.tab_widget.setCurrentIndex(idx)
            existing_editor.setFocus()
        else:
            self.editor_manager.open_file(file_path)

    def _install_packages_async(
        self, packages: list[str], setup_summary: str, cwd: str
    ) -> None:
        """Install required packages via pip using SmartShell's QProcess runner."""
        pkg_text = ", ".join(packages)
        self._open_terminal_panel()
        self._append_card_header(f"Auto-install: {pkg_text}")
        self._append_terminal(f"{setup_summary}\n", "#34d399")
        self._append_terminal(
            f"Command: {sys.executable} -m pip install {' '.join(packages)}\n", "#94a3b8"
        )
        self.statusBar().showMessage(f"Installing {pkg_text}...")

        self._active_task_mode = "pip_install"
        self._installing_packages = list(packages)
        self._pending_setup_summary = setup_summary
        self._start_process(sys.executable, DBSetupManager.build_pip_install_args(packages), cwd)

    # -------------------------------------------------------------------------
    # Database Actions
    # -------------------------------------------------------------------------
    def _on_action_connect_db(self) -> None:
        db_file, _ = QFileDialog.getOpenFileName(
            self,
            "Select SQLite Database",
            "",
            "SQLite Databases (*.db *.sqlite *.sqlite3);;All Files (*.*)"
        )
        if db_file:
            success, msg = self.db_manager.connect(db_file)
            if success:
                self.lbl_db_status.setText(f"DB: {Path(db_file).name}")
                self.db_explorer.db_title_label.setText(Path(db_file).name.upper())
                self.db_explorer.refresh()
                self.sql_console.update_connection_status()
                self.statusBar().showMessage(f"Connected to database: {db_file}", 3000)
            else:
                QMessageBox.critical(self, "Connection Error", f"Failed to connect:\n{msg}")

    def _on_action_new_db(self) -> None:
        db_file, _ = QFileDialog.getSaveFileName(
            self,
            "Create New SQLite Database",
            "",
            "SQLite Databases (*.db *.sqlite3)"
        )
        if db_file:
            # Ensure .db extension
            if not db_file.endswith((".db", ".sqlite", ".sqlite3")):
                db_file += ".db"
            success, msg = self.db_manager.connect(db_file)
            if success:
                self.lbl_db_status.setText(f"DB: {Path(db_file).name}")
                self.db_explorer.db_title_label.setText(Path(db_file).name.upper())
                self.db_explorer.refresh()
                self.sql_console.update_connection_status()
                self.statusBar().showMessage(f"Created database: {db_file}", 3000)
            else:
                QMessageBox.critical(self, "Creation Error", f"Failed to create database:\n{msg}")

    def _on_action_disconnect_db(self) -> None:
        self.db_manager.disconnect()
        self.lbl_db_status.setText("DB: Disconnected")
        self.db_explorer.db_title_label.setText("NO DATABASE CONNECTED")
        self.db_explorer.refresh()
        self.sql_console.update_connection_status()
        self.statusBar().showMessage("Database disconnected", 3000)

    @Slot(str)
    def _on_view_table(self, table_name: str) -> None:
        if not self.db_manager.is_connected():
            return
        dialog = TableViewerDialog(self.db_manager, table_name, self)
        dialog.exec()

    def _on_action_about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<h3>{APP_NAME} v{APP_VERSION}</h3>"
            f"<p>A professional Python Desktop IDE built with PySide6, QScintilla, and SQLite.</p>"
            f"<p>Features file explorer, syntax highlighting, integrated code runner, and embedded database manager.</p>"
        )