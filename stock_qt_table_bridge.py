import sys
import os
import socket
import threading
import pickle
import struct
import logging
import pandas as pd
from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget
from PyQt6.QtCore import pyqtSignal, QObject
from stock_table_view import StockTableView

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger("StockQTBridge")

class DataReceiver(QObject):
    """
    后台数据接收器，通过 Socket 接收 DataFrame 并转发给 UI
    """
    data_received = pyqtSignal(object)

    def __init__(self, port=26669):
        super().__init__()
        self.port = port
        self.running = True
        self.server_socket = None

    def start_listening(self):
        thread = threading.Thread(target=self._listen_loop, daemon=True)
        thread.start()

    def _listen_loop(self):
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            self.server_socket.bind(('127.0.0.1', self.port))
            self.server_socket.listen(5)
            logger.info(f"🚀 Bridge listening on port {self.port}...")
        except Exception as e:
            logger.error(f"❌ Failed to bind port {self.port}: {e}")
            return

        while self.running:
            try:
                conn, addr = self.server_socket.accept()
                
                # 1. 读取 4 字节协议头 "DATA"
                magic = conn.recv(4)
                if magic != b"DATA":
                    conn.close()
                    continue
                
                # 2. 读取 4 字节数据长度
                header = conn.recv(4)
                if not header:
                    conn.close()
                    continue
                size = struct.unpack("!I", header)[0]
                
                # 3. 读取完整负载
                data = b""
                while len(data) < size:
                    packet = conn.recv(size - len(data))
                    if not packet: break
                    data += packet
                
                if data:
                    try:
                        # 4. 解包：数据结构为 ('UPDATE_DF_DATA', sync_package)
                        msg_type, package = pickle.loads(data)
                        if msg_type == 'UPDATE_DF_DATA':
                            df_data = package.get('data')
                            ver = package.get('ver')
                            msg_inner = package.get('type')
                            
                            if isinstance(df_data, pd.DataFrame):
                                print(f"📥 Received data: {msg_inner}, rows={len(df_data)}, columns={df_data.columns.tolist()[:3]}...")
                                self.data_received.emit(df_data)
                            else:
                                print(f"⚠️ Received non-DataFrame data: {type(df_data)}")
                    except Exception as e:
                        print(f"❌ Data conversion error: {e}")
                
                conn.close()
            except Exception as e:
                if self.running:
                    logger.error(f"❌ Socket error: {e}")

    def stop(self):
        self.running = False
        if self.server_socket:
            self.server_socket.close()

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Stock Monitoring - High Performance View (PyQt6)")
        self.resize(1000, 600)
        
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        layout = QVBoxLayout(self.central_widget)
        
        self.stock_view = StockTableView()
        layout.addWidget(self.stock_view)
        
        self.receiver = DataReceiver(port=26669)
        self.receiver.data_received.connect(self.stock_view.update_data)
        self.receiver.start_listening()
        print(f"✅ Bridge initialized and listening on port 26669")

    def closeEvent(self, event):
        self.receiver.stop()
        event.accept()

def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
