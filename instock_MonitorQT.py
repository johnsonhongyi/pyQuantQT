import os
import sys
import time
import threading
import multiprocessing as mp
import pandas as pd
import logging
import json
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
    QLabel, QComboBox, QLineEdit, QPushButton, QSplitter, QStatusBar,
    QFrame
)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QEvent

# JohnsonUtil and Business Logic
from JohnsonUtil import commonTips as cct
from data_utils import fetch_and_process, PIPE_NAME_TK
from logger_utils import init_logging
from signal_bus import get_signal_bus, SignalBus, BusEvent
from history_manager import QueryHistoryManager
from stock_table_view import StockTableView
from query_engine_util import query_engine
from JohnsonUtil.stock_sender import StockSender
from monitor_utils import load_display_config, save_display_config
from qt_column_manager import QtColumnManager
from tk_gui_modules.gui_config import CONFIG_FILE
import pyperclip

# TK 1:1 默认显示列
DEFAULT_DISPLAY_COLS = [
    'code', 'name', 'trade', 'boll', 'dff', 'df2', 'couts',
    'percent', 'per1d', 'perc1d', 'ra', 'ral',
    'topR', 'volume', 'red', 'lastdu4', 'category', 'emotion_status'
]

# Initialize Logging
logger = init_logging(log_file='instock_qt.log', redirect_print=False)

# Configuration (Mirrored from global.ini or hardcoded defaults for now)
marketInit = "all"
marketblk = "boll"
duration_sleep_time = 5
log_level = logging.INFO
detect_calc_support = True
tip_var_status_flag = mp.Value('b', False)

class StockMonitorQTApp(QMainWindow):
    """
    Native PyQt6 replacement for instock_MonitorTK.py
    """
    def __init__(self):
        super().__init__()
        print("DEBUG: StockMonitorQTApp __init__ started")
        self.setWindowTitle("pyQuant3 - Native High Performance Monitor (PyQt6)")
        self.resize(1200, 800)
        
        # Core IPC and State
        self.manager = mp.Manager()
        self.global_dict = self.manager.dict()
        print("DEBUG: mp.Manager initialized")
        self.global_dict["resample"] = "d"
        self.global_values = cct.GlobalValues(self.global_dict)
        self.queue = mp.Queue()
        self.blkname = "061.blk" # Default for 'all'
        self._last_concept_hash = None # 🚀 [NEW] 用于缓存概念栏渲染
        self.concept_labels = []
        self.current_cols = DEFAULT_DISPLAY_COLS.copy()
        
        print("DEBUG: Calling _init_ui")
        self._init_ui()
        print("DEBUG: _init_ui done")
        
        # Initialize SignalBus (Main Process)
        self.bus = get_signal_bus()
        self.bus.subscribe(SignalBus.EVENT_HOTLIST, self._on_hotlist_received)
        
        # Initialize History Manager (Native PyQt6 wrapper or usage)
        self.history_mgr = QueryHistoryManager(
            search_combo1=None, # We'll sync manually
            history_file="query_history.json"
        )
        self._sync_history_to_combo()
        
        # Load Column Config
        self.current_cols_config = load_display_config(config_file=CONFIG_FILE, default_cols=DEFAULT_DISPLAY_COLS)
        self.current_cols = self.current_cols_config.get("current", DEFAULT_DISPLAY_COLS)
        
        # 🛡️ 强制确保 code 始终在可见列表中
        if 'code' not in self.current_cols:
            self.current_cols.insert(0, 'code')
            
        self.stock_view.set_columns(self.current_cols)
 
        # 🚀 [OPTIMIZE] 延迟启动后台进程，确保 UI 窗口先完成渲染并处理事件（解决黑屏/死锁）
        QTimer.singleShot(1000, self._start_process) 
        self._init_data_loop()
        
        # Connect Table Signals
        self.stock_view.code_clicked.connect(self._on_stock_selected)
        self.stock_view.action_triggered.connect(self._on_action_triggered)
        self.stock_view.columns_changed.connect(self._save_column_config)
        
        # Initialize StockSender for third party linkage
        self.sender = StockSender(callback=None)
        
        print("DEBUG: UI construction complete")
        # Apply dark theme
        self._apply_theme()

    def _apply_theme(self):
        self.setStyleSheet("""
            QMainWindow, QWidget#centralWidget {
                background-color: #0b0e14;
            }
            QLabel {
                color: #a0a0a0;
                font-family: 'Segoe UI', 'Microsoft YaHei';
                font-size: 9pt;
                background: transparent;
            }
            QComboBox, QLineEdit {
                background-color: #1a1e26;
                color: #ffffff;
                border: 1px solid #2d333d;
                border-radius: 4px;
                padding: 4px;
            }
            QPushButton {
                background-color: #2d333d;
                color: #ffffff;
                border: 1px solid #3d4554;
                border-radius: 4px;
                padding: 5px 12px;
            }
            QPushButton:hover {
                background-color: #3d4554;
            }
            QStatusBar {
                background-color: #0b0e14;
                color: #888;
                border-top: 1px solid #1a1e26;
            }
        """)

    def _init_ui(self):
        central_widget = QWidget()
        central_widget.setObjectName("centralWidget")
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(8)

        # --- 0️⃣ Concept Bar (Dynamic Hotspots) ---
        self.concept_bar = QFrame()
        self.concept_bar.setFrameShape(QFrame.Shape.StyledPanel)
        self.concept_bar.setStyleSheet("background-color: #161b22; border-radius: 4px;")
        self.concept_layout = QHBoxLayout(self.concept_bar)
        self.concept_layout.setContentsMargins(10, 2, 10, 2)
        self.concept_labels = []
        
        self.concept_layout.addWidget(QLabel("板块热点: "))
        self.placeholder_label = QLabel("正在同步实时热点...")
        self.placeholder_label.setStyleSheet("color: #666; font-style: italic;")
        self.concept_layout.addWidget(self.placeholder_label)
        self.concept_layout.addStretch()
        
        main_layout.addWidget(self.concept_bar)

        # --- 1️⃣ Top Control Bar ---
        top_bar = QHBoxLayout()
        
        top_bar.addWidget(QLabel("Market:"))
        self.market_combo = QComboBox()
        self.market_map = {
            "全部": "all", "上证": "sh", "深证": "sz", 
            "创业板": "cyb", "科创板": "kcb", "北证": "bj"
        }
        self.market_combo.addItems(list(self.market_map.keys()))
        self.market_combo.currentIndexChanged.connect(self._on_market_changed)
        top_bar.addWidget(self.market_combo)
        
        top_bar.addWidget(QLabel("stkey:"))
        self.stkey_edit = QLineEdit("3 3")
        self.stkey_edit.setFixedWidth(50)
        self.btn_cols = QPushButton("列管理器")
        self.btn_cols.clicked.connect(self._on_manage_columns)
        top_bar.addWidget(self.btn_cols)
        
        top_bar.addWidget(self.stkey_edit)
        
        top_bar.addWidget(QLabel("resample:"))
        self.resample_combo = QComboBox()
        self.resample_combo.addItems(["d", "2d", "3d", "w", "m"])
        self.resample_combo.currentIndexChanged.connect(self._on_market_changed) # Simplified reuse
        top_bar.addWidget(self.resample_combo)
        
        self.search_combo = QComboBox()
        self.search_combo.setEditable(True)
        self.search_combo.setPlaceholderText("表格内搜索 (代码/名称)...")
        self.search_combo.lineEdit().textChanged.connect(self._on_search_changed)
        # 🚀 [NEW] 回车触发过滤应用 (1:1 TK 逻辑)
        self.search_combo.lineEdit().returnPressed.connect(self._on_formula_applied)
        top_bar.addWidget(self.search_combo, 1)
        
        top_bar.addStretch()
        
        self.btn_refresh = QPushButton("刷新数据")
        self.btn_refresh.clicked.connect(self.refresh_data)
        top_bar.addWidget(self.btn_refresh)
        
        main_layout.addLayout(top_bar)

        # --- 2️⃣ Main Content (Table) ---
        self.stock_view = StockTableView()
        main_layout.addWidget(self.stock_view)

        # --- 3️⃣ Bottom Formula Bar ---
        bottom_bar = QHBoxLayout()
        self.formula_edit = QLineEdit()
        self.formula_edit.setPlaceholderText("底部过滤公式 (Complex Query)...")
        self.formula_edit.returnPressed.connect(self._on_formula_applied)
        bottom_bar.addWidget(self.formula_edit, 1)
        
        btn_search = QPushButton("搜索")
        btn_search.clicked.connect(self._on_formula_applied)
        bottom_bar.addWidget(btn_search)
        
        main_layout.addLayout(bottom_bar)

        self.setStatusBar(QStatusBar())

    def _sync_history_to_combo(self):
        """Syncs data from history_mgr to the search combo box"""
        if hasattr(self, 'history_mgr'):
            # TK 版本中 history1 存储的是 query 字典列表
            all_queries = [r.get("query") for r in self.history_mgr.history1 if isinstance(r, dict)]
            if not all_queries:
                # 兼容旧格式
                all_queries = [str(r) for r in self.history_mgr.history1 if r]
                
            self.search_combo.clear()
            self.search_combo.addItems(list(set(all_queries))) # 去重并添加

    def _on_hotlist_received(self, event: BusEvent):
        """Dynamic update for the Concept Bar based on bus events"""
        concepts = event.payload.get("group_data", [])
        self._update_concept_labels(concepts)

    def _update_concept_labels(self, concepts):
        """Updates the Concept Bar UI with results from either Bus or Queue"""
        if not concepts: return
        
        # 🚀 [OPTIMIZE] 仅在数据发生变化时重新渲染，避免布局抖动
        current_hash = json.dumps(concepts, sort_keys=True)
        if current_hash == self._last_concept_hash:
            return
        self._last_concept_hash = current_hash
        
        # Hide placeholder if it exists and is visible
        if hasattr(self, 'placeholder_label') and self.placeholder_label.isVisible():
            self.placeholder_label.hide()
        
        # Clear existing labels
        for lbl in self.concept_labels:
            self.concept_layout.removeWidget(lbl)
            lbl.deleteLater()
        self.concept_labels = []
        
        # Add Top 5 concepts as clickable buttons
        for i, item in enumerate(concepts[:5]):
            name = item.get("name", "Unknown")
            percent = item.get("percent", 0)
            color = "#ff4444" if percent > 0 else "#44ff44"
            
            btn = QPushButton(f"{name} {percent}%")
            btn.setStyleSheet(f"""
                QPushButton {{ 
                    background-color: transparent; border: none; color: {color}; 
                    font-weight: bold; font-size: 11pt; padding: 2px 5px;
                }}
                QPushButton:hover {{ color: #ffffff; text-decoration: underline; }}
            """)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, n=name: self._on_concept_clicked(n))
            
            self.concept_layout.addWidget(btn)
            self.concept_labels.append(btn)

    def _on_stock_selected(self, code, name):
        """Handle stock selection (e.g., sync to other windows or open K-line)"""
        self.statusBar().showMessage(f"Selected: {name} ({code})")
        # ⭐ [1:1 TK Parity] Sync to search box and publish for other tools
        self.search_combo.lineEdit().setText(code)
        
        # 🚀 [NEW] 同步至三方交易软件 (通达信/同花顺等)
        if hasattr(self, 'sender'):
            self.sender.send(code)
            
        # Propagate to SignalBus for tools like Visualizer or K-line
        # 🔧 [FIXED] Use correctly named constant EVENT_KLINE_CODE
        self.bus.publish(SignalBus.EVENT_KLINE_CODE, "StockMonitorQT", {"code": code, "name": name})

    def _on_action_triggered(self, code, name, action):
        """处理来自表格右键菜单的动作分发器"""
        self.statusBar().showMessage(f"Executing: {action} for {name} ({code})")
        
        if action == "copy":
            info = f"{code} {name}"
            pyperclip.copy(info)
            self.statusBar().showMessage(f"Copied: {info}", 2000)
            
        elif action == "test_code_strategy":
            # 取当前搜索框文字作为公式
            formula = self.search_combo.currentText() or self.formula_edit.text()
            from stock_logic_utils import check_code
            df_full = self.stock_view.raw_model._df
            check_code(df_full, code, formula)
            
        elif action == "push_stock":
            # 🚀 同步至通达信/同花顺/大智慧 (TK 1:1 逻辑)
            if hasattr(self, 'sender'):
                self.sender.send(code)
                self.statusBar().showMessage(f"Pushed {code} to terminal", 2000)
                
        elif action in ["add_remark", "view_remark"]:
            # 🏷️ 备注功能桥接
            from JohnsonUtil import commonTips as cct
            # 此处简单实现或调用现有工具
            self.statusBar().showMessage(f"Remark feature for {code} is coming soon...", 3000)
            
        elif action == "add_voice":
            # 🔔 语音预警桥接
            self.statusBar().showMessage(f"Adding {code} to Voice Monitor...", 3000)
            # self.open_voice_monitor_manager(code=code) # TODO
            
        else:
            self.statusBar().showMessage(f"Action '{action}' triggered but not yet implemented.", 3000)

    def _on_manage_columns(self):
        """打开 1:1 对齐的列管理器对话框"""
        try:
            # 获取当前所有列名 (从 TableModel 获取完整原始列集)
            all_cols = self.stock_view.table_model._data.columns.tolist() if not self.stock_view.table_model._data.empty else self.current_cols
            
            dlg = QtColumnManager(
                self, 
                all_columns=all_cols, 
                config_file=CONFIG_FILE,
                current_cols=self.current_cols,
                on_apply_callback=self._apply_new_columns
            )
            dlg.exec()
        except Exception as e:
            logger.error(f"Failed to open column manager: {e}")
            self.statusBar().showMessage(f"Error: {e}", 5000)

    def _apply_new_columns(self, new_cols):
        """列管理器应用后的回调"""
        self.current_cols = new_cols
        self.stock_view.set_columns(new_cols)
        self._save_column_config()
        self.statusBar().showMessage("Columns updated and saved.", 3000)

    def _save_column_config(self):
        """Persistent saving of column visibility to CONFIG_FILE"""
        try:
            visible_cols = self.stock_view.get_visible_columns()
            if visible_cols:
                self.current_cols_config["current"] = visible_cols
                save_display_config(config_file=CONFIG_FILE, config=self.current_cols_config)
                self.statusBar().showMessage("Column layout saved.", 2000)
        except Exception as e:
            logger.error(f"Failed to save columns: {e}")

    def _on_concept_clicked(self, name):
        self.search_combo.setEditText(name)
        self._on_search_changed(name)

    def _on_market_changed(self):
        market_cn = self.market_combo.currentText()
        market_code = self.market_map.get(market_cn, "all")
        resample = self.resample_combo.currentText()
        
        self.global_values.setkey("market", market_code)
        self.global_values.setkey("resample", resample)
        self.statusBar().showMessage(f"Switching to {market_cn} ({resample})...")
        self.refresh_data()

    def _on_search_changed(self, text):
        """Instant filtering of the table view"""
        self.stock_view.proxy_model.setFilterFixedString(text)
        self.stock_view.proxy_model.setFilterKeyColumn(-1)

    def _on_formula_applied(self):
        formula = self.search_combo.currentText() or self.formula_edit.text()
        formula = formula.strip()
        
        if not formula:
            # Clear filter if empty
            self.stock_view.set_formula(None)
            self.statusBar().showMessage("Filter Cleared.")
            return

        # Simple validation & execute via engine
        df = self.stock_view.raw_model._df
        if df.empty: return
        
        try:
            # 🚀 [FIX] 应用到 Table 视图模型实现过滤
            self.statusBar().showMessage(f"Applying Query: {formula}")
            res = query_engine.execute(df, formula)
            if res is not None:
                self.stock_view.set_formula(formula)
                count = len(res)
                self.statusBar().showMessage(f"Filter Applied: {count} rows matched.")
                # Save to history
                if hasattr(self, 'history_mgr'):
                    self.history_mgr.add_query(formula)
                    self._sync_history_to_combo()
                    self.search_combo.setEditText(formula)
            else:
                self.statusBar().showMessage("Filter error: No results or invalid formula.", 3000)
        except Exception as e:
            self.statusBar().showMessage(f"Filter error: {str(e)}", 5000)
            
        # For now, we perform local filtering support (instant sync)
        self._on_search_changed(formula)

    def _start_process(self):
        print("DEBUG: Starting background process (Delayed)")
        from data_fetcher_launcher import run_fetcher
        self.refresh_flag = mp.Value('b', True)
        self.log_level_var = mp.Value('i', log_level)
        self.detect_support_var = mp.Value('b', detect_calc_support)
        
        # Start fetcher using independent launcher
        self.proc = mp.Process(
            target=run_fetcher,
            args=(self.global_dict, self.queue, self.refresh_flag, 
                  self.log_level_var, self.detect_support_var),
            daemon=True
        )
        self.proc.start()
        logger.info(f"✅ Native Data Fetcher started (PID: {self.proc.pid})")
        print("DEBUG: Background process started successfully")

    def _init_data_loop(self):
        self.timer = QTimer()
        self.timer.timeout.connect(self._check_data_update)
        self.timer.start(1000) # 🚀 [OPTIMIZE] 降低频率至 1s，减轻 5000+ 数据量下的 CPU 压力

    def refresh_data(self):
        self.refresh_flag.value = True
        self.statusBar().showMessage("Refreshing...")

    def _check_data_update(self):
        drain_count = 0
        if self.queue.empty():
            # print("DEBUG: Queue is empty", time.strftime("%H:%M:%S"))
            return
            
        print(f"DEBUG: Processing queue... {time.strftime('%H:%M:%S')}")
        latest_packet = None
        while not self.queue.empty() and drain_count < 5: # 🚀 [OPTIMIZE] 限制单次时钟处理量，防止 UI 线程饥饿
            try:
                # Use a small timeout to avoid tight loop blocking
                packet = self.queue.get(block=False)
                latest_packet = packet
                drain_count += 1
            except:
                break
        
        if latest_packet is not None:
            logger.debug(f"Received data packet at {time.strftime('%H:%M:%S')}")
            # Extract common packet format
            if isinstance(latest_packet, dict):
                df = latest_packet.get('filtered_ui_data', pd.DataFrame())
                group_data = latest_packet.get('group_data') or []
                
                if df is not None and not df.empty:
                    try:
                        self.stock_view.update_data(df)
                        self.statusBar().showMessage(f"Updated: {len(df)} rows | {time.strftime('%H:%M:%S')}")
                    except Exception as e:
                        print(f"CRITICAL ERROR in StockTableView.update_data: {e}")
                        import traceback
                        traceback.print_exc()
                
                if group_data:
                    try:
                        self._update_concept_labels(group_data)
                    except Exception as e:
                        print(f"ERROR in _update_concept_labels: {e}")
                    
                # If packet contains special signals, bridge them to local Bus
                if 'signals' in latest_packet:
                    for sig in latest_packet['signals']:
                        self.bus.publish(sig['type'], "BackgroundProcess", sig['payload'])
            else:
                # Legacy behavior
                if not latest_packet.empty:
                    self.stock_view.update_data(latest_packet)
            
    def closeEvent(self, event):
        logger.info("Closing application...")
        if hasattr(self, 'refresh_flag'):
             self.refresh_flag.value = False
        if hasattr(self, 'proc') and self.proc.is_alive():
            self.proc.terminate()
            self.proc.join()
        event.accept()

if __name__ == "__main__":
    # Windows multiprocessing support
    mp.freeze_support()
    app = QApplication(sys.argv)
    app.setStyle("Fusion") 
    window = StockMonitorQTApp()
    window.show()
    sys.exit(app.exec())
