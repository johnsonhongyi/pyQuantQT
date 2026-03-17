import sys
import json
import os
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, 
                             QListWidgetItem, QPushButton, QLabel, QInputDialog, 
                             QMessageBox, QFrame, QSplitter)
from PyQt6.QtCore import Qt

class QtColumnManager(QDialog):
    def __init__(self, parent, all_columns, config_file, current_cols, on_apply_callback):
        super().__init__(parent)
        self.setWindowTitle("列组合管理器 (PyQt6)")
        self.resize(600, 500)
        
        self.all_columns = all_columns
        self.config_file = config_file
        self.current_cols = list(current_cols)
        self.on_apply_callback = on_apply_callback
        
        # Load full config for 'sets' support
        self.config = {}
        if os.path.exists(config_file):
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    self.config = json.load(f)
            except:
                pass
        
        self._init_ui()
        self._load_lists()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        
        splitter = QSplitter(Qt.Orientation.Horizontal)
        
        # Left: Available Columns
        left_widget = QWidget() if 'QWidget' in globals() else QFrame()
        left_layout = QVBoxLayout(left_widget)
        left_layout.addWidget(QLabel("待选列:"))
        self.available_list = QListWidget()
        self.available_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        left_layout.addWidget(self.available_list)
        splitter.addWidget(left_widget)
        
        # Middle: Buttons
        mid_widget = QFrame()
        mid_layout = QVBoxLayout(mid_widget)
        mid_layout.addStretch()
        self.btn_add = QPushButton(">>")
        self.btn_add.clicked.connect(self._add_cols)
        self.btn_remove = QPushButton("<<")
        self.btn_remove.clicked.connect(self._remove_cols)
        mid_layout.addWidget(self.btn_add)
        mid_layout.addWidget(self.btn_remove)
        mid_layout.addStretch()
        splitter.addWidget(mid_widget)
        
        # Right: Selected Columns
        right_widget = QFrame()
        right_layout = QVBoxLayout(right_widget)
        right_layout.addWidget(QLabel("当前显示列 (拖拽排序):"))
        self.selected_list = QListWidget()
        self.selected_list.setDragDropMode(QListWidget.DragDropMode.InternalMove)
        right_layout.addWidget(self.selected_list)
        splitter.addWidget(right_widget)
        
        layout.addWidget(splitter)
        
        # Bottom: Presets and Actions
        bottom_layout = QHBoxLayout()
        self.btn_save_set = QPushButton("存储为新组合")
        self.btn_save_set.clicked.connect(self._save_preset)
        self.btn_load_set = QPushButton("加载预设组合")
        self.btn_load_set.clicked.connect(self._load_preset_dialog)
        
        bottom_layout.addWidget(self.btn_save_set)
        bottom_layout.addWidget(self.btn_load_set)
        bottom_layout.addStretch()
        
        self.btn_apply = QPushButton("应用并在主窗显示")
        self.btn_apply.setStyleSheet("background-color: #2c3e50; color: white; font-weight: bold;")
        self.btn_apply.clicked.connect(self._apply)
        bottom_layout.addWidget(self.btn_apply)
        
        layout.addLayout(bottom_layout)

    def _load_lists(self):
        self.available_list.clear()
        self.selected_list.clear()
        
        selected_set = set(self.current_cols)
        for col in self.all_columns:
            if col not in selected_set:
                self.available_list.addItem(col)
        
        for col in self.current_cols:
            if col in self.all_columns:
                self.selected_list.addItem(col)

    def _add_cols(self):
        for item in self.available_list.selectedItems():
            col = item.text()
            self.selected_list.addItem(col)
            self.available_list.takeItem(self.available_list.row(item))

    def _remove_cols(self):
        for item in self.selected_list.selectedItems():
            col = item.text()
            if col == 'code': continue # 强制保留 code
            self.available_list.addItem(col)
            self.selected_list.takeItem(self.selected_list.row(item))

    def _apply(self):
        new_cols = [self.selected_list.item(i).text() for i in range(self.selected_list.count())]
        if 'code' not in new_cols:
            new_cols.insert(0, 'code')
            
        self.on_apply_callback(new_cols)
        self.accept()

    def _save_preset(self):
        name, ok = QInputDialog.getText(self, "保存组合", "输入组合名称:")
        if ok and name:
            new_cols = [self.selected_list.item(i).text() for i in range(self.selected_list.count())]
            sets = self.config.get("sets", [])
            sets.append({"name": name, "cols": new_cols})
            self.config["sets"] = sets
            self._save_to_file()
            QMessageBox.information(self, "成功", f"组合 '{name}' 已保存")

    def _load_preset_dialog(self):
        sets = self.config.get("sets", [])
        if not sets:
            QMessageBox.warning(self, "提示", "尚无保存的组合")
            return
            
        names = [s['name'] for s in sets]
        name, ok = QInputDialog.getItem(self, "加载预设", "选择一个组合:", names, 0, False)
        if ok and name:
            for s in sets:
                if s['name'] == name:
                    self.current_cols = s['cols']
                    self._load_lists()
                    break

    def _save_to_file(self):
        try:
            with open(self.config_file, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except Exception as e:
            QMessageBox.critical(self, "错误", f"保存配置失败: {e}")

from PyQt6.QtWidgets import QWidget # Helper polyfill
