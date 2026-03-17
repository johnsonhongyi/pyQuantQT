import sys
import logging
import time
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QTableView, QHeaderView, QAbstractItemView, 
    QFrame, QApplication, QMenu
)
from PyQt6.QtCore import Qt, pyqtSignal, QSortFilterProxyModel
from PyQt6.QtGui import QAction
from stock_table_model import StockTableModel
from query_engine_util import query_engine

logger = logging.getLogger(__name__)

class StockTableView(QWidget):
    """
    高性能股票行情表格视图
    """
    code_clicked = pyqtSignal(str, str) # (代码, 名称)
    action_triggered = pyqtSignal(str, str, str) # (代码, 名称, 动作类型)
    columns_changed = pyqtSignal() # 🚀 [NEW] 供外部持久化保存配置
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_formula = None # 🚀 [NEW] 持久化过滤公式
        self.priority_cols = ["code", "name", "percent", "trade", "dff", "volume", "amount", "open", "high", "low", "lastdu", "hold", "red"]
        self.desired_columns = None # 🚀 [NEW] 持久化保存的可见列集
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        self.table = QTableView()
        self.raw_model = StockTableModel()
        
        # 🚀 [OPTIMIZE] 仅针对特定列搜索，避免扫描 332 列
        self.proxy_model = QSortFilterProxyModel()
        self.proxy_model.setSourceModel(self.raw_model)
        self.proxy_model.setDynamicSortFilter(False) # 🔧 暂时关闭，提升首屏速度
        self.proxy_model.setFilterKeyColumn(0) # 默认搜代码
        self.proxy_model.setSortCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        
        self.table.setModel(self.proxy_model)
        
        # 表格配置
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True) # 启用点击表头排序
        
        # 🚀 [NEW] 右键菜单支持
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        
        # 表头配置
        self.header = self.table.horizontalHeader()
        self.header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.header.setStretchLastSection(True)
        self.header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header.customContextMenuRequested.connect(self._show_header_menu)
        
        # 默认显示的列
        self.priority_cols = ['code', 'name', 'trade', 'percent', 'dff', 'ratio', 'volume', 'amount']
        
        # 样式 - 深色主题
        self.table.setStyleSheet("""
            QTableView {
                background-color: #0d121f;
                color: #ffffff;
                gridline-color: #2a2d42;
                border: none;
                font-family: 'Segoe UI', 'Microsoft YaHei';
                font-size: 10pt;
            }
            QTableView::item:selected {
                background-color: #2a2d42;
            }
            QHeaderView::section {
                background-color: #1a1c2c;
                color: #888;
                padding: 4px;
                border: 1px solid #2a2d42;
            }
        """)
        
        self.table.clicked.connect(self._on_item_clicked)
        layout.addWidget(self.table)

    def _on_item_clicked(self, index):
        if index.isValid():
            # 🚀 [FIX] 映射代理模型索引到源模型索引
            source_index = self.proxy_model.mapToSource(index)
            row_data = self.raw_model.get_row_data(source_index.row())
            if row_data:
                code = str(row_data.get('code', ''))
                name = str(row_data.get('name', ''))
                self.code_clicked.emit(code, name)

    def update_data(self, df):
        """刷新行情数据"""
        
        # 🚀 [NEW] 如果存在持久化公式，先对数据进行预过滤
        if self.current_formula:
            try:
                df = query_engine.execute(df, self.current_formula)
            except:
                pass # 如果公式失效，显示全量数据或保持旧过滤？此处选全量

        is_first_load = self.raw_model.rowCount() == 0
        start_t = time.perf_counter()
        print(f"DEBUG: update_data start for {len(df)} rows")
        self.raw_model.update_data(df)
        
        if is_first_load:
            self._initial_column_setup()
        print(f"DEBUG: update_data finished in {time.perf_counter() - start_t:.3f}s")

    def set_formula(self, formula):
        """设置持久化过滤公式并立即应用"""
        self.current_formula = formula
        # 触发立即刷新（主程序会通过 update_data 传入新 df，此处可暂缓或强制重刷当前 model df）
        # 为简便起见，这里假设主程序的 refresh_data 会很快被调用，或者我们直接拿 model 里的数据重刷
        if not self.raw_model._df.empty:
            # 注意：raw_model 里的 df 已经是过滤后的（如果之前有公式），所以直接拿原始全量 df 最稳
            # 但是 StockTableView 目前不保留全量备份。建议在 instock_MonitorQT 中管理全量数据。
            # 目前此处仅保存状态，等待下一秒自动刷新应用。
            pass

    def _initial_column_setup(self):
        """首次加载时优化列宽和显示控制"""
        self.table.setUpdatesEnabled(False) # 🚀 [NEW] 批量布局时禁用渲染
        try:
            model = self.proxy_model
            cols = [model.headerData(i, Qt.Orientation.Horizontal) for i in range(model.columnCount())]
            
            # 🚀 [OPTIMIZE] 禁用全局自动调宽，这是卡死的主因 (万级数据扫描极慢)
            self.header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            
            # 1. 核心列设置特定宽度
            priority_lower = [c.lower() for c in self.priority_cols]
            for i, col in enumerate(cols):
                col_lower = str(col).lower()
                
                # 🚀 [NEW] 初始隐藏逻辑优化：优先遵守用户加载的配置
                if self.desired_columns:
                    col_found = False
                    for dc in self.desired_columns:
                        if dc.lower() == col_lower:
                             col_found = True
                             break
                    self.table.setColumnHidden(i, not col_found)
                    if not col_found: continue
                else:
                    # 默认隐藏逻辑
                    if col_lower not in priority_lower and i > 20:
                        self.table.setColumnHidden(i, True)
                        continue

                if col_lower == 'name':
                    self.table.setColumnWidth(i, 100)
                elif col_lower == 'code':
                    self.table.setColumnWidth(i, 80)
                elif col_lower in ['percent', 'trade', 'dff']:
                    self.table.setColumnWidth(i, 70)
                else:
                    # 其他列给个默认合理宽度
                    self.table.setColumnWidth(i, 60)
            
            self.table.horizontalHeader().setMinimumSectionSize(40)
            self.table.horizontalHeader().setStretchLastSection(True)
        finally:
            self.table.setUpdatesEnabled(True) # 🚀 保证无论如何都恢复渲染
            print("DEBUG: _initial_column_setup completed")

    def _show_header_menu(self, pos):
        menu = QMenu(self)
        model = self.proxy_model
        
        for i in range(model.columnCount()):
            col_name = model.headerData(i, Qt.Orientation.Horizontal)
            action = QAction(str(col_name), menu)
            action.setCheckable(True)
            action.setChecked(not self.table.isColumnHidden(i))
            # 🔧 使用闭包捕获索引
            def toggle_col(checked, idx=i):
                 self.table.setColumnHidden(idx, not checked)
                 self.columns_changed.emit() # 触发保存
            action.triggered.connect(toggle_col)
            menu.addAction(action)
            
        menu.exec(self.header.mapToGlobal(pos))

    def get_visible_columns(self):
        """获取当前所有可见列的列表"""
        visible = []
        model = self.proxy_model
        for i in range(model.columnCount()):
            if not self.table.isColumnHidden(i):
                visible.append(str(model.headerData(i, Qt.Orientation.Horizontal)))
        return visible

    def _show_context_menu(self, pos):
        """表格行右键菜单 - 实现与 TK 版本 1:1 功能对齐"""
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
            
        source_index = self.proxy_model.mapToSource(index)
        row_data = self.raw_model.get_row_data(source_index.row())
        if not row_data:
            return
            
        code = str(row_data.get('code', ''))
        name = str(row_data.get('name', ''))
        
        menu = QMenu(self)
        menu.setStyleSheet("QMenu { background-color: #1a1e26; color: #ddd; border: 1px solid #333; } QMenu::item:selected { background-color: #3d4554; }")
        
        # 1:1 TK 菜单项映射
        menu.addAction(f"📝 复制提取信息 ({code})", lambda: self.action_triggered.emit(code, name, "copy"))
        menu.addSeparator()
        menu.addAction("🧪 测试买卖策略", lambda: self.action_triggered.emit(code, name, "test_strategy"))
        menu.addAction("🧪 测试Code策略", lambda: self.action_triggered.emit(code, name, "test_code_strategy"))
        menu.addAction("🔍 策略白盒评估...", lambda: self.action_triggered.emit(code, name, "strategy_whitebox"))
        menu.addSeparator()
        menu.addAction("🧪 SBC 实时测试", lambda: self.action_triggered.emit(code, name, "sbc_live"))
        menu.addAction("🧪 SBC 回放测试", lambda: self.action_triggered.emit(code, name, "sbc_replay"))
        menu.addSeparator()
        menu.addAction("🏷️ 添加标注备注", lambda: self.action_triggered.emit(code, name, "add_remark"))
        menu.addAction("📖 查看标注手札", lambda: self.action_triggered.emit(code, name, "view_remark"))
        menu.addAction("🔔 加入语音预警", lambda: self.action_triggered.emit(code, name, "add_voice"))
        menu.addSeparator()
        menu.addAction("🚀 发送到关联软件", lambda: self.action_triggered.emit(code, name, "push_stock"))
        
        menu.exec(self.table.mapToGlobal(pos))

    def set_columns(self, columns):
        """设置显示的列集 (立即应用并持久化状态)"""
        self.desired_columns = columns
        model = self.proxy_model
        if model.columnCount() > 0:
            for i in range(model.columnCount()):
                col_name = str(model.headerData(i, Qt.Orientation.Horizontal)).lower()
                self.table.setColumnHidden(i, col_name not in [c.lower() for c in columns])

if __name__ == "__main__":
    import pandas as pd
    app = QApplication(sys.argv)
    view = StockTableView()
    
    # 测试数据
    data = {
        'code': ['000001', '600000', '000725'],
        'name': ['平安银行', '浦发银行', '京东方A'],
        'percent': [1.2, -0.5, 2.3],
        'volume': [1000, 2000, 3000]
    }
    df = pd.DataFrame(data)
    view.update_data(df)
    
    view.show()
    sys.exit(app.exec())
