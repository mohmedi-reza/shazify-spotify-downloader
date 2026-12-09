"""Hand-built widgets for the main window: the preview panel and what it shares with the card.

Everything here paints itself or is placed by a layout, so the window draws the
same on macOS, Windows and Linux, in a light or a dark OS theme. Type is sized
in pixels: a Qt point is one pixel on macOS and a third more elsewhere, which is
how one fixed-size window ends up with different text sizes per platform.
"""

from __future__ import annotations

import html
import math
import sys

from PyQt6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# Web glass UI — system UI font (ships with the OS; no missing-Inter warning).
FONT_FAMILY = (
    ".AppleSystemUIFont"
    if sys.platform == "darwin"
    else ("Segoe UI" if sys.platform == "win32" else "sans-serif")
)
WHITE = QColor(247, 247, 247)
BLACK = QColor(8, 8, 8)
GREEN = QColor(245, 245, 245)  # progress fill (monochrome)
VIOLET = QColor(18, 18, 18)
DEEP_VIOLET = QColor(0, 0, 0)

# —— Design system (glass shell) ——
# Radius nest: glass panels → controls/nav → rows → chips/covers.
BG_PAGE = "#070707"
BG_CONTENT = "qlineargradient(x1:0,y1:0,x2:0.35,y2:1, stop:0 #060606, stop:1 #101010)"
BG_GLASS = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #171717, stop:0.63 #0d0d0d, stop:1 #171717)"
BG_SIDEBAR = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #121212, stop:0.57 #090909, stop:1 #171717)"
BG_PLAYER = "qlineargradient(x1:0,y1:0,x2:1,y2:0.4, stop:0 #212121, stop:0.29 #101010, stop:1 #151515)"
BG_SEARCH = "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #111111, stop:0.77 #121212, stop:1 #1a1a1a)"
BG_MENU = "#1A1A1A"
# Qt QSS is #AARRGGBB — never CSS #RRGGBBAA (that made #ffffff29 paint yellow).
# Borders kept nearly invisible — separation comes from fill, not outlines.
BORDER_GLASS = "rgba(255,255,255,0.00)"
BORDER_SOFT = "rgba(255,255,255,0.00)"
BORDER_HAIR = "rgba(255,255,255,0.00)"
TEXT_PRIMARY = "#f7f7f7"
TEXT_SECONDARY = "#bcbcbc"
TEXT_MUTED = "#a7a7a7"
TEXT_INVERSE = "#0a0a0a"
SILVER_CTA = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #f7f7f7, stop:1 #aaaaaa)"
RADIUS_GLASS = 28
RADIUS_CONTROL = 18
RADIUS_NAV = 18
RADIUS_ROW = 16
RADIUS_CHIP = 12
RADIUS_COVER = 12
RADIUS_COVER_LG = 16
RADIUS_MENU = 12
# Layout rhythm — 4pt base; everything snaps to this scale.
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 12
SPACE_LG = 16
SPACE_XL = 20
SPACE_2XL = 24
SPACE_3XL = 32
INSET_CONTENT = 20
INSET_SHELL = 8
GAP_SHELL = 12
LIST_GAP = 8
ROW_PAD_X = 12
ROW_PAD_Y = 8

# Shared status color map (banner + preview).
STATUS_COLORS = {
    "idle": "rgba(255,255,255,0.40)",
    "info": "rgba(255,255,255,0.55)",
    "working": "rgba(255,255,255,0.88)",
    "success": "rgba(255,255,255,0.80)",
    "error": "rgba(255,210,210,0.88)",
}

GLASS_PANEL_QSS = (
    "border:none;"
    f"background:{BG_GLASS};"
    f"border-radius:{RADIUS_GLASS}px;"
)

SEARCH_BAR_QSS = (
    f"QFrame#searchBar{{"
    f"background:{BG_SEARCH};"
    "border:none;"
    f"border-radius:{RADIUS_GLASS}px;"
    f"}}"
)
# Kept for tests / legacy hosts — prefer PaintedPillButton (macOS ignores QSS radius).
ADD_BTN_QSS = (
    "QPushButton#AddBtn{"
    f"background:transparent;color:{TEXT_INVERSE};border:none;"
    f"border-radius:{RADIUS_CONTROL}px;font-weight:650;padding:0 18px;"
    "}"
)
SOFT_BTN_QSS = (
    "QPushButton{"
    "background:transparent;color:#efefef;"
    "border:none;"
    f"border-radius:{RADIUS_CONTROL}px;padding:0 16px;"
    "}"
)
SILVER_BTN_QSS = (
    "QPushButton{"
    f"background:transparent;color:{TEXT_INVERSE};border:none;"
    f"border-radius:{RADIUS_CONTROL}px;padding:0 20px;"
    "}"
)
MENU_QSS = (
    f"QMenu{{background:{BG_MENU};color:{TEXT_PRIMARY};"
    "border:none;outline:none;"
    f"border-radius:{RADIUS_MENU}px;padding:6px;}}"
    "QMenu::item{"
    "padding:9px 16px 9px 12px;"
    f"border-radius:{RADIUS_CHIP // 2}px;"
    "icon-size:16px;"
    "}"
    "QMenu::item:selected{background:rgba(255,255,255,0.10);}"
    "QMenu::item:disabled{color:rgba(255,255,255,0.28);}"
    "QMenu::separator{height:1px;background:rgba(255,255,255,0.06);margin:5px 10px;}"
    "QMenu::indicator{width:14px;height:14px;margin-left:4px;}"
    "QMenu::right-arrow{width:12px;height:12px;}"
)


def lucide_icon(kind: str, size: int = 16) -> QIcon:
    """Rasterize a Lucide stroke glyph into a menu/toolbar icon."""
    glyph = max(14, int(size))
    box = glyph + 8
    btn = LucideIconButton(kind, size=box, icon=glyph)
    btn.setStyleSheet("QPushButton{background:transparent;border:none;}")
    btn.resize(box, box)
    img = QImage(
        box * 2,
        box * 2,
        QImage.Format.Format_ARGB32_Premultiplied,
    )
    img.fill(Qt.GlobalColor.transparent)
    img.setDevicePixelRatio(2.0)
    painter = QPainter(img)
    btn.render(painter)
    painter.end()
    return QIcon(QPixmap.fromImage(img))


def make_app_menu(parent: QWidget | None = None) -> QMenu:
    """Borderless dark popup menu (non-native chrome on macOS)."""
    menu = QMenu(parent)
    menu.setStyleSheet(MENU_QSS)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    menu.setWindowFlags(
        Qt.WindowType.Popup
        | Qt.WindowType.FramelessWindowHint
        | Qt.WindowType.NoDropShadowWindowHint
    )
    return menu


def popup_menu(
    menu: QMenu,
    global_pos: QPoint,
    *,
    host: QWidget | None = None,
) -> None:
    """Show a menu clamped inside the host window (else the screen)."""
    menu.adjustSize()
    hint = menu.sizeHint()
    w = max(hint.width(), menu.width(), 1)
    h = max(hint.height(), menu.height(), 1)
    x, y = int(global_pos.x()), int(global_pos.y())

    bounds: QRect | None = None
    anchor = host.window() if host is not None else None
    if anchor is not None and anchor.isVisible():
        top_left = anchor.mapToGlobal(QPoint(0, 0))
        bounds = QRect(top_left, anchor.size())
    if bounds is None or bounds.width() < 40 or bounds.height() < 40:
        screen = QGuiApplication.screenAt(global_pos) or QGuiApplication.primaryScreen()
        bounds = screen.availableGeometry() if screen is not None else QRect(x, y, w, h)

    pad = 8
    max_x = bounds.right() - w - pad
    max_y = bounds.bottom() - h - pad
    x = max(bounds.left() + pad, min(x, max_x))
    y = max(bounds.top() + pad, min(y, max_y))
    menu.exec(QPoint(x, y))


AUTHOR_URL = "https://github.com/mohmedi-reza"

# Official Shazam mark (viewBox 0 0 24 24). Circle with S cutouts via evenodd.
_SHAZAM_PATH = (
    "m12.001 0c-6.627 0-12 5.373-12 12s5.373 12 12 12 12-5.373 12-12c0-6.627"
    "-5.373-12-12-12zm-2.128 16.736c-.016 0-.035 0-.054 0-1.34 0-2.567-.484"
    "-3.515-1.288l.008.007c-1.158-.985-1.92-2.406-2.028-4.006l-.001-.018c-.007"
    "-.101-.01-.22-.01-.339 0-1.439.55-2.749 1.45-3.732l-.004.004c1.142-1.264"
    " 3.189-3.225 3.275-3.309.247-.226.577-.365.94-.365.769 0 1.393.624 1.393"
    " 1.393 0 .386-.157.735-.411.988-.021.02-2.061 1.976-3.137 3.164-.449.489"
    "-.724 1.144-.724 1.864 0 .057.002.115.005.171v-.008c.064.841.464 1.577"
    " 1.065 2.082l.005.004c.477.376 1.087.603 1.75.603.687 0 1.317-.244 1.808"
    "-.65l-.005.004c.619-.559 1.372-1.377 1.38-1.386.254-.265.611-.429 1.006"
    "-.429.769 0 1.393.624 1.393 1.393 0 .355-.133.679-.352.925l.001-.001c"
    "-.035.035-.852.924-1.572 1.572-.961.843-2.228 1.357-3.615 1.357-.018 0"
    "-.036 0-.054 0zm8.41-.1c-1.143 1.262-3.189 3.225-3.276 3.309-.247.226"
    "-.577.365-.94.365-.769 0-1.393-.624-1.393-1.393 0-.386.157-.735.411"
    "-.988.021-.02 2.063-1.977 3.137-3.166.449-.489.724-1.144.724-1.863 0"
    "-.058-.002-.115-.005-.172v.008c-.063-.84-.464-1.576-1.065-2.08l-.005"
    "-.004c-.477-.376-1.086-.604-1.749-.604-.687 0-1.317.245-1.808.651l.005"
    "-.004c-.621.556-1.373 1.376-1.38 1.384-.255.276-.619.449-1.024.449-.769"
    " 0-1.392-.623-1.392-1.392 0-.364.14-.696.369-.944l-.001.001c.034-.037"
    ".85-.926 1.571-1.573.976-.843 2.258-1.356 3.659-1.356 1.359 0 2.606.483"
    " 3.577 1.287l-.009-.008c1.158.985 1.919 2.407 2.027 4.007l.001.018c.007"
    ".102.011.222.011.342 0 1.438-.549 2.747-1.448 3.73l.004-.004z"
)


def _shazam_svg_bytes(fill: str) -> bytes:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path fill="{fill}" fill-rule="evenodd" d="{_SHAZAM_PATH}"/></svg>'
    ).encode("utf-8")


def shazify_mark_image(
    size: int,
    *,
    ink: QColor | None = None,
    tile: bool = True,
) -> QImage:
    """Official Shazam SVG mark — exact path the user provided."""
    from PyQt6.QtCore import QByteArray, QRectF
    from PyQt6.QtSvg import QSvgRenderer

    size = max(16, int(size))
    ink = QColor(ink) if ink is not None else (QColor(0, 0, 0) if tile else WHITE)
    fill = f"#{ink.red():02x}{ink.green():02x}{ink.blue():02x}"
    renderer = QSvgRenderer(QByteArray(_shazam_svg_bytes(fill)))
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    # Tiny inset so edges aren't clipped when scaled into the square.
    pad = max(0.5, size * 0.02)
    renderer.render(painter, QRectF(pad, pad, size - 2 * pad, size - 2 * pad))
    painter.end()
    return image


def shazify_mark_pixmap(
    size: int,
    *,
    ink: QColor | None = None,
    tile: bool = True,
    dpr: float = 2.0,
) -> QPixmap:
    """Hi-DPI pixmap — call only after a QGuiApplication exists."""
    dpr = max(1.0, float(dpr))
    img = shazify_mark_image(int(round(size * dpr)), ink=ink, tile=tile)
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


def ui_font(pixel_size: int, bold: bool = False, mono: bool = False) -> QFont:
    family = "SF Mono" if mono else FONT_FAMILY
    font = QFont(family)
    if not mono:
        font.setFamilies(
            [
                FONT_FAMILY,
                ".AppleSystemUIFont",
                "Helvetica Neue",
                "Segoe UI",
                "Arial",
            ]
        )
    else:
        font.setFamilies(["SF Mono", "Menlo", "Consolas", "monospace"])
    font.setPixelSize(pixel_size)
    font.setBold(bold)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    return font


def plain_tooltip(text: str) -> str:
    """Tooltip text shown as typed: a tooltip has no plain-text mode, so markup is escaped."""
    return f"<span>{html.escape(text)}</span>" if Qt.mightBeRichText(text) else text


def release_year(release_date: str) -> str:
    """The year of a "2020-03-20", "2020-03" or "2020" date; "" for anything else."""
    year = (release_date or "").strip()[:4]
    return year if len(year) == 4 and year.isascii() and year.isdigit() else ""


class ElidedLabel(QLabel):
    """One line of plain text that ends in an ellipsis instead of clipping or wrapping.

    text() stays the full string, which is what a screen reader gets; the full
    string is also the tooltip whenever it does not fit.
    """

    def __init__(self, font: QFont, parent: QWidget | None = None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(font)
        # the text never sets the width; the layout does
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        # room for scripts whose fallback font stands taller than the latin face
        return QSize(0, self.fontMetrics().height() + 6)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def setText(self, text: str) -> None:
        super().setText(text)
        self._sync_tooltip()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_tooltip()

    def is_elided(self) -> bool:
        return self.fontMetrics().horizontalAdvance(self.text()) > self.width()

    def _sync_tooltip(self) -> None:
        self.setToolTip(plain_tooltip(self.text()) if self.is_elided() else "")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        shown = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, self.width()
        )
        flags = int(self.alignment()) or int(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        painter.drawText(self.rect(), flags, shown)


class ProgressLine(QProgressBar):
    """Hairline progress — quiet until something is moving."""

    THICKNESS = 3

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setTextVisible(False)
        self.setRange(0, 100)
        self.setValue(0)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(
            "QProgressBar{background:transparent;border:none;}"
            "QProgressBar::chunk{background:transparent;border:none;}"
        )

    def sizeHint(self) -> QSize:
        return QSize(120, self.THICKNESS)

    def minimumSizeHint(self) -> QSize:
        return QSize(self.THICKNESS, self.THICKNESS)

    def paintEvent(self, _event) -> None:
        # Idle: paint nothing — the old empty track read as a stray white hairline.
        span = self.maximum() - self.minimum()
        done = (self.value() - self.minimum()) / span if span > 0 else 0.0
        if done <= 0:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        track = QRectF(self.rect())
        radius = track.height() / 2
        painter.setBrush(QColor(255, 255, 255, 22))
        painter.drawRoundedRect(track, radius, radius)
        fill = QRectF(track)
        fill.setWidth(max(track.height(), track.width() * min(done, 1.0)))
        painter.setBrush(GREEN)
        painter.drawRoundedRect(fill, radius, radius)


class PaintedPillButton(QPushButton):
    """Rounded text CTA painted by hand — macOS QSS border-radius on QPushButton is ignored."""

    KIND_SOFT = "soft"
    KIND_SILVER = "silver"

    def __init__(
        self,
        text: str = "",
        parent: QWidget | None = None,
        *,
        kind: str = KIND_SOFT,
        radius: int | None = None,
        height: int = 36,
    ):
        super().__init__(text, parent)
        self._kind = kind if kind in (self.KIND_SOFT, self.KIND_SILVER) else self.KIND_SOFT
        self._radius = int(radius if radius is not None else RADIUS_CONTROL)
        self._pad_x = 18
        self.setFixedHeight(int(height))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.setStyleSheet("QPushButton{background:transparent;border:none;}")
        self._sync_width()

    def _sync_width(self) -> None:
        hint = self.sizeHint()
        self.setMinimumWidth(hint.width())

    def setText(self, text: str) -> None:  # noqa: N802 — Qt API
        super().setText(text)
        self._sync_width()

    def sizeHint(self) -> QSize:
        fm = self.fontMetrics()
        text_w = fm.horizontalAdvance(self.text() or "")
        w = text_w + self._pad_x * 2
        h = self.height() if self.height() > 0 else 36
        # Never collapse to a circle — keep pill proportions for short labels.
        w = max(w, h + self._pad_x)
        return QSize(int(w), int(h))

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = float(self._radius)
        enabled = self.isEnabled()
        hover = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        painter.setPen(Qt.PenStyle.NoPen)
        if self._kind == self.KIND_SILVER:
            if not enabled:
                painter.setBrush(QColor(255, 255, 255, 28))
            elif pressed:
                painter.setBrush(QColor(232, 232, 232))
            elif hover:
                painter.setBrush(QColor(255, 255, 255))
            else:
                grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
                grad.setColorAt(0.0, QColor(247, 247, 247))
                grad.setColorAt(1.0, QColor(170, 170, 170))
                painter.setBrush(grad)
            painter.drawRoundedRect(rect, r, r)
            painter.setPen(QColor(10, 10, 10) if enabled else QColor(255, 255, 255, 90))
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            if not enabled:
                painter.setBrush(QColor(255, 255, 255, 8))
            elif pressed:
                painter.setBrush(QColor(60, 60, 60))
            elif hover:
                painter.setBrush(QColor(51, 51, 51))
            else:
                painter.setBrush(QColor(34, 34, 34))
            painter.drawRoundedRect(rect, r, r)
            painter.setPen(QColor(239, 239, 239) if enabled else QColor(102, 102, 102))
        painter.setFont(self.font())
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), self.text())


class DownloadButton(QPushButton):
    """Download CTA that becomes a shaped progress bar while a run is active — no percent text."""

    HEIGHT = 46
    RADIUS = RADIUS_CONTROL

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Download", parent)
        self.setObjectName("DownloadBtn")
        self.setFixedHeight(self.HEIGHT)
        self.setFont(ui_font(14, bold=True))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        # We paint the whole control; keep Qt chrome out of the way.
        self.setStyleSheet(
            "QPushButton#DownloadBtn{background:transparent;border:none;color:transparent;}"
        )
        self._busy = False
        self._progress = 0
        self.setAccessibleName("Download")

    def set_busy(self, busy: bool) -> None:
        self._busy = bool(busy)
        if self._busy:
            self.setText("Stop")
            self.setAccessibleName("Stop download")
            self.setEnabled(True)
        else:
            self._progress = 0
            self.setText("Download")
            self.setAccessibleName("Download")
        self.update()

    def set_progress(self, value: int) -> None:
        self._progress = max(0, min(100, int(value)))
        if self._busy:
            self.update()

    def is_busy(self) -> bool:
        return self._busy

    def progress(self) -> int:
        return self._progress

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        radius = self.RADIUS
        enabled = self.isEnabled()
        hover = self.underMouse() and enabled

        if not self._busy:
            # Same silver language as PaintedPillButton / Add / Hero Play.
            painter.setPen(Qt.PenStyle.NoPen)
            if not enabled:
                painter.setBrush(QColor(255, 255, 255, 28))
            elif self.isDown():
                painter.setBrush(QColor(232, 232, 232))
            elif hover:
                painter.setBrush(QColor(255, 255, 255))
            else:
                grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
                grad.setColorAt(0.0, QColor(247, 247, 247))
                grad.setColorAt(1.0, QColor(170, 170, 170))
                painter.setBrush(grad)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setPen(QColor(10, 10, 10) if enabled else QColor(255, 255, 255, 72))
            painter.setFont(self.font())
            painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), "Download")
            return

        # Busy: soft glass track + white progress fill (shape only — no digits).
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 16 if not hover else 22))
        painter.drawRoundedRect(rect, radius, radius)

        done = self._progress / 100.0
        if done > 0:
            clip = QPainterPath()
            clip.addRoundedRect(rect, radius, radius)
            painter.setClipPath(clip)
            fill = QRectF(rect)
            fill.setWidth(max(rect.height() * 0.42, rect.width() * done))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 240))
            painter.drawRect(fill)
            painter.setClipping(False)

        # Keep Stop readable over both empty track and filled portion.
        painter.setFont(self.font())
        painter.setPen(QColor(8, 8, 8) if done >= 0.42 else QColor(255, 255, 255, 220))
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), "Stop")


class StatusBanner(QFrame):
    """One quiet status line — dot + text, no badge chrome."""

    _KINDS = STATUS_COLORS

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("statusBanner")
        self._kind = "idle"
        self._text = ""
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            "QFrame#statusBanner{background:transparent;border:none;}"
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACE_XS, 0, SPACE_XS, 0)
        layout.setSpacing(SPACE_SM)

        self._dot = QLabel()
        self._dot.setFixedSize(6, 6)
        layout.addWidget(self._dot, 0, Qt.AlignmentFlag.AlignVCenter)

        self._body = QLabel()
        self._body.setFont(ui_font(12))
        self._body.setWordWrap(True)
        self._body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self._body, 1)
        # Compatibility no-op badge for older call sites
        self._badge = QLabel("")
        self._badge.hide()
        self._apply_kind("idle")
        self.setText("Ready")

    def sizeHint(self) -> QSize:
        return QSize(280, 44)

    def minimumSizeHint(self) -> QSize:
        return QSize(160, 24)

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        self.set_status(text)

    def set_status(self, text: str, kind: str | None = None) -> None:
        self._text = (text or "").strip()
        self._apply_kind(kind or self.infer_kind(self._text))
        shown = self._text or "Ready"
        self._body.setText(shown)
        # Always keep the full message on hover — wrap shows most of it in-place.
        self.setToolTip(plain_tooltip(shown) if shown and shown != "Ready" else "")
        self.updateGeometry()

    @classmethod
    def infer_kind(cls, text: str) -> str:
        t = (text or "").lower()
        if not t:
            return "idle"
        if any(
            bit in t
            for bit in (
                "not found",
                "could not find",
                "could not",
                "failed",
                "error",
                "cannot",
                "couldn't",
                "can't",
                "invalid",
                "empty",
                "issue",
            )
        ):
            return "error"
        if any(
            bit in t
            for bit in ("complete", "successfully", "saved", "done", "finished", "added")
        ):
            return "success"
        if any(
            bit in t
            for bit in (
                "download",
                "scraping",
                "stopping",
                "queued",
                "live",
                "matching",
                "searching",
                "converting",
                "writing",
                "fetching",
            )
        ):
            return "working"
        if "begin" in t or "paste" in t or "add a track" in t:
            return "idle"
        return "info"

    def _apply_kind(self, kind: str) -> None:
        fg = self._KINDS.get(kind) or self._KINDS["info"]
        self._kind = kind
        self._dot.setStyleSheet(
            f"QLabel{{background:{fg};border-radius:3px;}}"
        )
        self._body.setStyleSheet(f"QLabel{{color:{fg};background:transparent;}}")


class CounterPill(QFrame):
    """Readable download counter on a dark pill so it does not disappear into the gradient."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("counterPill")
        self.setStyleSheet(
            "QFrame#counterPill{"
            "background-color: rgba(0,0,0,0.62);"
            "border:none;"
            f"border-radius:{RADIUS_CHIP}px;"
            "}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACE_MD, SPACE_SM - 2, SPACE_MD, SPACE_SM - 2)
        layout.setSpacing(SPACE_SM)
        self._caption = QLabel("COUNTER")
        self._caption.setFont(ui_font(10, bold=True))
        self._caption.setStyleSheet(
            f"color: {TEXT_MUTED}; letter-spacing: 0.4px;"
        )
        layout.addWidget(self._caption)
        self._value = QLabel("Songs downloaded 0")
        self._value.setFont(ui_font(13, bold=True))
        self._value.setStyleSheet(f"color: {TEXT_PRIMARY};")
        self._value.setWordWrap(True)
        layout.addWidget(self._value, 1)

    def text(self) -> str:
        return self._value.text()

    def setText(self, text: str) -> None:
        self._value.setText(text or "Songs downloaded 0")
        failed = "failed" in (text or "").lower()
        self._value.setStyleSheet(
            "color: rgba(255,210,210,250);" if failed else "color: rgba(255,255,255,245);"
        )


class CheckBox(QCheckBox):
    """A checkbox drawn here: the native one is a different colour and shape on every OS."""

    BOX = 16
    GAP = 7
    PAD = 3  # room for the focus ring

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # repaint on enter and leave
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._keyboard_focus = False

    def sizeHint(self) -> QSize:
        metrics = self.fontMetrics()
        width = self.BOX + self.GAP + metrics.horizontalAdvance(self.text()) + 2 * self.PAD
        return QSize(width, max(self.BOX, metrics.height()) + 2 * self.PAD)

    def focusInEvent(self, event) -> None:
        # a ring for someone tabbing through, none for a click
        self._keyboard_focus = event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
            Qt.FocusReason.ShortcutFocusReason,
        )
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._keyboard_focus = False
        super().focusOutEvent(event)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.5)
        top = (self.height() - self.BOX) / 2
        box = QRectF(self.PAD + 0.75, top + 0.75, self.BOX - 1.5, self.BOX - 1.5)
        if self.isChecked():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(WHITE)
            painter.drawRoundedRect(box, 4, 4)
            tick = QPainterPath(QPointF(box.left() + 3.4, box.top() + 7.6))
            tick.lineTo(box.left() + 6.2, box.top() + 10.4)
            tick.lineTo(box.left() + 11.2, box.top() + 4.6)
            pen = QPen(VIOLET, 2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(tick)
        else:
            painter.setPen(QPen(WHITE, 1.5))
            painter.setBrush(QColor(255, 255, 255, 60 if self.underMouse() else 28))
            painter.drawRoundedRect(box, 4, 4)
        if self._keyboard_focus:
            painter.setPen(QPen(QColor(255, 255, 255, 170), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        painter.setPen(WHITE)
        text_rect = self.rect().adjusted(self.PAD + self.BOX + self.GAP, 0, 0, 0)
        flags = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        painter.drawText(text_rect, flags, self.text())


class ToggleSwitch(QCheckBox):
    """Compact pill switch — replaces Off/On text in CTAs."""

    W = 42
    H = 24

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(self.W, self.H)
        self.setText("")

    def sizeHint(self) -> QSize:
        return QSize(self.W, self.H)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        track = QRectF(0.5, 0.5, self.W - 1.0, self.H - 1.0)
        if on:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 220))
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
            painter.setBrush(QColor(255, 255, 255, 18 if self.underMouse() else 10))
        painter.drawRoundedRect(track, self.H / 2, self.H / 2)
        knob_d = self.H - 8
        x = self.W - knob_d - 4 if on else 4
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(18, 18, 18) if on else QColor(255, 255, 255, 200))
        painter.drawEllipse(QRectF(x, 4, knob_d, knob_d))


class CoverStage(QWidget):
    """Cover art with a soft glass equalizer halo — bars live outside the image, never warp it."""

    HALO = 20
    BARS = 40

    def __init__(self, cover_size: int = 160, parent: QWidget | None = None):
        super().__init__(parent)
        self._cover = CoverArt(self)
        self._cover.setFixedSize(cover_size, cover_size)
        side = cover_size + 2 * self.HALO
        self.setFixedSize(side, side)
        self._cover.move(self.HALO, self.HALO)
        self._want_playing = False
        self._playing = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    @property
    def cover(self) -> CoverArt:
        return self._cover

    def set_playing(self, playing: bool) -> None:
        """Halo follows Spotify; bars only paint once cover art is actually here."""
        self._want_playing = bool(playing)
        active = self._want_playing and self._cover.has_image()
        if active == self._playing:
            self.update()
            return
        self._playing = active
        if active:
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def is_playing(self) -> bool:
        return self._want_playing

    def _tick(self) -> None:
        if not self._want_playing or not self._cover.has_image():
            self._playing = False
            self._timer.stop()
            self.update()
            return
        self._phase += 0.11
        self.update()

    def paintEvent(self, _event) -> None:
        if not self._playing or not self._cover.has_image():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)

        cx = self.width() / 2.0
        cy = self.height() / 2.0
        cover_r = self._cover.width() / 2.0

        # Soft frosted ring behind the bars (glass plate, not a drop-shadow).
        painter.setBrush(QColor(255, 255, 255, 14))
        painter.drawEllipse(
            QPointF(cx, cy),
            cover_r + self.HALO * 0.92,
            cover_r + self.HALO * 0.92,
        )
        painter.setBrush(QColor(255, 255, 255, 8))
        painter.drawEllipse(QPointF(cx, cy), cover_r + 5.0, cover_r + 5.0)

        bar_w = 2.4
        for i in range(self.BARS):
            wave = (
                0.55 * math.sin(self._phase * 1.65 + i * 0.52)
                + 0.28 * math.sin(self._phase * 2.85 + i * 1.05)
                + 0.17 * math.sin(self._phase * 0.75 + i * 0.21)
            )
            amp = 0.32 + 0.68 * (0.5 + 0.5 * wave)
            length = 4.5 + (self.HALO - 7.5) * amp
            angle = (i / self.BARS) * 2.0 * math.pi - math.pi / 2.0

            painter.save()
            painter.translate(cx, cy)
            painter.rotate(math.degrees(angle) + 90.0)
            # Capsule sits just outside the cover edge, growing outward.
            rect = QRectF(-bar_w / 2.0, -(cover_r + 3.0 + length), bar_w, length)
            painter.setBrush(QColor(255, 255, 255, int(22 + 48 * amp)))
            painter.drawRoundedRect(rect, bar_w / 2.0, bar_w / 2.0)
            # Inner glass highlight — keeps the bar soft, not chalky.
            painter.setBrush(QColor(255, 255, 255, int(10 + 22 * amp)))
            painter.drawRoundedRect(
                rect.adjusted(0.35, 0.6, -0.35, -0.6),
                bar_w / 2.0,
                bar_w / 2.0,
            )
            painter.restore()


class CoverArt(QWidget):
    """Square album art with rounded corners; an empty record sleeve until the art arrives."""

    RADIUS = 14

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._image = QImage()
        self._fitted = QPixmap()
        self.setAccessibleName("Cover art")

    def set_image(self, image: QImage | None) -> None:
        self._image = image if image is not None and not image.isNull() else QImage()
        self._fitted = QPixmap()
        self.update()
        parent = self.parentWidget()
        if parent is not None:
            # CoverStage: refresh / start the glass halo once art lands.
            if hasattr(parent, "set_playing") and getattr(parent, "_want_playing", False):
                parent.set_playing(True)
            else:
                parent.update()

    def has_image(self) -> bool:
        return not self._image.isNull()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fitted = QPixmap()

    def _fit(self) -> QPixmap:
        """The art cropped to the square and rounded once, at the screen's own pixel density."""
        ratio = self.devicePixelRatioF()
        side = QSize(round(self.width() * ratio), round(self.height() * ratio))
        if self._fitted.size() == side and self._fitted.devicePixelRatio() == ratio:
            return self._fitted
        scaled = self._image.scaled(
            side,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        left = (scaled.width() - side.width()) // 2
        top = (scaled.height() - side.height()) // 2
        scaled = scaled.copy(left, top, side.width(), side.height())
        canvas = QImage(side, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        # a brush fill rounds the corners smoothly; a clip path would leave them jagged
        painter.setBrush(QBrush(scaled))
        painter.drawRoundedRect(QRectF(canvas.rect()), self.RADIUS * ratio, self.RADIUS * ratio)
        painter.end()
        self._fitted = QPixmap.fromImage(canvas)
        self._fitted.setDevicePixelRatio(ratio)
        return self._fitted

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        frame = QRectF(self.rect())
        if self.has_image():
            painter.drawPixmap(0, 0, self._fit())
        else:
            self._paint_sleeve(painter, frame)
        # a hairline, so art the colour of the panel still has an edge
        painter.setPen(QPen(QColor(255, 255, 255, 46), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        edge = frame.adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(edge, self.RADIUS - 0.5, self.RADIUS - 0.5)

    def _paint_sleeve(self, painter: QPainter, frame: QRectF) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 34))
        painter.drawRoundedRect(frame, self.RADIUS, self.RADIUS)
        centre = frame.center()
        side = min(frame.width(), frame.height())
        for share, alpha in ((0.29, 30), (0.105, 56), (0.02, 150)):  # disc, label, spindle
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.drawEllipse(centre, side * share, side * share)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1))
        for share in (0.17, 0.23):  # grooves
            painter.drawEllipse(centre, side * share, side * share)


class Tag(QLabel):
    """A short value on a tinted pill, so it reads wherever on the gradient it lands."""

    def __init__(self, font: QFont, parent: QWidget | None = None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(font)

    def sizeHint(self) -> QSize:
        metrics = self.fontMetrics()
        return QSize(metrics.horizontalAdvance(self.text()) + 16, metrics.height() + 5)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        tint = QColor(DEEP_VIOLET)
        tint.setAlpha(95)
        painter.setBrush(tint)
        pill = QRectF(self.rect())
        painter.drawRoundedRect(pill, pill.height() / 2, pill.height() / 2)
        painter.setPen(WHITE)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class _PanelBody(QWidget):
    """The panel's contents at full size, so the drawer reveals them instead of squeezing them."""

    SHADOW_BLUR = 26
    SHADOW_DROP = 10

    def __init__(self, cover: CoverArt, parent: QWidget):
        super().__init__(parent)
        self._cover = cover
        self._shadow = QPixmap()

    def _cover_shadow(self) -> QPixmap:
        """A soft shadow for the cover, built once: stacked rounded rects fading outwards."""
        ratio = self.devicePixelRatioF()
        pad = self.SHADOW_BLUR
        size = QSize(self._cover.width() + 2 * pad, self._cover.height() + 2 * pad)
        device = size * ratio
        if self._shadow.size() == device and self._shadow.devicePixelRatio() == ratio:
            return self._shadow
        canvas = QImage(device, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.setDevicePixelRatio(ratio)
        canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(canvas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        steps = pad
        for step in range(steps):
            grow = pad - step - 1
            colour = QColor(DEEP_VIOLET)
            colour.setAlphaF(0.55 * (2 * step + 1) / (steps * steps))
            painter.setBrush(colour)
            rect = QRectF(
                pad - grow,
                pad - grow,
                size.width() - 2 * (pad - grow),
                size.height() - 2 * (pad - grow),
            )
            painter.drawRoundedRect(rect, CoverArt.RADIUS + grow, CoverArt.RADIUS + grow)
        painter.end()
        self._shadow = QPixmap.fromImage(canvas)
        self._shadow.setDevicePixelRatio(ratio)
        return self._shadow

    def paintEvent(self, _event) -> None:
        if not self._cover.has_image():
            return  # an empty sleeve is a recess; only real art is lifted off the panel
        painter = QPainter(self)
        corner = self._cover.geometry().topLeft()
        painter.drawPixmap(
            corner.x() - self.SHADOW_BLUR,
            corner.y() - self.SHADOW_BLUR + self.SHADOW_DROP,
            self._cover_shadow(),
        )


class NowPlayingHero(QFrame):
    """Inline live Spotify strip — title + artist only, no marketing copy."""

    COVER = 56

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("nowPlayingHero")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(76)
        self.setStyleSheet(
            "QFrame#nowPlayingHero{"
            "background:rgba(255,255,255,0.04);"
            "border:none;"
            f"border-radius:{RADIUS_ROW}px;"
            "}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE_MD, SPACE_MD, SPACE_MD, SPACE_MD)
        row.setSpacing(SPACE_MD)

        self._cover = CoverArt()
        self._cover.setFixedSize(self.COVER, self.COVER)
        self._cover.RADIUS = RADIUS_COVER
        row.addWidget(self._cover, 0, Qt.AlignmentFlag.AlignVCenter)

        text = QVBoxLayout()
        text.setSpacing(SPACE_XS // 2)
        text.setContentsMargins(0, SPACE_XS, 0, SPACE_XS)
        self._title = ElidedLabel(ui_font(14, bold=True))
        self._title.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        self._title.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._title.setText("Spotify")
        text.addWidget(self._title)
        self._artist = ElidedLabel(ui_font(12))
        self._artist.setStyleSheet(
            f"color:{TEXT_MUTED};background:transparent;"
        )
        self._artist.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._artist.setText("Nothing playing")
        text.addWidget(self._artist)
        row.addLayout(text, 1)

        self._cover_url = ""

    def show_track(self, title: str, artist: str, cover_url: str = "") -> None:
        self._title.setText(title or "Unknown track")
        self._artist.setText(artist or "Spotify")
        if cover_url != self._cover_url or not cover_url:
            self._cover.set_image(None)
        self._cover_url = cover_url or ""

    def wanted_cover(self) -> str:
        return "" if self._cover.has_image() else self._cover_url

    def show_cover(self, cover_url: str, image: QImage) -> None:
        if cover_url and cover_url == self._cover_url:
            self._cover.set_image(image)

    def clear_idle(self) -> None:
        self._title.setText("Spotify")
        self._artist.setText("Nothing playing")
        self._cover_url = ""
        self._cover.set_image(None)


# Standard Lucide sizing (viewBox 24) — hit target vs glyph.
LUCIDE_GLYPH = 24
LUCIDE_HIT = 44
LUCIDE_GLYPH_SM = 20
LUCIDE_HIT_SM = 36
LUCIDE_GLYPH_LG = 28
LUCIDE_HIT_LG = 52


class LucideIconButton(QPushButton):
    """Lucide-style stroke icons — one family for actions and chrome."""

    SIZE = LUCIDE_HIT
    ICON = LUCIDE_GLYPH
    STROKE = 2.1

    _TIPS = {
        "plus": "Add to list",
        "download": "Download now",
        "auto": "Auto-download while Spotify plays",
        "copy": "Copy link",
        "settings": "Settings",
        "x": "Close",
        "link": "Paste link",
        "eye": "Preview",
        "tag": "Tags",
        "folder": "Folder",
        "list": "Files",
        "search": "Search",
        "rotate-ccw": "Retry",
        "play": "Play",
        "pause": "Pause",
        "skip-back": "Previous",
        "skip-forward": "Next",
        "repeat": "Repeat list",
        "repeat-1": "Repeat one",
        "repeat-off": "Repeat off",
        "more-horizontal": "More",
        "home": "Home",
        "library": "Library",
        "disc": "Playlists",
        "info": "About",
        "shuffle": "Shuffle",
        "volume": "Volume",
        "clock": "History",
        "grid": "Grid",
        "user": "Profile",
        "live": "Spotify Live",
        "heart": "Add to queue",
    }

    def __init__(
        self,
        kind: str,
        parent: QWidget | None = None,
        *,
        size: int | None = None,
        icon: int | None = None,
    ):
        super().__init__(parent)
        self._kind = kind
        self._box = int(size) if size is not None else self.SIZE
        # Always prefer explicit Lucide 24px glyph — never shrink to half the hit box.
        if icon is not None:
            self._glyph = int(icon)
        elif size is not None:
            self._glyph = max(
                LUCIDE_GLYPH_SM,
                min(self._box - 8, round(self._box * (self.ICON / self.SIZE))),
            )
        else:
            self._glyph = self.ICON
        self._stroke = self.STROKE if self._glyph >= 22 else 1.85
        self.setFixedSize(self._box, self._box)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        tip = self._TIPS.get(kind, kind)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        r = self._box // 2
        self.setStyleSheet(
            "QPushButton{"
            "background:rgba(255,255,255,0.08);"
            "border:none;"
            f"border-radius:{r}px;"
            "}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
            "QPushButton:pressed{background:rgba(255,255,255,0.20);}"
            "QPushButton:checked{background:rgba(255,255,255,0.18);}"
            "QPushButton:disabled{background:rgba(255,255,255,0.03);}"
        )

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        alpha = 220 if self.isEnabled() else 70
        pen = QPen(QColor(255, 255, 255, alpha), self._stroke)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Lucide viewBox 24x24 mapped into ICON box centered in the button
        s = self._glyph / 24.0
        ox = (self.width() - self._glyph) / 2
        oy = (self.height() - self._glyph) / 2

        def P(x: float, y: float) -> QPointF:
            return QPointF(ox + x * s, oy + y * s)

        k = self._kind
        if k == "plus":
            # lucide:plus
            painter.drawLine(P(12, 5), P(12, 19))
            painter.drawLine(P(5, 12), P(19, 12))
        elif k == "download":
            # lucide:download
            painter.drawLine(P(12, 3), P(12, 15))
            painter.drawLine(P(7, 10), P(12, 15))
            painter.drawLine(P(17, 10), P(12, 15))
            painter.drawLine(P(5, 21), P(19, 21))
            painter.drawLine(P(5, 21), P(5, 17))
            painter.drawLine(P(19, 21), P(19, 17))
        elif k == "auto":
            # lucide:repeat-2 — looping arrows (auto-download)
            painter.drawArc(QRectF(P(4, 5).x(), P(5, 5).y(), 16 * s, 14 * s), 40 * 16, 160 * 16)
            painter.drawLine(P(18, 5), P(18, 9))
            painter.drawLine(P(18, 9), P(14, 9))
            painter.drawArc(QRectF(P(4, 5).x(), P(5, 5).y(), 16 * s, 14 * s), 220 * 16, 160 * 16)
            painter.drawLine(P(6, 19), P(6, 15))
            painter.drawLine(P(6, 15), P(10, 15))
        elif k == "copy":
            # lucide:copy
            painter.drawRoundedRect(QRectF(P(8, 8).x(), P(8, 8).y(), 10 * s, 14 * s), 2 * s, 2 * s)
            path = QPainterPath()
            path.moveTo(P(8, 16))
            path.lineTo(P(6, 16))
            path.quadTo(P(4, 16), P(4, 14))
            path.lineTo(P(4, 6))
            path.quadTo(P(4, 4), P(6, 4))
            path.lineTo(P(14, 4))
            path.quadTo(P(16, 4), P(16, 6))
            path.lineTo(P(16, 8))
            painter.drawPath(path)
        elif k == "settings":
            # lucide:settings — hub + ring + radial ticks
            c = P(12, 12)
            painter.drawEllipse(c, 3.0 * s, 3.0 * s)
            painter.drawEllipse(c, 6.5 * s, 6.5 * s)
            for i in range(8):
                a = math.radians(i * 45.0)
                painter.drawLine(
                    QPointF(c.x() + math.cos(a) * 7.4 * s, c.y() + math.sin(a) * 7.4 * s),
                    QPointF(c.x() + math.cos(a) * 9.6 * s, c.y() + math.sin(a) * 9.6 * s),
                )
        elif k == "x":
            # lucide:x
            painter.drawLine(P(18, 6), P(6, 18))
            painter.drawLine(P(6, 6), P(18, 18))
        elif k == "link":
            # lucide:link — two overlapping chain loops
            painter.drawRoundedRect(
                QRectF(P(3, 9).x(), P(9, 9).y(), 10 * s, 6 * s), 3 * s, 3 * s
            )
            painter.drawRoundedRect(
                QRectF(P(11, 9).x(), P(9, 9).y(), 10 * s, 6 * s), 3 * s, 3 * s
            )
        elif k == "eye":
            # lucide:eye
            eye = QPainterPath()
            eye.moveTo(P(2, 12))
            eye.quadTo(P(7, 6), P(12, 6))
            eye.quadTo(P(17, 6), P(22, 12))
            eye.quadTo(P(17, 18), P(12, 18))
            eye.quadTo(P(7, 18), P(2, 12))
            painter.drawPath(eye)
            painter.drawEllipse(P(12, 12), 2.5 * s, 2.5 * s)
        elif k == "tag":
            # lucide:tag
            tag = QPainterPath()
            tag.moveTo(P(12, 2))
            tag.lineTo(P(20, 10))
            tag.lineTo(P(12, 20))
            tag.lineTo(P(2, 20))
            tag.lineTo(P(2, 10))
            tag.closeSubpath()
            painter.drawPath(tag)
            painter.drawEllipse(P(7, 9), 1.4 * s, 1.4 * s)
        elif k == "folder":
            # lucide:folder
            painter.drawRoundedRect(QRectF(P(3, 8).x(), P(8, 8).y(), 18 * s, 12 * s), 2 * s, 2 * s)
            tab = QPainterPath()
            tab.moveTo(P(3, 10))
            tab.lineTo(P(3, 8))
            tab.quadTo(P(3, 6), P(5, 6))
            tab.lineTo(P(10, 6))
            tab.lineTo(P(12, 8))
            painter.drawPath(tab)
        elif k == "list":
            # lucide:list
            for y in (7, 12, 17):
                painter.drawLine(P(8, y), P(20, y))
                painter.drawEllipse(P(5, y), 1.1 * s, 1.1 * s)
        elif k == "search":
            # lucide:search
            painter.drawEllipse(P(11, 11), 6 * s, 6 * s)
            painter.drawLine(P(16, 16), P(21, 21))
        elif k == "rotate-ccw":
            # lucide:rotate-ccw (viewBox 24) — arc + corner arrow, centered in button
            painter.drawArc(
                QRectF(P(3, 3).x(), P(3, 3).y(), 18 * s, 18 * s),
                40 * 16,
                280 * 16,
            )
            painter.drawLine(P(3, 3), P(3, 8))
            painter.drawLine(P(3, 8), P(8, 8))
        elif k == "play":
            tri = QPainterPath()
            tri.moveTo(P(9, 6))
            tri.lineTo(P(19, 12))
            tri.lineTo(P(9, 18))
            tri.closeSubpath()
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawPath(tri)
        elif k == "pause":
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(P(8, 6).x(), P(6, 6).y(), 3.2 * s, 12 * s), s, s)
            painter.drawRoundedRect(QRectF(P(13.5, 6).x(), P(6, 6).y(), 3.2 * s, 12 * s), s, s)
        elif k == "skip-back":
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            left = QPainterPath()
            left.moveTo(P(12, 6))
            left.lineTo(P(5, 12))
            left.lineTo(P(12, 18))
            left.closeSubpath()
            painter.drawPath(left)
            right = QPainterPath()
            right.moveTo(P(19, 6))
            right.lineTo(P(12, 12))
            right.lineTo(P(19, 18))
            right.closeSubpath()
            painter.drawPath(right)
        elif k == "skip-forward":
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            left = QPainterPath()
            left.moveTo(P(5, 6))
            left.lineTo(P(12, 12))
            left.lineTo(P(5, 18))
            left.closeSubpath()
            painter.drawPath(left)
            right = QPainterPath()
            right.moveTo(P(12, 6))
            right.lineTo(P(19, 12))
            right.lineTo(P(12, 18))
            right.closeSubpath()
            painter.drawPath(right)
        elif k in ("repeat", "repeat-1", "repeat-off"):
            # lucide:repeat / repeat-1 — two U-turns with arrowheads
            dim = 110 if k == "repeat-off" else alpha
            rpen = QPen(QColor(255, 255, 255, dim), self._stroke)
            rpen.setCapStyle(Qt.PenCapStyle.RoundCap)
            rpen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(rpen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Top: M3 11v-1a4 4 0 0 1 4-4h14 + arrow m17 2 4 4-4 4
            top = QPainterPath()
            top.moveTo(P(3, 11))
            top.lineTo(P(3, 10))
            top.cubicTo(P(3, 6.5), P(4.5, 6), P(7, 6))
            top.lineTo(P(21, 6))
            painter.drawPath(top)
            painter.drawLine(P(17, 2), P(21, 6))
            painter.drawLine(P(17, 10), P(21, 6))
            # Bottom: M21 13v1a4 4 0 0 1-4 4H3 + arrow m7 22-4-4 4-4
            bottom = QPainterPath()
            bottom.moveTo(P(21, 13))
            bottom.lineTo(P(21, 14))
            bottom.cubicTo(P(21, 17.5), P(19.5, 18), P(17, 18))
            bottom.lineTo(P(3, 18))
            painter.drawPath(bottom)
            painter.drawLine(P(7, 22), P(3, 18))
            painter.drawLine(P(7, 14), P(3, 18))
            if k == "repeat-1":
                # lucide:repeat-1 center "1"
                one = QPen(QColor(255, 255, 255, alpha), self._stroke)
                one.setCapStyle(Qt.PenCapStyle.RoundCap)
                one.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(one)
                painter.drawLine(P(12, 9), P(12, 15))
                painter.drawLine(P(10.5, 10.5), P(12, 9))
        elif k == "more-horizontal":
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            for x in (6, 12, 18):
                painter.drawEllipse(P(x, 12), 1.6 * s, 1.6 * s)
        elif k == "home":
            roof = QPainterPath()
            roof.moveTo(P(4, 11))
            roof.lineTo(P(12, 4))
            roof.lineTo(P(20, 11))
            painter.drawPath(roof)
            painter.drawRoundedRect(QRectF(P(7, 11).x(), P(11, 11).y(), 10 * s, 9 * s), 1.5 * s, 1.5 * s)
            painter.drawLine(P(12, 20), P(12, 14))
        elif k == "library":
            painter.drawRoundedRect(QRectF(P(5, 4).x(), P(4, 4).y(), 4 * s, 16 * s), 1.2 * s, 1.2 * s)
            painter.drawRoundedRect(QRectF(P(11, 4).x(), P(4, 4).y(), 4 * s, 16 * s), 1.2 * s, 1.2 * s)
            painter.drawLine(P(18, 5), P(20, 19))
        elif k == "disc":
            painter.drawEllipse(P(12, 12), 8 * s, 8 * s)
            painter.drawEllipse(P(12, 12), 2.2 * s, 2.2 * s)
        elif k == "info":
            painter.drawEllipse(P(12, 12), 8 * s, 8 * s)
            painter.drawLine(P(12, 11), P(12, 17))
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(P(12, 8), 1.2 * s, 1.2 * s)
        elif k == "shuffle":
            painter.drawLine(P(3, 7), P(9, 7))
            painter.drawLine(P(15, 7), P(21, 7))
            painter.drawLine(P(9, 7), P(15, 17))
            painter.drawLine(P(3, 17), P(9, 17))
            painter.drawLine(P(15, 17), P(21, 17))
            painter.drawLine(P(18, 4), P(21, 7))
            painter.drawLine(P(18, 10), P(21, 7))
            painter.drawLine(P(18, 14), P(21, 17))
            painter.drawLine(P(18, 20), P(21, 17))
        elif k == "volume":
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.setPen(Qt.PenStyle.NoPen)
            sp = QPainterPath()
            sp.moveTo(P(4, 9))
            sp.lineTo(P(8, 9))
            sp.lineTo(P(13, 5))
            sp.lineTo(P(13, 19))
            sp.lineTo(P(8, 15))
            sp.lineTo(P(4, 15))
            sp.closeSubpath()
            painter.drawPath(sp)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(pen)
            painter.drawArc(QRectF(P(14, 8).x(), P(8, 8).y(), 6 * s, 8 * s), -70 * 16, 140 * 16)
        elif k == "clock":
            painter.drawEllipse(P(12, 12), 8 * s, 8 * s)
            painter.drawLine(P(12, 8), P(12, 12))
            painter.drawLine(P(12, 12), P(16, 14))
        elif k == "grid":
            for x, y in ((6, 6), (14, 6), (6, 14), (14, 14)):
                painter.drawRoundedRect(QRectF(P(x, y).x(), P(y, y).y(), 5 * s, 5 * s), s, s)
        elif k == "user":
            painter.drawEllipse(P(12, 8), 3.5 * s, 3.5 * s)
            body = QPainterPath()
            body.moveTo(P(5, 20))
            body.quadTo(P(5, 14), P(12, 14))
            body.quadTo(P(19, 14), P(19, 20))
            painter.drawPath(body)
        elif k == "live":
            painter.drawEllipse(P(12, 12), 2.2 * s, 2.2 * s)
            painter.drawEllipse(P(12, 12), 5.5 * s, 5.5 * s)
            painter.drawEllipse(P(12, 12), 8.5 * s, 8.5 * s)
        elif k == "heart":
            # lucide:heart
            heart = QPainterPath()
            heart.moveTo(P(12, 20))
            heart.cubicTo(P(5, 15), P(3, 11), P(5.5, 7.5))
            heart.cubicTo(P(7.5, 5), P(10.5, 5.5), P(12, 8))
            heart.cubicTo(P(13.5, 5.5), P(16.5, 5), P(18.5, 7.5))
            heart.cubicTo(P(21, 11), P(19, 15), P(12, 20))
            painter.drawPath(heart)


class HeroPlayButton(QPushButton):
    """Silver Play pill with triangle + label — matches the home hero mock."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("Play", parent)
        self.setFixedHeight(48)
        self.setMinimumWidth(128)
        self.setFont(ui_font(15, bold=True))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setStyleSheet("QPushButton{background:transparent;border:none;}")
        self.setToolTip("Play")
        self.setAccessibleName("Play")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        r = rect.height() / 2.0
        hover = self.underMouse() and self.isEnabled()
        pressed = self.isDown() and self.isEnabled()
        painter.setPen(Qt.PenStyle.NoPen)
        if pressed:
            painter.setBrush(QColor(232, 232, 232))
        elif hover:
            painter.setBrush(QColor(255, 255, 255))
        else:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor(247, 247, 247))
            grad.setColorAt(1.0, QColor(180, 180, 180))
            painter.setBrush(grad)
        painter.drawRoundedRect(rect, r, r)
        # Play triangle + label
        ink = QColor(10, 10, 10)
        tri = QPainterPath()
        cx = rect.left() + 22
        cy = rect.center().y()
        tri.moveTo(cx - 4, cy - 7)
        tri.lineTo(cx + 7, cy)
        tri.lineTo(cx - 4, cy + 7)
        tri.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ink)
        painter.drawPath(tri)
        painter.setPen(ink)
        painter.setFont(self.font())
        text_rect = QRectF(rect.left() + 40, rect.top(), rect.width() - 52, rect.height())
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            "Play",
        )


class GearButton(LucideIconButton):
    """Header settings control — Lucide gear, same family as Close."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("settings", parent, size=LUCIDE_HIT, icon=LUCIDE_GLYPH)


class PreviewPanel(QFrame):
    """Preview column: cover → meta → link → icons → Auto CTA.

    When ``embedded`` is True it lives inside the main card (left column).
    Legacy floating-drawer construction still works for tests.
    """

    OPEN_WIDTH = 292
    TUCK = 5
    INSET = 24
    COVER = 200
    EMPTY_TITLE = "Waiting"
    EMPTY_HINT = "Play something on Spotify"
    add_requested = pyqtSignal()
    download_requested = pyqtSignal()
    copy_requested = pyqtSignal()
    auto_toggled = pyqtSignal(bool)

    def __init__(
        self,
        card: QWidget | None = None,
        card_progress: QWidget | None = None,
        parent: QWidget | None = None,
        *,
        embedded: bool = False,
    ):
        super().__init__(parent)
        self.setObjectName("previewPanel")
        self._embedded = bool(embedded)
        self._card = card
        self._card_progress = card_progress
        self.setGraphicsEffect(None)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._open = False
        self._cover_url = ""
        self._track_url = ""
        self._animation: QPropertyAnimation | None = None
        self._has_track = False

        if self._embedded:
            root = QVBoxLayout(self)
            root.setContentsMargins(SPACE_LG, SPACE_XL, SPACE_LG, SPACE_MD)
            self.setStyleSheet(
                "QFrame#previewPanel{background:transparent;border:none;}"
            )
        else:
            # Legacy floating drawer (tests / older hosts).
            if card is not None:
                height = max(card.height() - 20, 420)
                self.setGeometry(card.x() + card.width() - self.TUCK, card.y() + 10, 0, height)
                self.stackUnder(card)
            root = QVBoxLayout(self)
            root.setContentsMargins(self.TUCK + self.INSET, 28, self.INSET, SPACE_XL)
        root.setSpacing(0)
        root.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)

        self._stage = CoverStage(self.COVER)
        self._cover = self._stage.cover
        self._cover.RADIUS = 20 if self._embedded else RADIUS_COVER_LG
        root.addWidget(self._stage, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(SPACE_MD)

        self._content_w = self.COVER + 24
        self._title = QLabel(self.EMPTY_TITLE)
        self._title.setFont(ui_font(16, bold=True))
        self._title.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        self._title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._title.setWordWrap(True)
        self._title.setMinimumWidth(120)
        self._title.setMaximumWidth(self._content_w)
        root.addWidget(self._title, 0, Qt.AlignmentFlag.AlignHCenter)

        self._artist = QLabel(self.EMPTY_HINT)
        self._artist.setFont(ui_font(12))
        self._artist.setStyleSheet(f"color:{TEXT_MUTED};background:transparent;")
        self._artist.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._artist.setWordWrap(True)
        self._artist.setMinimumWidth(120)
        self._artist.setMaximumWidth(self._content_w)
        root.addWidget(self._artist, 0, Qt.AlignmentFlag.AlignHCenter)

        self._year = Tag(ui_font(12))
        self._year.hide()
        root.addWidget(self._year, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(SPACE_MD)

        self._link = QLabel("")
        self._link.setFont(ui_font(11))
        self._link.setStyleSheet(f"color:{TEXT_MUTED};background:transparent;")
        self._link.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._link.setWordWrap(False)
        self._link.setMinimumWidth(120)
        self._link.setMaximumWidth(self._content_w)
        self._link.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._link.hide()
        root.addWidget(self._link, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(SPACE_LG)

        # Icon actions only — Auto lives as a full-width CTA below.
        actions = QHBoxLayout()
        actions.setSpacing(SPACE_MD)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch(1)
        self.copy_btn = LucideIconButton("copy", size=LUCIDE_HIT, icon=LUCIDE_GLYPH)
        self.add_btn = LucideIconButton("plus", size=LUCIDE_HIT, icon=LUCIDE_GLYPH)
        self.download_btn = LucideIconButton(
            "download", size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        actions.addWidget(self.copy_btn)
        actions.addWidget(self.add_btn)
        actions.addWidget(self.download_btn)
        actions.addStretch(1)
        root.addLayout(actions)
        root.addStretch(1)

        # Download / error status sits above Auto-download in the preview drawer.
        self._status = QLabel("")
        self._status.setObjectName("previewStatus")
        self._status.setFont(ui_font(11))
        self._status.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._status.setWordWrap(True)
        self._status.setMinimumWidth(120)
        self._status.setMaximumWidth(self._content_w)
        self._status.setStyleSheet(
            f"QLabel#previewStatus{{color:{TEXT_MUTED};background:transparent;}}"
        )
        self._status.setMinimumHeight(28)
        self._status.hide()
        root.addWidget(self._status, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(SPACE_SM)

        self.auto_btn = QFrame()
        self.auto_btn.setObjectName("previewAutoBtn")
        self.auto_btn.setMinimumHeight(44)
        self.auto_btn.setMaximumWidth(self._content_w)
        self.auto_btn.setMinimumWidth(160)
        self.auto_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_btn.setToolTip("Download each new Spotify track automatically")
        self.auto_btn.setAccessibleName("Auto-download")
        self.auto_btn.setStyleSheet(
            "QFrame#previewAutoBtn{"
            "background:rgba(255,255,255,0.07);"
            "border:none;"
            f"border-radius:{RADIUS_CONTROL}px;"
            "}"
            "QFrame#previewAutoBtn:hover{"
            "background:rgba(255,255,255,0.12);"
            "}"
        )
        auto_row = QHBoxLayout(self.auto_btn)
        auto_row.setContentsMargins(SPACE_LG, 0, SPACE_LG, 0)
        auto_row.setSpacing(SPACE_MD)
        self._auto_label = QLabel("Auto-download")
        self._auto_label.setFont(ui_font(13, bold=True))
        self._auto_label.setStyleSheet(
            f"color:{TEXT_PRIMARY};background:transparent;"
        )
        auto_row.addWidget(self._auto_label, 1)
        self._auto_toggle = ToggleSwitch(self.auto_btn)
        self._auto_toggle.setToolTip("Download each new Spotify track automatically")
        auto_row.addWidget(self._auto_toggle, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(self.auto_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(SPACE_MD)

        self._credit = QLabel(
            f'<a href="{AUTHOR_URL}" style="color:rgba(255,255,255,0.28);'
            'text-decoration:none;">Made by Reza Mohmedi</a>'
        )
        self._credit.setObjectName("previewCredit")
        self._credit.setFont(ui_font(9))
        self._credit.setStyleSheet("background:transparent;")
        self._credit.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._credit.setTextFormat(Qt.TextFormat.RichText)
        self._credit.setOpenExternalLinks(True)
        self._credit.setCursor(Qt.CursorShape.PointingHandCursor)
        root.addWidget(self._credit, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(SPACE_MD)

        self._progress = ProgressLine()
        self._progress.setFixedHeight(ProgressLine.THICKNESS)
        self._progress.hide()
        root.addWidget(self._progress)

        self._body = self

        self.add_btn.clicked.connect(self.add_requested.emit)
        self.download_btn.clicked.connect(self.download_requested.emit)
        self.copy_btn.clicked.connect(self.copy_requested.emit)
        self._auto_toggle.toggled.connect(self._on_auto_toggled)
        self.auto_btn.installEventFilter(self)
        # Always clickable — handlers report "nothing playing" if empty.
        for btn in (self.copy_btn, self.add_btn, self.download_btn, self._auto_toggle):
            btn.setEnabled(True)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.auto_btn:
            from PyQt6.QtCore import QEvent

            if (
                event.type() == QEvent.Type.MouseButtonPress
                and event.button() == Qt.MouseButton.LeftButton
            ):
                # Clicking the row (not only the knob) flips Auto-download.
                if not self._auto_toggle.geometry().contains(event.position().toPoint()):
                    self._auto_toggle.toggle()
                    return True
        return super().eventFilter(obj, event)

    def _on_auto_toggled(self, on: bool) -> None:
        self._refresh_auto_label(on)
        self.auto_toggled.emit(bool(on))

    def _refresh_auto_label(self, on: bool) -> None:
        self.auto_btn.setAccessibleName(
            "Auto-download on" if on else "Auto-download off"
        )
        self._auto_label.setStyleSheet(
            f"color:{TEXT_PRIMARY};background:transparent;"
            if on
            else f"color:{TEXT_SECONDARY};background:transparent;"
        )
        self.auto_btn.setStyleSheet(
            "QFrame#previewAutoBtn{"
            f"background:rgba(255,255,255,{'0.16' if on else '0.07'});"
            "border:none;"
            f"border-radius:{RADIUS_CONTROL}px;}}"
            "QFrame#previewAutoBtn:hover{background:rgba(255,255,255,0.14);}"
        )

    def set_auto_download(self, on: bool) -> None:
        on = bool(on)
        self._auto_toggle.blockSignals(True)
        self._auto_toggle.setChecked(on)
        self._refresh_auto_label(on)
        self._auto_toggle.blockSignals(False)

    def set_status(self, text: str, kind: str | None = None) -> None:
        """Show download / error status above the Auto-download control."""
        message = (text or "").strip()
        if not message:
            self._status.hide()
            self._status.setText("")
            return
        kind = kind or StatusBanner.infer_kind(message)
        color = STATUS_COLORS.get(kind, STATUS_COLORS["info"])
        self._status.setStyleSheet(
            f"QLabel#previewStatus{{color:{color};background:transparent;}}"
        )
        self._status.setText(message)
        self._status.show()

    def is_open(self) -> bool:
        return self._open

    def set_open(self, open_: bool) -> None:
        self._open = bool(open_)
        if self._embedded:
            self.setVisible(self._open)
            return
        end = QSize(self.OPEN_WIDTH if open_ else 0, self.height())
        if self._animation is not None:
            self._animation.stop()
        # Instant open — avoids half-drawn messy frames during animation
        self.resize(end)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self._embedded:
            return
        # Keep text / Auto CTA within the column with comfortable side inset.
        avail = max(140, self.width() - 44)
        self._content_w = avail
        for w in (self._title, self._artist, self._link, self._status, self.auto_btn):
            w.setMaximumWidth(avail)

    def show_track(
        self,
        title: str,
        artists: str,
        release_date: str = "",
        cover_url: str = "",
        track_url: str = "",
    ) -> None:
        cover_url = (cover_url or "").strip()
        # Only clear art when the URL actually changes (or disappears).
        if not cover_url:
            self._cover.set_image(None)
        elif cover_url != self._cover_url:
            self._cover.set_image(None)
        self._cover_url = cover_url
        self._track_url = (track_url or "").strip()
        self._title.setText(title or self.EMPTY_TITLE)
        self._artist.setText(artists or self.EMPTY_HINT)
        if self._track_url:
            short = self._track_url.replace("https://open.spotify.com/", "")
            self._link.setText(short)
            self._link.setToolTip(self._track_url)
            self._link.show()
        else:
            self._link.setText("")
            self._link.setToolTip("")
            self._link.hide()
        self._has_track = bool(title and self._track_url)
        year = release_year(release_date)
        if year:
            self._year.setText(year)
            tip = (release_date or "").strip()
            self._year.setToolTip(
                plain_tooltip(f"Released {tip}") if tip and tip != year else ""
            )
            self._year.show()
        else:
            self._year.setText("")
            self._year.setToolTip("")
            self._year.hide()
        for btn in (self.copy_btn, self.add_btn, self.download_btn):
            btn.setEnabled(True)
        if not self._has_track:
            self.set_playing(False)

    def set_playing(self, playing: bool) -> None:
        """Soft glass equalizer around the cover while Spotify is actively playing."""
        self._stage.set_playing(bool(playing))

    def track_url(self) -> str:
        return self._track_url

    def wanted_cover(self) -> str:
        return "" if self._cover.has_image() else self._cover_url

    def show_cover(self, cover_url: str, image: QImage) -> None:
        if cover_url and cover_url == self._cover_url:
            self._cover.set_image(image)
            # Cover just arrived — restore the halo if Spotify is still live.
            if self._stage.is_playing() or self._has_track:
                self._stage.set_playing(True)

    def set_progress(self, percent: int) -> None:
        value = max(0, min(100, int(percent or 0)))
        self._progress.setValue(value)
        self._progress.setVisible(value > 0)


class MiniEqualizer(QWidget):
    """Tiny animated bars used on the currently playing History row."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(14, 14)
        self._phase = 0.0
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def set_active(self, on: bool) -> None:
        on = bool(on)
        if on == self._active:
            return
        self._active = on
        if on:
            self._timer.start()
        else:
            self._timer.stop()
            self._phase = 0.0
        self.update()

    def _tick(self) -> None:
        self._phase += 0.22
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 230 if self._active else 90))
        bars = 3
        gap = 1.5
        bw = (self.width() - gap * (bars - 1)) / bars
        for i in range(bars):
            if self._active:
                h = 4 + (math.sin(self._phase + i * 1.1) * 0.5 + 0.5) * (self.height() - 4)
            else:
                h = 4 + i * 2
            x = i * (bw + gap)
            y = self.height() - h
            painter.drawRoundedRect(QRectF(x, y, bw, h), 1.2, 1.2)


class _CoverFadeMixin:
    """Rounded cover thumb + soft row chrome nested inside the glass content pane."""

    COVER_RADIUS = RADIUS_COVER
    ART_SIZE = 48
    _cover_url: str = ""
    _cover_image: QImage | None = None
    _cover_pix: QPixmap | None = None
    _art: QLabel | None = None
    _hovered: bool = False

    def _paint_row_chrome(
        self, painter: QPainter, *, playing: bool = False, hovered: bool | None = None
    ) -> QPainterPath:
        # Soft nested radius (parent glass ≈28–29) — paint fill so corners read on macOS.
        if hovered is None:
            hovered = bool(getattr(self, "_hovered", False))
        rect = QRectF(self.rect()).adjusted(1.5, 1.0, -1.5, -1.0)
        radius = float(RADIUS_ROW)
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        painter.setPen(Qt.PenStyle.NoPen)
        if playing:
            painter.setBrush(QColor(72, 72, 72, 110))
            painter.drawPath(path)
        elif hovered:
            painter.setBrush(QColor(255, 255, 255, 16))
            painter.drawPath(path)
        else:
            painter.setBrush(QColor(255, 255, 255, 7))
            painter.drawPath(path)
        return path

    def _arm_row_hover(self) -> None:
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._hovered = False

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def cover_url(self) -> str:
        return self._cover_url

    def set_cover_url(self, url: str) -> None:
        url = (url or "").strip()
        if url == self._cover_url:
            return
        self._cover_url = url
        if not url:
            self.set_cover_image(None)

    def set_cover_image(self, image: QImage | None) -> None:
        if image is not None and not image.isNull():
            self._cover_image = image
        else:
            self._cover_image = None
        self._cover_pix = None
        self._refresh_art_thumb()
        self.update()

    def has_cover(self) -> bool:
        return self._cover_image is not None and not self._cover_image.isNull()

    def _refresh_art_thumb(self) -> None:
        if self._art is None:
            return
        side = self.ART_SIZE
        ratio = self.devicePixelRatioF()
        px = max(1, int(side * ratio))
        canvas = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(QColor(255, 255, 255, 16))
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.has_cover():
            scaled = self._cover_image.scaled(
                px,
                px,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            left = max(0, (scaled.width() - px) // 2)
            top = max(0, (scaled.height() - px) // 2)
            p.drawImage(0, 0, scaled.copy(left, top, px, px))
        else:
            p.setPen(QColor(255, 255, 255, 70))
            p.setFont(ui_font(16, bold=True))
            p.drawText(QRectF(0, 0, px, px), int(Qt.AlignmentFlag.AlignCenter), "♪")
        mask = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        mask.fill(Qt.GlobalColor.transparent)
        mp = QPainter(mask)
        mp.setRenderHint(QPainter.RenderHint.Antialiasing)
        mp.setBrush(QColor(255, 255, 255))
        mp.setPen(Qt.PenStyle.NoPen)
        r = float(self.COVER_RADIUS) * ratio
        mp.drawRoundedRect(QRectF(0, 0, px, px), r, r)
        mp.end()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, mask)
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        self._art.setPixmap(pix)

    def _paint_cover_fade(self, painter: QPainter, clip: QPainterPath | None = None) -> None:
        # Kept for API compatibility — thumbs are drawn via `_art`.
        return


class QueueRow(_CoverFadeMixin, QWidget):
    """One queued Spotify link — title, artist, soft status, retry/remove."""

    removed = None  # set per-instance as a callable
    retried = None  # set per-instance as a callable (failed → retry)
    playlist_menu = None  # callable(QMenu, self)
    ROW_H = 68
    ACTION = LUCIDE_HIT_SM

    def __init__(
        self,
        url: str,
        title: str = "",
        artist: str = "",
        parent: QWidget | None = None,
        *,
        cover_url: str = "",
    ):
        super().__init__(parent)
        self.url = url
        self.title = (title or "").strip()
        self.artist = (artist or "").strip()
        self.status = "queued"
        self._cover_url = ""
        self._cover_image = None
        self._cover_pix = None
        self._art = None
        self.setFixedHeight(self.ROW_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._arm_row_hover()

        # Grid: art · text · chip · actions
        grid = QGridLayout(self)
        grid.setContentsMargins(ROW_PAD_X, ROW_PAD_Y, ROW_PAD_X, ROW_PAD_Y)
        grid.setHorizontalSpacing(SPACE_MD)
        grid.setVerticalSpacing(SPACE_XS // 2)
        grid.setColumnStretch(1, 1)
        grid.setColumnMinimumWidth(2, 54)
        grid.setColumnMinimumWidth(4, self.ACTION)

        self._art = QLabel()
        self._art.setFixedSize(self.ART_SIZE, self.ART_SIZE)
        self._art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        grid.addWidget(self._art, 0, 0, 2, 1, Qt.AlignmentFlag.AlignVCenter)
        self._refresh_art_thumb()

        self._title = QLabel(self._headline())
        self._title.setFont(ui_font(13, bold=True))
        self._title.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};background:transparent;padding:0;margin:0;}}"
        )
        self._title.setWordWrap(False)
        self._title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._title.setMinimumHeight(self._title.fontMetrics().height() + 2)
        grid.addWidget(self._title, 0, 1)

        self._sub = QLabel(self._subtitle())
        self._sub.setFont(ui_font(11))
        self._sub.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};background:transparent;padding:0;margin:0;}}"
        )
        self._sub.setWordWrap(False)
        self._sub.setMinimumHeight(self._sub.fontMetrics().height() + 2)
        grid.addWidget(self._sub, 1, 1)

        self._chip = QLabel("Queued")
        self._chip.setFont(ui_font(11))
        self._chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._chip.setFixedHeight(24)
        self._chip.setMinimumWidth(54)
        grid.addWidget(self._chip, 0, 2, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self._retry = LucideIconButton(
            "rotate-ccw", self, size=self.ACTION, icon=LUCIDE_GLYPH_SM
        )
        self._retry.setToolTip("Retry download")
        self._retry.setAccessibleName("Retry")
        self._retry.clicked.connect(self._emit_retried)
        self._retry.hide()
        grid.addWidget(self._retry, 0, 3, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self._remove = LucideIconButton(
            "x", self, size=self.ACTION, icon=LUCIDE_GLYPH_SM
        )
        self._remove.setToolTip("Remove")
        self._remove.setAccessibleName("Remove")
        self._remove.clicked.connect(self._emit_removed)
        grid.addWidget(self._remove, 0, 4, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        # Compat: old status-dot mark (hidden — status lives in the chip).
        self._mark = QLabel()
        self._mark.hide()

        self.set_status("queued")
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_custom_menu)
        if cover_url:
            self.set_cover_url(cover_url)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = self._paint_row_chrome(painter)
        self._paint_cover_fade(painter, clip)
        painter.end()
        super().paintEvent(event)

    def sizeHint(self) -> QSize:
        return QSize(320, self.ROW_H)

    def _headline(self) -> str:
        return self.title or "Spotify track"

    def _subtitle(self) -> str:
        if self.artist:
            return self.artist
        return self.url.replace("https://open.spotify.com/", "")

    def _on_custom_menu(self, pos) -> None:
        menu = make_app_menu(self)
        if callable(self.playlist_menu):
            add = menu.addMenu(lucide_icon("plus"), "Add to Playlist")
            add.setStyleSheet(MENU_QSS)
            self.playlist_menu(add, self)
            menu.addSeparator()
        remove = QAction(lucide_icon("x"), "Remove", menu)
        remove.triggered.connect(self._emit_removed)
        menu.addAction(remove)
        popup_menu(menu, self.mapToGlobal(pos), host=self)

    def _emit_removed(self) -> None:
        if callable(self.removed):
            self.removed(self)

    def _emit_retried(self) -> None:
        if callable(self.retried):
            self.retried(self)

    def set_status(self, status: str) -> None:
        self.status = status
        styles = {
            "queued": ("Queued", "rgba(255,255,255,0.08)", "rgba(255,255,255,0.55)", "rgba(255,255,255,0.35)"),
            "downloading": ("Live", "rgba(255,255,255,0.16)", "rgba(255,255,255,0.95)", "rgba(255,255,255,0.95)"),
            "done": ("Done", "rgba(255,255,255,0.14)", "rgba(255,255,255,0.85)", "rgba(255,255,255,0.55)"),
            "failed": ("Issue", "rgba(255,255,255,0.06)", "rgba(255,255,255,0.65)", "rgba(255,255,255,0.28)"),
            "skipped": ("Skip", "rgba(255,255,255,0.06)", "rgba(255,255,255,0.55)", "rgba(255,255,255,0.28)"),
        }
        label, bg, fg, mark = styles.get(status, styles["queued"])
        self._chip.setText(label)
        self._chip.setStyleSheet(
            f"QLabel{{background:{bg};color:{fg};border-radius:{RADIUS_CHIP}px;padding:0 10px;}}"
        )
        self._mark.setStyleSheet(
            f"QLabel{{background:{mark};border-radius:4px;}}"
        )
        self._remove.setEnabled(status in ("queued", "failed", "skipped", "done"))
        show_retry = status == "failed"
        self._retry.setVisible(show_retry)
        self._retry.setEnabled(show_retry)
        lay = self.layout()
        if isinstance(lay, QGridLayout):
            lay.setColumnMinimumWidth(3, self.ACTION if show_retry else 0)


class HistoryRow(_CoverFadeMixin, QWidget):
    """Downloaded track in History — cover fade, click-to-play, context-menu remove."""

    played = None  # callable(self)
    removed = None  # callable(self)
    # callable(QMenu, self) — host fills "Add to Playlist" submenu
    playlist_menu = None
    remove_label = "Remove from History"
    ROW_H = 68

    def __init__(
        self,
        title: str = "",
        artist: str = "",
        *,
        path: str = "",
        url: str = "",
        cover_url: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.title = (title or "").strip()
        self.artist = (artist or "").strip()
        self.path = (path or "").strip()
        self.url = (url or "").strip()
        self._playing = False
        self._cover_url = ""
        self._cover_image = None
        self._cover_pix = None
        self._art = None
        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.setInterval(480)
        self._hold_timer.timeout.connect(self._show_context_menu)
        self._press_pos = None
        self.setFixedHeight(self.ROW_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._arm_row_hover()
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_custom_menu)

        grid = QGridLayout(self)
        grid.setContentsMargins(ROW_PAD_X, ROW_PAD_Y, ROW_PAD_X, ROW_PAD_Y)
        grid.setHorizontalSpacing(SPACE_MD)
        grid.setVerticalSpacing(SPACE_XS // 2)
        grid.setColumnStretch(2, 1)

        self._eq = MiniEqualizer(self)
        self._eq.setFixedWidth(14)
        self._eq.hide()
        grid.addWidget(self._eq, 0, 0, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self._glyph = QLabel("")
        self._glyph.hide()

        self._art = QLabel()
        self._art.setFixedSize(self.ART_SIZE, self.ART_SIZE)
        self._art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        grid.addWidget(self._art, 0, 1, 2, 1, Qt.AlignmentFlag.AlignVCenter)
        self._refresh_art_thumb()

        self._title = QLabel(self.title or "Track")
        self._title.setFont(ui_font(13, bold=True))
        self._title.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};background:transparent;padding:0;margin:0;}}"
        )
        self._title.setWordWrap(False)
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        grid.addWidget(self._title, 0, 2)

        self._sub = QLabel(self.artist or "Downloaded")
        self._sub.setFont(ui_font(11))
        self._sub.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};background:transparent;padding:0;margin:0;}}"
        )
        self._sub.setWordWrap(False)
        self._sub.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        grid.addWidget(self._sub, 1, 2)

        self._playing_chip = QLabel("Playing")
        self._playing_chip.setFont(ui_font(10, bold=True))
        self._playing_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._playing_chip.setFixedHeight(24)
        self._playing_chip.setStyleSheet(
            f"QLabel{{background:rgba(255,255,255,0.12);color:{TEXT_PRIMARY};"
            f"border-radius:{RADIUS_CHIP}px;padding:0 10px;}}"
        )
        self._playing_chip.hide()
        grid.addWidget(self._playing_chip, 0, 3, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self._more = LucideIconButton(
            "more-horizontal", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self._more.setToolTip("More")
        self._more.clicked.connect(lambda: self._show_context_menu())
        grid.addWidget(self._more, 0, 4, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        if cover_url:
            self.set_cover_url(cover_url)
        self.set_playing(False)

    def sizeHint(self) -> QSize:
        return QSize(320, self.ROW_H)

    def set_playing(self, playing: bool) -> None:
        self._playing = bool(playing)
        if self._playing:
            self._eq.show()
            self._eq.set_active(True)
            self._playing_chip.show()
        else:
            self._eq.set_active(False)
            self._eq.hide()
            self._playing_chip.hide()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        clip = self._paint_row_chrome(painter, playing=self._playing)
        self._paint_cover_fade(painter, clip)
        painter.end()
        super().paintEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_pos = event.position().toPoint()
            self._hold_timer.start()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._press_pos is not None and self._hold_timer.isActive():
            if (event.position().toPoint() - self._press_pos).manhattanLength() > 8:
                self._hold_timer.stop()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        held = self._hold_timer.isActive()
        self._hold_timer.stop()
        if event.button() == Qt.MouseButton.LeftButton and held:
            if callable(self.played):
                self.played(self)
                return
        super().mouseReleaseEvent(event)

    def _on_custom_menu(self, pos) -> None:
        self._show_context_menu(global_pos=self.mapToGlobal(pos))

    def _show_context_menu(self, global_pos=None) -> None:
        self._hold_timer.stop()
        menu = make_app_menu(self)
        if callable(self.playlist_menu):
            add = menu.addMenu(lucide_icon("plus"), "Add to Playlist")
            add.setStyleSheet(MENU_QSS)
            self.playlist_menu(add, self)
            menu.addSeparator()
        label = self.remove_label or "Remove"
        icon_kind = "library" if "Library" in label else "x"
        remove = QAction(lucide_icon(icon_kind), label, menu)
        remove.triggered.connect(self._emit_removed)
        menu.addAction(remove)
        if global_pos is None:
            global_pos = self.mapToGlobal(self.rect().center())
        popup_menu(menu, global_pos, host=self)

    def _emit_removed(self) -> None:
        if callable(self.removed):
            self.removed(self)


class PlayerBar(QFrame):
    """Glass bottom player — track meta, transport, volume."""

    play_toggled = pyqtSignal()
    previous_clicked = pyqtSignal()
    next_clicked = pyqtSignal()
    seek_requested = pyqtSignal(float)  # 0..1
    repeat_mode_changed = pyqtSignal(str)  # off | list | one
    soft_switch_changed = pyqtSignal(bool)
    reveal_track_requested = pyqtSignal()
    volume_changed = pyqtSignal(float)  # 0..1

    HEIGHT = 92
    _REPEAT_CYCLE = ("list", "one", "off")

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PlayerBar")
        self.setFixedHeight(self.HEIGHT)
        self._repeat_mode = "list"
        self._soft_switch = False
        self._cover_image = None
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(
            "QFrame#PlayerBar{"
            f"background:{BG_PLAYER};"
            "border:none;"
            f"border-radius:{RADIUS_GLASS}px;}}"
            f"QLabel{{background:transparent;color:{TEXT_PRIMARY};}}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_LG, SPACE_MD, SPACE_LG, SPACE_MD)
        root.setSpacing(0)

        row = QHBoxLayout()
        row.setSpacing(SPACE_MD)
        row.setContentsMargins(0, 0, 0, 0)

        self._art = QLabel()
        self._art.setFixedSize(48, 48)
        self._art.setStyleSheet(
            f"QLabel{{background:rgba(255,255,255,0.08);border-radius:{RADIUS_COVER}px;}}"
        )
        row.addWidget(self._art, 0, Qt.AlignmentFlag.AlignVCenter)
        self._set_art_placeholder()

        self._meta = QFrame(self)
        self._meta.setObjectName("playerMeta")
        self._meta.setCursor(Qt.CursorShape.PointingHandCursor)
        self._meta.setStyleSheet("QFrame#playerMeta{background:transparent;border:none;}")
        self._meta.setToolTip("Show this track in History")
        meta = QVBoxLayout(self._meta)
        meta.setSpacing(SPACE_XS // 2)
        meta.setContentsMargins(0, 0, SPACE_SM, 0)
        meta.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.title = QLabel("Nothing playing")
        self.title.setFont(ui_font(13, bold=True))
        self.title.setStyleSheet(f"QLabel{{color:{TEXT_PRIMARY};}}")
        self.title.setWordWrap(False)
        self.artist = QLabel("Pick a track from History")
        self.artist.setFont(ui_font(11))
        self.artist.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};}}")
        self.artist.setWordWrap(False)
        meta.addWidget(self.title)
        meta.addWidget(self.artist)
        row.addWidget(self._meta, 1, Qt.AlignmentFlag.AlignVCenter)
        self._meta.mouseReleaseEvent = self._meta_clicked  # type: ignore[method-assign]

        transport = QHBoxLayout()
        transport.setSpacing(SPACE_SM)
        transport.setContentsMargins(0, 0, 0, 0)
        transport.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.shuffle_btn = LucideIconButton(
            "shuffle", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.shuffle_btn.setEnabled(False)
        self.prev_btn = LucideIconButton(
            "skip-back", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.play_btn = LucideIconButton(
            "play", self, size=LUCIDE_HIT_LG, icon=LUCIDE_GLYPH_LG
        )
        self.play_btn.setStyleSheet(
            "QPushButton{"
            "background:rgba(255,255,255,0.18);"
            "border:none;"
            f"border-radius:{LUCIDE_HIT_LG // 2}px;}}"
            "QPushButton:hover{background:rgba(255,255,255,0.28);}"
            "QPushButton:pressed{background:rgba(255,255,255,0.36);}"
        )
        self.next_btn = LucideIconButton(
            "skip-forward", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.repeat_btn = LucideIconButton(
            "repeat", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.repeat_btn.setCheckable(True)
        for btn in (
            self.shuffle_btn,
            self.prev_btn,
            self.play_btn,
            self.next_btn,
            self.repeat_btn,
        ):
            transport.addWidget(btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self.play_btn.clicked.connect(self.play_toggled.emit)
        self.prev_btn.clicked.connect(self.previous_clicked.emit)
        self.next_btn.clicked.connect(self.next_clicked.emit)
        self.repeat_btn.clicked.connect(self._cycle_repeat)
        row.addLayout(transport, 0)

        from PyQt6.QtWidgets import QSlider

        vol_wrap = QHBoxLayout()
        vol_wrap.setSpacing(SPACE_SM)
        vol_wrap.setContentsMargins(SPACE_SM, 0, 0, 0)
        vol_wrap.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._vol_icon = LucideIconButton(
            "volume", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self._vol_icon.setEnabled(False)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setObjectName("playerVolume")
        self.volume.setRange(0, 100)
        self.volume.setValue(100)
        self.volume.setFixedWidth(96)
        self.volume.setFixedHeight(28)
        self.volume.setStyleSheet(
            "QSlider::groove:horizontal{height:4px;background:rgba(255,255,255,0.14);border-radius:2px;}"
            "QSlider::handle:horizontal{width:12px;height:12px;margin:-4px 0;"
            "background:#FFFFFF;border-radius:6px;}"
            "QSlider::sub-page:horizontal{background:rgba(255,255,255,0.7);border-radius:2px;}"
        )
        self.volume.valueChanged.connect(lambda v: self.volume_changed.emit(v / 100.0))
        vol_wrap.addWidget(self._vol_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        vol_wrap.addWidget(self.volume, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(vol_wrap, 0)

        self.menu_btn = LucideIconButton(
            "more-horizontal", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.menu_btn.setToolTip("Playback options")
        self.menu_btn.clicked.connect(self._open_options_menu)
        row.addWidget(self.menu_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(row, 1)

        # Timeline sits below controls with clear breathing room (was glued to the edge).
        progress_wrap = QVBoxLayout()
        progress_wrap.setContentsMargins(0, SPACE_MD, 0, 0)
        progress_wrap.setSpacing(0)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setStyleSheet(
            "QProgressBar{background:rgba(255,255,255,0.10);border:none;border-radius:2px;}"
            "QProgressBar::chunk{background:rgba(255,255,255,0.85);border-radius:2px;}"
        )
        self.progress.setCursor(Qt.CursorShape.PointingHandCursor)
        self.progress.installEventFilter(self)
        progress_wrap.addWidget(self.progress)
        root.addLayout(progress_wrap, 0)
        self._scrubbing = False
        self._refresh_repeat_btn()

    def _set_art_placeholder(self) -> None:
        side = 48
        ratio = self.devicePixelRatioF()
        px = int(side * ratio)
        canvas = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(QColor(255, 255, 255, 18))
        p = QPainter(canvas)
        p.setPen(QColor(255, 255, 255, 70))
        p.setFont(ui_font(16, bold=True))
        p.drawText(QRectF(0, 0, px, px), int(Qt.AlignmentFlag.AlignCenter), "♪")
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        self._art.setPixmap(pix)

    def set_cover_image(self, image: QImage | None) -> None:
        self._cover_image = image if image is not None and not image.isNull() else None
        if self._cover_image is None:
            self._set_art_placeholder()
            return
        side = 48
        ratio = self.devicePixelRatioF()
        px = int(side * ratio)
        scaled = self._cover_image.scaled(
            px,
            px,
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        left = max(0, (scaled.width() - px) // 2)
        top = max(0, (scaled.height() - px) // 2)
        cropped = scaled.copy(left, top, px, px)
        canvas = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(0, 0, cropped)
        mask = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        mask.fill(Qt.GlobalColor.transparent)
        mp = QPainter(mask)
        mp.setRenderHint(QPainter.RenderHint.Antialiasing)
        mp.setBrush(QColor(255, 255, 255))
        mp.setPen(Qt.PenStyle.NoPen)
        mp.drawRoundedRect(
            QRectF(0, 0, px, px), RADIUS_COVER * ratio, RADIUS_COVER * ratio
        )
        mp.end()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, mask)
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        self._art.setPixmap(pix)

    def set_track(self, title: str, artist: str = "") -> None:
        self.title.setText((title or "Track").strip() or "Track")
        self.artist.setText((artist or "").strip() or "Downloaded")

    def _meta_clicked(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.reveal_track_requested.emit()
            return
        QFrame.mouseReleaseEvent(self._meta, event)

    def set_playing(self, playing: bool) -> None:
        self.play_btn._kind = "pause" if playing else "play"
        self.play_btn.setToolTip("Pause" if playing else "Play")
        self.play_btn.setAccessibleName("Pause" if playing else "Play")
        self.play_btn.update()

    def set_progress(self, ratio: float) -> None:
        if self._scrubbing:
            return
        self.progress.setValue(int(max(0.0, min(1.0, ratio)) * 1000))

    def set_repeat_mode(self, mode: str) -> None:
        mode = (mode or "list").strip().lower()
        if mode not in self._REPEAT_CYCLE:
            mode = "list"
        self._repeat_mode = mode
        self._refresh_repeat_btn()

    def repeat_mode(self) -> str:
        return self._repeat_mode

    def set_soft_switch(self, on: bool) -> None:
        self._soft_switch = bool(on)

    def soft_switch(self) -> bool:
        return self._soft_switch

    def _cycle_repeat(self) -> None:
        idx = self._REPEAT_CYCLE.index(self._repeat_mode)
        self._repeat_mode = self._REPEAT_CYCLE[(idx + 1) % len(self._REPEAT_CYCLE)]
        self._refresh_repeat_btn()
        self.repeat_mode_changed.emit(self._repeat_mode)

    def _refresh_repeat_btn(self) -> None:
        mode = self._repeat_mode
        kind = {"list": "repeat", "one": "repeat-1", "off": "repeat-off"}[mode]
        tip = {
            "list": "Repeat list",
            "one": "Repeat one",
            "off": "Repeat off",
        }[mode]
        self.repeat_btn._kind = kind
        self.repeat_btn.setToolTip(tip)
        self.repeat_btn.setAccessibleName(tip)
        self.repeat_btn.setChecked(mode != "off")
        self.repeat_btn.update()

    def _open_options_menu(self) -> None:
        menu = make_app_menu(self)
        soft = QAction(
            lucide_icon("clock"),
            "Soft switch · last 3 seconds",
            menu,
        )
        soft.setCheckable(True)
        soft.setChecked(self._soft_switch)
        soft.toggled.connect(self._on_soft_switch_toggled)
        menu.addAction(soft)
        origin = self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft())
        popup_menu(menu, origin, host=self)

    def _on_soft_switch_toggled(self, on: bool) -> None:
        self._soft_switch = bool(on)
        self.soft_switch_changed.emit(self._soft_switch)

    def eventFilter(self, obj, event) -> bool:
        if obj is self.progress:
            et = event.type()
            from PyQt6.QtCore import QEvent

            if et in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove):
                if et == QEvent.Type.MouseButtonPress:
                    self._scrubbing = True
                if self._scrubbing and event.buttons():
                    self._seek_from_progress(event.position().x())
                    return True
            if et == QEvent.Type.MouseButtonRelease and self._scrubbing:
                self._scrubbing = False
                self._seek_from_progress(event.position().x())
                return True
        return super().eventFilter(obj, event)

    def _seek_from_progress(self, x: float) -> None:
        w = max(1, self.progress.width())
        ratio = max(0.0, min(1.0, x / w))
        self.progress.setValue(int(ratio * 1000))
        self.seek_requested.emit(ratio)


class FadeScrollList(QListWidget):
    """List with an overlay scrollbar that stays invisible at rest and faint while scrolling."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setUniformItemSizes(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._sb_alpha = 0
        self._fade_timer = QTimer(self)
        self._fade_timer.setSingleShot(True)
        self._fade_timer.setInterval(850)
        self._fade_timer.timeout.connect(lambda: self._set_sb_alpha(0))
        sb = self.verticalScrollBar()
        sb.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)
        sb.valueChanged.connect(self._on_scroll)
        self._set_sb_alpha(0)

    def _on_scroll(self, *_args) -> None:
        self._set_sb_alpha(42)
        self._fade_timer.start()

    def enterEvent(self, event) -> None:
        if self._sb_alpha == 0 and self.verticalScrollBar().maximum() > 0:
            self._set_sb_alpha(22)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self._fade_timer.isActive():
            self._set_sb_alpha(0)
        super().leaveEvent(event)

    def _set_sb_alpha(self, alpha: int) -> None:
        self._sb_alpha = max(0, min(255, int(alpha)))
        a = self._sb_alpha
        self.verticalScrollBar().setStyleSheet(
            "QScrollBar:vertical{"
            "background:transparent;width:5px;margin:2px 1px 2px 0;}"
            "QScrollBar::handle:vertical{"
            f"background:rgba(255,255,255,{a});"
            "border-radius:2px;min-height:24px;}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}"
        )


class SegmentedTabs(QFrame):
    """Web `.segments` pill group — painted (macOS QSS radius on QPushButton is ignored)."""

    changed = pyqtSignal(int)
    _TRACK_R = 22.0
    _PILL_R = 18.0

    def __init__(self, labels: list[str], parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SegmentedTabs")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # Align with PaintedPillButton height 36 + track padding.
        self.setFixedHeight(44)
        self._index = 0
        self._badges: dict[int, str] = {}
        self.setStyleSheet("QFrame#SegmentedTabs{background:transparent;border:none;}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(SPACE_XS, SPACE_XS, SPACE_XS, SPACE_XS)
        lay.setSpacing(SPACE_XS // 2)
        self._buttons: list[QPushButton] = []
        for i, label in enumerate(labels):
            btn = QPushButton(label)
            btn.setObjectName(f"segTab{i}")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setFont(ui_font(13, bold=True))
            btn.setFlat(True)
            btn.setFixedHeight(36)
            btn.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            btn.setSizePolicy(
                QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed
            )
            btn.clicked.connect(lambda _=False, idx=i: self.set_index(idx))
            btn.installEventFilter(self)
            lay.addWidget(btn, 0)
            self._buttons.append(btn)
        lay.addStretch(1)
        self._polish()

    def count(self) -> int:
        return len(self._buttons)

    def current_index(self) -> int:
        return self._index

    def set_badge(self, index: int, text: str = "") -> None:
        self._badges[index] = (text or "").strip()
        self._polish()

    def set_index(self, index: int, *, emit: bool = True) -> None:
        index = max(0, min(len(self._buttons) - 1, int(index)))
        changed = index != self._index
        self._index = index
        self._polish()
        if emit and changed:
            self.changed.emit(self._index)

    def eventFilter(self, obj, event) -> bool:
        if obj in self._buttons and event.type() in (
            QEvent.Type.Enter,
            QEvent.Type.Leave,
            QEvent.Type.HoverEnter,
            QEvent.Type.HoverLeave,
        ):
            self.update()
        return super().eventFilter(obj, event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        track = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(22, 22, 22))
        painter.drawRoundedRect(track, self._TRACK_R, self._TRACK_R)
        # Hover ghost
        for i, btn in enumerate(self._buttons):
            if i == self._index or not btn.underMouse():
                continue
            hr = QRectF(btn.geometry()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 14))
            painter.drawRoundedRect(hr, self._PILL_R, self._PILL_R)
        # Active pill
        if 0 <= self._index < len(self._buttons):
            geo = QRectF(self._buttons[self._index].geometry()).adjusted(
                0.5, 0.5, -0.5, -0.5
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(54, 54, 54))
            painter.drawRoundedRect(geo, self._PILL_R, self._PILL_R)

    def _polish(self) -> None:
        defaults = ["Queue", "History", "Playlists"]
        for i, btn in enumerate(self._buttons):
            active = i == self._index
            stored = btn.property("baseLabel")
            if not stored:
                raw = btn.text().split(" · ")[0].strip()
                stored = raw or (defaults[i] if i < len(defaults) else btn.text())
                btn.setProperty("baseLabel", stored)
            badge = self._badges.get(i, "")
            label = f"{stored} · {badge}" if badge else stored
            btn.setText(label)
            # Transparent fill — pill is painted by the parent frame.
            color = TEXT_PRIMARY if active else TEXT_SECONDARY
            weight = "650" if active else "500"
            btn.setStyleSheet(
                "QPushButton{"
                f"background:transparent;color:{color};font-weight:{weight};"
                "border:none;padding:0 18px;}"
            )
        self.update()


class SoftNavButton(QPushButton):
    """Side-nav row — painted radius (macOS QSS on QPushButton stays square)."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._nav_active = False
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFlat(True)
        self.setStyleSheet("QPushButton{background:transparent;border:none;}")

    def set_nav_active(self, on: bool) -> None:
        self._nav_active = bool(on)
        self.update()

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = float(RADIUS_NAV)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._nav_active:
            grad = QLinearGradient(rect.topLeft(), rect.topRight())
            grad.setColorAt(0.0, QColor(70, 70, 70))
            grad.setColorAt(0.66, QColor(32, 32, 32))
            painter.setBrush(grad)
            painter.drawRoundedRect(rect, r, r)
        elif self.underMouse():
            painter.setBrush(QColor(255, 255, 255, 14))
            painter.drawRoundedRect(rect, r, r)
        painter.end()
        # Children (icon + label) paint themselves; skip QPushButton chrome.


class SideNav(QFrame):
    """Web sidebar — brand, primary nav, Settings/About."""

    navigated = pyqtSignal(str)
    live_clicked = pyqtSignal()  # kept for wire-compat; card removed

    PRIMARY = (
        ("home", "home", "Home"),
        ("search", "search", "Search"),
        ("library", "library", "Library"),
        ("playlists", "list", "Playlists"),
        ("downloads", "download", "Downloads"),
    )
    BOTTOM = (
        ("settings", "settings", "Settings"),
        ("about", "info", "About Shazify"),
    )

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SideNav")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(220)
        self._active = "home"
        self._buttons: dict[str, SoftNavButton] = {}
        self.setStyleSheet(
            f"QFrame#SideNav{{{GLASS_PANEL_QSS}background:{BG_SIDEBAR};}}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_LG, SPACE_LG, SPACE_LG, SPACE_MD)
        root.setSpacing(SPACE_SM)

        brand = QHBoxLayout()
        brand.setSpacing(SPACE_MD)
        logo_wrap = QLabel()
        logo_wrap.setFixedSize(35, 35)
        logo_wrap.setStyleSheet(
            "QLabel{background:#f7f7f7;border-radius:17px;}"
        )
        logo_wrap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Dark mark on light disc
        logo_wrap.setPixmap(shazify_mark_pixmap(22, ink=QColor(16, 16, 16), tile=False, dpr=3.0))
        brand.addWidget(logo_wrap, 0, Qt.AlignmentFlag.AlignVCenter)
        name = QLabel("Shazify")
        name.setFont(ui_font(22, bold=True))
        name.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;letter-spacing:-0.5px;")
        brand.addWidget(name, 0, Qt.AlignmentFlag.AlignVCenter)
        brand.addStretch(1)
        root.addLayout(brand)
        root.addSpacing(SPACE_XL)

        for key, icon, label in self.PRIMARY:
            btn = self._make_nav_btn(key, icon, label)
            root.addWidget(btn)
            self._buttons[key] = btn

        root.addStretch(1)
        for key, icon, label in self.BOTTOM:
            btn = self._make_nav_btn(key, icon, label, small=True)
            root.addWidget(btn)
            self._buttons[key] = btn

        self._polish()

    def _make_nav_btn(
        self, key: str, icon: str, label: str, *, small: bool = False
    ) -> SoftNavButton:
        btn = SoftNavButton()
        btn.setObjectName(f"nav_{key}")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setMinimumHeight(52 if not small else 48)
        row = QHBoxLayout(btn)
        row.setContentsMargins(SPACE_MD, 0, SPACE_MD, 0)
        row.setSpacing(SPACE_MD)
        glyph = LucideIconButton(
            icon, btn, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        glyph.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        glyph.setStyleSheet("QPushButton{background:transparent;border:none;}")
        glyph.setObjectName(f"navIcon_{key}")
        row.addWidget(glyph, 0, Qt.AlignmentFlag.AlignVCenter)
        text = QLabel(label)
        text.setObjectName(f"navLabel_{key}")
        text.setFont(ui_font(14 if small else 16, bold=True))
        text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        text.setStyleSheet("QLabel{background:transparent;}")
        row.addWidget(text, 1, Qt.AlignmentFlag.AlignVCenter)
        btn.setProperty("navIcon", glyph)
        btn.setProperty("navLabel", text)
        btn.clicked.connect(lambda _=False, k=key: self._activate(k))
        return btn

    def set_version(self, text: str) -> None:
        """No-op — version chip removed from the side nav."""
        return

    def set_live_active(self, on: bool) -> None:
        """No-op — Live card removed; Auto-download lives on the preview panel."""
        return

    def set_active(self, key: str) -> None:
        if key in self._buttons:
            self._active = key
            self._polish()

    def _activate(self, key: str) -> None:
        if key in ("settings", "about", "search"):
            self.navigated.emit(key)
            return
        self._active = key
        self._polish()
        self.navigated.emit(key)

    def _polish(self) -> None:
        for key, btn in self._buttons.items():
            active = key == self._active
            btn.set_nav_active(active)
            label = btn.property("navLabel")
            if isinstance(label, QLabel):
                if active:
                    label.setStyleSheet(
                        f"QLabel{{background:transparent;color:{TEXT_PRIMARY};font-weight:650;}}"
                    )
                else:
                    label.setStyleSheet(
                        f"QLabel{{background:transparent;color:{TEXT_SECONDARY};}}"
                    )


class HomeHero(QFrame):
    """Full-bleed cover banner — left gradient, title, Play / heart / more, dots."""

    play_requested = pyqtSignal()
    add_queue_requested = pyqtSignal()
    open_downloads = pyqtSignal()
    slide_changed = pyqtSignal(int)

    RADIUS = 24
    HEIGHT = 248

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("homeHero")
        self.setMinimumHeight(self.HEIGHT)
        self.setMaximumHeight(self.HEIGHT + 28)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QFrame#homeHero{background:transparent;border:none;}")
        self._cover: QImage | None = None
        self._cover_url = ""
        self._slide = 0
        self._slide_count = 1

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_2XL, SPACE_2XL, SPACE_2XL, SPACE_XL)
        root.setSpacing(0)
        root.addStretch(1)

        self.hero_title = QLabel("Nothing playing")
        self.hero_title.setFont(ui_font(34, bold=True))
        self.hero_title.setWordWrap(True)
        self.hero_title.setStyleSheet(
            f"color:{TEXT_PRIMARY};background:transparent;"
        )
        self.hero_title.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        root.addWidget(self.hero_title)

        self.hero_sub = QLabel("Play something on Spotify or open your library")
        self.hero_sub.setFont(ui_font(15))
        self.hero_sub.setStyleSheet(
            f"color:{TEXT_SECONDARY};background:transparent;"
        )
        self.hero_sub.setWordWrap(True)
        self.hero_sub.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        root.addWidget(self.hero_sub)
        root.addSpacing(SPACE_LG)

        actions = QHBoxLayout()
        actions.setSpacing(SPACE_MD)
        actions.setContentsMargins(0, 0, 0, 0)
        self.hero_play = HeroPlayButton(self)
        self.hero_play.clicked.connect(self.play_requested.emit)
        actions.addWidget(self.hero_play, 0, Qt.AlignmentFlag.AlignVCenter)

        self.hero_add = LucideIconButton(
            "heart", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.hero_add.setToolTip("Add to queue")
        self.hero_add.setAccessibleName("Add to queue")
        self.hero_add.setStyleSheet(
            "QPushButton{"
            "background:rgba(0,0,0,0.42);"
            "border:none;"
            f"border-radius:{LUCIDE_HIT // 2}px;}}"
            "QPushButton:hover{background:rgba(0,0,0,0.55);}"
            "QPushButton:pressed{background:rgba(0,0,0,0.65);}"
        )
        self.hero_add.clicked.connect(self.add_queue_requested.emit)
        actions.addWidget(self.hero_add, 0, Qt.AlignmentFlag.AlignVCenter)

        self.hero_dl = LucideIconButton(
            "more-horizontal", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.hero_dl.setToolTip("Downloads")
        self.hero_dl.setAccessibleName("More")
        self.hero_dl.setStyleSheet(self.hero_add.styleSheet())
        self.hero_dl.clicked.connect(self.open_downloads.emit)
        actions.addWidget(self.hero_dl, 0, Qt.AlignmentFlag.AlignVCenter)
        actions.addStretch(1)
        root.addLayout(actions)

        # Compat aliases used by older wiring / tests
        self.hero_more = self.hero_dl

    def set_text(self, title: str, artist: str = "") -> None:
        self.hero_title.setText((title or "").strip() or "Nothing playing")
        self.hero_sub.setText(
            (artist or "").strip()
            or "Play something on Spotify or open your library"
        )

    def cover_url(self) -> str:
        return self._cover_url

    def set_cover_url(self, url: str) -> None:
        self._cover_url = (url or "").strip()
        if not self._cover_url:
            self.set_cover_image(None)

    def set_cover_image(self, image: QImage | None) -> None:
        if image is not None and not image.isNull():
            self._cover = image
        else:
            self._cover = None
        self.update()

    def set_slide_meta(self, index: int, count: int) -> None:
        self._slide = max(0, int(index))
        self._slide_count = max(1, int(count))
        self.update()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._slide_count > 1:
            # Tap dots zone (bottom-right) to advance slides.
            p = event.position()
            if p.y() >= self.height() - 28 and p.x() >= self.width() - 90:
                nxt = (self._slide + 1) % self._slide_count
                self.slide_changed.emit(nxt)
                return
        super().mousePressEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        r = float(self.RADIUS)
        clip = QPainterPath()
        clip.addRoundedRect(rect, r, r)
        painter.setClipPath(clip)

        # Cover fill (cover-crop) or dark fallback
        if self._cover is not None and not self._cover.isNull():
            scaled = self._cover.scaled(
                int(rect.width()),
                int(rect.height()),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = rect.x() + (rect.width() - scaled.width()) / 2
            y = rect.y() + (rect.height() - scaled.height()) / 2
            painter.drawImage(QPointF(x, y), scaled)
            # Slight cool desat wash so chrome stays monochrome-friendly
            painter.fillRect(rect, QColor(0, 0, 0, 28))
        else:
            grad = QLinearGradient(rect.topLeft(), rect.bottomRight())
            grad.setColorAt(0.0, QColor(28, 28, 28))
            grad.setColorAt(1.0, QColor(10, 10, 10))
            painter.fillRect(rect, grad)

        # Left readability gradient (mock: solid → transparent)
        shade = QLinearGradient(rect.left(), 0, rect.left() + rect.width() * 0.62, 0)
        shade.setColorAt(0.0, QColor(0, 0, 0, 210))
        shade.setColorAt(0.45, QColor(0, 0, 0, 120))
        shade.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.fillRect(rect, shade)

        painter.setClipping(False)

        # Pagination dots (bottom-right)
        n = min(4, max(1, self._slide_count))
        active = self._slide % n
        dot_r = 3.2
        gap = 10.0
        total_w = n * (dot_r * 2) + (n - 1) * gap
        x0 = rect.right() - 22 - total_w
        y0 = rect.bottom() - 18
        for i in range(n):
            cx = x0 + i * (dot_r * 2 + gap) + dot_r
            if i == active:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 255, 255, 235))
                painter.drawEllipse(QPointF(cx, y0), dot_r, dot_r)
            else:
                painter.setPen(QPen(QColor(255, 255, 255, 160), 1.2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(cx, y0), dot_r, dot_r)


class HomeView(QWidget):
    """Web Home — cover hero banner + recently played strip."""

    play_requested = pyqtSignal()
    add_queue_requested = pyqtSignal()
    open_downloads = pyqtSignal()
    open_library = pyqtSignal()
    recent_play = pyqtSignal(int)  # history index
    hero_slide_changed = pyqtSignal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("HomeView")
        root = QVBoxLayout(self)
        root.setContentsMargins(INSET_CONTENT, INSET_CONTENT, INSET_CONTENT, 0)
        root.setSpacing(0)

        self.hero = HomeHero(self)
        self.hero.play_requested.connect(self.play_requested.emit)
        self.hero.add_queue_requested.connect(self.add_queue_requested.emit)
        self.hero.open_downloads.connect(self.open_downloads.emit)
        self.hero.slide_changed.connect(self.hero_slide_changed.emit)
        # Compat aliases
        self.hero_title = self.hero.hero_title
        self.hero_sub = self.hero.hero_sub
        self.hero_play = self.hero.hero_play
        self.hero_add = self.hero.hero_add
        self.hero_dl = self.hero.hero_dl
        root.addWidget(self.hero)

        section = QWidget()
        sec = QVBoxLayout(section)
        sec.setContentsMargins(0, SPACE_XL, 0, SPACE_SM)
        sec.setSpacing(SPACE_SM)
        head = QHBoxLayout()
        h2 = QLabel("Recently Played")
        h2.setFont(ui_font(22, bold=True))
        h2.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        head.addWidget(h2)
        head.addStretch(1)
        see = QPushButton("See All →")
        see.setCursor(Qt.CursorShape.PointingHandCursor)
        see.setFlat(True)
        see.setFont(ui_font(12, bold=True))
        see.setStyleSheet(
            f"QPushButton{{background:transparent;color:{TEXT_SECONDARY};border:none;}}"
            f"QPushButton:hover{{color:{TEXT_PRIMARY};}}"
        )
        see.clicked.connect(self.open_library.emit)
        head.addWidget(see)
        sec.addLayout(head)
        self.recentList = FadeScrollList()
        self.recentList.setObjectName("HomeRecentList")
        self.recentList.setSpacing(LIST_GAP)
        self.recentList.setStyleSheet(
            "QListWidget{background:transparent;border:none;outline:none;}"
            "QListWidget::item{background:transparent;border:none;}"
        )
        sec.addWidget(self.recentList, 1)
        root.addWidget(section, 1)

    def set_hero(self, title: str, artist: str = "", *, cover_url: str = "") -> None:
        self.hero.set_text(title, artist)
        if cover_url is not None:
            self.hero.set_cover_url(cover_url)

    def set_hero_cover(self, image: QImage | None) -> None:
        self.hero.set_cover_image(image)

    def wanted_cover(self) -> str:
        return self.hero.cover_url()

    def set_hero_slides(self, index: int, count: int) -> None:
        self.hero.set_slide_meta(index, count)


class PlaylistRow(QWidget):
    """Playlist card — 2×2 cover collage on top, title + track count below (grid)."""

    opened = None  # callable(self)
    menu_actions = None  # callable(QMenu, self)
    CARD_W = 200
    ART = 176
    ROW_H = 248
    TILE = 176  # alias used by collage

    def __init__(
        self,
        playlist_id: str,
        name: str,
        *,
        track_count: int = 0,
        covers: list | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.playlist_id = playlist_id
        self.name = (name or "Playlist").strip() or "Playlist"
        self.track_count = int(track_count or 0)
        self._covers: list[QImage] = [c for c in (covers or []) if c is not None][:4]
        self.setFixedSize(self.CARD_W, self.ROW_H)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._hovered = False
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_menu)

        col = QVBoxLayout(self)
        col.setContentsMargins(SPACE_MD, SPACE_MD, SPACE_MD, SPACE_MD)
        col.setSpacing(SPACE_MD)

        self._art = QLabel()
        self._art.setFixedSize(self.ART, self.ART)
        self._art.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        col.addWidget(self._art, 0, Qt.AlignmentFlag.AlignHCenter)

        self._title = QLabel(self.name)
        self._title.setFont(ui_font(14, bold=True))
        self._title.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};background:transparent;padding:0;margin:0;}}"
        )
        self._title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._title.setWordWrap(False)
        col.addWidget(self._title)

        self._sub = QLabel(self._count_label())
        self._sub.setFont(ui_font(12))
        self._sub.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};background:transparent;padding:0;margin:0;}}"
        )
        self._sub.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        col.addWidget(self._sub)
        col.addStretch(1)

        self._refresh_collage()

    def sizeHint(self) -> QSize:
        return QSize(self.CARD_W, self.ROW_H)

    def set_name(self, name: str) -> None:
        self.name = (name or "Playlist").strip() or "Playlist"
        self._title.setText(self.name)

    def set_track_count(self, n: int) -> None:
        self.track_count = int(n or 0)
        self._sub.setText(self._count_label())

    def set_covers(self, covers: list) -> None:
        self._covers = [c for c in (covers or []) if c is not None][:4]
        self._refresh_collage()

    def _count_label(self) -> str:
        n = self.track_count
        if n <= 0:
            return "No tracks"
        return "1 track" if n == 1 else f"{n} tracks"

    def _refresh_collage(self) -> None:
        side = self.ART
        ratio = self.devicePixelRatioF()
        px = int(side * ratio)
        canvas = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(QColor(255, 255, 255, 14))
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        half = px // 2
        gap = max(1, int(ratio))
        slots = [
            QRectF(0, 0, half - gap, half - gap),
            QRectF(half + gap, 0, half - gap, half - gap),
            QRectF(0, half + gap, half - gap, half - gap),
            QRectF(half + gap, half + gap, half - gap, half - gap),
        ]
        art_r = 14.0 * ratio
        if not self._covers:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, 22))
            p.drawRoundedRect(QRectF(0, 0, px, px), art_r, art_r)
            p.setPen(QColor(255, 255, 255, 90))
            p.setFont(ui_font(28, bold=True))
            p.drawText(QRectF(0, 0, px, px), int(Qt.AlignmentFlag.AlignCenter), "♪")
        elif len(self._covers) == 1:
            img = self._covers[0].scaled(
                px,
                px,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            left = max(0, (img.width() - px) // 2)
            top = max(0, (img.height() - px) // 2)
            p.drawImage(0, 0, img.copy(left, top, px, px))
        else:
            for i, slot in enumerate(slots):
                if i >= len(self._covers):
                    p.fillRect(slot, QColor(255, 255, 255, 16))
                    continue
                img = self._covers[i].scaled(
                    int(slot.width()),
                    int(slot.height()),
                    Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                    Qt.TransformationMode.SmoothTransformation,
                )
                p.drawImage(slot.topLeft(), img)
        mask = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        mask.fill(Qt.GlobalColor.transparent)
        mp = QPainter(mask)
        mp.setRenderHint(QPainter.RenderHint.Antialiasing)
        mp.setBrush(QColor(255, 255, 255))
        mp.setPen(Qt.PenStyle.NoPen)
        mp.drawRoundedRect(QRectF(0, 0, px, px), art_r, art_r)
        mp.end()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        p.drawImage(0, 0, mask)
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        self._art.setPixmap(pix)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, float(RADIUS_ROW), float(RADIUS_ROW))
        painter.setPen(Qt.PenStyle.NoPen)
        # Card surface — slightly lifted dark panel like the web mock.
        base = 28 if self._hovered else 22
        painter.setBrush(QColor(base, base, base))
        painter.drawPath(path)
        painter.end()
        super().paintEvent(event)

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and callable(self.opened):
            self.opened(self)
            return
        super().mouseReleaseEvent(event)

    def _on_menu(self, pos) -> None:
        menu = make_app_menu(self)
        if callable(self.menu_actions):
            self.menu_actions(menu, self)
        popup_menu(menu, self.mapToGlobal(pos), host=self)
