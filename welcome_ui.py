"""Welcome screen components for Agregat."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class LayerArtwork(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(150, 132)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for y, top, bottom in [
            (81, '#438f84', '#286660'),
            (62, '#65c9ac', '#318f80'),
            (43, '#b5f6d3', '#56cba3'),
        ]:
            shape = QPolygonF(
                [QPointF(75, y - 23), QPointF(132, y + 4), QPointF(75, y + 32), QPointF(18, y + 4)]
            )
            gradient = QLinearGradient(20, y - 20, 125, y + 32)
            gradient.setColorAt(0, QColor(top))
            gradient.setColorAt(1, QColor(bottom))
            p.setBrush(gradient)
            p.setPen(QPen(QColor('#193e37'), 1.5))
            p.drawPolygon(shape)
        p.setBrush(QColor('#225446'))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(
            QPolygonF([QPointF(75, 39), QPointF(89, 46), QPointF(75, 53), QPointF(61, 46)])
        )


class SuggestionCard(QPushButton):
    def __init__(self, title, description, glyph, icon_factory):
        super().__init__()
        self.setObjectName('suggestionCard')
        self.setAccessibleName(title)
        self.setToolTip(description)
        self.setMinimumHeight(110)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(13, 12, 13, 12)
        self.grid.setSpacing(5)
        self.mark = QLabel()
        self.mark.setPixmap(icon_factory(glyph, '#9de8c5').pixmap(22, 22))
        self.title_label = QLabel(title)
        self.title_label.setObjectName('cardTitle')
        self.detail = QLabel(description)
        self.detail.setObjectName('cardDetail')
        self.detail.setWordWrap(True)
        for label in (self.mark, self.title_label, self.detail):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.compact = None
        self.set_compact(False)

    def set_compact(self, compact):
        if self.compact == compact:
            return
        self.compact = compact
        for label in (self.mark, self.title_label, self.detail):
            self.grid.removeWidget(label)
        self.setMinimumHeight(48 if compact else 110)
        if compact:
            self.grid.setContentsMargins(10, 6, 10, 6)
        else:
            self.grid.setContentsMargins(13, 12, 13, 12)
        self.grid.setSpacing(2 if compact else 5)
        if compact:
            self.grid.addWidget(self.mark, 0, 0, 2, 1)
            self.grid.addWidget(self.title_label, 0, 1)
            self.grid.addWidget(self.detail, 1, 1)
            self.grid.setColumnStretch(1, 1)
        else:
            self.grid.setColumnStretch(1, 0)
            self.grid.addWidget(self.mark, 0, 0)
            self.grid.addWidget(self.title_label, 1, 0)
            self.grid.addWidget(self.detail, 2, 0)


class WelcomePanel(QWidget):
    def __init__(self, icon_factory, suggest):
        super().__init__()
        self.outer = outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 16, 0, 16)
        outer.setSpacing(14)
        outer.addStretch(1)
        hero = QFrame()
        hero.setObjectName('welcomeHero')
        self.hero_row = row = QHBoxLayout(hero)
        self.hero_labels = []
        row.setContentsMargins(22, 18, 16, 18)
        text = QVBoxLayout()
        text.setSpacing(7)
        for value, name in [
            ('AGREGAT AI', 'eyebrow'),
            ('Чем займёмся?', 'hero'),
            ('Выбери задачу или опиши свою в поле ниже.', 'heroDetail'),
        ]:
            label = QLabel(value)
            label.setObjectName(name)
            label.setWordWrap(True)
            text.addWidget(label)
            self.hero_labels.append(label)
        row.addLayout(text, 1)
        self.artwork = LayerArtwork()
        row.addWidget(self.artwork)
        outer.addWidget(hero)
        caption = QLabel('БЫСТРЫЙ СТАРТ')
        caption.setObjectName('section')
        outer.addWidget(caption)
        self.cards_layout = cards = QHBoxLayout()
        self.cards = []
        self.compact = None
        cards.setSpacing(10)
        for title, detail, glyph, prompt in [
            (
                'Разобрать проект',
                'Структура и логика кода',
                'code',
                'Объясни структуру проекта и основные части кода.',
            ),
            (
                'Найти ошибки',
                'Проверка и исправления',
                'shield',
                'Проверь проект на ошибки и предложи исправления.',
            ),
            (
                'Написать тесты',
                'Проверка функций',
                'spark',
                'Добавь тесты для основных функций проекта.',
            ),
        ]:
            card = SuggestionCard(title, detail, glyph, icon_factory)
            card.clicked.connect(lambda checked=False, p=prompt: suggest(p))
            self.cards.append(card)
            cards.addWidget(card, 1)
        outer.addLayout(cards)
        outer.addStretch(1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, 'cards'):
            return
        compact = event.size().width() < 650
        self.artwork.setVisible(not compact)
        if self.compact == compact:
            return
        self.compact = compact
        self.hero_labels[0].setVisible(not compact)
        self.hero_labels[2].setVisible(not compact)
        self.hero_row.setContentsMargins(
            14, 8, 14, 8
        ) if compact else self.hero_row.setContentsMargins(22, 18, 16, 18)
        self.outer.setSpacing(8 if compact else 14)
        self.outer.setContentsMargins(0, 8 if compact else 16, 0, 8 if compact else 16)
        from PySide6.QtWidgets import QBoxLayout

        self.cards_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if compact else QBoxLayout.Direction.LeftToRight
        )
        for card in self.cards:
            card.set_compact(compact)
