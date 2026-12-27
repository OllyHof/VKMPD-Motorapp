"""Colours and style sheet, taken from the approved design."""

# Operator
TEAL, TEAL_DARK, CREAM = "#0E4247", "#0A3034", "#F5F1E4"
TEAL_MUTED, AMBER, NEEDLE = "#B9D3D3", "#FFC933", "#E5392F"
# Admin
INK, PANEL, RAISED = "#0E1013", "#171A1F", "#23272E"
LINE, EDGE = "#30353D", "#59616C"
WHITE, MUTED = "#F1F3F5", "#A6AEB8"
YELLOW, ON_YELLOW = "#FFD84D", "#14160F"
CYAN, PINK, GREEN, ORANGE = "#4DD8E6", "#FF8AD0", "#8CE06B", "#F0B572"
RED = "#D42F29"

STYLE = f"""
* {{ font-family: "Segoe UI"; font-size: 14px; }}
QLabel, QCheckBox {{ background: transparent; }}
QScrollArea, #page {{ background: transparent; border: 0; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {EDGE}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent; height: 0; }}

#operator {{ background: {TEAL}; }}
#operatorBar {{ background: {TEAL_DARK}; }}
#admin {{ background: {INK}; }}
#admin QLabel, #admin QCheckBox {{ color: {WHITE}; }}
#operator QLabel {{ color: {CREAM}; }}
#adminHeader {{ background: {INK}; border: 0; border-bottom: 1px solid {LINE}; }}
#adminMenu {{ background: {INK}; border: 0; border-right: 1px solid {LINE}; }}
#card {{ background: {PANEL}; border: 1px solid {LINE}; border-radius: 10px; }}
#pinCard {{ background: {CREAM}; border: 0; border-radius: 12px; }}
#strip {{ background: {RAISED}; border: 0; border-radius: 10px; }}
#line {{ background: {LINE}; }}

QPushButton {{ font-weight: 600; border-radius: 8px; padding: 0 16px; outline: 0; }}
QPushButton[kind="plain"] {{ background: {RAISED}; color: {WHITE}; border: 1px solid {EDGE}; }}
QPushButton[kind="plain"]:hover {{ background: {LINE}; }}
QPushButton[kind="plain"]:checked {{ background: {WHITE}; color: {ON_YELLOW}; }}
QPushButton[kind="quiet"] {{ background: transparent; color: {WHITE}; border: 1px solid transparent; }}
QPushButton[kind="quiet"]:hover {{ background: {RAISED}; }}
QPushButton[kind="main"] {{ background: {YELLOW}; color: {ON_YELLOW}; font-weight: 700;
    border: 1px solid {YELLOW}; }}
QPushButton[kind="main"]:hover {{ background: #FFE27A; }}
QPushButton[kind="brake"] {{ background: {RED}; color: white; font-size: 18px; font-weight: 700;
    border: 1px solid {RED}; }}
QPushButton[kind="brake"]:hover, QPushButton[kind="round"]:hover {{ background: #E3403A; }}
QPushButton[kind="round"] {{ background: {RED}; color: white; font-size: 27px; font-weight: 700;
    border: 10px solid {AMBER}; border-radius: 94px; padding: 0; }}
QPushButton[kind="link"] {{ background: transparent; border: 0; padding: 0; color: {CYAN};
    font-weight: 400; text-decoration: underline; text-align: left; }}
QPushButton[kind="menu"] {{ background: transparent; color: {WHITE}; border: 1px solid transparent;
    font-size: 15px; text-align: left; }}
QPushButton[kind="menu"]:hover {{ background: {PANEL}; }}
QPushButton[kind="menu"]:checked {{ background: {RAISED}; color: {YELLOW}; }}
QPushButton[kind="dark"] {{ background: {TEAL_DARK}; color: {CREAM}; font-size: 22px;
    border: 2px solid {TEAL_DARK}; padding: 0 6px; }}
QPushButton[kind="dark"]:hover {{ background: #0D3B40; }}
QPushButton[kind="amber"] {{ background: {AMBER}; color: {TEAL_DARK}; font-size: 22px;
    border: 2px solid {AMBER}; }}
QPushButton[kind="amber"]:hover {{ background: #FFD35C; }}
QPushButton[kind="cream"] {{ background: {CREAM}; color: {TEAL_DARK}; font-size: 24px;
    border: 2px solid {CREAM}; }}
QPushButton[kind="cream"]:hover {{ background: white; }}
QPushButton:pressed {{ padding-top: 2px; }}
QPushButton[kind="plain"]:disabled, QPushButton[kind="main"]:disabled {{
    background: {RAISED}; color: {MUTED}; border: 1px solid {LINE}; }}
QPushButton[kind="quiet"]:disabled {{ color: {MUTED}; }}
QPushButton[kind="dark"]:disabled, QPushButton[kind="amber"]:disabled {{
    background: {TEAL_DARK}; color: #7FA3A4; border: 2px solid {TEAL_DARK}; }}
QPushButton[kind="plain"]:focus, QPushButton[kind="quiet"]:focus, QPushButton[kind="menu"]:focus {{
    border: 1px solid {WHITE}; }}
QPushButton[kind="main"]:focus, QPushButton[kind="brake"]:focus {{ border: 2px solid white; }}
QPushButton[kind="dark"]:focus, QPushButton[kind="amber"]:focus {{ border: 2px solid {CREAM}; }}
QPushButton[kind="cream"]:focus {{ border: 2px solid {AMBER}; }}
QPushButton[kind="round"]:focus {{ border-color: white; }}
QPushButton[kind="link"]:focus {{ color: {WHITE}; }}

#modes {{ border-radius: 26px; background: {RAISED}; }}
#operatorBar #modes {{ background: {TEAL}; }}
QPushButton[kind="mode"] {{ border: 2px solid transparent; border-radius: 22px; background: transparent;
    color: {WHITE}; font-size: 15px; font-weight: 700; padding: 0; }}
QPushButton[kind="mode"]:checked {{ background: {YELLOW}; color: {ON_YELLOW}; }}
#operatorBar QPushButton[kind="mode"]:checked {{ background: {CREAM}; color: {TEAL_DARK}; }}
QPushButton[kind="mode"]:focus {{ border-color: {EDGE}; }}

#field {{ background: {INK}; border: 1px solid {EDGE}; border-radius: 8px; }}
#field[look="changed"] {{ border-color: {CYAN}; }}
#field[look="focus"] {{ border-color: {WHITE}; }}
#field QLineEdit {{ background: transparent; border: 0; color: {WHITE}; font-size: 15px; font-weight: 600;
    selection-background-color: {CYAN}; selection-color: {INK}; }}
QComboBox {{ background: {INK}; color: {WHITE}; border: 1px solid {EDGE}; border-radius: 8px;
    padding: 0 30px 0 12px; font-size: 15px; font-weight: 600; }}
QComboBox[look="changed"] {{ border-color: {CYAN}; }}
QComboBox:focus, QComboBox:on {{ border-color: {WHITE}; }}
QComboBox::drop-down {{ border: 0; width: 30px; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QLineEdit {{ background: transparent; border: 0; color: {WHITE}; font-size: 15px; font-weight: 600; }}
QComboBox QAbstractItemView {{ background: {RAISED}; color: {WHITE}; border: 1px solid {EDGE}; outline: 0;
    selection-background-color: {YELLOW}; selection-color: {ON_YELLOW}; }}
#target {{ background: {CREAM}; color: {TEAL_DARK}; border: 2px solid {CREAM}; border-radius: 8px;
    font-size: 28px; font-weight: 700; padding: 0 14px; }}
#target:focus {{ border-color: {AMBER}; }}

QTableWidget {{ background: {INK}; color: {WHITE}; border: 1px solid {LINE}; gridline-color: {LINE}; }}
QTableWidget::item {{ padding: 0 8px; }}
QHeaderView::section {{ background: {RAISED}; color: {MUTED}; border: 0; padding: 6px 8px; }}
QPlainTextEdit {{ background: {INK}; color: {WHITE}; border: 1px solid {LINE}; }}
"""
