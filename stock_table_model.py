import logging
import pandas as pd
from PyQt6.QtCore import Qt, QAbstractTableModel, QModelIndex, pyqtSignal
from PyQt6.QtGui import QColor, QBrush

logger = logging.getLogger(__name__)

class StockTableModel(QAbstractTableModel):
    """
    高性能股票数据模型，支持大数据量高效渲染
    """
    def __init__(self, df=None):
        super().__init__()
        self._df = df if df is not None else pd.DataFrame()
        self._columns = self._df.columns.tolist() if not self._df.empty else []
        
        # 缓存样式信息
        self._color_cache = {}

    def rowCount(self, parent=QModelIndex()):
        return len(self._df)

    def columnCount(self, parent=QModelIndex()):
        return len(self._columns)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._df)):
            return None

        row = index.row()
        col = index.column()
        col_name = self._columns[col]
        value = self._df.iloc[row, col]

        if role == Qt.ItemDataRole.DisplayRole:
            # 格式化数字显示
            if isinstance(value, float):
                if 'percent' in col_name.lower():
                    return f"{value:+.2f}%"
                return f"{value:.2f}"
            return str(value)

        elif role == Qt.ItemDataRole.ForegroundRole:
            # 颜色逻辑：涨红跌绿
            if 'percent' in col_name.lower() or 'change' in col_name.lower() or col_name == 'dff':
                try:
                    val = float(value)
                    if val > 0:
                        return QBrush(QColor("#ff4444")) # 红色
                    elif val < 0:
                        return QBrush(QColor("#44ff44")) # 绿色
                except (ValueError, TypeError):
                    pass
            return QBrush(QColor("#ffffff")) # 默认白色

        elif role == Qt.ItemDataRole.TextAlignmentRole:
            # 居中对齐
            return Qt.AlignmentFlag.AlignCenter

        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            if 0 <= section < len(self._columns):
                return self._columns[section]
        return None

    def update_data(self, new_df, force_full=False):
        """
        更新数据。优化：如果行数一致，使用 dataChanged 代替 resetModel
        """
        old_rows = len(self._df)
        new_rows = len(new_df)
        
        if not force_full and old_rows == new_rows and not self._df.empty:
            # 高性能路径：行数一致，仅更新数据
            self._df = new_df.copy()
            # 只有在列名变化时才重置表头，通常列名在初始化后不变
            new_cols = new_df.columns.tolist()
            if new_cols != self._columns:
                self.beginResetModel()
                self._columns = new_cols
                self.endResetModel()
            else:
                # 仅发送数据变更信号，View 只会刷新可见部分，极大提升性能
                self.dataChanged.emit(self.index(0, 0), self.index(new_rows-1, len(self._columns)-1))
        else:
            # 降级路径：全量重置
            self.beginResetModel()
            self._df = new_df.copy()
            self._columns = self._df.columns.tolist()
            self.endResetModel()
        
    def get_row_data(self, row):
        if 0 <= row < len(self._df):
            return self._df.iloc[row].to_dict()
        return None
