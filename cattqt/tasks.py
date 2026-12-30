"""Run blocking calls off the GUI thread."""

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal

_active_tasks = set()


class _TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = _TaskSignals()

    def run(self):
        try:
            result = self.function()
        except Exception as error:
            self.signals.failed.emit(f"{type(error).__name__}: {error}")
        else:
            self.signals.finished.emit(result)


def run_async(function, on_success=None, on_error=None):
    task = _Task(function)
    if on_success is not None:
        task.signals.finished.connect(on_success, Qt.ConnectionType.QueuedConnection)
    if on_error is not None:
        task.signals.failed.connect(on_error, Qt.ConnectionType.QueuedConnection)
    _active_tasks.add(task)
    task.signals.finished.connect(lambda *_: _active_tasks.discard(task))
    task.signals.failed.connect(lambda *_: _active_tasks.discard(task))
    QThreadPool.globalInstance().start(task)
    return task
