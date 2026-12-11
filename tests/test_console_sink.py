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


class _EventSink(_Sink):
    """notice と result も受け取る受け手（events.StepEvents）。"""

    def __init__(self):
        super().__init__()
        self.notices, self.results = [], []

    def notice(self, level, text):
        self.notices.append((level, text))

    def result(self, result):
        self.results.append(result)


def test_warning_and_error_are_passed_as_notices():
    """警告・エラーは、行の表示とは別に、色も記号もない文として渡る（画面が文字列を読み解かなくてよい）。"""
    from photoworkflow_gui.core.events import Level

    sink = _EventSink()
    console.set_sink(sink)
    try:
        console.message("お知らせ")
        console.warning("気をつけて")
        console.error("だめでした", blank_line_before=True)
    finally:
        console.set_sink(None)
    assert sink.notices == [(Level.WARNING, "気をつけて"), (Level.ERROR, "だめでした")]
    assert " -> [警告] 気をつけて" in sink.lines   # 詳しいログにはこれまでどおり出る


def test_result_is_passed_as_typed_value(capsys):
    from photoworkflow_gui.core.events import FrameResult

    sink = _EventSink()
    console.set_sink(sink)
    try:
        console.result(FrameResult(created=2, skipped=1))
    finally:
        console.set_sink(None)
    assert sink.results == [FrameResult(created=2, skipped=1)]
    console.result(FrameResult(created=1))   # ターミナルでは何も出さない
    assert capsys.readouterr().out == ""


def test_sink_without_notice_still_works():
    """notice / result を持たない古い受け手でも、行の表示は届く。"""
    sink = _Sink()
    console.set_sink(sink)
    try:
        console.warning("気をつけて")
        console.result(object())
    finally:
        console.set_sink(None)
    assert " -> [警告] 気をつけて" in sink.lines


def test_attention_of_results():
    from photoworkflow_gui.core.events import CopyResult, GpsTagResult, GpxImportResult, FrameResult

    assert GpxImportResult(conflicts=1).attention and not GpxImportResult(new=3).attention
    assert GpsTagResult(not_tagged=1).attention and GpsTagResult(error_files=1).attention
    assert not GpsTagResult(updated=2, skipped_existing=1).attention
    assert GpsTagResult(updated=2, skipped_existing=1).with_gps == 3
    assert CopyResult(unknown_date=1).attention and CopyResult(trash_failed=1).attention
    assert not CopyResult(jpeg_copied=1).attention
    assert not FrameResult(created=1).attention
