"""手動GPS付与の地図画面（Leaflet + OpenStreetMap + 住所検索）の HTML。

CUI 版の manual_gps_tagger.py の get_html() と同じもの。
地図ライブラリの版を上げるときは python tools/update_map_libs.py を実行する
（このファイルの版番号と integrity をまとめて書き換える）。
"""

MAP_HTML = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        #map { height: 100vh; width: 100%; margin: 0; }
        body { margin: 0; overflow: hidden; }
        .leaflet-control-geocoder {
            font-family: 'Yu Gothic', sans-serif;
            font-size: 14px;
        }
    </style>
    <!-- 地図（Leaflet）と住所検索（Control Geocoder）。
         バージョンを固定し、integrity（ファイルのハッシュ値）で CDN 上のファイルが
         差し替えられていないことを確認してから読み込む。
         版を上げるときは python tools/update_map_libs.py を実行する（版番号と integrity をまとめて書き換える） -->
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
          integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=" crossorigin="anonymous" />
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
            integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=" crossorigin="anonymous"></script>
    <link rel="stylesheet" href="https://unpkg.com/leaflet-control-geocoder@4.0.0/dist/Control.Geocoder.css"
          integrity="sha256-vr5IJO0F6LgGu+mxvetFMT4zmDFKgGCAmuPogzocpPg=" crossorigin="anonymous" />
    <script src="https://unpkg.com/leaflet-control-geocoder@4.0.0/dist/Control.Geocoder.js"
            integrity="sha256-3Jooni2IBvaowfQENjXNb/5SoWoVBqLFJLo9c5OUigc=" crossorigin="anonymous"></script>
    <script src="qrc:///qtwebchannel/qwebchannel.js"></script>
</head>
<body>
    <div id="map"></div>
    <script>
        let bridge, map, marker;
        // QWebChannel初期化：Python側のMapBridgeオブジェクトをJS変数 bridge として受け取る
        new QWebChannel(qt.webChannelTransport, (c) => { bridge = c.objects.bridge; });

        document.addEventListener("DOMContentLoaded", function() {
            // マップの初期化（初期位置：東京駅周辺）
            map = L.map('map').setView([35.6812, 139.7671], 15);

            // OpenStreetMapのタイルレイヤーを追加
            L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                maxZoom: 19,
                attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            }).addTo(map);

            // 検索コントロール（Geocoding）の追加
            const geocoder = L.Control.geocoder({
                defaultMarkGeocode: false,
                placeholder: "住所を検索...",
                errorMessage: "住所が見つかりませんでした。"
            }).addTo(map);

            // 検索結果が選ばれたら、その位置にマーカーを立てて地図を移動する
            geocoder.on('markgeocode', function(e) {
                const center = e.geocode.center;
                updateMarker(center.lat, center.lng, true);
                map.setView(center, 16);
            });

            // マップクリック時のイベント（クリック位置にマーカーを立ててPython側に通知）
            map.on('click', function(e) {
                updateMarker(e.latlng.lat, e.latlng.lng, true);
            });
        });

        // マーカーの作成／移動を行う共通関数。notify=trueのときのみPython側へ座標を通知する
        function updateMarker(lat, lng, notify) {
            const ll = [lat, lng];
            if (marker) {
                marker.setLatLng(ll);
            } else {
                marker = L.marker(ll).addTo(map);
            }
            map.panTo(ll);
            if (notify && bridge) {
                bridge.updateCoords(lat, lng);
            }
        }

        // 選択が空になったとき等にマーカーを取り除く
        function clearMarker() {
            if (marker) {
                map.removeLayer(marker);
                marker = null;
            }
        }
    </script>
</body>
</html>
"""
