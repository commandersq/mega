
from mega_bot.spy_game import is_spy_trigger, word_leaked, default_settings

def test_triggers():
    assert is_spy_trigger("جاسوس")
    assert is_spy_trigger("SPY")
    assert is_spy_trigger("  jasos ")
    assert is_spy_trigger("بازی جاسوس")
    assert not is_spy_trigger("سلام")

def test_leak():
    assert word_leaked("کلمه من صندلی است", "صندلی")
    assert word_leaked("صندلی", "صندلی")
    assert not word_leaked("صندل", "صندلی")
    assert word_leaked("این صندلى تست", "صندلی")  # arabic yeh normalized in word

def test_settings():
    s = default_settings()
    assert s["citizens"] >= 1 and s["spies"] >= 1
