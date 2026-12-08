"""Hand-built widgets for the main window: the preview panel and what it shares with the card.

Everything here paints itself or is placed by a layout, so the window draws the
same on macOS, Windows and Linux, in a light or a dark OS theme. Type is sized
in pixels: a Qt point is one pixel on macOS and a third more elsewhere, which is
how one fixed-size window ends up with different text sizes per platform.
"""

from __future__ import annotations

import html
import math

from PyQt6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

# Prefer Apple's system face; fall back cleanly elsewhere.
FONT_FAMILY = ".AppleSystemUIFont"
WHITE = QColor(255, 255, 255)
BLACK = QColor(8, 8, 8)
GREEN = QColor(245, 245, 245)  # progress fill (monochrome)
VIOLET = QColor(18, 18, 18)
DEEP_VIOLET = QColor(0, 0, 0)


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
        # Helvetica Neue keeps metrics close if SF isn't resolved by name
        font.setFamilies([FONT_FAMILY, "Helvetica Neue", "Arial"])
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

    def sizeHint(self) -> QSize:
        return QSize(120, self.THICKNESS)

    def minimumSizeHint(self) -> QSize:
        return QSize(self.THICKNESS, self.THICKNESS)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        track = QRectF(self.rect())
        radius = track.height() / 2
        painter.setBrush(QColor(255, 255, 255, 22))
        painter.drawRoundedRect(track, radius, radius)
        span = self.maximum() - self.minimum()
        done = (self.value() - self.minimum()) / span if span > 0 else 0.0
        if done > 0:
            fill = QRectF(track)
            fill.setWidth(max(track.height(), track.width() * min(done, 1.0)))
            painter.setBrush(GREEN)
            painter.drawRoundedRect(fill, radius, radius)


class DownloadButton(QPushButton):
    """Download CTA that becomes a shaped progress bar while a run is active — no percent text."""

    HEIGHT = 46
    RADIUS = 14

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
            fill = QColor(255, 255, 255) if enabled else QColor(255, 255, 255, 20)
            if hover and enabled:
                fill = QColor(242, 242, 242)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(rect, radius, radius)
            painter.setPen(QColor(10, 10, 10) if enabled else QColor(255, 255, 255, 72))
            painter.setFont(self.font())
            painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignCenter), "Download")
            return

        # Busy: soft glass track + white progress fill (shape only — no digits).
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1))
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

    _KINDS = {
        "idle": "rgba(255,255,255,0.35)",
        "info": "rgba(255,255,255,0.55)",
        "working": "rgba(255,255,255,0.92)",
        "success": "rgba(255,255,255,0.85)",
        "error": "rgba(255,255,255,0.70)",
    }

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
        layout.setContentsMargins(2, 0, 2, 0)
        layout.setSpacing(8)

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
            "background-color: rgba(0,0,0,160);"
            "border: 1px solid rgba(255,255,255,40);"
            "border-radius: 10px;"
            "}"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(8)
        self._caption = QLabel("COUNTER")
        self._caption.setFont(ui_font(10, bold=True))
        self._caption.setStyleSheet(
            "color: rgba(255,255,255,180); letter-spacing: 0.4px;"
        )
        layout.addWidget(self._caption)
        self._value = QLabel("Songs downloaded 0")
        self._value.setFont(ui_font(13, bold=True))
        self._value.setStyleSheet("color: rgba(255,255,255,245);")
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
            "border:1px solid rgba(255,255,255,0.06);"
            "border-radius:14px;"
            "}"
        )
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 10, 12, 10)
        row.setSpacing(12)

        self._cover = CoverArt()
        self._cover.setFixedSize(self.COVER, self.COVER)
        self._cover.RADIUS = 10
        row.addWidget(self._cover, 0, Qt.AlignmentFlag.AlignVCenter)

        text = QVBoxLayout()
        text.setSpacing(2)
        text.setContentsMargins(0, 4, 0, 4)
        self._title = ElidedLabel(ui_font(14, bold=True))
        self._title.setStyleSheet("color:#FFFFFF;background:transparent;")
        self._title.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self._title.setText("Spotify")
        text.addWidget(self._title)
        self._artist = ElidedLabel(ui_font(12))
        self._artist.setStyleSheet(
            "color:rgba(255,255,255,0.42);background:transparent;"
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


class LucideIconButton(QPushButton):
    """Lucide-style stroke icons — one family for actions and chrome."""

    SIZE = 40
    ICON = 20
    STROKE = 1.75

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
        "search": "Matching",
        "rotate-ccw": "Retry",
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
        self._box = int(size) if size else self.SIZE
        self._glyph = int(icon) if icon else max(14, round(self._box * 0.5))
        self._stroke = 1.5 if self._box <= 32 else self.STROKE
        self.setFixedSize(self._box, self._box)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        tip = self._TIPS.get(kind, kind)
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        r = self._box // 2
        self.setStyleSheet(
            "QPushButton{"
            "background:rgba(255,255,255,0.07);"
            "border:1px solid rgba(255,255,255,0.10);"
            f"border-radius:{r}px;"
            "}"
            "QPushButton:hover{background:rgba(255,255,255,0.14);}"
            "QPushButton:pressed{background:rgba(255,255,255,0.20);}"
            "QPushButton:checked{background:rgba(255,255,255,0.18);"
            "border-color:rgba(255,255,255,0.22);}"
            "QPushButton:disabled{background:rgba(255,255,255,0.03);"
            "border-color:rgba(255,255,255,0.05);}"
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


class GearButton(LucideIconButton):
    """Header settings control — Lucide gear, same family as Close."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__("settings", parent, size=30, icon=16)


class PreviewPanel(QFrame):
    """Centered preview card: cover → meta → link → icons → Auto CTA."""

    OPEN_WIDTH = 292
    TUCK = 5
    INSET = 24
    COVER = 160
    EMPTY_TITLE = "Waiting"
    EMPTY_HINT = "Play something on Spotify"
    add_requested = pyqtSignal()
    download_requested = pyqtSignal()
    copy_requested = pyqtSignal()
    auto_toggled = pyqtSignal(bool)

    def __init__(self, card: QWidget, card_progress: QWidget, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("previewPanel")
        height = max(card.height() - 20, 420)
        self.setGeometry(card.x() + card.width() - self.TUCK, card.y() + 10, 0, height)
        self.stackUnder(card)
        # Same as the main card: Qt drop shadows paint a soft glass rectangle
        # that does not follow border-radius and looks like a broken outer layer.
        self.setGraphicsEffect(None)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._open = False
        self._cover_url = ""
        self._track_url = ""
        self._animation: QPropertyAnimation | None = None
        self._has_track = False

        root = QVBoxLayout(self)
        root.setContentsMargins(self.TUCK + self.INSET, 28, self.INSET, 20)
        root.setSpacing(0)
        root.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)

        self._stage = CoverStage(self.COVER)
        self._cover = self._stage.cover
        self._cover.RADIUS = 16
        root.addWidget(self._stage, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(10)

        self._title = QLabel(self.EMPTY_TITLE)
        self._title.setFont(ui_font(16, bold=True))
        self._title.setStyleSheet("color:#FFFFFF;background:transparent;")
        self._title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._title.setWordWrap(True)
        self._title.setFixedWidth(self.COVER + 24)
        root.addWidget(self._title, 0, Qt.AlignmentFlag.AlignHCenter)

        self._artist = QLabel(self.EMPTY_HINT)
        self._artist.setFont(ui_font(12))
        self._artist.setStyleSheet("color:rgba(255,255,255,0.45);background:transparent;")
        self._artist.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._artist.setWordWrap(True)
        self._artist.setFixedWidth(self.COVER + 24)
        root.addWidget(self._artist, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(10)

        self._link = QLabel("")
        self._link.setFont(ui_font(11))
        self._link.setStyleSheet("color:rgba(255,255,255,0.32);background:transparent;")
        self._link.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._link.setWordWrap(False)
        self._link.setFixedWidth(self.COVER + 24)
        self._link.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._link.hide()
        root.addWidget(self._link, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(16)

        # Icon actions only — Auto lives as a full-width CTA below.
        actions = QHBoxLayout()
        actions.setSpacing(14)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch(1)
        self.copy_btn = LucideIconButton("copy")
        self.add_btn = LucideIconButton("plus")
        self.download_btn = LucideIconButton("download")
        actions.addWidget(self.copy_btn)
        actions.addWidget(self.add_btn)
        actions.addWidget(self.download_btn)
        actions.addStretch(1)
        root.addLayout(actions)
        root.addStretch(1)

        self.auto_btn = QPushButton("Auto-download")
        self.auto_btn.setObjectName("previewAutoBtn")
        self.auto_btn.setCheckable(True)
        self.auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.auto_btn.setFixedSize(self.COVER + 24, 44)
        self.auto_btn.setFont(ui_font(13, bold=True))
        self.auto_btn.setToolTip("Download each new Spotify track automatically")
        self.auto_btn.setAccessibleName("Auto-download")
        self.auto_btn.setStyleSheet(
            "QPushButton#previewAutoBtn{"
            "background:rgba(255,255,255,0.07);"
            "border:1px solid rgba(255,255,255,0.12);"
            "border-radius:12px;"
            "color:rgba(255,255,255,0.72);"
            "padding:0 12px;"
            "}"
            "QPushButton#previewAutoBtn:hover{"
            "background:rgba(255,255,255,0.12);"
            "color:rgba(255,255,255,0.92);"
            "}"
            "QPushButton#previewAutoBtn:pressed{"
            "background:rgba(255,255,255,0.16);"
            "}"
            "QPushButton#previewAutoBtn:checked{"
            "background:rgba(255,255,255,0.18);"
            "border-color:rgba(255,255,255,0.30);"
            "color:#FFFFFF;"
            "}"
        )
        root.addWidget(self.auto_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        root.addSpacing(14)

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
        root.addSpacing(10)

        self._progress = ProgressLine()
        self._progress.setFixedHeight(ProgressLine.THICKNESS)
        root.addWidget(self._progress)

        self._year = Tag(ui_font(12))
        self._year.hide()
        self._body = self

        self.add_btn.clicked.connect(self.add_requested.emit)
        self.download_btn.clicked.connect(self.download_requested.emit)
        self.copy_btn.clicked.connect(self.copy_requested.emit)
        self.auto_btn.toggled.connect(self._on_auto_toggled)
        # Always clickable — handlers report "nothing playing" if empty.
        for btn in (self.copy_btn, self.add_btn, self.download_btn, self.auto_btn):
            btn.setEnabled(True)

    def _on_auto_toggled(self, on: bool) -> None:
        self._refresh_auto_label(on)
        self.auto_toggled.emit(bool(on))

    def _refresh_auto_label(self, on: bool) -> None:
        self.auto_btn.setText("Auto-download · On" if on else "Auto-download")
        self.auto_btn.setAccessibleName(
            "Auto-download on" if on else "Auto-download off"
        )

    def set_auto_download(self, on: bool) -> None:
        on = bool(on)
        self.auto_btn.blockSignals(True)
        self.auto_btn.setChecked(on)
        self._refresh_auto_label(on)
        self.auto_btn.blockSignals(False)

    def is_open(self) -> bool:
        return self._open

    def set_open(self, open_: bool) -> None:
        self._open = open_
        end = QSize(self.OPEN_WIDTH if open_ else 0, self.height())
        if self._animation is not None:
            self._animation.stop()
        # Instant open — avoids half-drawn messy frames during animation
        self.resize(end)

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
        self._progress.setValue(percent)


class QueueRow(QWidget):
    """One queued Spotify link — title, artist, soft status, retry/remove."""

    removed = None  # set per-instance as a callable
    retried = None  # set per-instance as a callable (failed → retry)
    ROW_H = 72
    ACTION = 28

    def __init__(
        self,
        url: str,
        title: str = "",
        artist: str = "",
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.url = url
        self.title = (title or "").strip()
        self.artist = (artist or "").strip()
        self.status = "queued"
        self.setFixedHeight(self.ROW_H)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # Grid keeps text + trailing controls on one shared vertical mid-line.
        grid = QGridLayout(self)
        grid.setContentsMargins(16, 14, 12, 14)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(3)
        grid.setColumnStretch(1, 1)
        grid.setColumnMinimumWidth(2, 54)
        grid.setColumnMinimumWidth(4, self.ACTION)

        self._mark = QLabel()
        self._mark.setFixedSize(8, 8)
        self._mark.setStyleSheet(
            "QLabel{background:rgba(255,255,255,0.35);border-radius:4px;}"
        )
        grid.addWidget(self._mark, 0, 0, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self._title = QLabel(self._headline())
        self._title.setFont(ui_font(13, bold=True))
        self._title.setStyleSheet(
            "QLabel{color:#FFFFFF;background:transparent;padding:0;margin:0;}"
        )
        self._title.setWordWrap(False)
        self._title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._title.setMinimumHeight(self._title.fontMetrics().height() + 2)
        grid.addWidget(self._title, 0, 1)

        self._sub = QLabel(self._subtitle())
        self._sub.setFont(ui_font(11))
        self._sub.setStyleSheet(
            "QLabel{color:rgba(255,255,255,0.42);background:transparent;padding:0;margin:0;}"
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

        self._retry = LucideIconButton("rotate-ccw", self, size=self.ACTION, icon=14)
        self._retry.setToolTip("Retry download")
        self._retry.setAccessibleName("Retry")
        self._retry.clicked.connect(self._emit_retried)
        self._retry.hide()
        grid.addWidget(self._retry, 0, 3, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self._remove = LucideIconButton("x", self, size=self.ACTION, icon=14)
        self._remove.setToolTip("Remove")
        self._remove.setAccessibleName("Remove")
        # Same footprint as Retry so the trailing trio shares one mid-line.
        self._remove.clicked.connect(self._emit_removed)
        grid.addWidget(self._remove, 0, 4, 2, 1, Qt.AlignmentFlag.AlignVCenter)

        self.set_status("queued")

    def sizeHint(self) -> QSize:
        return QSize(320, self.ROW_H)

    def _headline(self) -> str:
        return self.title or "Spotify track"

    def _subtitle(self) -> str:
        if self.artist:
            return self.artist
        return self.url.replace("https://open.spotify.com/", "")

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
            f"QLabel{{background:{bg};color:{fg};border-radius:11px;padding:0 10px;}}"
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
