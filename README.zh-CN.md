# last-word-check

[English](README.md) · **简体中文** · [한국어](README.ko.md)

找出成片里句尾没说完的台词。比如脚本写的是“I told him to leave”，声音却停在“I told him to lea”。

- 按字幕把视频的声音逐条切开，分别转写。语音模型看不到脚本。
- 每句只比较结尾，中间有一点听错不会报。
- 带问号的句子，还会检查句尾音调是否上扬。

在你自己的电脑上运行。第一次运行会下载语音模型。

## 用法

需要 Python 3.10 或更高版本，并且 `ffmpeg` 在 PATH 中。

```
pip install -r requirements.txt
python last_word_check.py video.mp4 --lang zh
```

2026 年 12 月 28 日查看时，`pyworld` 还没有适用于 Python 3.14 的预编译包，所以在 3.14 上不会安装它。请加上 `--no-questions`；如果也要检查问句，请用 Python 3.12。在 macOS 和 Linux 上，pip 可能需要用 C++ 编译器构建 `pyworld`。

字幕从视频旁边的 `video.srt` 读取，字幕文字必须和脚本一致。如果字幕缩短了脚本或去掉了问号，请另外提供一个文本文件，每条字幕对应一行脚本：

```
python last_word_check.py video.mp4 --lang zh --script script.txt
```

结果写入 `video_last_word.md`，表格里并排列出脚本和听到的内容。`video_last_word.json` 里是同样的数据。程序输出只有英文。

## 结果

| 结果 | 含义 |
|---|---|
| ok | 听到了句尾 |
| missing | 没听到句尾，或者那段时间没有声音 |
| question | 听到了句尾，但音调没有上扬、最后一个音节拖长，或者测不出音调 |
| skipped | 字幕里没有文字，例如 ♪ |

退出码 0 表示没有需要去听的句子，1 表示至少有一句是 `missing` 或 `question`，2 表示检查没能运行。

## 句尾怎么比较

| 脚本 | 规则 |
|---|---|
| 韩语、日语、中文 | 最后两个字必须出现在听到的最后四个字里 |
| 用空格分词的语言 | 最后一个词必须是听到的最后两个词之一 |

留出余量是因为下一句的第一个词常常会混进来。数字写法不同也能对上，例如“twenty-five”和“25”。用文字写的数字只支持韩语和英语，中文数字不支持。

## 选项

| 选项 | 默认值 | |
|---|---|---|
| `--srt FILE` | 视频同名 `.srt` | 字幕 |
| `--script FILE` | 字幕文字 | 每条字幕一行脚本 |
| `--lang CODE` | `ko` | 说话的语言 |
| `--model NAME` | `small` | 任意 faster-whisper 模型 |
| `--no-questions` | 关 | 不检查音调，这时不需要 `pyworld` |
| `--out FILE` | `<视频>_last_word.md` | 结果文件路径 |

## 会漏掉什么

- 语音模型会猜。如果只切掉最后一个音节的尾巴，模型可能仍然写出完整的词，这句就会通过。重要的句尾请自己听一遍。
- 我们只用一段 29 句的韩语旁白测过，没有用中文视频测过。每句去掉最后 0.5 秒，29 句全部报出。去掉最后 0.25 秒，报出 20 句，9 句通过。
- JSON 里有 `last_word_probability`。那 9 句被切却通过的是 0.34 到 0.75，完整的句子大多高于 0.8。有两句完整的因为模型听错，得了 0.65 和 0.76，所以工具只给出数字，不用它判断。数字低就值得去听一下。
- 反过来，没问题的句子也可能被报出来。在三个韩语成片（89 句）里，有 3 句是这样，结尾都是自造的流行语。先看 `heard` 一栏，再去听。
- 有些问句本来就是降调，例如很多以 what 或 where 开头的英语问句。如果脚本里多数是这种，请用 `--no-questions`。
- 字幕时间必须和声音对上。字幕开始晚了或结束早了，看起来就像被切断的句子。

## 测试

```
python tests/test_last_word_check.py
```

我们在 Windows 11 上全新安装后，跑过测试和一个完整视频：Python 3.12 用默认设置，Python 3.14 加了 `--no-questions`。没有在 macOS 和 Linux 上测试。

## 许可证

[MIT](LICENSE)
