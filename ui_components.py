"""Reusable desktop dialog elements."""

from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class DialogHeader(QWidget):
    def __init__(self, title, subtitle, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        heading = QLabel(title)
        heading.setObjectName('dialogTitle')
        detail = QLabel(subtitle)
        detail.setObjectName('dialogSubtitle')
        detail.setWordWrap(True)
        layout.addWidget(heading)
        layout.addWidget(detail)
        line = QFrame()
        line.setObjectName('dialogDivider')
        line.setFrameShape(QFrame.Shape.HLine)
        layout.addSpacing(8)
        layout.addWidget(line)


def dialog_footer(layout, widget):
    line = QFrame()
    line.setObjectName('dialogDivider')
    line.setFrameShape(QFrame.Shape.HLine)
    layout.addWidget(line)
    layout.addWidget(widget)
