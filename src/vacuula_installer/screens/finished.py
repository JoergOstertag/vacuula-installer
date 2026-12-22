from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from vacuula_installer.constants import (
    BUYMEACOFFEE_SVG,
    DISCORD_SVG,
    GITHUB_SVG,
    KOFI_SVG,
)
from vacuula_installer.i18n import Translator

CIRCLE_BUTTON_DIAMETER = 48
CIRCLE_ICON_SIZE = 22
ICON_COLOR = QColor("white")


@dataclass(frozen=True)
class RobotConnectionInfo:
    """What the finished screen tells the user about the installed robot."""

    model: str          # display name, e.g. "Neato D9"
    gen: str            # "gen3" or "gen4"
    server_ip: str      # address vacuula.local resolves to on the robot
    robot_port: int     # port the robot connects to (gen3_port / gen4_port)
    manual_ip: bool     # address entered by hand (gen4: hosts entry, no mDNS)


@dataclass(frozen=True)
class LinkButtonSpec:
    """One circular link button: an svg icon, a hover-name translation key,
    and the url it opens. Add more of these to `LINK_BUTTONS` below -- the
    row lays itself out automatically, nothing else needs to change."""

    svg_path: Path
    tooltip_key: str
    url: str


LINK_BUTTONS: tuple[LinkButtonSpec, ...] = (
    LinkButtonSpec(GITHUB_SVG, "GitHub", "https://github.com/vacuula/vacuula"),
    LinkButtonSpec(DISCORD_SVG, "Discord", "https://discord.gg/PAgwhWvyD8"),
    LinkButtonSpec(BUYMEACOFFEE_SVG, "Buy Me a Coffee", "https://www.buymeacoffee.com/philip2809"),
    LinkButtonSpec(KOFI_SVG, "Ko-Fi", "https://ko-fi.com/V7V61PBIY6"),
)

class CircleLinkButton(QPushButton):
    """A round, outlined button with a centered svg icon. Click opens `url`
    in the system browser; hover shows the translated tooltip."""

    def __init__(
        self,
        spec: LinkButtonSpec,
        translator: Translator,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._spec = spec
        self._translator = translator

        self.setObjectName("circleLinkButton")
        self.setFixedSize(CIRCLE_BUTTON_DIAMETER, CIRCLE_BUTTON_DIAMETER)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

        self.setIcon(QIcon(str(spec.svg_path)))
        self.setIconSize(QSize(CIRCLE_ICON_SIZE, CIRCLE_ICON_SIZE))

        self.clicked.connect(self._open_url)
        self._retranslate()

    def _open_url(self) -> None:
        QDesktopServices.openUrl(QUrl(self._spec.url))

    def _retranslate(self) -> None:
        self.setToolTip(self._translator.tr(self._spec.tooltip_key))


def _section(title: str, lines: str) -> str:
    """A bold title and a bullet list; the translation holds one bullet
    per line (separated by newlines), so translators never write HTML lists."""
    items = "".join(f"<li>{line}</li>" for line in lines.split("\n") if line.strip())
    return (f"<p style='margin-bottom:2px'><b>{title}</b></p>"
            f"<ul style='margin-top:0px; margin-bottom:8px; -qt-list-indent:1'>{items}</ul>")


class FinishedScreen(QWidget):
    def __init__(self, translator: Translator, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._translator = translator
        self._vacuula_url = "vacuula.local"
        self._robot: RobotConnectionInfo | None = None
        self._link_buttons: list[CircleLinkButton] = []

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 40, 20, 26)
        outer.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        outer.setSpacing(16)

        self._icon_label = QLabel("🎉", self)
        self._icon_label.setObjectName("errorIconLabel")
        self._icon_label.setStyleSheet(
            "font-size: 45px;"
        )
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        self._finished_title = QLabel(self)
        self._finished_title.setObjectName("serversearchTitleLabel")
        self._finished_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._finished_title.setWordWrap(True)

        self.finished_subtitle = QLabel(self)
        self.finished_subtitle.setObjectName("serversearchDetailLabel")
        self.finished_subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.finished_subtitle.setOpenExternalLinks(True)
        self.finished_subtitle.setWordWrap(True)

        # Model specific: one large line (unplug USB), then how to switch the
        # robot on/off and where it will connect to, as short lists. Filled
        # by set_robot_info(); hidden until then, the generic subtitle above
        # is shown instead.
        self._unplug = QLabel(self)
        self._unplug.setObjectName("serversearchBodyLabel")
        self._unplug.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self._unplug.setWordWrap(True)
        self._unplug.hide()

        self._details = QLabel(self)
        self._details.setObjectName("serversearchDetailLabel")
        self._details.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self._details.setOpenExternalLinks(True)
        self._details.setWordWrap(True)
        self._details.hide()

        outer.addWidget(self._icon_label)
        outer.addWidget(self._finished_title)
        outer.addWidget(self.finished_subtitle)
        outer.addWidget(self._unplug)
        outer.addWidget(self._details)

        outer.addSpacing(24)
        outer.addLayout(self._build_link_row())

        self._translator.languageChanged.connect(self._retranslate)
        self._retranslate()

    def _build_link_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(14)
        row.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        for spec in LINK_BUTTONS:
            button = CircleLinkButton(spec, self._translator, self)
            self._link_buttons.append(button)
            row.addWidget(button)
        return row

    def set_vacuula_url(self, url: str) -> None:
        self._vacuula_url = url
        self._retranslate()

    def set_robot_info(self, info: RobotConnectionInfo | None) -> None:
        """Show power on/off and server connection details for the
        installed robot. ``None`` falls back to the generic subtitle."""
        self._robot = info
        self._retranslate()

    def _details_html(self, info: RobotConnectionInfo) -> str:
        tr = self._translator.tr
        if info.gen == "gen4":
            server_key = "finished.server.gen4.manual" if info.manual_ip else "finished.server.gen4.mdns"
        else:
            server_key = "finished.server.gen3"
        return (
            _section(tr("finished.power.title"), tr(f"finished.power.{info.gen}", model=info.model))
            + _section(tr("finished.server.title"), tr(server_key, ip=info.server_ip, port=info.robot_port))
            + "<p>" + tr("finished.server.web", url=self._vacuula_url) + "</p>"
        )

    def _retranslate(self) -> None:
        self._finished_title.setText(self._translator.tr("finished.title"))
        if self._robot is not None and self._robot.gen in ("gen3", "gen4"):
            self.finished_subtitle.hide()
            self._unplug.setText(self._translator.tr("finished.unplug"))
            self._unplug.show()
            self._details.setText(self._details_html(self._robot))
            self._details.show()
        else:
            self._unplug.hide()
            self._details.hide()
            self.finished_subtitle.setText(self._translator.tr("finished.subtitle", url=self._vacuula_url))
            self.finished_subtitle.show()
        for button in self._link_buttons:
            button._retranslate()