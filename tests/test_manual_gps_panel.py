"""手動GPS付与の画面: 写真を読み込み、地図で選んだ位置を書き込む。"""

import subprocess

from conftest import EXIFTOOL, requires_exiftool, write_jpeg

from photoworkflow_gui.ui.manual_gps import ManualGpsPanel
from photoworkflow_gui.ui.manual_gps.panel import ROLE_GPS
from photoworkflow_gui.ui.manual_gps.workers import GPS_NO, GPS_YES


@requires_exiftool
def test_load_select_missing_and_write(qtbot, tmp_path, make_config):
    folder = tmp_path / "from_camera"
    folder.mkdir()
    write_jpeg(folder / "a_nogps.jpg")
    write_jpeg(folder / "b_gps.jpg", GPSLatitude="35.0", GPSLatitudeRef="N",
               GPSLongitude="135.0", GPSLongitudeRef="E")
    config = make_config()

    panel = ManualGpsPanel()
    qtbot.addWidget(panel)
    with qtbot.waitSignal(_load(panel, folder, config), timeout=20000):
        pass
    assert panel.list_widget.count() == 2
    assert panel.count_states() == (1, 1, 0)

    # 位置を選ぶまで書き込めない
    panel.select_missing()
    assert [i.text() for i in panel.list_widget.selectedItems()] == ["a_nogps.jpg"]
    assert not panel.save_btn.isEnabled()
    panel.on_map_clicked(35.681236, 139.767125)
    assert panel.save_btn.isEnabled()

    with qtbot.waitSignal(panel.written, timeout=20000) as blocker:
        assert panel.start_writing(confirm=False)
    assert blocker.args == [1, 1]
    assert panel.list_widget.item(0).data(ROLE_GPS) == GPS_YES

    out = subprocess.run([EXIFTOOL, "-n", "-s3", "-GPSLatitude", str(folder / "a_nogps.jpg")],
                         capture_output=True, text=True, check=True).stdout
    assert abs(float(out.strip()) - 35.681236) < 1e-5
    panel.shutdown()


def _load(panel, folder, config):
    panel.load_folder(str(folder), config)
    return panel.loader.finished_loading


def test_states_are_reported(qtbot):
    panel = ManualGpsPanel()
    qtbot.addWidget(panel)
    assert panel.count_states() == (0, 0, 0)
    assert not panel.save_btn.isEnabled()
    assert GPS_NO == "no"
