"""console.set_sink() で、表示が画面側（sink）へ流れることの確認。"""

from photoworkflow_gui.core import console
from photoworkflow_gui.ui import theme
from photoworkflow_gui.ui.log_view import ansi_to_html


class _Sink:
    def __init__(self):
        self.lines, self.steps, self.ended = [], [], []

    def line(self, text):
        self.lines.append(console.strip_color(text))

    def progress(self, label, current, total, name):
        self.steps.append((label, current, total, name))

    def progress_end(self, label):
        self.ended.append(label)


def test_sink_receives_lines_and_progress(capsys):
    sink = _Sink()
    console.set_sink(sink)
    try:
        console.step_start("テスト", blank_line_before=False)
        console.message("お知らせ")
        with console.Progress("コピー", total=2, names=["a.jpg", "b.jpg"]) as p:
            p.item("a.jpg")
            p.item("b.jpg", "失敗", problem=True)
    finally:
        console.set_sink(None)

    assert capsys.readouterr().out == ""  # ターミナルには出ない
    assert " 【開始】テスト" in sink.lines
    assert " -> お知らせ" in sink.lines
    assert "  [警告] b.jpg: 失敗" in sink.lines
    assert any("コピー: 2/2 件 完了" in line for line in sink.lines)
    assert sink.steps == [("コピー", 1, 2, "a.jpg"), ("コピー", 2, 2, "b.jpg")]
    assert sink.ended == ["コピー"]


def test_terminal_output_unchanged_without_sink(capsys):
    console.item("項目")
    assert capsys.readouterr().out == "    ・項目\n"


def test_ansi_to_html_colors():
    html = ansi_to_html("\033[31m -> [エラー] x\033[0m")
    assert f"color:{theme.RED.name()}" in html and "[エラー]" in html and "\033" not in html
