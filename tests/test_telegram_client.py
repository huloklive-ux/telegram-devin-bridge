from telegram_devin_bridge.telegram_client import split_message


def test_short_message_not_split() -> None:
    assert split_message("hello") == ["hello"]


def test_message_split_on_newline() -> None:
    long_line = "x" * 30
    text = "\n".join([long_line] * 10)  # 30*10 + 9 newlines = 309 chars
    chunks = split_message(text, limit=100)
    assert all(len(c) <= 100 for c in chunks)
    assert "\n".join(chunks).replace("\n\n", "\n").startswith(long_line)


def test_message_hard_split_when_no_newline() -> None:
    text = "y" * 250
    chunks = split_message(text, limit=100)
    assert chunks == ["y" * 100, "y" * 100, "y" * 50]
