"""Hand-built widgets for the main window: the preview panel and what it shares with the card.

Everything here paints itself or is placed by a layout, so the window draws the
same on macOS, Windows and Linux, in a light or a dark OS theme. Type is sized
in pixels: a Qt point is one pixel on macOS and a third more elsewhere, which is
how one fixed-size window ends up with different text sizes per platform.
"""

from __future__ import annotations

import contextlib
import html
import math
import os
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
    QUrl,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRegion,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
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

# —— Design system (glass shell · Music liquid-glass logic) ——
# Sidebar quieter than content; player is a floating pill, not a dock slab.
# Radius nest: glass panels → pill player → controls/nav → rows → chips/covers.
BG_PAGE = "#050505"
BG_CONTENT = "qlineargradient(x1:0,y1:0,x2:0.2,y2:1, stop:0 #0c0c0c, stop:1 #141414)"
BG_GLASS = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #161616, stop:0.63 #0e0e0e, stop:1 #161616)"
BG_SIDEBAR = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #0a0a0a, stop:0.55 #070707, stop:1 #0c0c0c)"
BG_PLAYER = "qlineargradient(x1:0,y1:0,x2:1,y2:0.55, stop:0 #1c1c1c, stop:0.4 #121212, stop:1 #181818)"
BG_SEARCH = "qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #101010, stop:0.77 #121212, stop:1 #181818)"
BG_MENU = "#1A1A1A"
# Qt QSS is #AARRGGBB — never CSS #RRGGBBAA (that made #ffffff29 paint yellow).
# Borders kept nearly invisible — separation comes from fill, not outlines.
BORDER_GLASS = "rgba(255,255,255,0.00)"
BORDER_SOFT = "rgba(255,255,255,0.00)"
BORDER_HAIR = "rgba(255,255,255,0.00)"
TEXT_PRIMARY = "#f5f5f7"
TEXT_SECONDARY = "#9a9a9e"
TEXT_MUTED = "#7c7c80"
TEXT_INVERSE = "#0a0a0a"
SILVER_CTA = "qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #f7f7f7, stop:1 #aaaaaa)"
RADIUS_GLASS = 26
RADIUS_PLAYER = 26  # same outer radius as sidebar / preview panels
RADIUS_CONTROL = 16
RADIUS_NAV = 12
RADIUS_ROW = 14
RADIUS_CHIP = 11
RADIUS_COVER = 11
RADIUS_COVER_LG = 14
RADIUS_MENU = 12
# Layout rhythm — 4pt base; everything snaps to this scale.
SPACE_XS = 4
SPACE_SM = 8
SPACE_MD = 12
SPACE_LG = 16
SPACE_XL = 20
SPACE_2XL = 24
SPACE_3XL = 32
INSET_CONTENT = 24
# Single outer gutter — sidebar, preview, and player share this edge.
INSET_SHELL = 12
GAP_SHELL = 12
# Vertical gap above the floating player (same as GAP_SHELL).
INSET_PLAYER_TOP = GAP_SHELL
INSET_PLAYER_BOTTOM = INSET_SHELL
# Inner padding inside glass panels (preview / nav / player chrome).
INSET_PANEL = 16  # == SPACE_LG
LIST_GAP = 8
ROW_PAD_X = 12
ROW_PAD_Y = 8
# Type scale (Music: one loud page title, quiet chrome).
TYPE_PAGE = 34
TYPE_HERO = 40
TYPE_SECTION = 22
TYPE_NAV = 13
TYPE_BRAND = 17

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
DONATE_URL = "https://paypal.me/RezaMohmedi"
REPO_URL = "https://github.com/mohmedi-reza/shazify-spotify-downloader"

# Support / tip details (shown in DonateDialog — no WebView).
DONATE_USDT_ADDRESS = "0xf17D34b5E6132D33F3a6ED3c9C2F187d5ea5353B"
DONATE_USDT_NETWORK = "USDT · ERC-20 (Ethereum)"
DONATE_PAYPAL_URL = "https://paypal.me/RezaMohmedi"
DONATE_CARD_NUMBER = "6219861926599977"
DONATE_CARD_NAME = "Mohmammadreza Mohmedi"
DONATE_CARD_BANK = "بلو بانک"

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
        self._body.setTextFormat(Qt.TextFormat.PlainText)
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

    def textFormat(self):
        return self._body.textFormat()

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

    def textFormat(self):
        return self._value.textFormat()

    def setTextFormat(self, text_format) -> None:
        self._value.setTextFormat(text_format)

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
        # Own paint — kill inherited QCheckBox::indicator QSS from parents.
        self.setStyleSheet(
            "QCheckBox{background:transparent;border:none;spacing:0;padding:0;}"
            "QCheckBox::indicator{width:0;height:0;border:none;background:transparent;}"
        )

    def sizeHint(self) -> QSize:
        return QSize(self.W, self.H)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        enabled = self.isEnabled()
        track = QRectF(0.5, 0.5, self.W - 1.0, self.H - 1.0)
        if on:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 220 if enabled else 110))
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 40 if enabled else 22), 1))
            painter.setBrush(
                QColor(
                    255,
                    255,
                    255,
                    (18 if self.underMouse() else 10) if enabled else 6,
                )
            )
        painter.drawRoundedRect(track, self.H / 2, self.H / 2)
        knob_d = self.H - 8
        x = self.W - knob_d - 4 if on else 4
        painter.setPen(Qt.PenStyle.NoPen)
        if on:
            painter.setBrush(QColor(18, 18, 18, 255 if enabled else 160))
        else:
            painter.setBrush(QColor(255, 255, 255, 200 if enabled else 110))
        painter.drawEllipse(QRectF(x, 4, knob_d, knob_d))


class CoverStage(QWidget):
    """Cover with an Apple Music–style luminous equalizer halo (never warps the art)."""

    HALO = 28
    BARS = 56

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
        self._timer.setInterval(28)
        self._timer.timeout.connect(self._tick)

    @property
    def cover(self) -> CoverArt:
        return self._cover

    def set_playing(self, playing: bool) -> None:
        """Halo follows playback; radiant bars only once cover art is here."""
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
        self._phase += 0.085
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
        breath = 0.5 + 0.5 * math.sin(self._phase * 0.9)

        # Soft ambient bloom — MagSafe / Music glow, not a drop-shadow.
        for radius, alpha in (
            (cover_r + self.HALO * 1.05, int(10 + 8 * breath)),
            (cover_r + self.HALO * 0.72, int(16 + 10 * breath)),
            (cover_r + 8.0, int(12 + 6 * breath)),
        ):
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Concentric glass rings that pulse gently outward.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for i, share in enumerate((0.42, 0.68, 0.94)):
            pulse = 0.55 + 0.45 * math.sin(self._phase * 1.15 - i * 0.85)
            painter.setPen(
                QPen(QColor(255, 255, 255, int(10 + 22 * pulse)), 1.15)
            )
            rad = cover_r + 4.0 + (self.HALO - 4.0) * share * (0.92 + 0.08 * pulse)
            painter.drawEllipse(QPointF(cx, cy), rad, rad)

        painter.setPen(Qt.PenStyle.NoPen)
        bar_w = 2.15
        for i in range(self.BARS):
            wave = (
                0.48 * math.sin(self._phase * 1.55 + i * 0.48)
                + 0.30 * math.sin(self._phase * 2.65 + i * 0.97)
                + 0.22 * math.sin(self._phase * 0.72 + i * 0.19)
            )
            amp = 0.28 + 0.72 * (0.5 + 0.5 * wave)
            length = 5.0 + (self.HALO - 9.0) * amp
            angle = (i / self.BARS) * 2.0 * math.pi - math.pi / 2.0

            painter.save()
            painter.translate(cx, cy)
            painter.rotate(math.degrees(angle) + 90.0)
            # Soft outer glow capsule
            glow = QRectF(
                -bar_w * 0.95,
                -(cover_r + 2.4 + length + 1.2),
                bar_w * 1.9,
                length + 2.4,
            )
            painter.setBrush(QColor(255, 255, 255, int(6 + 14 * amp)))
            painter.drawRoundedRect(glow, bar_w, bar_w)
            # Primary glass bar
            rect = QRectF(-bar_w / 2.0, -(cover_r + 2.8 + length), bar_w, length)
            painter.setBrush(QColor(255, 255, 255, int(28 + 56 * amp)))
            painter.drawRoundedRect(rect, bar_w / 2.0, bar_w / 2.0)
            # Specular highlight
            painter.setBrush(QColor(255, 255, 255, int(14 + 28 * amp)))
            painter.drawRoundedRect(
                rect.adjusted(0.4, 0.7, -0.4, -0.7),
                bar_w / 2.0,
                bar_w / 2.0,
            )
            painter.restore()


class CoverArt(QWidget):
    """Square album art with nested rounded corners; luminous sleeve while art loads."""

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
        # Hairline inside the rounded mask — avoids a white fringe outside the corner.
        painter.setPen(QPen(QColor(255, 255, 255, 22), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        edge = frame.adjusted(1.0, 1.0, -1.0, -1.0)
        painter.drawRoundedRect(edge, max(0.0, self.RADIUS - 1.0), max(0.0, self.RADIUS - 1.0))

    def _paint_sleeve(self, painter: QPainter, frame: QRectF) -> None:
        """Quiet glass vinyl — soft radial plate + sonar rings (Apple idle chrome)."""
        painter.setPen(Qt.PenStyle.NoPen)
        # Soft gradient plate (drawn as layered fills — Qt radial is heavy here).
        painter.setBrush(QColor(255, 255, 255, 18))
        painter.drawRoundedRect(frame, self.RADIUS, self.RADIUS)
        painter.setBrush(QColor(255, 255, 255, 10))
        inset = frame.adjusted(10, 10, -10, -10)
        painter.drawRoundedRect(inset, max(6.0, self.RADIUS - 6.0), max(6.0, self.RADIUS - 6.0))

        centre = frame.center()
        side = min(frame.width(), frame.height())
        # Soft concentric sonar
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for share, alpha in ((0.38, 18), (0.28, 28), (0.18, 40)):
            painter.setPen(QPen(QColor(255, 255, 255, alpha), 1.1))
            painter.drawEllipse(centre, side * share, side * share)
        painter.setPen(Qt.PenStyle.NoPen)
        for share, alpha in ((0.11, 70), (0.035, 160)):
            painter.setBrush(QColor(255, 255, 255, alpha))
            painter.drawEllipse(centre, side * share, side * share)
        # Quiet waveform ticks under the disc
        painter.setPen(QPen(QColor(255, 255, 255, 55), 1.6))
        base_y = centre.y() + side * 0.22
        for i, ht in enumerate((5, 10, 7, 14, 9, 12, 6)):
            x = centre.x() - 21 + i * 7
            painter.drawLine(
                QPointF(x, base_y - ht * 0.5),
                QPointF(x, base_y + ht * 0.5),
            )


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
        "clock": "Downloads",
        "grid": "Grid",
        "user": "Profile",
        "live": "Spotify Live",
        "heart": "Like",
        "donate": "Donate",
        "chevron-left": "Collapse",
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
        elif k == "chevron-left":
            painter.drawLine(P(15, 6), P(9, 12))
            painter.drawLine(P(9, 12), P(15, 18))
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
            # lucide:heart — outline normally, solid fill when liked/checked
            heart = QPainterPath()
            heart.moveTo(P(12, 20))
            heart.cubicTo(P(5, 15), P(3, 11), P(5.5, 7.5))
            heart.cubicTo(P(7.5, 5), P(10.5, 5.5), P(12, 8))
            heart.cubicTo(P(13.5, 5.5), P(16.5, 5), P(18.5, 7.5))
            heart.cubicTo(P(21, 11), P(19, 15), P(12, 20))
            heart.closeSubpath()
            if self.isChecked():
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 90, 110, alpha))
                painter.drawPath(heart)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(pen)
            else:
                painter.drawPath(heart)
        elif k == "external-link":
            # lucide:external-link
            box = QPainterPath()
            box.addRoundedRect(QRectF(4 * s, 9 * s, 11 * s, 11 * s), 1.5 * s, 1.5 * s)
            painter.drawPath(box)
            painter.drawLine(P(14, 4), P(20, 4))
            painter.drawLine(P(20, 4), P(20, 10))
            painter.drawLine(P(12, 12), P(20, 4))
        elif k == "donate":
            # lucide:hand-heart — palm + small heart (donate)
            palm = QPainterPath()
            palm.moveTo(P(4, 14))
            palm.quadTo(P(4, 10), P(7, 10))
            palm.lineTo(P(10, 10))
            palm.lineTo(P(11, 7))
            palm.quadTo(P(12, 5.5), P(13.2, 7))
            palm.lineTo(P(14, 10))
            palm.lineTo(P(16, 9.5))
            palm.quadTo(P(18, 9.5), P(18, 12))
            palm.lineTo(P(18, 16))
            palm.quadTo(P(18, 20), P(14, 20))
            palm.lineTo(P(7, 20))
            palm.quadTo(P(4, 20), P(4, 16))
            palm.closeSubpath()
            painter.drawPath(palm)
            heart = QPainterPath()
            heart.moveTo(P(16.5, 7.2))
            heart.cubicTo(P(14.2, 5.2), P(13.2, 3.6), P(14.6, 2.6))
            heart.cubicTo(P(15.5, 2.0), P(16.3, 2.4), P(16.5, 3.2))
            heart.cubicTo(P(16.7, 2.4), P(17.5, 2.0), P(18.4, 2.6))
            heart.cubicTo(P(19.8, 3.6), P(18.8, 5.2), P(16.5, 7.2))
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
    COVER = 204
    EMPTY_TITLE = "Spotify isn’t running"
    EMPTY_HINT = "Open Spotify and play anything — Shazify notices automatically."
    add_requested = pyqtSignal()
    download_requested = pyqtSignal()
    copy_requested = pyqtSignal()
    auto_toggled = pyqtSignal(bool)
    donate_requested = pyqtSignal()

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
        self._spotify_state = "offline"

        if self._embedded:
            root = QVBoxLayout(self)
            root.setContentsMargins(INSET_PANEL, SPACE_XL, INSET_PANEL, INSET_PANEL)
            self.setStyleSheet(
                "QFrame#previewPanel{background:transparent;border:none;}"
            )
            self._body = self
        else:
            # Legacy floating drawer (tests / older hosts).
            if card is not None:
                height = max(card.height() - 20, 420)
                self.setGeometry(card.x() + card.width() - self.TUCK, card.y() + 10, 0, height)
                self.stackUnder(card)
            self._body = QWidget(self)
            self._body.setGeometry(0, 0, self.OPEN_WIDTH, max(self.height(), 420))
            self._body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
            root = QVBoxLayout(self._body)
            root.setContentsMargins(
                28, SPACE_2XL, 28, SPACE_XL
            )
        root.setSpacing(0)
        root.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)

        self._stage = CoverStage(self.COVER)
        self._cover = self._stage.cover
        # Nest cover radius inside preview glass (outer 26 − panel pad ≈ 18).
        self._cover.RADIUS = float(max(12, RADIUS_GLASS - INSET_PANEL + 8))
        root.addWidget(self._stage, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(SPACE_MD)

        self._content_w = self.COVER
        self._title = ElidedLabel(ui_font(16, bold=True), self._body)
        self._title.setText(self.EMPTY_TITLE)
        self._title.setTextFormat(Qt.TextFormat.PlainText)
        self._title.setFont(ui_font(16, bold=True))
        self._title.setStyleSheet(f"color:{TEXT_PRIMARY};background:transparent;")
        self._title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._title.setMinimumWidth(self.COVER)
        self._title.setMaximumWidth(self.COVER)
        root.addWidget(
            self._title,
            0,
            Qt.AlignmentFlag.AlignHCenter if self._embedded else Qt.AlignmentFlag.AlignLeft,
        )

        self._artist = QLabel(self.EMPTY_HINT)
        self._artist.setTextFormat(Qt.TextFormat.PlainText)
        self._artist.setFont(ui_font(12))
        self._artist.setStyleSheet(f"color:{TEXT_MUTED};background:transparent;")
        self._artist.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._artist.setWordWrap(True)
        self._artist.setMinimumWidth(120)
        self._artist.setMaximumWidth(self._content_w)
        root.addWidget(self._artist, 0, Qt.AlignmentFlag.AlignHCenter)

        self._year = Tag(ui_font(12))
        self._year.setTextFormat(Qt.TextFormat.PlainText)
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
        auto_row.setContentsMargins(INSET_PANEL, 0, INSET_PANEL, 0)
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

        credit_row = QHBoxLayout()
        credit_row.setContentsMargins(0, 0, 0, 0)
        credit_row.setSpacing(SPACE_SM)
        credit_row.addStretch(1)
        self._credit = QLabel(
            f'<a href="{AUTHOR_URL}" style="color:rgba(255,255,255,0.34);'
            'text-decoration:none;">Made by Reza Mohmedi</a>'
        )
        self._credit.setObjectName("previewCredit")
        self._credit.setFont(ui_font(9))
        self._credit.setStyleSheet("background:transparent;")
        self._credit.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._credit.setTextFormat(Qt.TextFormat.RichText)
        self._credit.setOpenExternalLinks(True)
        self._credit.setCursor(Qt.CursorShape.PointingHandCursor)
        credit_row.addWidget(self._credit, 0, Qt.AlignmentFlag.AlignVCenter)
        self.donate_btn = LucideIconButton(
            "donate", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self.donate_btn.setToolTip("Support Shazify — Donate")
        self.donate_btn.setAccessibleName("Donate")
        self.donate_btn.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.06);border:none;"
            f"border-radius:{LUCIDE_HIT_SM // 2}px;}}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
        )
        self.donate_btn.clicked.connect(self.donate_requested.emit)
        credit_row.addWidget(self.donate_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        credit_row.addStretch(1)
        root.addLayout(credit_row)
        root.addSpacing(SPACE_MD)

        self._progress = ProgressLine(self._body)
        self._progress.setFixedHeight(max(4, ProgressLine.THICKNESS))
        self._progress.setFixedWidth(self.COVER)
        self._progress.hide()
        if self._embedded:
            root.addWidget(self._progress)
        else:
            root.addWidget(self._progress, 0, Qt.AlignmentFlag.AlignHCenter)


        self.add_btn.clicked.connect(self.add_requested.emit)
        self.download_btn.clicked.connect(self.download_requested.emit)
        self.copy_btn.clicked.connect(self.copy_requested.emit)
        self._auto_toggle.toggled.connect(self._on_auto_toggled)
        self.auto_btn.installEventFilter(self)
        # Always clickable — handlers report "nothing playing" if empty.
        for btn in (self.copy_btn, self.add_btn, self.download_btn, self._auto_toggle):
            btn.setEnabled(True)
        if not self._embedded:
            self._align_card_progress()
            QTimer.singleShot(0, self._align_card_progress)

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
        try:
            animations_on = int(self.style().styleHint(
                0
            )) > 0
        except Exception:
            animations_on = True
        if not animations_on:
            self.resize(end)
            self._animation = None
            return
        self._animation = QPropertyAnimation(self, b"size", self)
        self._animation.setDuration(260)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.setStartValue(QSize(self.width(), self.height()))
        self._animation.setEndValue(end)
        self._animation.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._embedded:
            # Keep text / Auto CTA within the column with comfortable side inset.
            avail = max(140, self.width() - 44)
            self._content_w = avail
            for w in (self._title, self._artist, self._link, self._status, self.auto_btn):
                w.setMaximumWidth(avail)
            return
        if getattr(self, "_body", None) is not None:
            self._body.setGeometry(0, 0, self.OPEN_WIDTH, max(self.height(), 420))
        self._align_card_progress()

    def _align_card_progress(self) -> None:
        """Legacy drawer: keep its progress line at the card's progress height."""
        if self._card_progress is None:
            return
        host = self.parentWidget()
        if host is None:
            host = self.window()
        if host is None:
            return
        global_point = self._card_progress.mapTo(host, QPoint(0, 0))
        local_point = self._body.mapFrom(host, global_point)
        self._progress.setGeometry(
            28,
            local_point.y(),
            self.COVER,
            max(4, self._card_progress.height()),
        )

    def clear_now_playing(self) -> None:
        """Reset to idle empty state — no stale title, link, or cover."""
        self._has_track = False
        self._track_url = ""
        self._cover_url = ""
        self._link.setText("")
        self._link.setToolTip("")
        self._link.hide()
        self._year.setText("")
        self._year.setToolTip("")
        self._year.hide()
        self._cover.set_image(None)
        self.set_playing(False)
        self.set_progress(0)
        # Restore Spotify status copy for the right sidebar empty chrome.
        self.set_spotify_status(getattr(self, "_spotify_state", "offline") or "offline")
        # Keep action buttons enabled so “nothing playing” handlers can respond.

    def set_spotify_status(
        self,
        state: str,
        *,
        title: str = "",
        artist: str = "",
    ) -> None:
        """Right-sidebar Spotify listen status (offline / idle / listening / denied)."""
        state = (state or "offline").strip().lower()
        if state not in ("offline", "idle", "listening", "denied"):
            state = "offline"
        self._spotify_state = state
        # While a real track is on the panel, keep its meta — status is for empty chrome.
        if self._has_track and state == "listening":
            return
        if state == "listening":
            # Listening without a filled track yet — soft placeholder until show_track.
            if not self._has_track:
                self._title.setText((title or "Now playing").strip() or "Now playing")
                self._artist.setText(
                    (artist or "").strip() or "Listening from Spotify"
                )
            return
        if state == "denied":
            self._title.setText("Can’t read Spotify")
            if sys.platform == "win32":
                self._artist.setText(
                    "Play something in the Spotify desktop app — Shazify reads it via Windows media controls."
                )
            else:
                self._artist.setText(
                    "Allow Automation for osascript → Spotify so Shazify can follow playback."
                )
        elif state == "idle":
            self._title.setText("Spotify is open")
            self._artist.setText("Play a track — we’ll pick it up right away.")
        else:
            self._title.setText("Spotify isn’t running")
            self._artist.setText(
                "Open Spotify and play anything — Shazify notices automatically."
            )

    def show_track(
        self,
        title: str,
        artists: str,
        release_date: str = "",
        cover_url: str = "",
        track_url: str = "",
    ) -> None:
        cover_url = (cover_url or "").strip()
        title = (title or "").strip()
        artists = (artists or "").strip()
        track_url = (track_url or "").strip()
        # Empty payload → idle chrome (never leave a previous track visible).
        if not title and not track_url and not cover_url:
            self.clear_now_playing()
            return
        # Only clear art when the URL actually changes (or disappears).
        if not cover_url:
            self._cover.set_image(None)
        elif cover_url != self._cover_url:
            self._cover.set_image(None)
        self._cover_url = cover_url
        self._track_url = track_url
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
        if self.url:
            copy_link = QAction(lucide_icon("link"), "Copy Spotify link", menu)
            copy_link.triggered.connect(
                lambda: QGuiApplication.clipboard().setText(self.url)
            )
            menu.addAction(copy_link)
        if callable(self.playlist_menu):
            add = menu.addMenu(lucide_icon("plus"), "Add to Playlist")
            add.setStyleSheet(MENU_QSS)
            self.playlist_menu(add, self)
        if self.status == "failed" and callable(self.retried):
            menu.addSeparator()
            retry = QAction(lucide_icon("rotate-ccw"), "Retry download", menu)
            retry.triggered.connect(self._emit_retried)
            menu.addAction(retry)
        menu.addSeparator()
        remove = QAction(lucide_icon("x"), "Remove from queue", menu)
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
    """Local/download track row — cover fade, click-to-play, like, context menu."""

    played = None  # callable(self)
    removed = None  # callable(self)
    liked = None  # callable(self, liked: bool)
    # callable(QMenu, self) — host fills "Add to Playlist" submenu
    playlist_menu = None
    remove_label = "Remove from Downloads"
    # When False, Remove runs immediately (e.g. home “Open in Downloads”).
    confirm_remove = True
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

        self._like = LucideIconButton(
            "heart", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self._like.setCheckable(True)
        self._like.setToolTip("Like")
        self._like.setAccessibleName("Like")
        self._like.clicked.connect(self._emit_liked)
        grid.addWidget(self._like, 0, 4, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self._more = LucideIconButton(
            "more-horizontal", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self._more.setToolTip("More")
        self._more.clicked.connect(lambda: self._show_context_menu())
        grid.addWidget(self._more, 0, 5, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self.liked = None  # optional callback(row, liked: bool)
        if cover_url:
            self.set_cover_url(cover_url)
        self.set_playing(False)
        self.set_liked(False)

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

        if callable(self.played):
            play = QAction(lucide_icon("play"), "Play", menu)
            play.triggered.connect(lambda: self.played(self))
            menu.addAction(play)

        if callable(self.liked):
            liked = self.is_liked()
            like = QAction(
                lucide_icon("heart"),
                "Remove from Liked Songs" if liked else "Add to Liked Songs",
                menu,
            )
            like.triggered.connect(lambda: self._emit_liked(not self.is_liked()))
            menu.addAction(like)

        menu.addSeparator()

        if callable(self.playlist_menu):
            add = menu.addMenu(lucide_icon("plus"), "Add to Playlist")
            add.setStyleSheet(MENU_QSS)
            self.playlist_menu(add, self)

        menu.addSeparator()

        path = (self.path or "").strip()
        url = (self.url or "").strip()
        if url:
            copy_link = QAction(lucide_icon("link"), "Copy Spotify link", menu)
            copy_link.triggered.connect(
                lambda: QGuiApplication.clipboard().setText(url)
            )
            menu.addAction(copy_link)
            open_sp = QAction(lucide_icon("external-link"), "Open in Spotify", menu)
            open_sp.triggered.connect(
                lambda: QDesktopServices.openUrl(QUrl(url))
            )
            menu.addAction(open_sp)
        if path:
            copy_path = QAction(lucide_icon("copy"), "Copy file path", menu)
            copy_path.triggered.connect(
                lambda: QGuiApplication.clipboard().setText(path)
            )
            menu.addAction(copy_path)
            if os.path.isfile(path):
                show = QAction(
                    lucide_icon("folder"),
                    "Show in Finder"
                    if sys.platform == "darwin"
                    else (
                        "Show in Explorer"
                        if sys.platform == "win32"
                        else "Show in folder"
                    ),
                    menu,
                )
                show.triggered.connect(lambda: reveal_path_in_os(path))
                menu.addAction(show)

        menu.addSeparator()
        label = self.remove_label or "Remove"
        remove = QAction(lucide_icon("x"), label, menu)
        remove.triggered.connect(self._confirm_and_remove)
        menu.addAction(remove)

        if global_pos is None:
            global_pos = self.mapToGlobal(self.rect().center())
        popup_menu(menu, global_pos, host=self)

    def _confirm_and_remove(self) -> None:
        if not bool(getattr(self, "confirm_remove", True)):
            self._emit_removed(delete_file=False)
            return
        path = (self.path or "").strip()
        has_file = bool(path and os.path.isfile(path))
        dlg = RemoveTrackDialog(
            self.window() if self.window() is not None else self,
            title_text=self.title or "this track",
            artist_text=self.artist or "",
            remove_label=self.remove_label or "Remove",
            offer_delete_file=has_file,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._emit_removed(delete_file=bool(dlg.delete_file))

    def _emit_removed(self, delete_file: bool = False) -> None:
        if callable(self.removed):
            try:
                self.removed(self, delete_file=bool(delete_file))
            except TypeError:
                self.removed(self)

    def set_liked(self, liked: bool) -> None:
        on = bool(liked)
        self._like.setChecked(on)
        self._like.setToolTip("Remove from Liked Songs" if on else "Add to Liked Songs")
        self._like.setStyleSheet(
            "QPushButton{"
            f"background:{'rgba(255,255,255,0.18)' if on else 'transparent'};"
            "border:none;"
            f"border-radius:{LUCIDE_HIT_SM // 2}px;}}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
        )

    def is_liked(self) -> bool:
        return bool(self._like.isChecked())

    def _emit_liked(self, checked: bool | None = None) -> None:
        # Button click already toggled checkable state; menu passes an explicit bool.
        if checked is None:
            on = bool(self._like.isChecked())
        else:
            on = bool(checked)
            self._like.setChecked(on)
        self.set_liked(on)
        if callable(self.liked):
            self.liked(self, on)


class PlayerBar(QFrame):
    """Floating liquid-glass player — Spotify-style 3-column item positions.

    Left meta · center transport+timeline (true middle) · right utilities.
    Shape/glass stay Shazify; only layout / responsive positions follow Spotify.
    """

    play_toggled = pyqtSignal()
    previous_clicked = pyqtSignal()
    next_clicked = pyqtSignal()
    seek_requested = pyqtSignal(float)  # 0..1
    repeat_mode_changed = pyqtSignal(str)  # off | list | one
    soft_switch_changed = pyqtSignal(bool)
    like_toggled = pyqtSignal(bool)
    reveal_track_requested = pyqtSignal()
    volume_changed = pyqtSignal(float)  # 0..1

    HEIGHT = 92
    # Fill the pill height (minus equal inset) — square art, nests with RADIUS_PLAYER.
    ART_PAD = SPACE_SM  # 8 — matches left inset so cover radius reads with the pill
    ART = HEIGHT - 2 * ART_PAD  # 76
    ART_RADIUS = float(max(10, RADIUS_PLAYER - ART_PAD))  # 18 — outer 26 − pad 8
    # Breakpoints for meta / volume density (center stays centered throughout).
    BREAK_WIDE = 900
    BREAK_MID = 700
    CENTER_W_WIDE = 420
    CENTER_W_MID = 360
    CENTER_W_NARROW = 300
    _REPEAT_CYCLE = ("list", "one", "off")

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("PlayerBar")
        self.setFixedHeight(self.HEIGHT)
        self._repeat_mode = "list"
        self._soft_switch = False
        self._cover_image = None
        self._cover_url = ""
        self._mode = ""
        self._position_ms = 0
        self._duration_ms = 0
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(
            "QFrame#PlayerBar{background:transparent;border:none;}"
            f"QLabel{{background:transparent;color:{TEXT_PRIMARY};}}"
        )
        self._root = QHBoxLayout(self)
        # Left pad = ART_PAD so cover sits flush with the pill’s vertical inset.
        self._root.setContentsMargins(self.ART_PAD, self.ART_PAD, INSET_PANEL, self.ART_PAD)
        self._root.setSpacing(SPACE_MD)

        # —— Left: cover + meta (flex; content left-anchored) ——
        self._left_host = QWidget(self)
        self._left_host.setMinimumWidth(120)
        left = QHBoxLayout(self._left_host)
        left.setSpacing(SPACE_MD)
        left.setContentsMargins(0, 0, 0, 0)
        self._art = QLabel()
        self._art.setFixedSize(self.ART, self.ART)
        self._art.setStyleSheet("QLabel{background:transparent;border:none;}")
        self._art.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        left.addWidget(self._art, 0, Qt.AlignmentFlag.AlignVCenter)
        self._set_art_placeholder()

        self._meta = QFrame(self)
        self._meta.setObjectName("playerMeta")
        self._meta.setCursor(Qt.CursorShape.PointingHandCursor)
        self._meta.setStyleSheet("QFrame#playerMeta{background:transparent;border:none;}")
        self._meta.setToolTip("Show this track in Downloads")
        self._meta.setMinimumWidth(88)
        self._meta.setMaximumWidth(240)
        meta = QVBoxLayout(self._meta)
        meta.setSpacing(3)
        meta.setContentsMargins(0, 2, 0, 2)
        meta.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.title = QLabel("Nothing playing")
        self.title.setFont(ui_font(14, bold=True))
        self.title.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};letter-spacing:-0.25px;}}"
        )
        self.title.setWordWrap(False)
        self.artist = QLabel("Pick a track from Downloads or Folders")
        self.artist.setFont(ui_font(12))
        self.artist.setStyleSheet(f"QLabel{{color:{TEXT_SECONDARY};}}")
        self.artist.setWordWrap(False)
        meta.addWidget(self.title)
        meta.addWidget(self.artist)
        left.addWidget(self._meta, 1, Qt.AlignmentFlag.AlignVCenter)
        self._meta.mouseReleaseEvent = self._meta_clicked  # type: ignore[method-assign]
        left.addStretch(0)
        self._root.addWidget(self._left_host, 1)

        # —— Center: transport over timeline+times (optically centered) ——
        self._center_host = QWidget(self)
        self._center_host.setFixedWidth(self.CENTER_W_WIDE)
        center = QVBoxLayout(self._center_host)
        center.setSpacing(SPACE_SM)
        center.setContentsMargins(0, 0, 0, 0)
        center.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter)

        self._transport_host = QWidget(self._center_host)
        transport = QHBoxLayout(self._transport_host)
        # Air between circular hits — was SPACE_XS and felt glued together.
        transport.setSpacing(SPACE_MD + 2)
        transport.setContentsMargins(SPACE_SM, 0, SPACE_SM, 0)
        transport.setAlignment(Qt.AlignmentFlag.AlignHCenter)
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
        center.addWidget(self._transport_host, 0, Qt.AlignmentFlag.AlignHCenter)

        # Timeline row: elapsed · scrub · duration (Spotify center cluster).
        self._timeline_row = QWidget(self._center_host)
        tl = QHBoxLayout(self._timeline_row)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(SPACE_SM)
        self._elapsed = QLabel("0:00")
        self._elapsed.setFont(ui_font(10))
        self._elapsed.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};}}")
        self._elapsed.setFixedWidth(34)
        self._elapsed.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._scrub_host = QWidget(self._timeline_row)
        self._scrub_host.setMinimumWidth(80)
        self._scrub_host.setFixedHeight(16)
        self._scrub_host.setCursor(Qt.CursorShape.PointingHandCursor)
        scrub_lay = QVBoxLayout(self._scrub_host)
        scrub_lay.setContentsMargins(0, 5, 0, 5)
        scrub_lay.setSpacing(0)
        self.progress = QProgressBar(self._scrub_host)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setStyleSheet(
            "QProgressBar{"
            "background:rgba(255,255,255,0.16);"
            "border:none;"
            "border-radius:2px;"
            "}"
            "QProgressBar::chunk{"
            "background:rgba(255,255,255,0.92);"
            "border-radius:2px;"
            "}"
        )
        self.progress.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        scrub_lay.addWidget(self.progress)
        self._scrub_host.installEventFilter(self)
        self._duration = QLabel("0:00")
        self._duration.setFont(ui_font(10))
        self._duration.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};}}")
        self._duration.setFixedWidth(34)
        self._duration.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        tl.addWidget(self._elapsed, 0, Qt.AlignmentFlag.AlignVCenter)
        tl.addWidget(self._scrub_host, 1, Qt.AlignmentFlag.AlignVCenter)
        tl.addWidget(self._duration, 0, Qt.AlignmentFlag.AlignVCenter)
        center.addWidget(self._timeline_row, 0)
        self._root.addWidget(self._center_host, 0, Qt.AlignmentFlag.AlignVCenter)

        # —— Right: volume + menu (flex; content right-anchored) ——
        from PyQt6.QtWidgets import QSlider

        self._right_host = QWidget(self)
        self._right_host.setMinimumWidth(120)
        right = QHBoxLayout(self._right_host)
        right.setSpacing(SPACE_SM)
        right.setContentsMargins(0, 0, 0, 0)
        right.addStretch(1)
        self.like_btn = LucideIconButton(
            "heart", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.like_btn.setCheckable(True)
        self.like_btn.setToolTip("Add to Liked Songs")
        self.like_btn.clicked.connect(self._on_like_clicked)
        right.addWidget(self.like_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._vol_icon = LucideIconButton(
            "volume", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self._vol_icon.setEnabled(False)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setObjectName("playerVolume")
        self.volume.setRange(0, 100)
        self.volume.setValue(100)
        self.volume.setFixedWidth(88)
        self.volume.setFixedHeight(28)
        self.volume.setStyleSheet(
            "QSlider::groove:horizontal{height:4px;background:rgba(255,255,255,0.14);border-radius:2px;}"
            "QSlider::handle:horizontal{width:12px;height:12px;margin:-4px 0;"
            "background:#FFFFFF;border-radius:6px;}"
            "QSlider::sub-page:horizontal{background:rgba(255,255,255,0.7);border-radius:2px;}"
        )
        self.volume.valueChanged.connect(lambda v: self.volume_changed.emit(v / 100.0))
        right.addWidget(self._vol_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        right.addWidget(self.volume, 0, Qt.AlignmentFlag.AlignVCenter)

        self.menu_btn = LucideIconButton(
            "more-horizontal", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.menu_btn.setToolTip("Playback options")
        self.menu_btn.clicked.connect(self._open_options_menu)
        right.addWidget(self.menu_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._root.addWidget(self._right_host, 1)

        self._scrubbing = False
        self._refresh_repeat_btn()
        QTimer.singleShot(0, self._apply_width_mode)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_width_mode()

    def _apply_width_mode(self) -> None:
        """Spotify-like density: shrink meta/volume; keep center truly centered."""
        w = self.width()
        if w >= self.BREAK_WIDE:
            mode = "wide"
        elif w >= self.BREAK_MID:
            mode = "mid"
        else:
            mode = "narrow"
        if mode == self._mode:
            return
        self._mode = mode
        self.setFixedHeight(self.HEIGHT)
        if mode == "wide":
            self._center_host.setFixedWidth(self.CENTER_W_WIDE)
            self._meta.setMaximumWidth(220)
            self._left_host.setMinimumWidth(180)
            self._right_host.setMinimumWidth(180)
            self.volume.setFixedWidth(88)
            self.volume.show()
            self._vol_icon.show()
        elif mode == "mid":
            self._center_host.setFixedWidth(self.CENTER_W_MID)
            self._meta.setMaximumWidth(160)
            self._left_host.setMinimumWidth(140)
            self._right_host.setMinimumWidth(140)
            self.volume.setFixedWidth(64)
            self.volume.show()
            self._vol_icon.show()
        else:
            self._center_host.setFixedWidth(self.CENTER_W_NARROW)
            self._meta.setMaximumWidth(110)
            self._left_host.setMinimumWidth(100)
            self._right_host.setMinimumWidth(72)
            self.volume.hide()
            self._vol_icon.show()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Full width — L/R edges must match sidebar / preview (no horizontal shrink).
        # Only a hairline top/bottom inset so the soft shadow can sit under the pill.
        rect = QRectF(self.rect()).adjusted(0.5, 1.0, -0.5, -2.0)
        r = float(RADIUS_PLAYER)
        # Soft float shadow under the pill (down only — keeps side edges flush).
        for i, alpha in ((5, 26), (2, 38)):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, alpha))
            painter.drawRoundedRect(rect.adjusted(0, i * 0.4, 0, i * 0.5), r, r)
        # Glass body
        body = QLinearGradient(rect.topLeft(), rect.bottomRight())
        body.setColorAt(0.0, QColor(32, 32, 34, 245))
        body.setColorAt(0.45, QColor(18, 18, 20, 250))
        body.setColorAt(1.0, QColor(26, 26, 28, 245))
        painter.setBrush(body)
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        painter.drawRoundedRect(rect, r, r)
        # Top specular — liquid glass highlight
        hi = QLinearGradient(rect.topLeft(), QPointF(rect.left(), rect.top() + 18))
        hi.setColorAt(0.0, QColor(255, 255, 255, 22))
        hi.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(hi)
        painter.drawRoundedRect(rect.adjusted(1, 1, -1, -rect.height() * 0.45), r, r)

    def _art_rounded_pixmap(self, source: QImage | None) -> QPixmap:
        """Cover cropped into an Apple-soft rounded square — no square fill bleed."""
        side = self.ART
        ratio = max(1.0, self.devicePixelRatioF())
        px = int(side * ratio)
        r = self.ART_RADIUS * ratio
        canvas = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, px, px), r, r)
        p.setClipPath(path)
        if source is not None and not source.isNull():
            scaled = source.scaled(
                px,
                px,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            left = max(0, (scaled.width() - px) // 2)
            top = max(0, (scaled.height() - px) // 2)
            p.drawImage(0, 0, scaled.copy(left, top, px, px))
        else:
            p.fillPath(path, QColor(255, 255, 255, 22))
            p.setPen(QColor(255, 255, 255, 70))
            p.setFont(ui_font(14, bold=True))
            p.drawText(QRectF(0, 0, px, px), int(Qt.AlignmentFlag.AlignCenter), "♪")
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        return pix

    def _set_art_placeholder(self) -> None:
        self._art.setPixmap(self._art_rounded_pixmap(None))

    def set_cover_image(self, image: QImage | None) -> None:
        self._cover_image = image if image is not None and not image.isNull() else None
        self._art.setPixmap(self._art_rounded_pixmap(self._cover_image))

    def has_cover(self) -> bool:
        return self._cover_image is not None and not self._cover_image.isNull()

    def cover_url(self) -> str:
        return getattr(self, "_cover_url", "") or ""

    def set_cover_url(self, url: str) -> None:
        self._cover_url = (url or "").strip()

    def set_track(self, title: str, artist: str = "") -> None:
        self.title.setText((title or "Track").strip() or "Track")
        self.artist.setText((artist or "").strip() or "Local file")
        # Prefer eliding over wrap so the large cover + meta stay one clean line pair.
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.artist.setTextFormat(Qt.TextFormat.PlainText)
        self._meta.setToolTip(
            f"{self.title.text()} — {self.artist.text()}"
            if self.artist.text()
            else self.title.text()
        )

    def set_liked(self, liked: bool) -> None:
        on = bool(liked)
        self.like_btn.setChecked(on)
        self.like_btn.setToolTip(
            "Remove from Liked Songs" if on else "Add to Liked Songs"
        )
        self.like_btn.setStyleSheet(
            "QPushButton{"
            f"background:{'rgba(255,255,255,0.18)' if on else 'transparent'};"
            "border:none;"
            f"border-radius:{LUCIDE_HIT // 2}px;}}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
        )

    def _on_like_clicked(self) -> None:
        self.set_liked(self.like_btn.isChecked())
        self.like_toggled.emit(self.like_btn.isChecked())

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

    @staticmethod
    def _fmt_ms(ms: int) -> str:
        sec = max(0, int(ms) // 1000)
        return f"{sec // 60}:{sec % 60:02d}"

    def set_progress(
        self,
        ratio: float,
        *,
        position_ms: int | None = None,
        duration_ms: int | None = None,
    ) -> None:
        if duration_ms is not None:
            self._duration_ms = max(0, int(duration_ms))
            self._duration.setText(self._fmt_ms(self._duration_ms))
        if position_ms is not None:
            self._position_ms = max(0, int(position_ms))
            self._elapsed.setText(self._fmt_ms(self._position_ms))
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
        if obj is self._scrub_host:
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
        w = max(1, self._scrub_host.width())
        ratio = max(0.0, min(1.0, x / w))
        self.progress.setValue(int(ratio * 1000))
        if self._duration_ms > 0:
            self._position_ms = int(ratio * self._duration_ms)
            self._elapsed.setText(self._fmt_ms(self._position_ms))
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
        # Windows paints list viewports with the OS palette unless they opt out.
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(False)
        viewport = self.viewport()
        viewport.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        viewport.setAutoFillBackground(False)
        viewport.setStyleSheet("background:transparent;")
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
        for i, btn in enumerate(self._buttons):
            active = i == self._index
            stored = btn.property("baseLabel")
            if not stored:
                raw = btn.text().split(" · ")[0].strip()
                stored = raw or btn.text()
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
    """Nav hit — circle in mini rail, soft pill row when the sidebar is expanded."""

    SIZE = 44

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._nav_active = False
        self._expanded = False
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFlat(True)
        self.setStyleSheet("QPushButton{background:transparent;border:none;}")

    def set_nav_active(self, on: bool) -> None:
        self._nav_active = bool(on)
        self.update()

    def set_expanded_chrome(self, on: bool) -> None:
        self._expanded = bool(on)
        if self._expanded:
            self.setMinimumSize(0, 40)
            self.setMaximumSize(16777215, 44)
            self.setFixedHeight(40)
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
        else:
            self.setFixedSize(self.SIZE, self.SIZE)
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
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._expanded:
            r = float(RADIUS_NAV)
            if self._nav_active:
                painter.setBrush(QColor(255, 255, 255, 22))
                painter.drawRoundedRect(rect, r, r)
            elif self.underMouse():
                painter.setBrush(QColor(255, 255, 255, 10))
                painter.drawRoundedRect(rect, r, r)
        else:
            if self._nav_active:
                painter.setBrush(QColor(255, 255, 255, 28))
                painter.drawEllipse(rect)
            elif self.underMouse():
                painter.setBrush(QColor(255, 255, 255, 12))
                painter.drawEllipse(rect)
        painter.end()


class SideNav(QFrame):
    """Glass left rail — mini by default; logo expands to folders + playlists.

    Only this pane can collapse to mini. Width is driven by the shell splitter.
    """

    navigated = pyqtSignal(str)
    live_clicked = pyqtSignal()  # wire-compat
    expanded_changed = pyqtSignal(bool)
    playlist_opened = pyqtSignal(str)
    folder_opened = pyqtSignal(str)
    folder_add_requested = pyqtSignal()
    folder_remove_requested = pyqtSignal(str)
    folder_add_all_requested = pyqtSignal(str)  # folder path → add tracks to playlist
    resize_requested = pyqtSignal(int)  # preferred width after expand/collapse

    RAIL_W = 72
    EXPANDED_MIN = 220
    EXPANDED_DEFAULT = 280
    EXPANDED_MAX = 360
    PRIMARY = (
        ("home", "home", "Home"),
        ("search", "search", "Search"),
        ("library", "library", "Downloads"),
        ("playlists", "list", "Playlists"),
        ("downloads", "download", "Queue"),
    )
    BOTTOM = (
        ("settings", "settings", "Settings"),
        ("about", "info", "About Shazify"),
    )

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("SideNav")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._active = "home"
        self._expanded = False
        self._expanded_width = self.EXPANDED_DEFAULT
        self._buttons: dict[str, SoftNavButton] = {}
        self._playlist_ids: list[str] = []
        self._folder_paths: list[str] = []
        self.setMinimumWidth(self.RAIL_W)
        self.setMaximumWidth(self.RAIL_W)
        self.setStyleSheet(
            f"QFrame#SideNav{{{GLASS_PANEL_QSS}background:{BG_SIDEBAR};}}"
        )
        self._root = QVBoxLayout(self)
        self._root.setContentsMargins(SPACE_SM + 2, SPACE_LG, SPACE_SM + 2, SPACE_LG)
        self._root.setSpacing(SPACE_SM)
        self._root.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)

        # —— Brand / logo (click toggles mini ↔ expanded) ——
        self._brand = QWidget(self)
        brand = QHBoxLayout(self._brand)
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(SPACE_SM)
        self._logo = QLabel()
        self._logo.setFixedSize(40, 40)
        self._logo.setStyleSheet("QLabel{background:#f5f5f7;border-radius:20px;}")
        self._logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._logo.setPixmap(
            shazify_mark_pixmap(22, ink=QColor(16, 16, 16), tile=False, dpr=3.0)
        )
        self._logo.setCursor(Qt.CursorShape.PointingHandCursor)
        self._logo.setToolTip("Expand library")
        self._logo.mouseReleaseEvent = self._logo_clicked  # type: ignore[method-assign]
        brand.addWidget(self._logo, 0, Qt.AlignmentFlag.AlignVCenter)
        self._brand_title = QLabel("Library")
        self._brand_title.setFont(ui_font(TYPE_BRAND, bold=True))
        self._brand_title.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};background:transparent;letter-spacing:-0.3px;}}"
        )
        self._brand_title.hide()
        brand.addWidget(self._brand_title, 1, Qt.AlignmentFlag.AlignVCenter)
        self._add_folder_btn = LucideIconButton(
            "plus", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self._add_folder_btn.setToolTip("Add folder")
        self._add_folder_btn.setAccessibleName("Add folder")
        self._add_folder_btn.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.08);border:none;"
            f"border-radius:{LUCIDE_HIT_SM // 2}px;}}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
        )
        self._add_folder_btn.clicked.connect(self.folder_add_requested.emit)
        self._add_folder_btn.hide()
        brand.addWidget(self._add_folder_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._collapse_btn = LucideIconButton(
            "chevron-left", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        self._collapse_btn.setToolTip("Collapse to mini")
        self._collapse_btn.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.08);border:none;"
            f"border-radius:{LUCIDE_HIT_SM // 2}px;}}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
        )
        self._collapse_btn.clicked.connect(lambda: self.set_expanded(False))
        self._collapse_btn.hide()
        brand.addWidget(self._collapse_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        self._root.addWidget(self._brand, 0, Qt.AlignmentFlag.AlignHCenter)
        self._root.addSpacing(SPACE_SM)

        # Mini-rail nav only — hidden while Library is expanded (Spotify pattern).
        self._nav_host = QWidget(self)
        self._nav_box = QVBoxLayout(self._nav_host)
        self._nav_box.setSpacing(SPACE_SM)
        self._nav_box.setContentsMargins(0, 0, 0, 0)
        self._nav_box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        for key, icon, label in self.PRIMARY:
            btn = self._make_nav_btn(key, icon, label)
            self._nav_box.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
            self._buttons[key] = btn
        self._root.addWidget(self._nav_host, 0)

        # —— Expanded library body: Folders + Playlists (Spotify status lives on the right) ——
        self._lib_body = QWidget(self)
        lib_lay = QVBoxLayout(self._lib_body)
        lib_lay.setContentsMargins(0, SPACE_SM, 0, 0)
        lib_lay.setSpacing(SPACE_MD)

        self._folder_section = QWidget(self._lib_body)
        folder_lay = QVBoxLayout(self._folder_section)
        folder_lay.setContentsMargins(0, 0, 0, 0)
        folder_lay.setSpacing(SPACE_SM)
        self._folder_header = QLabel("Folders")
        self._folder_header.setFont(ui_font(12, bold=True))
        self._folder_header.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};padding:0 {SPACE_XS}px;}}"
        )
        folder_lay.addWidget(self._folder_header)
        self.folderList = FadeScrollList()
        self.folderList.setObjectName("sideFolderList")
        self.folderList.setSpacing(SPACE_XS)
        self.folderList.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.folderList.setStyleSheet(
            "QListWidget{background:transparent;border:none;outline:none;}"
            "QListWidget::item{background:transparent;border:none;padding:0;}"
            "QListWidget::item:selected{background:transparent;}"
            "QListWidget::item:hover{background:transparent;}"
        )
        self.folderList.itemClicked.connect(self._on_folder_item)
        self.folderList.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.folderList.customContextMenuRequested.connect(self._on_folder_menu)
        folder_lay.addWidget(self.folderList, 1)
        self._folder_empty = QLabel("Tap + to add a music folder")
        self._folder_empty.setFont(ui_font(12))
        self._folder_empty.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};padding:0 {SPACE_XS}px;}}"
        )
        self._folder_empty.setWordWrap(True)
        folder_lay.addWidget(self._folder_empty)
        lib_lay.addWidget(self._folder_section, 1)

        self._pl_section = QWidget(self._lib_body)
        pl_lay = QVBoxLayout(self._pl_section)
        pl_lay.setContentsMargins(0, 0, 0, 0)
        pl_lay.setSpacing(SPACE_SM)
        self._pl_header = QLabel("Playlists")
        self._pl_header.setFont(ui_font(12, bold=True))
        self._pl_header.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};padding:0 {SPACE_XS}px;}}"
        )
        pl_lay.addWidget(self._pl_header)
        self.playlistList = FadeScrollList()
        self.playlistList.setObjectName("sidePlaylistList")
        self.playlistList.setSpacing(SPACE_XS)
        self.playlistList.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.playlistList.setStyleSheet(
            "QListWidget{background:transparent;border:none;outline:none;}"
            "QListWidget::item{background:transparent;border:none;padding:0;}"
            "QListWidget::item:selected{background:transparent;}"
            "QListWidget::item:hover{background:transparent;}"
        )
        self.playlistList.itemClicked.connect(self._on_playlist_item)
        pl_lay.addWidget(self.playlistList, 1)
        self._pl_empty = QLabel("Create a playlist from Downloads or Folders")
        self._pl_empty.setFont(ui_font(12))
        self._pl_empty.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};padding:0 {SPACE_XS}px;}}"
        )
        self._pl_empty.setWordWrap(True)
        pl_lay.addWidget(self._pl_empty)
        lib_lay.addWidget(self._pl_section, 1)

        self._lib_body.hide()
        self._root.addWidget(self._lib_body, 1)

        self._root.addStretch(1)
        self._bottom_host = QWidget(self)
        self._bottom_box = QVBoxLayout(self._bottom_host)
        self._bottom_box.setSpacing(SPACE_SM)
        self._bottom_box.setContentsMargins(0, 0, 0, 0)
        self._bottom_box.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        for key, icon, label in self.BOTTOM:
            btn = self._make_nav_btn(key, icon, label)
            self._bottom_box.addWidget(btn, 0, Qt.AlignmentFlag.AlignHCenter)
            self._buttons[key] = btn
        self._root.addWidget(self._bottom_host, 0)

        self._polish()

    def _make_nav_btn(self, key: str, icon: str, label: str) -> SoftNavButton:
        btn = SoftNavButton()
        btn.setObjectName(f"nav_{key}")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setToolTip(label)
        btn.setAccessibleName(label)
        lay = QHBoxLayout(btn)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(SPACE_SM)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        glyph = LucideIconButton(
            icon, btn, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        glyph.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        glyph.setStyleSheet("QPushButton{background:transparent;border:none;}")
        glyph.setObjectName(f"navIcon_{key}")
        lay.addWidget(glyph, 0, Qt.AlignmentFlag.AlignVCenter)
        text = QLabel(label)
        text.setObjectName(f"navLabel_{key}")
        text.setFont(ui_font(TYPE_NAV, bold=False))
        text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        text.setStyleSheet(f"QLabel{{background:transparent;color:{TEXT_MUTED};}}")
        text.hide()
        lay.addWidget(text, 1, Qt.AlignmentFlag.AlignVCenter)
        btn.setProperty("navIcon", glyph)
        btn.setProperty("navLabel", text)
        btn.clicked.connect(lambda _=False, k=key: self._activate(k))
        return btn

    def _logo_clicked(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.set_expanded(not self._expanded)
            return
        QLabel.mouseReleaseEvent(self._logo, event)

    def is_expanded(self) -> bool:
        return self._expanded

    def set_expanded(self, on: bool) -> None:
        on = bool(on)
        if on == self._expanded:
            if on:
                self.resize_requested.emit(
                    max(self.EXPANDED_MIN, min(self._expanded_width, self.EXPANDED_MAX))
                )
            return
        self._expanded = on
        if on:
            self.setMinimumWidth(self.EXPANDED_MIN)
            self.setMaximumWidth(self.EXPANDED_MAX)
            w = max(self.EXPANDED_MIN, min(self._expanded_width, self.EXPANDED_MAX))
            self.resize_requested.emit(w)
            self._logo.setToolTip("Collapse library")
        else:
            if self.width() > self.RAIL_W + 8:
                self._expanded_width = self.width()
            self.setMinimumWidth(self.RAIL_W)
            self.setMaximumWidth(self.RAIL_W)
            self.resize_requested.emit(self.RAIL_W)
            self._logo.setToolTip("Expand library")
        self._apply_expanded_chrome()
        self.expanded_changed.emit(on)
        self._polish()

    def remember_width(self, width: int) -> None:
        """Called by the shell while the user drags the splitter."""
        if self._expanded and width >= self.EXPANDED_MIN:
            self._expanded_width = max(
                self.EXPANDED_MIN, min(int(width), self.EXPANDED_MAX)
            )

    def set_playlists(self, playlists: list[dict]) -> None:
        """Refresh playlists: [{id, name, track_count, cover?}]."""
        self.playlistList.clear()
        self._playlist_ids = []
        items = playlists or []
        self._pl_empty.setVisible(not items)
        self.playlistList.setVisible(bool(items))
        for pl in items:
            pid = (pl.get("id") or "").strip()
            name = (pl.get("name") or "Playlist").strip() or "Playlist"
            count = int(pl.get("track_count") or 0)
            cover = pl.get("cover_image")
            row = SideLibraryRow(name, count, kind="playlist", cover_image=cover)
            item = QListWidgetItem(self.playlistList)
            item.setData(Qt.ItemDataRole.UserRole, pid)
            item.setToolTip(name)
            item.setSizeHint(row.sizeHint())
            self.playlistList.addItem(item)
            self.playlistList.setItemWidget(item, row)
            self._playlist_ids.append(pid)

    def set_folders(self, folders: list[dict]) -> None:
        """Refresh folders: [{path, name, track_count}]."""
        self.folderList.clear()
        self._folder_paths = []
        items = folders or []
        self._folder_empty.setVisible(not items)
        self.folderList.setVisible(bool(items))
        for folder in items:
            path = (folder.get("path") or "").strip()
            if not path:
                continue
            name = (folder.get("name") or os.path.basename(path) or path).strip()
            count = int(folder.get("track_count") or 0)
            row = SideLibraryRow(name, count, kind="folder")
            item = QListWidgetItem(self.folderList)
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(path)
            item.setSizeHint(row.sizeHint())
            self.folderList.addItem(item)
            self.folderList.setItemWidget(item, row)
            self._folder_paths.append(path)

    def _on_playlist_item(self, item: QListWidgetItem) -> None:
        pid = (item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if pid:
            self.playlist_opened.emit(pid)

    def _on_folder_item(self, item: QListWidgetItem) -> None:
        path = (item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if path:
            self.folder_opened.emit(path)

    def _on_folder_menu(self, pos) -> None:
        item = self.folderList.itemAt(pos)
        if item is None:
            return
        path = (item.data(Qt.ItemDataRole.UserRole) or "").strip()
        if not path:
            return
        menu = make_app_menu(self)
        add_all = QAction(lucide_icon("plus"), "Add all to playlist…", menu)
        add_all.triggered.connect(
            lambda _=False, p=path: self.folder_add_all_requested.emit(p)
        )
        menu.addAction(add_all)
        menu.addSeparator()
        remove = QAction(lucide_icon("x"), "Remove folder", menu)
        remove.triggered.connect(
            lambda _=False, p=path: self.folder_remove_requested.emit(p)
        )
        menu.addAction(remove)
        popup_menu(menu, self.folderList.mapToGlobal(pos), host=self)

    def _apply_expanded_chrome(self) -> None:
        on = self._expanded
        self._brand_title.setVisible(on)
        self._add_folder_btn.setVisible(on)
        self._collapse_btn.setVisible(on)
        self._lib_body.setVisible(on)
        # Spotify Your Library: no duplicate nav icons while expanded.
        self._nav_host.setVisible(not on)
        self._bottom_host.setVisible(not on)
        self._root.setAlignment(
            Qt.AlignmentFlag.AlignTop
            if on
            else (Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        )
        self._root.setContentsMargins(
            SPACE_SM if on else SPACE_SM + 2,
            SPACE_LG,
            SPACE_SM if on else SPACE_SM + 2,
            SPACE_LG,
        )
        for btn in self._buttons.values():
            btn.set_expanded_chrome(False)
            label = btn.property("navLabel")
            if isinstance(label, QLabel):
                label.hide()
            lay = btn.layout()
            if lay is not None:
                lay.setContentsMargins(0, 0, 0, 0)
                lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._root.setAlignment(
            self._brand,
            Qt.AlignmentFlag.AlignLeft if on else Qt.AlignmentFlag.AlignHCenter,
        )

    def set_version(self, text: str) -> None:
        return

    def set_live_active(self, on: bool) -> None:
        # Kept for wire-compat; Spotify status lives on the right preview panel.
        return

    def set_spotify_status(
        self,
        state: str,
        *,
        title: str = "",
        artist: str = "",
    ) -> None:
        # Legacy no-op — host routes status to PreviewPanel instead.
        return

    def set_active(self, key: str) -> None:
        if key in self._buttons or key == "settings":
            self._active = key
            self._polish()

    def _activate(self, key: str) -> None:
        if key == "about":
            self.navigated.emit(key)
            return
        if key == "search":
            self.navigated.emit(key)
            return
        self._active = key
        self._polish()
        self.navigated.emit(key)

    def _polish(self) -> None:
        for key, btn in self._buttons.items():
            btn.set_nav_active(key == self._active)


class SpotifyListenCard(QFrame):
    """Expanded-sidebar listening status — idle illustration or now-playing."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("spotifyListenCard")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._state = "offline"
        self.setStyleSheet(
            "QFrame#spotifyListenCard{"
            "background:rgba(255,255,255,0.04);"
            f"border:none;border-radius:{RADIUS_ROW}px;}}"
        )
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SPACE_SM + 2, SPACE_SM + 2, SPACE_SM + 2, SPACE_SM + 2)
        lay.setSpacing(SPACE_SM)

        self._art = QLabel()
        self._art.setFixedHeight(72)
        self._art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._art.setStyleSheet("QLabel{background:transparent;}")
        lay.addWidget(self._art)

        self._title = QLabel("Spotify isn’t running")
        self._title.setFont(ui_font(13, bold=True))
        self._title.setWordWrap(True)
        self._title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._title.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};background:transparent;}}"
        )
        lay.addWidget(self._title)

        self._hint = QLabel(
            "Open Spotify and play anything — Shazify notices automatically."
        )
        self._hint.setFont(ui_font(11))
        self._hint.setWordWrap(True)
        self._hint.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._hint.setStyleSheet(
            f"QLabel{{color:{TEXT_MUTED};background:transparent;}}"
        )
        lay.addWidget(self._hint)
        self._paint_idle_art()

    def state(self) -> str:
        return self._state

    def set_status(
        self,
        state: str,
        *,
        title: str = "",
        artist: str = "",
    ) -> None:
        state = (state or "offline").strip().lower()
        if state not in ("offline", "idle", "listening", "denied"):
            state = "offline"
        self._state = state
        if state == "listening":
            self._title.setText((title or "Now playing").strip() or "Now playing")
            self._hint.setText(
                (artist or "").strip() or "Listening from Spotify"
            )
            self._paint_live_art()
        elif state == "denied":
            self._title.setText("Can’t read Spotify")
            if sys.platform == "win32":
                self._hint.setText(
                    "Play something in the Spotify desktop app — Shazify reads it via Windows media controls."
                )
            else:
                self._hint.setText(
                    "Allow Automation for osascript → Spotify so Shazify can follow playback."
                )
            self._paint_idle_art()
        elif state == "idle":
            self._title.setText("Spotify is open")
            self._hint.setText("Play a track — we’ll pick it up right away.")
            self._paint_idle_art()
        else:
            self._title.setText("Spotify isn’t running")
            self._hint.setText(
                "Open Spotify and play anything — Shazify notices automatically."
            )
            self._paint_idle_art()

    def _paint_idle_art(self) -> None:
        ratio = max(1.0, self.devicePixelRatioF())
        w, h = int(160 * ratio), int(72 * ratio)
        canvas = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Soft concentric discs — calm “waiting” illustration, not a brand mark.
        cx, cy = w * 0.5, h * 0.52
        for i, (rad, alpha) in enumerate(
            ((28 * ratio, 28), (20 * ratio, 48), (12 * ratio, 90))
        ):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, alpha))
            p.drawEllipse(QPointF(cx, cy), rad, rad)
        # Quiet waveform ticks
        p.setPen(QPen(QColor(255, 255, 255, 70), max(1.5, 1.6 * ratio)))
        base_y = cy + 22 * ratio
        for i, ht in enumerate((6, 12, 8, 16, 10, 14, 7)):
            x = cx - 24 * ratio + i * 8 * ratio
            p.drawLine(
                QPointF(x, base_y - ht * ratio * 0.5),
                QPointF(x, base_y + ht * ratio * 0.5),
            )
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        self._art.setPixmap(pix)

    def _paint_live_art(self) -> None:
        ratio = max(1.0, self.devicePixelRatioF())
        w, h = int(160 * ratio), int(72 * ratio)
        canvas = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = w * 0.5, h * 0.5
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 36))
        p.drawEllipse(QPointF(cx, cy), 26 * ratio, 26 * ratio)
        p.setBrush(QColor(255, 255, 255, 210))
        # Play triangle
        tri = QPainterPath()
        tri.moveTo(cx - 5 * ratio, cy - 10 * ratio)
        tri.lineTo(cx - 5 * ratio, cy + 10 * ratio)
        tri.lineTo(cx + 12 * ratio, cy)
        tri.closeSubpath()
        p.drawPath(tri)
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        self._art.setPixmap(pix)


class SideLibraryRow(QWidget):
    """Compact Spotify-style library row — cover + title + Playlist/Folder · N."""

    COVER = 48

    def __init__(
        self,
        name: str,
        track_count: int = 0,
        *,
        kind: str = "playlist",
        cover_image: QImage | None = None,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setObjectName("sideLibraryRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(56)
        self._kind = (kind or "playlist").strip().lower() or "playlist"
        self.setStyleSheet(
            "QWidget#sideLibraryRow{background:transparent;border:none;}"
            "QWidget#sideLibraryRow:hover{background:rgba(255,255,255,0.06);"
            f"border-radius:{RADIUS_ROW}px;}}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(SPACE_XS, SPACE_XS, SPACE_SM, SPACE_XS)
        row.setSpacing(SPACE_SM)
        self._art = QLabel()
        self._art.setFixedSize(self.COVER, self.COVER)
        self._art.setStyleSheet("QLabel{background:transparent;border:none;}")
        self._set_art(cover_image)
        row.addWidget(self._art, 0, Qt.AlignmentFlag.AlignVCenter)
        text = QVBoxLayout()
        text.setContentsMargins(0, 0, 0, 0)
        text.setSpacing(2)
        title = QLabel(name)
        title.setFont(ui_font(13, bold=True))
        title.setStyleSheet(f"QLabel{{color:{TEXT_PRIMARY};background:transparent;}}")
        title.setWordWrap(False)
        text.addWidget(title)
        label = "Folder" if self._kind == "folder" else "Playlist"
        sub = label if track_count <= 0 else f"{label} · {track_count}"
        hint = QLabel(sub)
        hint.setFont(ui_font(11))
        hint.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        text.addWidget(hint)
        row.addLayout(text, 1)

    def _set_art(self, image: QImage | None) -> None:
        side = self.COVER
        ratio = max(1.0, self.devicePixelRatioF())
        px = int(side * ratio)
        r = 6.0 * ratio
        canvas = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.GlobalColor.transparent)
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, px, px), r, r)
        p.setClipPath(path)
        if image is not None and not image.isNull():
            scaled = image.scaled(
                px,
                px,
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            left = max(0, (scaled.width() - px) // 2)
            top = max(0, (scaled.height() - px) // 2)
            p.drawImage(0, 0, scaled.copy(left, top, px, px))
        else:
            p.fillPath(path, QColor(255, 255, 255, 18))
            p.setPen(QColor(255, 255, 255, 70))
            p.setFont(ui_font(14, bold=True))
            glyph = "📁" if self._kind == "folder" else "♪"
            # Prefer drawn folder mark without emoji when possible.
            if self._kind == "folder":
                icon = lucide_icon("folder", size=int(18 * ratio))
                pix = icon.pixmap(int(18 * ratio), int(18 * ratio))
                if not pix.isNull():
                    x = (px - pix.width()) // 2
                    y = (px - pix.height()) // 2
                    p.drawPixmap(x, y, pix)
                else:
                    p.drawText(
                        QRectF(0, 0, px, px), int(Qt.AlignmentFlag.AlignCenter), glyph
                    )
            else:
                p.drawText(
                    QRectF(0, 0, px, px), int(Qt.AlignmentFlag.AlignCenter), glyph
                )
        p.end()
        pix = QPixmap.fromImage(canvas)
        pix.setDevicePixelRatio(ratio)
        self._art.setPixmap(pix)

    def sizeHint(self) -> QSize:
        return QSize(200, 56)


class HomeHero(QFrame):
    """Full-bleed cover banner — one loud title, quiet chrome (Music hierarchy)."""

    play_requested = pyqtSignal()
    like_toggled = pyqtSignal(bool)
    add_queue_requested = pyqtSignal()  # compat
    open_downloads = pyqtSignal()
    slide_changed = pyqtSignal(int)

    RADIUS = 22
    HEIGHT = 260

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("homeHero")
        self.setMinimumHeight(self.HEIGHT)
        self.setMaximumHeight(self.HEIGHT + 32)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QFrame#homeHero{background:transparent;border:none;}")
        self._cover: QImage | None = None
        self._cover_url = ""
        self._slide = 0
        self._slide_count = 1

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACE_3XL, SPACE_2XL, SPACE_2XL, SPACE_XL)
        root.setSpacing(0)
        root.addStretch(1)

        self.hero_title = QLabel("Welcome to Shazify")
        self.hero_title.setFont(ui_font(TYPE_HERO, bold=True))
        self.hero_title.setWordWrap(True)
        self.hero_title.setStyleSheet(
            f"color:{TEXT_PRIMARY};background:transparent;letter-spacing:-0.8px;"
        )
        self.hero_title.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        root.addWidget(self.hero_title)

        self.hero_sub = QLabel(
            "Play on Spotify or open a download — this banner follows along."
        )
        self.hero_sub.setFont(ui_font(14))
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
        self.hero_play.setToolTip("Play this track")
        self.hero_play.clicked.connect(self.play_requested.emit)
        actions.addWidget(self.hero_play, 0, Qt.AlignmentFlag.AlignVCenter)

        self.hero_add = LucideIconButton(
            "heart", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.hero_add.setCheckable(True)
        self.hero_add.setToolTip("Add to Liked Songs")
        self.hero_add.setAccessibleName("Like")
        self.hero_add.setStyleSheet(
            "QPushButton{"
            "background:rgba(0,0,0,0.42);"
            "border:none;"
            f"border-radius:{LUCIDE_HIT // 2}px;}}"
            "QPushButton:hover{background:rgba(0,0,0,0.55);}"
            "QPushButton:pressed{background:rgba(0,0,0,0.65);}"
            "QPushButton:checked{background:rgba(255,255,255,0.22);}"
        )
        self.hero_add.clicked.connect(self._on_like_clicked)
        actions.addWidget(self.hero_add, 0, Qt.AlignmentFlag.AlignVCenter)

        self.hero_dl = LucideIconButton(
            "download", self, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.hero_dl.setToolTip("Open Downloads")
        self.hero_dl.setAccessibleName("Downloads")
        self.hero_dl.setStyleSheet(
            "QPushButton{"
            "background:rgba(0,0,0,0.42);"
            "border:none;"
            f"border-radius:{LUCIDE_HIT // 2}px;}}"
            "QPushButton:hover{background:rgba(0,0,0,0.55);}"
            "QPushButton:pressed{background:rgba(0,0,0,0.65);}"
        )
        self.hero_dl.clicked.connect(self.open_downloads.emit)
        actions.addWidget(self.hero_dl, 0, Qt.AlignmentFlag.AlignVCenter)
        actions.addStretch(1)
        root.addLayout(actions)

        # Compat aliases used by older wiring / tests
        self.hero_more = self.hero_dl

    def _on_like_clicked(self) -> None:
        on = bool(self.hero_add.isChecked())
        self.set_liked(on)
        self.like_toggled.emit(on)
        # Keep legacy queue signal unused for new like semantics.

    def set_liked(self, liked: bool) -> None:
        on = bool(liked)
        self.hero_add.setChecked(on)
        self.hero_add.setToolTip(
            "Remove from Liked Songs" if on else "Add to Liked Songs"
        )

    def set_text(self, title: str, artist: str = "") -> None:
        self.hero_title.setText((title or "").strip() or "Welcome to Shazify")
        self.hero_sub.setText(
            (artist or "").strip()
            or "Play on Spotify or open a download — this banner follows along."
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
    like_toggled = pyqtSignal(bool)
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
        self.hero.like_toggled.connect(self.like_toggled.emit)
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
        sec.setContentsMargins(0, SPACE_2XL, 0, SPACE_SM)
        sec.setSpacing(SPACE_MD)
        head = QHBoxLayout()
        h2 = QLabel("Recent downloads")
        h2.setFont(ui_font(TYPE_SECTION, bold=True))
        h2.setStyleSheet(
            f"color:{TEXT_PRIMARY};background:transparent;letter-spacing:-0.3px;"
        )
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


def reveal_path_in_os(path: str) -> None:
    """Reveal a local file in Finder / Explorer / file manager."""
    path = os.path.abspath((path or "").strip())
    if not path or not os.path.exists(path):
        return
    try:
        if sys.platform == "darwin":
            import subprocess

            subprocess.Popen(["open", "-R", path])  # noqa: S603
        elif sys.platform == "win32":
            import subprocess

            subprocess.Popen(  # noqa: S603
                ["explorer", f"/select,{os.path.normpath(path)}"]
            )
        else:
            folder = path if os.path.isdir(path) else os.path.dirname(path)
            QDesktopServices.openUrl(QUrl.fromLocalFile(folder or path))
    except Exception:
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder or path))


class _GlassSheetDialog(QDialog):
    """Frameless single-layer glass sheet — no outer pad / drop-shadow double edge."""

    CARD_W = 420

    def __init__(self, parent: QWidget | None = None, *, title: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title or "Shazify")
        self.setModal(True)
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint
        )
        # One painted surface only — translucent pad + QGraphicsDropShadow
        # was what made the sheet look double-edged on macOS.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(self.CARD_W)
        self.setStyleSheet(
            "QDialog{"
            "background:qlineargradient(x1:0,y1:0,x2:0.2,y2:1,"
            "stop:0 #1c1c1e, stop:0.55 #101012, stop:1 #080808);"
            f"border:1px solid rgba(255,255,255,0.10);"
            f"border-radius:{RADIUS_GLASS}px;}}"
        )

        self._card = self  # layout host is the dialog itself
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(SPACE_XL, SPACE_LG, SPACE_XL, SPACE_LG)
        self._lay.setSpacing(SPACE_MD)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._clip_rounded()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._clip_rounded)

    def _clip_rounded(self) -> None:
        if self.width() < 8 or self.height() < 8:
            return
        path = QPainterPath()
        path.addRoundedRect(
            QRectF(self.rect()), float(RADIUS_GLASS), float(RADIUS_GLASS)
        )
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

    def _make_header(self, title: str) -> QHBoxLayout:
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        label = QLabel(title)
        label.setFont(ui_font(20, bold=True))
        label.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};background:transparent;letter-spacing:-0.4px;}}"
        )
        head.addWidget(label, 1)
        close_btn = LucideIconButton(
            "x", self, size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH_SM
        )
        close_btn.setToolTip("Close")
        close_btn.setStyleSheet(
            "QPushButton{background:rgba(255,255,255,0.06);border:none;"
            f"border-radius:{LUCIDE_HIT_SM // 2}px;}}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
        )
        close_btn.clicked.connect(self.reject)
        head.addWidget(close_btn, 0)
        return head


class RemoveTrackDialog(_GlassSheetDialog):
    """Confirm remove with an optional soft toggle to also delete the audio file."""

    CARD_W = 400

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        title_text: str = "this track",
        artist_text: str = "",
        remove_label: str = "Remove",
        offer_delete_file: bool = True,
        default_delete_file: bool = False,
    ):
        super().__init__(parent, title="Remove track?")
        self.delete_file = False

        self._lay.addLayout(self._make_header("Remove track?"))

        track = (title_text or "this track").strip() or "this track"
        artist = (artist_text or "").strip()
        sub = QLabel(
            f"Remove “{track}”"
            + (f" — {artist}" if artist else "")
            + " from your library list?"
        )
        sub.setWordWrap(True)
        sub.setFont(ui_font(13))
        sub.setStyleSheet(
            f"QLabel{{color:{TEXT_SECONDARY};background:transparent;}}"
        )
        self._lay.addWidget(sub)

        self._toggle: ToggleSwitch | None = None
        if offer_delete_file:
            row = QFrame()
            row.setObjectName("softSwitchRow")
            row.setStyleSheet(
                "QFrame#softSwitchRow{"
                "background:rgba(255,255,255,0.06);"
                f"border-radius:{RADIUS_ROW}px;"
                "border:1px solid rgba(255,255,255,0.06);}"
            )
            row_lay = QHBoxLayout(row)
            row_lay.setContentsMargins(SPACE_MD, SPACE_MD, SPACE_MD, SPACE_MD)
            row_lay.setSpacing(SPACE_MD)

            icon = QLabel()
            icon.setPixmap(lucide_icon("folder", 18).pixmap(18, 18))
            icon.setFixedSize(22, 22)
            row_lay.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)

            texts = QVBoxLayout()
            texts.setContentsMargins(0, 0, 0, 0)
            texts.setSpacing(2)
            title = QLabel("Also delete file from device")
            title.setFont(ui_font(13, bold=True))
            title.setStyleSheet(
                f"QLabel{{color:{TEXT_PRIMARY};background:transparent;}}"
            )
            hint = QLabel("Soft switch · permanently removes the audio file")
            hint.setFont(ui_font(11))
            hint.setStyleSheet(
                f"QLabel{{color:{TEXT_MUTED};background:transparent;}}"
            )
            texts.addWidget(title)
            texts.addWidget(hint)
            row_lay.addLayout(texts, 1)

            self._toggle = ToggleSwitch(row)
            self._toggle.setChecked(bool(default_delete_file))
            row_lay.addWidget(self._toggle, 0, Qt.AlignmentFlag.AlignVCenter)
            self._lay.addWidget(row)

        btns = QHBoxLayout()
        btns.setSpacing(SPACE_SM)
        cancel = PaintedPillButton("Cancel", height=42)
        cancel.setFont(ui_font(13, bold=True))
        cancel.clicked.connect(self.reject)
        confirm = PaintedPillButton(
            remove_label or "Remove",
            kind=PaintedPillButton.KIND_SILVER,
            height=42,
        )
        confirm.setFont(ui_font(13, bold=True))
        confirm.clicked.connect(self._accept_remove)
        btns.addWidget(cancel, 1)
        btns.addWidget(confirm, 1)
        self._lay.addLayout(btns)

    def _accept_remove(self) -> None:
        self.delete_file = bool(self._toggle is not None and self._toggle.isChecked())
        self.accept()


def _qr_pixmap(data: str, *, size: int = 200, quiet: int = 2) -> QPixmap:
    """Build a crisp QR pixmap (no Pillow). Falls back to a placeholder tile."""
    try:
        import qrcode

        qr = qrcode.QRCode(border=quiet, box_size=1, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(data)
        qr.make(fit=True)
        matrix = qr.get_matrix()
    except Exception:
        pix = QPixmap(size, size)
        pix.fill(QColor(255, 255, 255))
        return pix

    n = len(matrix)
    dpr = 2.0
    img = QImage(int(size * dpr), int(size * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(255, 255, 255).rgb())
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    cell = (size * dpr) / float(n)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(12, 12, 14))
    for y, row in enumerate(matrix):
        for x, on in enumerate(row):
            if not on:
                continue
            p.drawRect(QRectF(x * cell, y * cell, cell + 0.6, cell + 0.6))
    p.end()
    img.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(img)


def _logo_usdt(size: int = 36) -> QPixmap:
    """Tether-style green disc with a T mark."""
    dpr = 2.0
    img = QImage(int(size * dpr), int(size * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(dpr, dpr)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(38, 161, 123))
    p.drawEllipse(QRectF(0.5, 0.5, size - 1, size - 1))
    p.setPen(QPen(QColor(255, 255, 255), max(2.0, size * 0.08), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    cx, cy = size / 2.0, size / 2.0
    p.drawLine(QPointF(cx, cy - size * 0.22), QPointF(cx, cy + size * 0.26))
    p.drawLine(QPointF(cx - size * 0.18, cy - size * 0.12), QPointF(cx + size * 0.18, cy - size * 0.12))
    p.setPen(QPen(QColor(255, 255, 255), max(1.6, size * 0.06)))
    p.drawLine(QPointF(cx - size * 0.14, cy + size * 0.08), QPointF(cx + size * 0.14, cy + size * 0.08))
    p.end()
    img.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(img)


def _logo_paypal(size: int = 36) -> QPixmap:
    """PayPal-style dual-P mark on a rounded tile."""
    dpr = 2.0
    img = QImage(int(size * dpr), int(size * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(dpr, dpr)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), 9, 9)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(0, 112, 186))
    grad.setColorAt(1.0, QColor(0, 50, 160))
    p.fillPath(path, grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 156, 222))
    p.setFont(ui_font(int(size * 0.42), bold=True))
    p.setPen(QColor(255, 255, 255))
    p.drawText(QRectF(0, 0, size, size), int(Qt.AlignmentFlag.AlignCenter), "P")
    p.setPen(QColor(0, 200, 255, 180))
    p.drawText(QRectF(size * 0.08, size * 0.06, size, size), int(Qt.AlignmentFlag.AlignCenter), "P")
    p.end()
    img.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(img)


def _logo_blubank(size: int = 36) -> QPixmap:
    """Blue Bank–inspired card chip mark."""
    dpr = 2.0
    img = QImage(int(size * dpr), int(size * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(dpr, dpr)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), 9, 9)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(56, 120, 255))
    grad.setColorAt(1.0, QColor(20, 48, 160))
    p.fillPath(path, grad)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(255, 210, 90))
    chip = QRectF(size * 0.18, size * 0.28, size * 0.28, size * 0.22)
    p.drawRoundedRect(chip, 2.5, 2.5)
    p.setPen(QPen(QColor(255, 255, 255, 220), 1.6))
    p.drawLine(QPointF(size * 0.18, size * 0.68), QPointF(size * 0.82, size * 0.68))
    p.drawLine(QPointF(size * 0.18, size * 0.78), QPointF(size * 0.55, size * 0.78))
    p.end()
    img.setDevicePixelRatio(dpr)
    return QPixmap.fromImage(img)


class _DonateTabButton(QPushButton):
    """Pill tab with a brand logo + label."""

    def __init__(self, text: str, logo: QPixmap, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(54)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setIcon(QIcon(logo))
        self.setIconSize(QSize(22, 22))
        self.setText(text)
        self.setFont(ui_font(12, bold=True))
        self._refresh()
        self.toggled.connect(lambda _=False: self._refresh())

    def _refresh(self) -> None:
        if self.isChecked():
            self.setStyleSheet(
                "QPushButton{"
                "background:rgba(255,255,255,0.12);"
                f"color:{TEXT_PRIMARY};"
                "border:1px solid rgba(255,255,255,0.16);"
                f"border-radius:{RADIUS_ROW}px;"
                "padding:6px 8px;}"
            )
        else:
            self.setStyleSheet(
                "QPushButton{"
                "background:rgba(255,255,255,0.04);"
                f"color:{TEXT_MUTED};"
                "border:1px solid rgba(255,255,255,0.06);"
                f"border-radius:{RADIUS_ROW}px;"
                "padding:6px 8px;}"
                "QPushButton:hover{"
                "background:rgba(255,255,255,0.08);"
                f"color:{TEXT_PRIMARY};}}"
            )


class DonateDialog(_GlassSheetDialog):
    """Tabbed support sheet: USDT, PayPal, and bank card — with QR where useful."""

    CARD_W = 440

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        url: str = DONATE_PAYPAL_URL,
        start_in_webview: bool = False,
    ):
        super().__init__(parent, title="Support Shazify")
        _ = (url, start_in_webview)  # compat with older call sites

        self._lay.setContentsMargins(SPACE_LG, SPACE_MD, SPACE_LG, SPACE_MD)
        self._lay.setSpacing(SPACE_SM)
        self._lay.addLayout(self._make_header("Support Shazify"))

        hint = QLabel("Tips keep Shazify independent — pick a method below")
        hint.setFont(ui_font(12))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        self._lay.addWidget(hint)

        tabs = QHBoxLayout()
        tabs.setContentsMargins(0, SPACE_XS, 0, 0)
        tabs.setSpacing(SPACE_SM)
        self._tab_crypto = _DonateTabButton("Crypto", _logo_usdt(28), self)
        self._tab_paypal = _DonateTabButton("PayPal", _logo_paypal(28), self)
        self._tab_card = _DonateTabButton("کارت", _logo_blubank(28), self)
        for btn in (self._tab_crypto, self._tab_paypal, self._tab_card):
            tabs.addWidget(btn)
        self._lay.addLayout(tabs)

        self._stack = QStackedWidget(self)
        self._stack.addWidget(self._build_crypto_page())
        self._stack.addWidget(self._build_paypal_page())
        self._stack.addWidget(self._build_card_page())
        self._lay.addWidget(self._stack, 1)

        self._tab_crypto.clicked.connect(lambda: self._select_tab(0))
        self._tab_paypal.clicked.connect(lambda: self._select_tab(1))
        self._tab_card.clicked.connect(lambda: self._select_tab(2))
        self._select_tab(0)

        self.setMinimumHeight(560)
        self.resize(self.CARD_W, 600)

    def _select_tab(self, index: int) -> None:
        self._stack.setCurrentIndex(index)
        self._tab_crypto.setChecked(index == 0)
        self._tab_paypal.setChecked(index == 1)
        self._tab_card.setChecked(index == 2)

    def _flash_copied(self, button: QPushButton, label: str = "Copied") -> None:
        old = button.text()
        button.setText(label)
        button.setEnabled(False)
        QTimer.singleShot(
            1200,
            lambda: (button.setText(old), button.setEnabled(True)),
        )

    def _copy_text(self, text: str, button: QPushButton | None = None) -> None:
        QGuiApplication.clipboard().setText(text)
        if button is not None:
            self._flash_copied(button)

    def _mono_box(self, text: str) -> QLabel:
        box = QLabel(text)
        box.setWordWrap(True)
        box.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        box.setFont(ui_font(12))
        box.setStyleSheet(
            f"QLabel{{color:{TEXT_PRIMARY};background:rgba(255,255,255,0.05);"
            f"border:1px solid rgba(255,255,255,0.08);border-radius:{RADIUS_ROW}px;"
            f"padding:{SPACE_MD}px;}}"
        )
        return box

    def _primary_btn(self, text: str) -> PaintedPillButton:
        btn = PaintedPillButton(text, kind=PaintedPillButton.KIND_SILVER, height=42)
        btn.setFont(ui_font(13, bold=True))
        return btn

    def _qr_frame(self, data: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("donateQr")
        frame.setStyleSheet(
            "QFrame#donateQr{"
            "background:#ffffff;"
            f"border-radius:{RADIUS_ROW}px;"
            "padding:10px;}"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(0)
        qr = QLabel()
        qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        qr.setPixmap(_qr_pixmap(data, size=188))
        lay.addWidget(qr)
        return frame

    def _build_crypto_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, SPACE_SM, 0, 0)
        lay.setSpacing(SPACE_SM)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(_logo_usdt(40))
        head.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        t = QLabel("Tether (USDT)")
        t.setFont(ui_font(15, bold=True))
        t.setStyleSheet(f"QLabel{{color:{TEXT_PRIMARY};background:transparent;}}")
        s = QLabel(DONATE_USDT_NETWORK)
        s.setFont(ui_font(12))
        s.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        titles.addWidget(t)
        titles.addWidget(s)
        head.addLayout(titles, 1)
        lay.addLayout(head)

        lay.addWidget(self._qr_frame(f"ethereum:{DONATE_USDT_ADDRESS}"), 0, Qt.AlignmentFlag.AlignHCenter)
        tip = QLabel("Scan with your wallet · ERC-20 only")
        tip.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        tip.setFont(ui_font(11))
        tip.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        lay.addWidget(tip)

        lay.addWidget(self._mono_box(DONATE_USDT_ADDRESS))
        copy_btn = self._primary_btn("Copy wallet address")
        copy_btn.clicked.connect(
            lambda: self._copy_text(DONATE_USDT_ADDRESS, copy_btn)
        )
        lay.addWidget(copy_btn)
        lay.addStretch(1)
        return page

    def _build_paypal_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, SPACE_SM, 0, 0)
        lay.setSpacing(SPACE_SM)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(_logo_paypal(40))
        head.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        t = QLabel("PayPal")
        t.setFont(ui_font(15, bold=True))
        t.setStyleSheet(f"QLabel{{color:{TEXT_PRIMARY};background:transparent;}}")
        s = QLabel("paypal.me/RezaMohmedi")
        s.setFont(ui_font(12))
        s.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        titles.addWidget(t)
        titles.addWidget(s)
        head.addLayout(titles, 1)
        lay.addLayout(head)

        lay.addWidget(self._qr_frame(DONATE_PAYPAL_URL), 0, Qt.AlignmentFlag.AlignHCenter)
        tip = QLabel("Scan to open PayPal · or use the button below")
        tip.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        tip.setFont(ui_font(11))
        tip.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        lay.addWidget(tip)

        lay.addWidget(self._mono_box(DONATE_PAYPAL_URL))
        row = QHBoxLayout()
        row.setSpacing(SPACE_SM)
        open_btn = self._primary_btn("Open PayPal")
        open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(DONATE_PAYPAL_URL))
        )
        copy_btn = PaintedPillButton("Copy link", height=42)
        copy_btn.setFont(ui_font(13, bold=True))
        copy_btn.clicked.connect(
            lambda: self._copy_text(DONATE_PAYPAL_URL, copy_btn)
        )
        row.addWidget(open_btn, 1)
        row.addWidget(copy_btn, 1)
        lay.addLayout(row)
        lay.addStretch(1)
        return page

    def _build_card_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, SPACE_SM, 0, 0)
        lay.setSpacing(SPACE_SM)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(_logo_blubank(40))
        head.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        t = QLabel(DONATE_CARD_BANK)
        t.setFont(ui_font(15, bold=True))
        t.setStyleSheet(f"QLabel{{color:{TEXT_PRIMARY};background:transparent;}}")
        s = QLabel("Card-to-card · Iran")
        s.setFont(ui_font(12))
        s.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        titles.addWidget(t)
        titles.addWidget(s)
        head.addLayout(titles, 1)
        lay.addLayout(head)

        # Visual bank card
        card = QFrame()
        card.setObjectName("blueCard")
        card.setMinimumHeight(150)
        card.setStyleSheet(
            "QFrame#blueCard{"
            "background:qlineargradient(x1:0,y1:0,x2:1,y2:1,"
            "stop:0 #3a78ff, stop:0.55 #1e3fb8, stop:1 #0b1a66);"
            f"border-radius:{RADIUS_GLASS - 4}px;"
            "border:1px solid rgba(255,255,255,0.18);}"
        )
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(SPACE_LG, SPACE_LG, SPACE_LG, SPACE_LG)
        card_lay.setSpacing(SPACE_SM)
        bank = QLabel(DONATE_CARD_BANK)
        bank.setFont(ui_font(12, bold=True))
        bank.setStyleSheet("QLabel{color:rgba(255,255,255,0.85);background:transparent;}")
        card_lay.addWidget(bank)
        card_lay.addStretch(1)
        spaced = " ".join(
            DONATE_CARD_NUMBER[i : i + 4]
            for i in range(0, len(DONATE_CARD_NUMBER), 4)
        )
        num = QLabel(spaced)
        num.setFont(ui_font(20, bold=True))
        num.setStyleSheet(
            "QLabel{color:#ffffff;background:transparent;letter-spacing:1.5px;}"
        )
        card_lay.addWidget(num)
        name = QLabel(DONATE_CARD_NAME)
        name.setFont(ui_font(12))
        name.setStyleSheet("QLabel{color:rgba(255,255,255,0.9);background:transparent;}")
        card_lay.addWidget(name)
        lay.addWidget(card)

        tip = QLabel("Copy the number, then transfer from your banking app")
        tip.setWordWrap(True)
        tip.setFont(ui_font(11))
        tip.setStyleSheet(f"QLabel{{color:{TEXT_MUTED};background:transparent;}}")
        lay.addWidget(tip)

        copy_btn = self._primary_btn("Copy card number")
        copy_btn.clicked.connect(
            lambda: self._copy_text(DONATE_CARD_NUMBER, copy_btn)
        )
        lay.addWidget(copy_btn)
        lay.addStretch(1)
        return page


# Back-compat alias for older imports / call sites.
DonateWebDialog = DonateDialog


class AboutChooserDialog(_GlassSheetDialog):
    """About entry — choose Donate or project Info."""

    CHOICE_DONATE = "donate"
    CHOICE_INFO = "info"
    CARD_W = 400

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent, title="About Shazify")
        self.choice: str | None = None

        self._lay.addLayout(self._make_header("About Shazify"))

        sub = QLabel(
            "Built independently by Reza Mohmedi. Pick how you’d like to continue."
        )
        sub.setWordWrap(True)
        sub.setFont(ui_font(13))
        sub.setStyleSheet(
            f"QLabel{{color:{TEXT_SECONDARY};background:transparent;}}"
        )
        self._lay.addWidget(sub)
        self._lay.addSpacing(SPACE_SM)

        donate = PaintedPillButton(
            "Donate",
            kind=PaintedPillButton.KIND_SILVER,
            height=44,
        )
        donate.setFont(ui_font(14, bold=True))
        donate.clicked.connect(self._pick_donate)
        self._lay.addWidget(donate)

        info = PaintedPillButton("Info", height=44)
        info.setFont(ui_font(14, bold=True))
        info.clicked.connect(self._pick_info)
        self._lay.addWidget(info)

    def _pick_donate(self) -> None:
        self.choice = self.CHOICE_DONATE
        self.accept()

    def _pick_info(self) -> None:
        self.choice = self.CHOICE_INFO
        self.accept()
