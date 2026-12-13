"""College Management System (CMS) desktop application shell."""

import sys
import threading

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from db import check_connection

MODULES = (
    {
        "key": "timetable",
        "title": "Time Table Generator",
        "category": "SCHEDULING",
        "description": (
            "Organize weekly class timetables, faculty allocations, and room "
            "slots into conflict-free academic schedules."
        ),
        "highlights": ("Weekly Grids", "Faculty Slots", "Room Sync"),
        "cta": "Open Generator",
        "accent": "#4F46E5",
        "accent_hover": "#4338CA",
        "btn_bg": "#4F46E5",
        "btn_hover": "#4338CA",
        "pill_fg": "#3730A3",
        "pill_border": "#C7D2FE",
        "tint": "#E8ECFA",
        "hover_bg": "#FCFDFE",
        "icon": "calendar",
    },
    {
        "key": "question_paper",
        "title": "Exam Paper Generator",
        "category": "EXAMINATIONS",
        "description": (
            "Design structured exam papers with balanced difficulty, section "
            "blueprints, and customizable mark distributions."
        ),
        "highlights": ("Blueprints", "Mark Splits", "Paper Sets"),
        "cta": "Open Generator",
        "accent": "#0D9488",
        "accent_hover": "#0F766E",
        "btn_bg": "#0D9488",
        "btn_hover": "#0F766E",
        "pill_fg": "#115E59",
        "pill_border": "#A7E3DC",
        "tint": "#E2F3F0",
        "hover_bg": "#FBFDFF",
        "icon": "document",
    },
)

MODULE_BY_KEY = {module["key"]: module for module in MODULES}

APP_STYLESHEET = """
QMainWindow, #AppStage {
    background: qlineargradient(
        x1: 0, y1: 0, x2: 0, y2: 1,
        stop: 0 #ECEFF5,
        stop: 1 #E4E9F2
    );
}
#TopBar {
    background-color: #F4F6FA;
    border-bottom: 1px solid #D8E0EC;
}
#BrandTitle {
    color: #1E293B;
    font-size: 15px;
    font-weight: 700;
}
#BrandSubtitle {
    color: #64748B;
    font-size: 12px;
}
#EyebrowPill {
    background-color: #E2E7F7;
    color: #3730A3;
    border: 1px solid #C7D2FE;
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.6px;
}
#HeroTitle {
    color: #1E293B;
    font-size: 28px;
    font-weight: 700;
}
#HeroSubtitle {
    color: #526075;
    font-size: 14px;
}
#BackButton {
    background-color: #F5F7FB;
    color: #1E293B;
    border: 1px solid #CBD5E1;
    border-radius: 10px;
    padding: 8px 16px;
    font-size: 13px;
    font-weight: 600;
}
#BackButton:hover {
    background-color: #EAEFF7;
    border-color: #94A3B8;
}
#PlaceholderPanel {
    background-color: #F7F9FC;
    border: 1px solid #D6DFEC;
    border-radius: 20px;
}
#SectionTitle {
    color: #64748B;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.7px;
}
QScrollArea#DashboardScroll, #DashboardViewport {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 6px 2px 6px 0;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    border-radius: 4px;
    min-height: 32px;
}
QScrollBar::handle:vertical:hover {
    background: #94A3B8;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
#DbStatusBar {
    background-color: #F4F6FA;
    border-top: 1px solid #D8E0EC;
}
#DbRetryButton {
    background-color: transparent;
    color: #4F46E5;
    border: none;
    font-size: 12px;
    font-weight: 600;
    padding: 2px 6px;
}
#DbRetryButton:hover {
    color: #3730A3;
    text-decoration: underline;
}
"""


def make_shadow(blur: int = 26, y_offset: int = 6, alpha: int = 20) -> QGraphicsDropShadowEffect:
    """Create a soft elevation shadow for paled light card surfaces."""
    shadow = QGraphicsDropShadowEffect()
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, y_offset)
    shadow.setColor(QColor(15, 23, 42, alpha))
    return shadow


class VectorIcon(QWidget):
    """Crisp anti-aliased vector badge for brand and module cards."""

    def __init__(self, kind: str, accent: str, tint: str, size: int = 52) -> None:
        super().__init__()
        self.kind = kind
        self.accent = QColor(accent)
        self.tint = QColor(tint)
        self.setFixedSize(size, size)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = QRectF(0, 0, self.width(), self.height())
        if self.kind == "brand":
            grad = QLinearGradient(0, 0, self.width(), self.height())
            grad.setColorAt(0.0, QColor("#6366F1"))
            grad.setColorAt(1.0, QColor("#4F46E5"))
            painter.setBrush(grad)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(rect, 11, 11)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "C")
            return

        painter.setBrush(self.tint)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, 14, 14)

        cx = self.width() / 2
        cy = self.height() / 2
        pen = QPen(self.accent, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self.kind == "calendar":
            painter.drawRoundedRect(QRectF(cx - 11, cy - 9, 22, 20), 4, 4)
            painter.drawLine(QPointF(cx - 11, cy - 2), QPointF(cx + 11, cy - 2))
            painter.drawLine(QPointF(cx - 5, cy - 12), QPointF(cx - 5, cy - 7))
            painter.drawLine(QPointF(cx + 5, cy - 12), QPointF(cx + 5, cy - 7))
            thin = QPen(self.accent, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(thin)
            painter.drawLine(QPointF(cx - 3.5, cy - 2), QPointF(cx - 3.5, cy + 11))
            painter.drawLine(QPointF(cx + 3.5, cy - 2), QPointF(cx + 3.5, cy + 11))
            painter.drawLine(QPointF(cx - 11, cy + 4.5), QPointF(cx + 11, cy + 4.5))
        else:
            painter.drawRoundedRect(QRectF(cx - 9, cy - 12, 18, 24), 3.5, 3.5)
            painter.drawLine(QPointF(cx - 5, cy - 5), QPointF(cx + 5, cy - 5))
            painter.drawLine(QPointF(cx - 5, cy), QPointF(cx + 5, cy))
            painter.drawLine(QPointF(cx - 5, cy + 5), QPointF(cx + 2, cy + 5))


class ModuleCard(QFrame):
    """Interactive card widget representing one generator module."""

    clicked = Signal(str)

    def __init__(self, module: dict) -> None:
        super().__init__()
        self.module = module
        self.setObjectName("ModuleCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setGraphicsEffect(make_shadow(blur=24, y_offset=6, alpha=18))
        self.installEventFilter(self)

        self._apply_card_style(hovered=False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 24)
        layout.setSpacing(0)

        top_row = QHBoxLayout()
        top_row.setSpacing(12)
        top_row.addWidget(VectorIcon(module["icon"], module["accent"], module["tint"], size=52))
        top_row.addStretch(1)

        cat_pill = QLabel(module["category"])
        cat_pill.setStyleSheet(
            f"background-color: {module['tint']};"
            f"color: {module['pill_fg']};"
            f"border: 1px solid {module['pill_border']};"
            "border-radius: 11px;"
            "padding: 5px 11px;"
            "font-size: 10px;"
            "font-weight: 700;"
            "letter-spacing: 0.5px;"
        )
        top_row.addWidget(cat_pill, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top_row)

        layout.addSpacing(22)

        title = QLabel(module["title"])
        title.setStyleSheet("color: #1E293B; font-size: 21px; font-weight: 700;")
        layout.addWidget(title)

        layout.addSpacing(8)

        desc = QLabel(module["description"])
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #526075; font-size: 13px; line-height: 1.45;")
        desc.setMinimumHeight(44)
        layout.addWidget(desc)

        layout.addSpacing(18)

        chips_row = QHBoxLayout()
        chips_row.setSpacing(8)
        for tag in module["highlights"]:
            chip = QLabel(tag)
            chip.setStyleSheet(
                "background-color: #EDF1F7;"
                "color: #334155;"
                "border: 1px solid #D8E0EC;"
                "border-radius: 8px;"
                "padding: 4px 10px;"
                "font-size: 11px;"
                "font-weight: 600;"
            )
            chips_row.addWidget(chip)
        chips_row.addStretch(1)
        layout.addLayout(chips_row)

        layout.addSpacing(22)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #E2E8F0;")
        layout.addWidget(divider)

        layout.addSpacing(18)

        footer = QHBoxLayout()
        status = QLabel("Module ready")
        status.setStyleSheet("color: #64748B; font-size: 12px; font-weight: 500;")
        footer.addWidget(status)
        footer.addStretch(1)

        cta = QPushButton(f"{module['cta']}  \u2192")
        cta.setCursor(Qt.CursorShape.PointingHandCursor)
        cta.setStyleSheet(
            f"QPushButton {{"
            f"  background-color: {module['btn_bg']};"
            f"  color: #FFFFFF;"
            f"  border: none;"
            f"  border-radius: 10px;"
            f"  padding: 10px 18px;"
            f"  font-size: 13px;"
            f"  font-weight: 600;"
            f"}}"
            f"QPushButton:hover {{"
            f"  background-color: {module['btn_hover']};"
            f"}}"
        )
        cta.clicked.connect(lambda: self.clicked.emit(self.module["key"]))
        footer.addWidget(cta)
        layout.addLayout(footer)

    def _apply_card_style(self, hovered: bool) -> None:
        border = self.module["accent"] if hovered else "#D6DFEC"
        bg = self.module["hover_bg"] if hovered else "#F7F9FC"
        width = 2 if hovered else 1
        self.setStyleSheet(
            f"#ModuleCard {{"
            f"  background-color: {bg};"
            f"  border: {width}px solid {border};"
            f"  border-radius: 20px;"
            f"}}"
        )

    def eventFilter(self, watched, event) -> bool:
        if watched is self:
            if event.type() == QEvent.Type.Enter:
                self._apply_card_style(hovered=True)
                self.setGraphicsEffect(make_shadow(blur=32, y_offset=10, alpha=28))
            elif event.type() == QEvent.Type.Leave:
                self._apply_card_style(hovered=False)
                self.setGraphicsEffect(make_shadow(blur=24, y_offset=6, alpha=18))
            elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self.clicked.emit(self.module["key"])
        return super().eventFilter(watched, event)


class CMSApp(QMainWindow):
    """Main desktop window opening directly onto the module cards dashboard."""

    _db_status_ready = Signal(bool, str)

    def __init__(self, db_checker=check_connection) -> None:
        super().__init__()
        self.setWindowTitle("College Management System")
        self.resize(1060, 680)
        self.setMinimumSize(560, 520)
        self.setStyleSheet(APP_STYLESHEET)
        self._center_on_screen()

        self.active_view = ""
        self.cards: list[ModuleCard] = []
        self._page_indices: dict[str, int] = {}
        self._grid_cols = 0
        self._db_checker = db_checker
        self._db_checking = False
        self._db_status_ready.connect(self._on_db_status)

        root = QWidget()
        root.setObjectName("AppStage")
        self.setCentralWidget(root)

        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_topbar())

        self.stack = QStackedWidget()
        root_layout.addWidget(self.stack, 1)

        root_layout.addWidget(self._build_db_statusbar())

        self._page_indices["dashboard"] = self.stack.addWidget(self._build_dashboard_page())
        for module in MODULES:
            self._page_indices[module["key"]] = self.stack.addWidget(self._build_module_page(module))

        self.show_dashboard()
        self.refresh_db_status()

    def _center_on_screen(self) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        frame = self.frameGeometry()
        frame.moveCenter(geo.center())
        self.move(frame.topLeft())

    def _build_topbar(self) -> QFrame:
        topbar = QFrame()
        topbar.setObjectName("TopBar")
        layout = QHBoxLayout(topbar)
        layout.setContentsMargins(36, 14, 36, 14)

        layout.addWidget(VectorIcon("brand", "#4F46E5", "#E8ECFA", size=38))
        layout.addSpacing(12)

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        brand_title = QLabel("College Management System")
        brand_title.setObjectName("BrandTitle")
        brand_subtitle = QLabel("Academic Operations Suite")
        brand_subtitle.setObjectName("BrandSubtitle")
        brand_col.addWidget(brand_title)
        brand_col.addWidget(brand_subtitle)
        layout.addLayout(brand_col)

        layout.addStretch(1)
        return topbar

    def _build_db_statusbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("DbStatusBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(36, 8, 36, 8)

        self.db_dot = QLabel("\u25cf")
        self.db_dot.setStyleSheet("color: #94A3B8; font-size: 10px;")
        layout.addWidget(self.db_dot)
        layout.addSpacing(8)

        self.db_status_label = QLabel("PostgreSQL: Checking...")
        self.db_status_label.setStyleSheet("color: #64748B; font-size: 12px;")
        layout.addWidget(self.db_status_label, 1)

        self.db_retry_btn = QPushButton("Reconnect")
        self.db_retry_btn.setObjectName("DbRetryButton")
        self.db_retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.db_retry_btn.clicked.connect(self.refresh_db_status)
        layout.addWidget(self.db_retry_btn)
        return bar

    def refresh_db_status(self) -> None:
        """Check PostgreSQL connectivity off the UI thread."""
        if self._db_checking:
            return
        self._db_checking = True
        self.db_dot.setStyleSheet("color: #94A3B8; font-size: 10px;")
        self.db_status_label.setText("PostgreSQL: Checking...")
        self.db_retry_btn.setEnabled(False)

        def _worker() -> None:
            ok, message = self._db_checker()
            self._db_status_ready.emit(ok, message)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_db_status(self, ok: bool, message: str) -> None:
        self._db_checking = False
        self.db_retry_btn.setEnabled(True)
        dot_color = "#10B981" if ok else "#D97706"
        text_color = "#334155" if ok else "#64748B"
        self.db_dot.setStyleSheet(f"color: {dot_color}; font-size: 10px;")
        self.db_status_label.setStyleSheet(f"color: {text_color}; font-size: 12px;")
        self.db_status_label.setText(f"PostgreSQL: {message}")

    def _build_dashboard_page(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setObjectName("DashboardScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        viewport_container = QWidget()
        viewport_container.setObjectName("DashboardViewport")
        outer = QVBoxLayout(viewport_container)
        outer.setContentsMargins(48, 36, 48, 44)
        outer.setSpacing(0)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        content = QWidget()
        content.setMaximumWidth(1080)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        eyebrow = QLabel("ACADEMIC DASHBOARD")
        eyebrow.setObjectName("EyebrowPill")
        content_layout.addWidget(eyebrow, alignment=Qt.AlignmentFlag.AlignLeft)
        content_layout.addSpacing(12)

        hero_title = QLabel("Choose a workspace to begin")
        hero_title.setObjectName("HeroTitle")
        content_layout.addWidget(hero_title)
        content_layout.addSpacing(6)

        hero_sub = QLabel(
            "Select a module below to open its workspace."
        )
        hero_sub.setObjectName("HeroSubtitle")
        content_layout.addWidget(hero_sub)
        content_layout.addSpacing(26)

        section_row = QHBoxLayout()
        section_title = QLabel("WORKSPACE MODULES")
        section_title.setObjectName("SectionTitle")
        section_row.addWidget(section_title)
        section_row.addStretch(1)
        content_layout.addLayout(section_row)
        content_layout.addSpacing(12)

        self._cards_grid = QGridLayout()
        self._cards_grid.setSpacing(22)
        for module in MODULES:
            card = ModuleCard(module)
            card.clicked.connect(self.open_module)
            self.cards.append(card)

        self._reflow_cards(self.width())
        content_layout.addLayout(self._cards_grid)
        outer.addWidget(content)
        outer.addStretch(1)

        scroll.setWidget(viewport_container)
        return scroll

    def _reflow_cards(self, width: int) -> None:
        if width < 760:
            cols = 1
        elif len(self.cards) >= 3 and width >= 1060:
            cols = 3
        else:
            cols = 2

        if cols == self._grid_cols:
            return
        self._grid_cols = cols

        while self._cards_grid.count():
            self._cards_grid.takeAt(0)
        for col in range(3):
            self._cards_grid.setColumnStretch(col, 0)

        for idx, card in enumerate(self.cards):
            self._cards_grid.addWidget(card, idx // cols, idx % cols)
        for col in range(cols):
            self._cards_grid.setColumnStretch(col, 1)

    def _build_module_page(self, module: dict) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(48, 34, 48, 44)
        outer.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        content = QWidget()
        content.setMaximumWidth(980)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(22)

        back_btn = QPushButton("\u2190  Back to Dashboard")
        back_btn.setObjectName("BackButton")
        back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        back_btn.clicked.connect(self.show_dashboard)
        layout.addWidget(back_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        panel = QFrame()
        panel.setObjectName("PlaceholderPanel")
        panel.setGraphicsEffect(make_shadow(blur=24, y_offset=6, alpha=18))
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(36, 34, 36, 34)
        panel_layout.setSpacing(0)

        top = QHBoxLayout()
        top.addWidget(VectorIcon(module["icon"], module["accent"], module["tint"], size=52))
        top.addSpacing(14)

        badge = QLabel(f"{module['category']}  \u2022  NOT IMPLEMENTED YET")
        badge.setStyleSheet(
            f"background-color: {module['tint']};"
            f"color: {module['pill_fg']};"
            f"border: 1px solid {module['pill_border']};"
            "border-radius: 11px;"
            "padding: 5px 12px;"
            "font-size: 11px;"
            "font-weight: 700;"
        )
        top.addWidget(badge, alignment=Qt.AlignmentFlag.AlignVCenter)
        top.addStretch(1)
        panel_layout.addLayout(top)

        panel_layout.addSpacing(22)

        title = QLabel(module["title"])
        title.setStyleSheet("color: #1E293B; font-size: 24px; font-weight: 700;")
        panel_layout.addWidget(title)

        panel_layout.addSpacing(8)

        desc = QLabel(module["description"])
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #526075; font-size: 14px;")
        panel_layout.addWidget(desc)

        panel_layout.addSpacing(28)

        return_btn = QPushButton("Return to Dashboard")
        return_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return_btn.setStyleSheet(
            f"QPushButton {{"
            f"  background-color: {module['btn_bg']};"
            f"  color: #FFFFFF;"
            f"  border: none;"
            f"  border-radius: 10px;"
            f"  padding: 10px 20px;"
            f"  font-size: 13px;"
            f"  font-weight: 600;"
            f"}}"
            f"QPushButton:hover {{"
            f"  background-color: {module['btn_hover']};"
            f"}}"
        )
        return_btn.clicked.connect(self.show_dashboard)
        panel_layout.addWidget(return_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(panel)
        outer.addWidget(content)
        outer.addStretch(1)
        return page

    def show_dashboard(self) -> None:
        """Display the dashboard cards view."""
        self.active_view = "dashboard"
        self.stack.setCurrentIndex(self._page_indices["dashboard"])

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow_cards(event.size().width())

    def open_module(self, key: str) -> None:
        """Open a module placeholder view until feature logic is added."""
        if key not in MODULE_BY_KEY:
            raise ValueError(f"Unknown module key: {key}")
        self.active_view = key
        self.stack.setCurrentIndex(self._page_indices[key])

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.active_view != "dashboard":
            self.show_dashboard()
            return
        super().keyPressEvent(event)


def main() -> None:
    app = QApplication(sys.argv)
    app.setFont(QFont("Segoe UI", 10))
    window = CMSApp()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
