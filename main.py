import sys
from pathlib import Path
from PySide6.QtCore import QLockFile, QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox
from ui import Window

if __name__ == '__main__':
    app = QApplication(sys.argv)
    app.setApplicationName('UT Dining Desktop')
    directory = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation))
    directory.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(directory / 'instance.lock'))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        QMessageBox.warning(None,'UT Dining Desktop','برنامه از قبل در حال اجرا است یا قفل محلی در دسترس نیست.')
        sys.exit(1)
    window = Window(); window.show()
    sys.exit(app.exec())
