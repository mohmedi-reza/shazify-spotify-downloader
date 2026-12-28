# -*- coding: utf-8 -*-

"""Shazify desktop shell — port of web glass layout (sidebar · content · preview · player)."""

from PyQt6 import QtCore, QtWidgets

from shazify_ui import (
    BG_CONTENT,
    BG_PAGE,
    CheckBox,
    CounterPill,
    DownloadButton,
    FadeScrollList,
    GAP_SHELL,
    GLASS_PANEL_QSS,
    HomeView,
    INSET_CONTENT,
    INSET_PLAYER_BOTTOM,
    INSET_PLAYER_TOP,
    INSET_SHELL,
    LIST_GAP,
    LUCIDE_GLYPH,
    LUCIDE_HIT,
    LUCIDE_HIT_SM,
    LucideIconButton,
    PaintedPillButton,
    PlayerBar,
    ProgressLine,
    RADIUS_CHIP,
    RADIUS_GLASS,
    RADIUS_ROW,
    SEARCH_BAR_QSS,
    SPACE_2XL,
    SPACE_3XL,
    SPACE_LG,
    SPACE_MD,
    SPACE_SM,
    SPACE_XL,
    SPACE_XS,
    SegmentedTabs,
    SideNav,
    StatusBanner,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    ui_font,
)


class Ui_MainWindow(object):
    def setupUi(self, MainWindow):
        MainWindow.setObjectName("MainWindow")
        MainWindow.resize(1220, 760)
        MainWindow.setMinimumSize(980, 600)
        MainWindow.setStyleSheet(
            f"""
            QWidget#centralwidget {{ background: {BG_PAGE}; }}
            QFrame#frame {{
                background: {BG_PAGE};
                border: none;
            }}
            QFrame#previewHost {{
                {GLASS_PANEL_QSS}
            }}
            QFrame#contentPane {{
                border: none;
                background: {BG_CONTENT};
                border-radius: {RADIUS_GLASS}px;
            }}
            QLabel#title {{ color: {TEXT_PRIMARY}; }}
            QLabel#queueCount, QLabel#version {{ color: {TEXT_MUTED}; }}
            QLabel#emptyTitle {{ color: {TEXT_PRIMARY}; }}
            QLabel#emptyHint {{ color: {TEXT_SECONDARY}; }}
            QLabel#sectionTitle {{ color: {TEXT_PRIMARY}; }}
            QLabel#sectionSub {{ color: {TEXT_SECONDARY}; }}
            QLabel#playlistDetailTitle {{ color: {TEXT_PRIMARY}; }}
            QListWidget#HistoryList, QListWidget#QueueList,
            QListWidget#FoldersList,
            QListWidget#PlaylistList, QListWidget#PlaylistTracksList,
            QListWidget#HomeRecentList {{
                background: transparent; border: none; outline: none;
                color: {TEXT_PRIMARY}; padding: 2px;
            }}
            QListWidget#HistoryList::item, QListWidget#QueueList::item,
            QListWidget#FoldersList::item,
            QListWidget#PlaylistList::item, QListWidget#PlaylistTracksList::item,
            QListWidget#HomeRecentList::item {{
                background: transparent; border: none; margin: 0; padding: 0;
            }}
            QListWidget#HistoryList::item:selected,
            QListWidget#QueueList::item:selected,
            QListWidget#FoldersList::item:selected,
            QListWidget#PlaylistList::item:selected,
            QListWidget#PlaylistTracksList::item:selected,
            QListWidget#HomeRecentList::item:selected,
            QListWidget#HistoryList::item:hover,
            QListWidget#QueueList::item:hover,
            QListWidget#FoldersList::item:hover,
            QListWidget#PlaylistList::item:hover,
            QListWidget#PlaylistTracksList::item:hover,
            QListWidget#HomeRecentList::item:hover {{
                background: transparent; border: none;
            }}
            QLineEdit#PlaylistLink {{
                background: transparent; border: none; color: {TEXT_PRIMARY};
                padding: 2px 4px; border-radius: {RADIUS_CHIP}px;
                selection-background-color: rgba(255,255,255,0.22);
            }}
            QLabel#searchHint {{
                color: {TEXT_PRIMARY}; background: rgba(255,255,255,0.10);
                border-radius: 14px; padding: 6px 11px;
            }}
            QFrame#composer {{ background: transparent; border: none; }}
            QFrame#previewDivider {{ background: transparent; border: none; }}
            QScrollBar:vertical {{
                background: transparent; width: 5px; margin: 0;
            }}
            QScrollBar::handle:vertical {{
                background: transparent; border-radius: 2px; min-height: 24px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
            """
        )

        self.centralwidget = QtWidgets.QWidget(MainWindow)
        self.centralwidget.setObjectName("centralwidget")
        outer = QtWidgets.QVBoxLayout(self.centralwidget)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.frame = QtWidgets.QFrame()
        self.frame.setObjectName("frame")
        self.frame.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        outer.addWidget(self.frame, 1)

        # Shell: splitter (side · mid · preview) over the floating player.
        shell = QtWidgets.QVBoxLayout(self.frame)
        shell.setContentsMargins(INSET_SHELL, INSET_SHELL, INSET_SHELL, 0)
        shell.setSpacing(GAP_SHELL)

        self.shellSplit = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        self.shellSplit.setObjectName("shellSplit")
        self.shellSplit.setChildrenCollapsible(False)
        self.shellSplit.setHandleWidth(GAP_SHELL)
        self.shellSplit.setStyleSheet(
            "QSplitter::handle{background:transparent;}"
            "QSplitter::handle:hover{background:rgba(255,255,255,0.06);}"
        )

        # —— Sidebar (only pane that can go mini) ——
        self.sideNav = SideNav()
        self.sideNav.setObjectName("sideNav")
        self.shellSplit.addWidget(self.sideNav)

        # —— Mid column: search + content ——
        self.midColumn = QtWidgets.QWidget()
        self.midColumn.setObjectName("midColumn")
        self.midColumn.setMinimumWidth(360)
        mid = QtWidgets.QVBoxLayout(self.midColumn)
        mid.setContentsMargins(0, 0, 0, 0)
        mid.setSpacing(GAP_SHELL)

        # —— Top search ——
        self.searchBar = QtWidgets.QFrame()
        self.searchBar.setObjectName("searchBar")
        self.searchBar.setFixedHeight(56)
        self.searchBar.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.searchBar.setStyleSheet(SEARCH_BAR_QSS)
        search_row = QtWidgets.QHBoxLayout(self.searchBar)
        search_row.setContentsMargins(0, SPACE_XS, 0, SPACE_XS)
        search_row.setSpacing(SPACE_MD)
        self._searchIcon = LucideIconButton(
            "search", size=LUCIDE_HIT_SM, icon=LUCIDE_GLYPH
        )
        self._searchIcon.setEnabled(False)
        self._searchIcon.setStyleSheet(
            "QPushButton{background:transparent;border:none;}"
        )
        self._searchIcon.hide()
        search_row.addWidget(self._searchIcon)
        self.PlaylistLink = QtWidgets.QLineEdit()
        self.PlaylistLink.setObjectName("PlaylistLink")
        self.PlaylistLink.setFont(ui_font(14))
        self.PlaylistLink.setClearButtonEnabled(True)
        self.PlaylistLink.setFrame(False)
        self.PlaylistLink.setPlaceholderText(
            "Paste Spotify link (track, album or playlist)…"
        )
        search_row.addWidget(self.PlaylistLink, 1)
        self.searchHint = QtWidgets.QLabel("⌘K")
        self.searchHint.setObjectName("searchHint")
        self.searchHint.setFont(ui_font(11, bold=True))
        self.searchHint.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_StyledBackground, True
        )
        self.searchHint.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.searchHint.setFixedHeight(28)
        self.searchHint.setMinimumWidth(40)
        self.searchHint.setStyleSheet(
            f"QLabel#searchHint{{color:{TEXT_PRIMARY};background:rgba(255,255,255,0.10);"
            f"border:none;border-radius:14px;padding:0 12px;}}"
        )
        self.searchHint.hide()
        search_row.addWidget(self.searchHint)
        self.AddBtn = PaintedPillButton(
            "Download", kind=PaintedPillButton.KIND_SILVER, height=36
        )
        self.AddBtn.setObjectName("AddBtn")
        self.AddBtn.setMinimumWidth(72)
        self.AddBtn.setFixedWidth(100)
        self.AddBtn.setFont(ui_font(12, bold=True))
        self.AddBtn.setAutoDefault(False)
        self.AddBtn.setDefault(False)
        search_row.addWidget(self.AddBtn)
        self.DownloadBtn = self.AddBtn
        self.composer = self.searchBar
        self.linkRow = self.searchBar
        mid.addWidget(self.searchBar)

        # Header action icons removed — Downloads / Library / Settings live in the side nav;
        # window close uses native chrome / tray. Keep hidden stubs for wiring + tests.
        self.SettingsBtn = LucideIconButton(
            "settings", self.centralwidget, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.SettingsBtn.setObjectName("SettingsBtn")
        self.SettingsBtn.hide()
        self.Closed = LucideIconButton(
            "x", self.centralwidget, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.Closed.setObjectName("Closed")
        self.Closed.hide()

        # Compat brand (hidden) — always parented so they never become blank windows.
        self.brandLogo = QtWidgets.QLabel(self.centralwidget)
        self.brandLogo.hide()
        self.title = QtWidgets.QLabel("Shazify", self.centralwidget)
        self.title.setObjectName("title")
        self.title.hide()
        self.author = QtWidgets.QLabel("", self.centralwidget)
        self.author.hide()
        self.LinkToggleBtn = LucideIconButton(
            "search", self.centralwidget, size=LUCIDE_HIT, icon=LUCIDE_GLYPH
        )
        self.LinkToggleBtn.setObjectName("LinkToggleBtn")
        self.LinkToggleBtn.setCheckable(True)
        self.LinkToggleBtn.setChecked(True)
        self.LinkToggleBtn.hide()
        self.nowPlayingHero = None

        # —— Content pane (view stack) ——
        self.contentPane = QtWidgets.QFrame()
        self.contentPane.setObjectName("contentPane")
        self.contentPane.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.mainColumn = self.contentPane
        content_lay = QtWidgets.QVBoxLayout(self.contentPane)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)

        self.viewStack = QtWidgets.QStackedWidget()
        self.viewStack.setObjectName("viewStack")

        # View 0: Home
        self.homeView = HomeView()
        self.viewStack.addWidget(self.homeView)

        # View 1: Library (segments + lists)
        self.libraryHost = QtWidgets.QWidget()
        lib = QtWidgets.QVBoxLayout(self.libraryHost)
        lib.setContentsMargins(INSET_CONTENT, INSET_CONTENT, INSET_CONTENT, SPACE_LG)
        lib.setSpacing(0)

        # Title + subtitle left · primary CTA right (Playlists mock).
        sec_head = QtWidgets.QHBoxLayout()
        sec_head.setSpacing(SPACE_MD)
        sec_left = QtWidgets.QVBoxLayout()
        sec_left.setSpacing(SPACE_SM)
        self.sectionTitle = QtWidgets.QLabel("Your library")
        self.sectionTitle.setObjectName("sectionTitle")
        self.sectionTitle.setFont(ui_font(34, bold=True))
        self.sectionTitle.setStyleSheet(
            f"QLabel#sectionTitle{{color:{TEXT_PRIMARY};letter-spacing:-0.6px;}}"
        )
        sec_left.addWidget(self.sectionTitle)
        self.sectionSub = QtWidgets.QLabel(
            "Downloads, folders, and playlists in one place."
        )
        self.sectionSub.setObjectName("sectionSub")
        self.sectionSub.setFont(ui_font(13))
        sec_left.addWidget(self.sectionSub)
        sec_head.addLayout(sec_left, 1)
        self.NewPlaylistBtn = PaintedPillButton(
            "+ New playlist",
            kind=PaintedPillButton.KIND_SILVER,
            height=40,
        )
        self.NewPlaylistBtn.setObjectName("NewPlaylistBtn")
        self.NewPlaylistBtn.setFont(ui_font(13, bold=True))
        self.NewPlaylistBtn.setMinimumWidth(148)
        self.NewPlaylistBtn.hide()
        sec_head.addWidget(
            self.NewPlaylistBtn,
            0,
            QtCore.Qt.AlignmentFlag.AlignTop | QtCore.Qt.AlignmentFlag.AlignRight,
        )
        lib.addLayout(sec_head)
        lib.addSpacing(SPACE_LG)

        tab_head = QtWidgets.QHBoxLayout()
        tab_head.setSpacing(SPACE_MD)
        tab_head.setAlignment(QtCore.Qt.AlignmentFlag.AlignVCenter)
        self.listSeg = SegmentedTabs(
            ["Queue", "Downloads", "Folders", "Playlists"]
        )
        self.listSeg.setObjectName("listSeg")
        tab_head.addWidget(self.listSeg, 0)
        tab_head.addStretch(1)
        self.folderSortSeg = SegmentedTabs(["Name", "Artist", "Newest"])
        self.folderSortSeg.setObjectName("folderSortSeg")
        self.folderSortSeg.hide()
        tab_head.addWidget(self.folderSortSeg, 0)
        self.ClearQueueBtn = PaintedPillButton("Clear", height=36)
        self.ClearQueueBtn.setObjectName("ClearQueueBtn")
        self.ClearQueueBtn.setFont(ui_font(12, bold=True))
        self.ClearQueueBtn.setText("Clear")  # recompute width after bold font
        tab_head.addWidget(self.ClearQueueBtn)
        self.ClearHistoryBtn = self.ClearQueueBtn
        self.tabHeadHost = QtWidgets.QWidget()
        self.tabHeadHost.setObjectName("tabHeadHost")
        self.tabHeadHost.setLayout(tab_head)
        lib.addWidget(self.tabHeadHost)
        lib.addSpacing(SPACE_LG)

        self.queueTab = self.listSeg._buttons[0]
        self.historyTab = self.listSeg._buttons[1]  # Downloads
        self.foldersTab = self.listSeg._buttons[2]
        self.playlistsTab = self.listSeg._buttons[3]
        self.queueLabel = self.queueTab
        self.historyLabel = self.historyTab
        self.queueCount = CounterPill()
        self.queueCount.setObjectName("queueCount")
        self.queueCount.hide()

        self.listTabs = QtWidgets.QStackedWidget()
        self.listTabs.setObjectName("listTabs")

        self.queueStack = QtWidgets.QStackedWidget()
        self.queueStack.setObjectName("queueStack")
        self.emptyState = QtWidgets.QFrame()
        self.emptyState.setObjectName("emptyState")
        self.emptyState.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_StyledBackground, True
        )
        self.emptyState.setStyleSheet(
            f"QFrame#emptyState{{"
            f"background:rgba(255,255,255,0.03);"
            f"border:none;"
            f"border-radius:{RADIUS_ROW}px;}}"
        )
        empty_layout = QtWidgets.QVBoxLayout(self.emptyState)
        empty_layout.setContentsMargins(SPACE_XL, SPACE_3XL + SPACE_LG, SPACE_XL, SPACE_2XL)
        empty_layout.setSpacing(SPACE_SM)
        empty_layout.addStretch(1)
        self.emptyGlyph = QtWidgets.QLabel("")
        self.emptyGlyph.hide()
        self.emptyTitle = QtWidgets.QLabel("Queue is empty")
        self.emptyTitle.setObjectName("emptyTitle")
        self.emptyTitle.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.emptyTitle.setFont(ui_font(18, bold=True))
        empty_layout.addWidget(self.emptyTitle)
        self.emptyHint = QtWidgets.QLabel(
            "Paste a Spotify track, album, or playlist link to get started."
        )
        self.emptyHint.setObjectName("emptyHint")
        self.emptyHint.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.emptyHint.setFont(ui_font(13))
        self.emptyHint.setWordWrap(True)
        empty_layout.addWidget(self.emptyHint)
        empty_layout.addStretch(1)
        self.queueStack.addWidget(self.emptyState)

        self.QueueList = FadeScrollList()
        self.QueueList.setObjectName("QueueList")
        self.QueueList.setSpacing(LIST_GAP)
        self.QueueList.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection
        )
        self.queueStack.addWidget(self.QueueList)
        self.listTabs.addWidget(self.queueStack)

        self.HistoryList = FadeScrollList()
        self.HistoryList.setObjectName("HistoryList")
        self.HistoryList.setSpacing(LIST_GAP)
        self.HistoryList.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection
        )
        self.listTabs.addWidget(self.HistoryList)

        self.FoldersList = FadeScrollList()
        self.FoldersList.setObjectName("FoldersList")
        self.FoldersList.setSpacing(LIST_GAP)
        self.FoldersList.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection
        )
        self.listTabs.addWidget(self.FoldersList)

        self.playlistStack = QtWidgets.QStackedWidget()
        self.playlistStack.setObjectName("playlistStack")
        self.PlaylistList = FadeScrollList()
        self.PlaylistList.setObjectName("PlaylistList")
        self.PlaylistList.setViewMode(QtWidgets.QListView.ViewMode.IconMode)
        self.PlaylistList.setFlow(QtWidgets.QListView.Flow.LeftToRight)
        self.PlaylistList.setWrapping(True)
        self.PlaylistList.setResizeMode(QtWidgets.QListView.ResizeMode.Adjust)
        self.PlaylistList.setMovement(QtWidgets.QListView.Movement.Static)
        self.PlaylistList.setUniformItemSizes(True)
        self.PlaylistList.setSpacing(SPACE_LG)
        self.PlaylistList.setGridSize(QtCore.QSize(220, 268))
        self.PlaylistList.setSelectionMode(
            QtWidgets.QAbstractItemView.SelectionMode.SingleSelection
        )
        self.playlistStack.addWidget(self.PlaylistList)

        self.playlistDetail = QtWidgets.QWidget()
        detail_lay = QtWidgets.QVBoxLayout(self.playlistDetail)
        detail_lay.setContentsMargins(0, 0, 0, 0)
        detail_lay.setSpacing(SPACE_SM)
        detail_head = QtWidgets.QHBoxLayout()
        self.playlistBackBtn = PaintedPillButton("← Back", height=36)
        self.playlistBackBtn.setObjectName("playlistBackBtn")
        self.playlistBackBtn.setFont(ui_font(12, bold=True))
        detail_head.addWidget(self.playlistBackBtn)
        self.playlistDetailTitle = QtWidgets.QLabel("Playlist")
        self.playlistDetailTitle.setObjectName("playlistDetailTitle")
        self.playlistDetailTitle.setFont(ui_font(16, bold=True))
        detail_head.addWidget(self.playlistDetailTitle, 1)
        detail_lay.addLayout(detail_head)
        self.PlaylistTracksList = FadeScrollList()
        self.PlaylistTracksList.setObjectName("PlaylistTracksList")
        self.PlaylistTracksList.setSpacing(LIST_GAP)
        detail_lay.addWidget(self.PlaylistTracksList, 1)
        self.playlistStack.addWidget(self.playlistDetail)
        self.listTabs.addWidget(self.playlistStack)

        self.listShell = QtWidgets.QWidget()
        shell_stack = QtWidgets.QGridLayout(self.listShell)
        shell_stack.setContentsMargins(0, 0, 0, 0)
        shell_stack.setSpacing(0)
        shell_stack.addWidget(self.listTabs, 0, 0)

        self.listFooter = QtWidgets.QWidget()
        self.listFooter.setObjectName("listFooter")
        self.listFooter.setStyleSheet("QWidget#listFooter{background:transparent;}")
        # Stay height-for-content — filling the grid cell steals clicks from the list.
        self.listFooter.setSizePolicy(
            QtWidgets.QSizePolicy.Policy.Preferred,
            QtWidgets.QSizePolicy.Policy.Maximum,
        )
        foot_list = QtWidgets.QVBoxLayout(self.listFooter)
        foot_list.setContentsMargins(0, SPACE_SM, 0, 0)
        foot_list.setSpacing(SPACE_SM)
        self.statusMsg = StatusBanner()
        self.statusMsg.setObjectName("statusMsg")
        foot_list.addWidget(self.statusMsg)
        self.DownloadListBtn = DownloadButton()
        self.DownloadListBtn.setEnabled(False)
        foot_list.addWidget(self.DownloadListBtn)
        self.SongDownloadprogress = ProgressLine()
        self.SongDownloadprogress.setObjectName("SongDownloadprogress")
        self.SongDownloadprogress.setFixedHeight(3)
        self.SongDownloadprogress.hide()
        foot_list.addWidget(self.SongDownloadprogress)
        shell_stack.addWidget(
            self.listFooter, 0, 0, QtCore.Qt.AlignmentFlag.AlignBottom
        )
        self.listFooter.raise_()
        lib.addWidget(self.listShell, 1)
        self.viewStack.addWidget(self.libraryHost)

        # View 2: Settings (Spotify-like page inside the app frame)
        self.settingsHost = QtWidgets.QWidget()
        self.settingsHost.setObjectName("settingsHost")
        self.settingsHost.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_StyledBackground, True
        )
        self.settingsHost.setStyleSheet(
            "QWidget#settingsHost{background:transparent;border:none;}"
        )
        settings_lay = QtWidgets.QVBoxLayout(self.settingsHost)
        settings_lay.setContentsMargins(0, 0, 0, 0)
        settings_lay.setSpacing(0)
        self.viewStack.addWidget(self.settingsHost)

        content_lay.addWidget(self.viewStack, 1)
        mid.addWidget(self.contentPane, 1)
        self.shellSplit.addWidget(self.midColumn)

        # —— Preview (right) — cannot go mini; hard min/max ——
        self.previewHost = QtWidgets.QFrame()
        self.previewHost.setObjectName("previewHost")
        self.previewHost.setMinimumWidth(265)
        self.previewHost.setMaximumWidth(325)
        self.previewHost.setAttribute(QtCore.Qt.WidgetAttribute.WA_StyledBackground, True)
        self.shellSplit.addWidget(self.previewHost)

        self.shellSplit.setStretchFactor(0, 0)
        self.shellSplit.setStretchFactor(1, 1)
        self.shellSplit.setStretchFactor(2, 0)
        self.shellSplit.setSizes(
            [SideNav.RAIL_W, 720, 290]
        )
        shell.addWidget(self.shellSplit, 1)

        self.previewDivider = QtWidgets.QFrame(self.centralwidget)
        self.previewDivider.setObjectName("previewDivider")
        self.previewDivider.hide()

        # —— Floating player — full width under the splitter ——
        self.stickyFooter = QtWidgets.QWidget()
        self.stickyFooter.setObjectName("stickyFooter")
        self.stickyFooter.setAttribute(
            QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True
        )
        foot = QtWidgets.QVBoxLayout(self.stickyFooter)
        foot.setContentsMargins(0, INSET_PLAYER_TOP, 0, INSET_PLAYER_BOTTOM)
        foot.setSpacing(0)
        self.actionStack = QtWidgets.QStackedWidget()
        self.actionStack.setObjectName("actionStack")
        self._actionDownloadShim = QtWidgets.QWidget()
        self.actionStack.addWidget(self._actionDownloadShim)
        self.PlayerBar = PlayerBar()
        self.actionStack.addWidget(self.PlayerBar)
        self.actionStack.setCurrentIndex(1)
        foot.addWidget(self.actionStack)
        shell.addWidget(self.stickyFooter, 0)

        # Hidden settings checkboxes (parented — unparented QWidget == blank OS window)
        self.showPreviewCheck = CheckBox(self.centralwidget)
        self.showPreviewCheck.setObjectName("showPreviewCheck")
        self.showPreviewCheck.setText("Preview")
        self.showPreviewCheck.hide()
        self.AddMetaDataCheck = CheckBox(self.centralwidget)
        self.AddMetaDataCheck.setObjectName("AddMetaDataCheck")
        self.AddMetaDataCheck.setText("Tags")
        self.AddMetaDataCheck.hide()
        self.version = QtWidgets.QLabel("2.12.5", self.centralwidget)
        self.version.setObjectName("version")
        self.version.hide()

        self.AlbumName = QtWidgets.QLabel("", self.centralwidget)
        self.AlbumName.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.AlbumName.hide()
        self.MainSongName = QtWidgets.QLabel("", self.centralwidget)
        self.MainSongName.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.MainSongName.hide()
        self.PlaylistMsg_2 = QtWidgets.QLabel("", self.centralwidget)
        self.PlaylistMsg_2.hide()
        self.Select_Home = QtWidgets.QPushButton("", self.centralwidget)
        self.Select_Home.hide()
        self.CounterLabel = self.queueCount
        self.CounterLabel.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        self.horizontalLayoutWidget_5 = QtWidgets.QWidget(self.centralwidget)
        self.horizontalLayoutWidget_5.hide()
        self.horizontalLayoutWidget_5.setLayout(QtWidgets.QHBoxLayout())
        self.sizeGrip = None
        self.glassMain = self.contentPane

        MainWindow.setCentralWidget(self.centralwidget)
        self.retranslateUi(MainWindow)
        QtCore.QMetaObject.connectSlotsByName(MainWindow)

    def retranslateUi(self, MainWindow):
        _translate = QtCore.QCoreApplication.translate
        MainWindow.setWindowTitle(_translate("MainWindow", "Shazify"))
        self.title.setText(_translate("MainWindow", "Shazify"))
        self.PlaylistLink.setPlaceholderText(
            _translate(
                "MainWindow",
                "Paste Spotify link (track, album or playlist)…",
            )
        )
        self.AddBtn.setText(_translate("MainWindow", "Download"))
        self.ClearQueueBtn.setText(_translate("MainWindow", "Clear"))
        self.NewPlaylistBtn.setText(_translate("MainWindow", "+ New playlist"))
        self.DownloadListBtn.setText(_translate("MainWindow", "Download"))
        self.queueCount.setText(_translate("MainWindow", "0"))
        self.emptyTitle.setText(_translate("MainWindow", "No tracks yet"))
        self.emptyHint.setText(
            _translate("MainWindow", "Paste a Spotify link above")
        )
        self.statusMsg.setText(_translate("MainWindow", "Ready"))
        self.showPreviewCheck.setText(_translate("MainWindow", "Preview"))
        self.AddMetaDataCheck.setText(_translate("MainWindow", "Tags"))
        self.playlistBackBtn.setText(_translate("MainWindow", "← Back"))
        self.sectionTitle.setText(_translate("MainWindow", "Library"))
        self.sectionSub.setText(
            _translate("MainWindow", "Queue, local files, and playlists.")
        )
