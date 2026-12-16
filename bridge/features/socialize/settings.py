"""What the state machine is told: words, times, fixed lines. Defaults here; increment 2 loads them from config.toml."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    greeting_words: tuple[str, ...] = ("hello", "hi", "hey", "good morning", "good afternoon", "perseus", "你好", "珀尔修斯")
    goodbye_words: tuple[str, ...] = ("goodbye", "bye", "see you", "that's all", "thank you bye", "再见", "拜拜")
    notice_s: float = 2.0  # a seen person is greeted after this long
    silence_s: float = 20.0  # a conversation ends after this long with nobody speaking
    patience_s: float = 1.5  # never answer sooner than this after someone spoke: they may only be pausing
    greeting_text: str = "Hello, I'm Perseus. How can I help you?"
    farewell_text: str = "It was nice talking to you. Goodbye!"
    farewell_text_zh: str = "很高兴和您聊天，再见！"  # when the person last spoke Chinese
