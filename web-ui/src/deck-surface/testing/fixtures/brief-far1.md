# Brief: FAR-1

## 聴き手と場

AWS の SA と、Physical AI に関心のある技術者（お客様を含む）。中身と使えるかどうかを
知りたい。画面共有で話者が操作しながら 5〜8 分で説明する短い資料。

## 見終わったあとに信じていてほしいこと

1. FAR-1 は Amazon FAR がロボットのためにゼロから学習した、知覚と理解の基盤モデルで
   ある。
2. 62B を 1 つのトークン系列で動かし、**用途に合わせて使う部分（`fast` /
   `thinking`）** を変える設計である。
3. 既存 VLA の土台になっている VLM を上回るという数字は、自己申告であり割り引いて読む。

## このデッキの形

- **操作する図（PPTX の `interactive` 要素）** を全スライドに入れる。

  リハーサルで話者がクリックして見せる前提。

- 質の目標は高い。

## Assets

| タスク | ファイル（デッキ相対） | 画像 | 音声の問い（原文） | 回答（原文） | 画面に出る数字 |
|---|---|---|---|---|---|
| 分割 | `attachments/imports/a34c54eb9dfdcd2b1eefc9ca16862e2192052483b5a62fb1e5155494da88d4b9/extracted/images/d7db7575_pens-0.jpg` | 出力前 | Segment the pen. | pen ①〜⑧ | TTFT 62 ms |

4. 約 500 台の本番ロボットですでに動いている。

論文は https://arxiv.invalid/abs/2612.06623.very.long.identifier.that.cannot.break にある。

> 引用が二行に折り返されて
> いても、一つの段落として読める。

See the [FAR blog](https://far.amazon.invalid/blog/far-1-base/) for the figures.
