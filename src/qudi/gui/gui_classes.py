from PySide6.QtWidgets import QPushButton


class QPushButton(QPushButton):
    """QPushButton with a cyan focus border instead of qdark's focus background."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.setStyleSheet(
            "QPushButton:focus {"
            "  background-color: #302F2F;"
            "  border-color: #3d8ec9;"
            "}"
            "QPushButton:checked:focus {"
            "  background-color: #4A4949;"
            "}"
        )