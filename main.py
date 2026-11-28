import sys
from PySide6.QtWidgets import QApplication
from ui import Window
if __name__=='__main__':
    app=QApplication(sys.argv); app.setApplicationName('UT Dining Desktop');window=Window();window.show();sys.exit(app.exec())
