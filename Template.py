# -*- coding: utf-8 -*-

"""Shazify — tight menu-bar listening desk."""

from PyQt6 import QtCore, QtGui, QtWidgets

from shazify_ui import (
    CheckBox,
    DownloadButton,
    LucideIconButton,
    ProgressLine,
    StatusBanner,
    shazify_mark_pixmap,
    ui_font,
)


class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        MainWindow.setObjectName("MainWindow")
        MainWindow.resize(400, 680)
        MainWindow.setStyleSheet(
            """
            QFrame#frame {
                background: qlineargradient(
                    spread:pad, x1:0, y1:0, x2:0.35, y2:1,
                    stop:0 #1C1C1C, stop:0.42 #0C0C0C, stop:1 #000000
                );
                border: 1px solid rgba(255,255,255,0.08);
                border-radius: 22px;
            }
            QFrame#previewPanel {
                background: qlineargradient(
                    spread:pad, x1:0, y1:0, x2:0.35, y2:1,
                    stop:0 #1C1C1C, stop:0.42 #0C0C0C, stop:1 #000000
                );
                border: 1px solid rgba(255,255,255,0.08);
                border-radius: 22px;
            }
            QLabel#title { color: #FFFFFF; }
            QLabel#queueCount, QLabel#version {
                color: rgba(255,255,255,0.38);
            }
            QPushButton#queueTab, QPushButton#historyTab {
                background: transparent;
                border: none;
                color: rgba(255,255,255,0.34);
                padding: 2px 2px 6px 2px;
                font-weight: 650;
            }
            QPushButton#queueTab:hover, QPushButton#historyTab:hover {
                color: rgba(255,255,255,0.7);
            }
            QPushButton#queueTab[active="true"], QPushButton#historyTab[active="true"] {
                color: #FFFFFF;
            }
            QLabel#emptyTitle { color: rgba(255,255,255,0.82); }
            QLabel#emptyHint { color: rgba(255,255,255,0.36); }
            QListWidget#HistoryList {
                background: transparent;
                border: none;
                outline: none;
                color: #FFFFFF;
                padding: 0;
            }
            /* padding must stay 0 — item widgets (QueueRow) own their inset;
               stylesheet padding here clips title descenders and knocks alignment. */
            QListWidget#HistoryList::item {
                background: rgba(255,255,255,0.035);
                border: 1px solid rgba(255,255,255,0.05);
                border-radius: 14px;
                margin: 0 0 8px 0;
                padding: 0;
            }
            QListWidget#HistoryList::item:selected {
                background: rgba(255,255,255,0.07);
                border: 1px solid rgba(255,255,255,0.12);
            }
            QListWidget#HistoryList::item:hover {
                background: rgba(255,255,255,0.055);
            }
            QFrame#composer {
                background: rgba(255,255,255,0.05);
                border: 1px solid rgba(255,255,255,0.07);
                border-radius: 14px;
            }
            QLineEdit#PlaylistLink {
                background: transparent;
                border: none;
                color: #FFFFFF;
                padding: 2px 4px;
                selection-background-color: rgba(255,255,255,0.22);
            }
            QPushButton#AddBtn {
                background: #FFFFFF;
                color: #0A0A0A;
                border: none;
                border-radius: 11px;
                font-weight: 650;
            }
            QPushButton#AddBtn:hover { background: #F2F2F2; }
            QPushButton#AddBtn:pressed { background: #E4E4E4; }
            QPushButton#ClearQueueBtn {
                background: transparent;
                color: rgba(255,255,255,0.4);
                border: none;
                border-radius: 8px;
                padding: 4px 8px;
            }
            QPushButton#ClearQueueBtn:hover {
                color: rgba(255,255,255,0.9);
                background: rgba(255,255,255,0.06);
            }
            QListWidget#QueueList {
                background: transparent;
                border: none;
                outline: none;
                color: #FFFFFF;
                padding: 0;
            }
            QListWidget#QueueList::item {
                background: rgba(255,255,255,0.035);
                border: 1px solid rgba(255,255,255,0.05);
                border-radius: 14px;
                margin: 0 0 8px 0;
                padding: 0;
            }
            QListWidget#QueueList::item:selected {
                background: rgba(255,255,255,0.07);
                border: 1px solid rgba(255,255,255,0.12);
            }
            QListWidget#QueueList::item:hover {
                background: rgba(255,255,255,0.055);
            }
            QScrollBar:vertical {
                background: transparent;
                width: 8px;
                margin: 4px 0;
            }
            QScrollBar::handle:vertical {
                background: rgba(255,255,255,0.14);
                border-radius: 4px;
                min-height: 24px;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0;
            }
            /* DownloadBtn paints itself (idle CTA + busy progress shape). */
            """
        )

        self.centralwidget = QtWidgets.QWidget(MainWindow)
        self.centralwidget.setObjectName("centralwidget")
        self.centralwidget.setStyleSheet("QWidget#centralwidget{background:transparent;}")

        self.frame = QtWidgets.QFrame(self.centralwidget)
        self.frame.setGeometry(QtCore.QRect(14, 12, 372, 656))
        self.frame.setObjectName("frame")
        # Drop-shadow effects blur a second copy of the card that ignores the
        # rounded clip, so it reads as a glass slab hanging outside the UI.
        self.frame.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_StyledBackground, True
        )
        self.frame.setGraphicsEffect(None)

        root = QtWidgets.QVBoxLayout(self.frame)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(0)

        # Header — brand mark + name + controls
        header = QtWidgets.QHBoxLayout()
        header.setSpacing(8)
        header.setContentsMargins(0, 0, 0, 0)

        brand = QtWidgets.QHBoxLayout()
        brand.setSpacing(8)
        brand.setContentsMargins(0, 0, 0, 0)

        self.brandLogo = QtWidgets.QLabel()
        self.brandLogo.setObjectName("brandLogo")
        self.brandLogo.setFixedSize(28, 28)
        self.brandLogo.setScaledContents(False)
        self.brandLogo.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_TransparentForMouseEvents, True
        )
        # Hi-DPI vector Shazam-S (white on transparent) beside Shazify.
        self.brandLogo.setPixmap(shazify_mark_pixmap(28, ink=None, tile=False, dpr=3.0))
        brand.addWidget(
            self.brandLogo, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
        )

        self.title = QtWidgets.QLabel("Shazify")
        self.title.setObjectName("title")
        self.title.setFont(ui_font(22, bold=True))
        brand.addWidget(self.title, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        brand.addStretch(1)
        header.addLayout(brand, 1)

        # Keep author for compatibility; hidden (no tagline clutter)
        self.author = QtWidgets.QLabel("")
        self.author.setObjectName("author")
        self.author.hide()

        self.LinkToggleBtn = LucideIconButton("link", size=30, icon=16)
        self.LinkToggleBtn.setObjectName("LinkToggleBtn")
        self.LinkToggleBtn.setCheckable(True)
        self.LinkToggleBtn.setToolTip("Paste link")
        self.LinkToggleBtn.setAccessibleName("Paste link")
        header.addWidget(self.LinkToggleBtn, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

        self.SettingsBtn = LucideIconButton("settings", size=30, icon=16)
        self.SettingsBtn.setObjectName("SettingsBtn")
        header.addWidget(self.SettingsBtn, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

        self.Closed = LucideIconButton("x", size=30, icon=16)
        self.Closed.setObjectName("Closed")
        header.addWidget(self.Closed, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)
        root.addSpacing(10)

        # Compatibility stub (hero removed — preview owns now-playing)
        self.nowPlayingHero = None

        # Composer — collapsed under header; toggle via link icon
        self.composer = QtWidgets.QFrame()
        self.composer.setObjectName("composer")
        self.composer.setFixedHeight(52)
        composer_row = QtWidgets.QHBoxLayout(self.composer)
        composer_row.setContentsMargins(14, 6, 6, 6)
        composer_row.setSpacing(8)

        self.linkRow = self.composer
        self.PlaylistLink = QtWidgets.QLineEdit()
        self.PlaylistLink.setObjectName("PlaylistLink")
        self.PlaylistLink.setFont(ui_font(13))
        self.PlaylistLink.setClearButtonEnabled(True)
        self.PlaylistLink.setPlaceholderText("Paste link, or Add what’s playing")
        composer_row.addWidget(self.PlaylistLink, 1)

        self.AddBtn = QtWidgets.QPushButton("Add")
        self.AddBtn.setObjectName("AddBtn")
        self.AddBtn.setFixedSize(68, 40)
        self.AddBtn.setFont(ui_font(13, bold=True))
        self.AddBtn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        composer_row.addWidget(self.AddBtn)
        self.DownloadBtn = self.AddBtn
        self.composer.hide()
        root.addWidget(self.composer)
        root.addSpacing(12)

        # Queue / History text tabs — one list area switches underneath
        tab_head = QtWidgets.QHBoxLayout()
        tab_head.setContentsMargins(2, 0, 2, 0)
        tab_head.setSpacing(14)

        self.queueTab = QtWidgets.QPushButton("Queue")
        self.queueTab.setObjectName("queueTab")
        self.queueTab.setFont(ui_font(13, bold=True))
        self.queueTab.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.queueTab.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.queueTab.setProperty("active", "true")
        tab_head.addWidget(self.queueTab, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

        self.queueCount = QtWidgets.QLabel("0")
        self.queueCount.setObjectName("queueCount")
        self.queueCount.setFont(ui_font(11))
        tab_head.addWidget(self.queueCount, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

        self.historyTab = QtWidgets.QPushButton("History")
        self.historyTab.setObjectName("historyTab")
        self.historyTab.setFont(ui_font(13, bold=True))
        self.historyTab.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        self.historyTab.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.historyTab.setProperty("active", "false")
        tab_head.addWidget(self.historyTab, 0, QtCore.Qt.AlignmentFlag.AlignVCenter)

        # Compat aliases for older code paths
        self.queueLabel = self.queueTab
        self.historyLabel = self.historyTab

        tab_head.addStretch(1)
        self.ClearQueueBtn = QtWidgets.QPushButton("Clear")
        self.ClearQueueBtn.setObjectName("ClearQueueBtn")
        self.ClearQueueBtn.setFont(ui_font(11))
        self.ClearQueueBtn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        tab_head.addWidget(self.ClearQueueBtn)
        self.ClearHistoryBtn = self.ClearQueueBtn
        root.addLayout(tab_head)
        root.addSpacing(8)

        self.listTabs = QtWidgets.QStackedWidget()
        self.listTabs.setObjectName("listTabs")

        self.queueStack = QtWidgets.QStackedWidget()
        self.queueStack.setObjectName("queueStack")

        self.emptyState = QtWidgets.QFrame()
        self.emptyState.setObjectName("emptyState")
        empty_layout = QtWidgets.QVBoxLayout(self.emptyState)
        empty_layout.setContentsMargins(12, 24, 12, 24)
        empty_layout.setSpacing(6)
        empty_layout.addStretch(1)
        self.emptyGlyph = QtWidgets.QLabel("")
        self.emptyGlyph.hide()
        self.emptyTitle = QtWidgets.QLabel("No tracks yet")
        self.emptyTitle.setObjectName("emptyTitle")
        self.emptyTitle.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.emptyTitle.setFont(ui_font(14, bold=True))
        empty_layout.addWidget(self.emptyTitle)
        self.emptyHint = QtWidgets.QLabel("Add what’s playing in Spotify")
        self.emptyHint.setObjectName("emptyHint")
        self.emptyHint.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.emptyHint.setFont(ui_font(12))
        self.emptyHint.setWordWrap(True)
        empty_layout.addWidget(self.emptyHint)
        empty_layout.addStretch(1)
        self.queueStack.addWidget(self.emptyState)

        self.QueueList = QtWidgets.QListWidget()
        self.QueueList.setObjectName("QueueList")
        self.QueueList.setSpacing(0)
        self.QueueList.setUniformItemSizes(False)
        self.QueueList.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection
        )
        self.QueueList.setVerticalScrollMode(
            QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.QueueList.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.QueueList.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.queueStack.addWidget(self.QueueList)
        self.listTabs.addWidget(self.queueStack)

        self.HistoryList = QtWidgets.QListWidget()
        self.HistoryList.setObjectName("HistoryList")
        self.HistoryList.setSpacing(0)
        self.HistoryList.setUniformItemSizes(False)
        self.HistoryList.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.NoSelection
        )
        self.HistoryList.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
        self.HistoryList.setHorizontalScrollBarPolicy(
            QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.HistoryList.setVerticalScrollMode(
            QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.listTabs.addWidget(self.HistoryList)
        root.addWidget(self.listTabs, 1)
        root.addSpacing(12)

        # Preview / Tags live in Settings; keep hidden checks for wiring + tests
        self.showPreviewCheck = CheckBox()
        self.showPreviewCheck.setObjectName("showPreviewCheck")
        self.showPreviewCheck.setText("Preview")
        self.showPreviewCheck.hide()
        self.AddMetaDataCheck = CheckBox()
        self.AddMetaDataCheck.setObjectName("AddMetaDataCheck")
        self.AddMetaDataCheck.setText("Tags")
        self.AddMetaDataCheck.hide()
        self.version = QtWidgets.QLabel("2.9.0")
        self.version.setObjectName("version")
        self.version.hide()

        self.statusMsg = StatusBanner()
        self.statusMsg.setObjectName("statusMsg")
        root.addWidget(self.statusMsg)
        root.addSpacing(10)

        self.DownloadListBtn = DownloadButton()
        self.DownloadListBtn.setEnabled(False)
        root.addWidget(self.DownloadListBtn)
        root.addSpacing(8)

        # Kept for wiring/tests; the Download button itself is the progress shape.
        self.SongDownloadprogress = ProgressLine()
        self.SongDownloadprogress.setObjectName("SongDownloadprogress")
        self.SongDownloadprogress.setFixedHeight(3)
        self.SongDownloadprogress.hide()
        root.addWidget(self.SongDownloadprogress)

        self.AlbumName = QtWidgets.QLabel("")
        self.AlbumName.hide()
        self.MainSongName = QtWidgets.QLabel("")
        self.MainSongName.hide()
        self.PlaylistMsg_2 = QtWidgets.QLabel("")
        self.PlaylistMsg_2.hide()
        self.Select_Home = QtWidgets.QPushButton("")
        self.Select_Home.hide()
        self.CounterLabel = self.queueCount
        self.horizontalLayoutWidget_5 = QtWidgets.QWidget()
        self.horizontalLayoutWidget_5.hide()
        self.horizontalLayoutWidget_5.setLayout(QtWidgets.QHBoxLayout())

        MainWindow.setCentralWidget(self.centralwidget)
        self.retranslateUi(MainWindow)
        QtCore.QMetaObject.connectSlotsByName(MainWindow)

    def retranslateUi(self, MainWindow):
        _translate = QtCore.QCoreApplication.translate
        MainWindow.setWindowTitle(_translate("MainWindow", "Shazify"))
        self.title.setText(_translate("MainWindow", "Shazify"))
        self.PlaylistLink.setPlaceholderText(
            _translate("MainWindow", "Paste link, or Add what’s playing")
        )
        self.AddBtn.setText(_translate("MainWindow", "Add"))
        self.ClearQueueBtn.setText(_translate("MainWindow", "Clear"))
        self.DownloadListBtn.setText(_translate("MainWindow", "Download"))
        self.queueCount.setText(_translate("MainWindow", "0"))
        self.queueTab.setText(_translate("MainWindow", "Queue"))
        self.historyTab.setText(_translate("MainWindow", "History"))
        self.emptyTitle.setText(_translate("MainWindow", "No tracks yet"))
        self.emptyHint.setText(
            _translate("MainWindow", "Add what’s playing in Spotify")
        )
        self.statusMsg.setText(_translate("MainWindow", "Ready"))
        self.showPreviewCheck.setText(_translate("MainWindow", "Preview"))
        self.AddMetaDataCheck.setText(_translate("MainWindow", "Tags"))
        if hasattr(self, "LinkToggleBtn"):
            self.LinkToggleBtn.setToolTip(_translate("MainWindow", "Paste link"))
            self.LinkToggleBtn.setAccessibleName(_translate("MainWindow", "Paste link"))
