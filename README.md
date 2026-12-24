# EtchTTY

GTK 3 / VTE と uim-mozc を使った Linux 向け端末です。
未確定文字と変換候補は端末と別のレイヤーに表示し、入力状態を最下段に表示します。
手元で変換して確定した文字だけをシェルに送るため、SSH 先に Mozc は不要です。

## 起動

Debian 系では python3-gi、python3-gi-cairo、gir1.2-gtk-3.0、gir1.2-vte-2.91、libuim8、uim-mozc が必要です。

```sh
./etchtty.py
./etchtty.py -e tmux new-session -A -s work
```

`make install` で ~/.local 以下にコマンドと GNOME 用ランチャーをインストールします。
更新時も同じコマンドを実行してください。

## 操作

- Ctrl+]：英数と日本語を切り替え。英数に戻すと未確定文字は破棄します。
- Ctrl+j：変換を破棄して英数に戻り、端末に Ctrl+j を送ります。
- Ctrl+Shift+C / V：選択範囲のコピー / 貼り付け。tmux のマウス操作中は Shift を押しながらドラッグします。
- フォーカスが外れると未確定文字を破棄して英数に戻ります。

uim-fep は重ねて起動しないでください。OSC 52 によるリモートからのコピーは未対応です。

## 動作確認

GUI セッションで `make test` を実行します。テスト用の独立した tmux サーバーを使い、
連続描画中の候補表示、キャンセル、確定、入力状態のリセットを確認します。
