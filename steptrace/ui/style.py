"""Colori, foglio di stile e piccoli aiuti grafici comuni."""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

INK = "#16191D"
GROUND = "#F3F4F1"
LINE = "#DADDD8"
MUTED = "#5B6168"
ACCENT = "#0E6E66"
ACCENT_LIGHT = "#7FD1C7"
ACCENT_BG = "#E3F1EF"
WARN_BG = "#FEF3C7"
WARN_FG = "#78350F"

QSS = f"""
QWidget {{ font-family: "Segoe UI", "IBM Plex Sans", sans-serif; font-size: 10pt; color: {INK}; }}
QMainWindow, QStackedWidget > QWidget#page {{ background: {GROUND}; }}
QWidget#page {{ background: {GROUND}; }}
QFrame#topbar {{ background: {INK}; }}
QFrame#topbar QLabel {{ color: #F3F4F1; }}
QFrame#topbar QLabel#subtle {{ color: #A9B0B8; font-size: 9pt; }}
QFrame#topbar QPushButton {{ color: #F3F4F1; background: transparent; border: 1px solid #5B6168; border-radius: 6px; padding: 6px 14px; }}
QFrame#topbar QPushButton:hover {{ border-color: {ACCENT_LIGHT}; }}
QFrame#topbar QPushButton#primary {{ background: {ACCENT_LIGHT}; color: #10231F; border: none; font-weight: 600; }}
QFrame#topbar QPushButton#accent {{ background: #F59E0B; color: #16191D; border: none; font-weight: 600; padding: 6px 16px; }}
QFrame#topbar QPushButton#accent:hover {{ background: #FBBF24; }}
QPushButton#accent {{ background: #F59E0B; color: #16191D; border: none; font-weight: 600; padding: 7px 14px; }}
QPushButton#accent:hover {{ background: #FBBF24; }}
QFrame#topbar QPushButton:disabled {{ color: #6B7178; border-color: #3A4048; }}
QFrame#card, QGroupBox {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 10px; }}
QGroupBox {{ margin-top: 14px; padding: 18px 12px 12px 12px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; top: 4px; padding: 0 4px; background: transparent; }}
QGroupBox QWidget {{ font-weight: normal; }}
QPushButton {{ background: #FFFFFF; border: 1px solid #C9CDC6; border-radius: 6px; padding: 6px 12px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:disabled {{ color: #9AA0A6; background: #F7F7F5; }}
QPushButton#primary {{ background: {ACCENT}; color: #FFFFFF; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: #0B5A53; }}
QPushButton#primary:disabled {{ background: #B7CFCB; color: #F3F4F1; }}
QListWidget#segments::item {{ border: 2px solid transparent; border-radius: 6px; padding: 6px; }}
QListWidget#segments::item:selected {{ border: 2px solid {ACCENT}; }}
QPushButton#danger {{ color: #B42318; border-color: #B42318; }}
QPushButton#tile {{ text-align: left; padding: 20px; border-radius: 12px; font-size: 11pt; }}
QPushButton#tile:hover {{ border: 2px solid {ACCENT}; }}
QLineEdit, QPlainTextEdit, QDateTimeEdit, QComboBox, QDoubleSpinBox, QSpinBox {{
  background: #FFFFFF; border: 1px solid #C9CDC6; border-radius: 6px; padding: 5px 8px; min-height: 22px; }}
QLineEdit:focus, QPlainTextEdit:focus, QDateTimeEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down, QDateTimeEdit::drop-down {{ border: none; width: 22px; }}
QTableWidget, QListWidget {{ background: #FFFFFF; border: 1px solid {LINE}; border-radius: 8px; gridline-color: #ECEEEA;
  selection-background-color: {ACCENT_BG}; selection-color: {INK}; }}
QHeaderView::section {{ background: #FFFFFF; color: {MUTED}; border: none; border-bottom: 1px solid {LINE}; padding: 6px; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: transparent; padding: 8px 16px; color: {MUTED}; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {INK}; border-bottom: 2px solid {ACCENT}; }}
QLabel#h1 {{ font-size: 18pt; font-weight: 700; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#warn {{ background: {WARN_BG}; color: {WARN_FG}; border-radius: 6px; padding: 6px 8px; }}
QScrollArea {{ border: none; background: transparent; }}
QProgressBar {{ background: #2A2F36; border: none; border-radius: 4px; height: 8px; }}
QProgressBar::chunk {{ background: {ACCENT_LIGHT}; border-radius: 4px; }}
"""


def svg_icon(path_d: str, color: str = INK, size: int = 32, stroke: float = 1.8) -> QIcon:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="{stroke}" stroke-linecap="round" stroke-linejoin="round"><path d="{path_d}"/></svg>')
    r = QSvgRenderer(QByteArray(svg.encode()))
    pm = QPixmap(QSize(size, size))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    r.render(p, QRectF(0, 0, size, size))
    p.end()
    return QIcon(pm)


def file_icon(path: str, size: int = 32) -> QIcon:
    if path.lower().endswith(".svg"):
        r = QSvgRenderer(path)
        pm = QPixmap(QSize(size, size))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        r.render(p, QRectF(0, 0, size, size))
        p.end()
        return QIcon(pm)
    return QIcon(QPixmap(path).scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))


def color_dot(color: str, size: int = 12) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(0, 0, size, size)
    p.end()
    return QIcon(pm)


LOGO_PATH = "M12 40 L22 28 L32 33 L44 16"


def draw_logo(p: QPainter, x: float, y: float, s: float) -> None:
    """Logo StepTrace: tracciato a zig zag con punto finale, in un quadrato di lato s."""
    from PySide6.QtGui import QPainterPath, QPen
    k = s / 56
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#3A4048"), 2 * k))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(QRectF(x + k, y + k, 54 * k, 54 * k), 12 * k, 12 * k)
    path = QPainterPath()
    pts = [(12, 40), (22, 28), (32, 33), (44, 16)]
    path.moveTo(x + pts[0][0] * k, y + pts[0][1] * k)
    for px, py in pts[1:]:
        path.lineTo(x + px * k, y + py * k)
    pen = QPen(QColor(ACCENT_LIGHT), 3 * k)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#F59E0B"))
    p.drawEllipse(QRectF(x + 39.5 * k, y + 11.5 * k, 9 * k, 9 * k))
    p.setBrush(QColor(ACCENT_LIGHT))
    p.drawEllipse(QRectF(x + 8.5 * k, y + 36.5 * k, 7 * k, 7 * k))
    p.restore()
