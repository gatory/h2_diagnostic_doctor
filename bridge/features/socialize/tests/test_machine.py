"""Every transition of socialize mode's state machine. Run from bridge/: uv run pytest features/socialize/tests"""

import pytest

from machine import (STATES, Allowed, Answer, AnswerStarted, Forget, Heard, Light, Mode, NotAllowed, PersonLost, PersonSeen, Quit,
                     Say, SpokeDone, Stop, StopSpeaking, Tick, Toggle, step)
from settings import Settings
from words import mentions

SETTINGS = Settings(notice_s=2.0, silence_s=20.0, greeting_text="hello there", farewell_text="bye now")


def run(events, mode=Mode()):
    """Feed (time, event) pairs; return the last mode and every action, in order."""
    actions = []
    for now, event in events:
        result = step(mode, event, now, SETTINGS)
        mode = result.mode
        actions.extend(result.actions)
    return mode, actions


def mode_in(state, **fields):
    return Mode(**({"state": state, "since": 0.0, "last_activity": 0.0} | fields))


# off

def test_starts_off_and_allowed_goes_idle():
    mode, actions = run([(0, Allowed())])
    assert mode.state == "idle"
    assert actions == [Light("idle")]


@pytest.mark.parametrize("event", [Heard("hello"), PersonSeen(), PersonLost(), SpokeDone(), Tick(), NotAllowed()])
def test_off_ignores_everything_but_allowed_and_stop(event):
    mode, actions = run([(0, event)])
    assert mode.state == "off"
    assert actions == []


# idle

def test_idle_person_seen_notices():
    mode, actions = run([(1, PersonSeen())], mode_in("idle"))
    assert mode.state == "noticing"
    assert actions == [Light("noticing")]


def test_idle_greeting_words_greet_with_the_brain():
    mode, actions = run([(1, Heard("Hello Perseus!"))], mode_in("idle"))
    assert mode.state == "greeting"
    assert actions == [Answer("Hello Perseus!"), Light("greeting")]


def test_idle_other_words_go_straight_to_talking():
    mode, actions = run([(1, Heard("where is the bathroom"))], mode_in("idle"))
    assert mode.state == "talking"
    assert mode.replying
    assert actions == [Answer("where is the bathroom"), Light("talking")]


def test_idle_chinese_greeting():
    mode, _ = run([(1, Heard("你好"))], mode_in("idle"))
    assert mode.state == "greeting"


@pytest.mark.parametrize("event", [PersonLost(), SpokeDone(), Tick()])
def test_idle_ignores(event):
    mode, actions = run([(100, event)], mode_in("idle"))
    assert mode.state == "idle"
    assert actions == []


# noticing

def test_noticing_greets_after_notice_s():
    mode, actions = run([(1.9, Tick())], mode_in("noticing"))
    assert mode.state == "noticing"
    mode, actions = run([(2.0, Tick())], mode)
    assert mode.state == "greeting"
    assert actions == [Say("hello there"), Light("greeting")]


def test_noticing_person_lost_goes_idle():
    mode, actions = run([(1, PersonLost())], mode_in("noticing"))
    assert mode.state == "idle"
    assert actions == [Light("idle")]


def test_noticing_speech_starts_by_its_words():
    assert run([(1, Heard("hi"))], mode_in("noticing"))[0].state == "greeting"
    assert run([(1, Heard("what time is it"))], mode_in("noticing"))[0].state == "talking"


# greeting

def test_greeting_done_starts_talking():
    mode, actions = run([(5, SpokeDone())], mode_in("greeting"))
    assert mode.state == "talking"
    assert not mode.replying
    assert mode.last_activity == 5
    assert actions == [Light("talking")]


@pytest.mark.parametrize("event", [Heard("hello?"), PersonSeen(), PersonLost(), Tick()])
def test_greeting_ignores_while_speaking(event):
    mode, actions = run([(100, event)], mode_in("greeting"))
    assert mode.state == "greeting"
    assert actions == []


# talking

def test_talking_answers_and_ignores_speech_while_it_is_heard():
    mode, actions = run([(1, Heard("how long is the wait"))], mode_in("talking"))
    assert mode.replying
    assert actions == [Answer("how long is the wait")]
    mode, actions = run([(2, AnswerStarted("how long is the wait")), (2, Heard("hello?"))], mode)
    assert actions == []
    mode, actions = run([(3, SpokeDone())], mode)
    assert not mode.replying
    assert mode.last_activity == 3
    assert actions == []


def test_talking_goodbye_words_part_with_the_brain():
    mode, actions = run([(1, Heard("ok thanks, goodbye"))], mode_in("talking"))
    assert mode.state == "parting"
    assert actions == [Answer("ok thanks, goodbye"), Light("parting")]


def test_talking_silence_parts():
    mode = mode_in("talking", last_activity=10.0)
    mode, actions = run([(29.9, Tick())], mode)
    assert mode.state == "talking"
    mode, actions = run([(30.0, Tick())], mode)
    assert mode.state == "parting"
    assert actions == [Say("bye now"), Light("parting")]


def test_talking_silence_waits_while_replying():
    mode, actions = run([(100, Tick())], mode_in("talking", replying=True))
    assert mode.state == "talking"


def test_speech_resets_the_silence_clock():
    mode, _ = run([(15, Heard("one more question")), (16, SpokeDone()), (35, Tick())], mode_in("talking"))
    assert mode.state == "talking"
    mode, _ = run([(36, Tick())], mode)
    assert mode.state == "parting"


def test_talking_person_lost_cuts_off_and_parts():
    mode, actions = run([(1, PersonLost())], mode_in("talking", replying=True))
    assert mode.state == "parting"
    assert actions == [StopSpeaking(), Say("bye now"), Light("parting")]


def test_talking_person_lost_while_listening_parts():
    _, actions = run([(1, PersonLost())], mode_in("talking"))
    assert actions == [Say("bye now"), Light("parting")]


# parting

def test_parting_done_forgets_and_goes_idle():
    mode, actions = run([(5, SpokeDone())], mode_in("parting"))
    assert mode.state == "idle"
    assert actions == [Forget(), Light("idle")]


@pytest.mark.parametrize("event", [Heard("wait"), PersonSeen(), PersonLost(), Tick()])
def test_parting_ignores_while_speaking(event):
    mode, actions = run([(100, event)], mode_in("parting"))
    assert mode.state == "parting"
    assert actions == []


# not allowed, stop: from every state

@pytest.mark.parametrize("state", [s for s in STATES if s != "off"])
def test_not_allowed_goes_off_from_any_state(state):
    mode, actions = run([(1, NotAllowed())], mode_in(state))
    assert mode.state == "off"
    assert actions[-1] == Light("off")


@pytest.mark.parametrize("mode", [mode_in("greeting"), mode_in("parting"), mode_in("talking", replying=True)])
def test_not_allowed_cuts_off_speech(mode):
    _, actions = run([(1, NotAllowed())], mode)
    assert actions == [StopSpeaking(), Forget(), Light("off")]


@pytest.mark.parametrize("mode", [mode_in("idle"), mode_in("noticing"), mode_in("talking")])
def test_not_allowed_while_silent_has_nothing_to_cut(mode):
    _, actions = run([(1, NotAllowed())], mode)
    assert actions == [Forget(), Light("off")]


def test_allowed_again_starts_fresh_in_idle():
    mode, _ = run([(1, NotAllowed()), (2, Allowed())], mode_in("talking"))
    assert mode.state == "idle"


@pytest.mark.parametrize("state", STATES)
def test_stop_from_any_state_quits(state):
    mode, actions = run([(1, Stop())], mode_in(state))
    assert mode.stopped
    assert Quit() in actions


def test_stop_while_speaking_cuts_off_first():
    _, actions = run([(1, Stop())], mode_in("talking", replying=True))
    assert actions[0] == StopSpeaking()


def test_stopped_ignores_everything():
    mode, _ = run([(1, Stop())], mode_in("idle"))
    mode, actions = run([(2, Allowed()), (3, Heard("hello"))], mode)
    assert mode.stopped
    assert actions == []


# a whole visit

def test_a_whole_visit():
    mode, actions = run([
        (0, Allowed()),
        (1, PersonSeen()),
        (3, Tick()),  # greets after notice_s
        (5, SpokeDone()),
        (6, Heard("is the dentist late")),
        (8, SpokeDone()),
        (9, Heard("bye")),
        (10, SpokeDone()),
    ])
    assert mode.state == "idle"
    assert [a for a in actions if not isinstance(a, Light)] == [
        Say("hello there"), Answer("is the dentist late"), Answer("bye"), Forget()]
    assert [a.state for a in actions if isinstance(a, Light)] == ["idle", "noticing", "greeting", "talking", "parting", "idle"]


# words

@pytest.mark.parametrize("text, expected", [
    ("Hi!", True), ("this is it", False), ("Hello, Perseus.", True), ("good morning", True),
    ("morning", False), ("你好呀", True), ("", False),
])
def test_greeting_words(text, expected):
    assert mentions(text, SETTINGS.greeting_words) is expected


# toggle

def test_toggle_turns_it_on_when_off():
    mode, actions = run([(0, Toggle())])
    assert mode.state == "idle"
    assert actions == [Light("idle")]


@pytest.mark.parametrize("state", [s for s in STATES if s != "off"])
def test_toggle_turns_it_off_from_every_other_state(state):
    mode, _ = run([(1, Toggle())], mode_in(state))
    assert mode.state == "off"


def test_toggle_cuts_off_a_reply():
    _, actions = run([(1, Toggle())], mode_in("talking", replying=True))
    assert actions == [StopSpeaking(), Forget(), Light("off")]


# farewell language

CHINESE_FAREWELL = Say(SETTINGS.farewell_text_zh)
ENGLISH_FAREWELL = Say(SETTINGS.farewell_text)


@pytest.mark.parametrize("ending", [(30, Tick()), (3, PersonLost())])
def test_farewell_is_chinese_after_chinese(ending):
    _, actions = run([(0, Allowed()), (1, Heard("诊所几点开门？")), (2, SpokeDone()), ending])
    assert CHINESE_FAREWELL in actions and ENGLISH_FAREWELL not in actions


def test_farewell_follows_the_last_language_spoken():
    _, actions = run([(0, Allowed()), (1, Heard("你好")), (2, SpokeDone()), (3, Heard("when do you open")),
                      (4, SpokeDone()), (30, Tick())])
    assert ENGLISH_FAREWELL in actions and CHINESE_FAREWELL not in actions


@pytest.mark.parametrize("end_of_first_visit", [
    [(3, PersonLost()), (4, SpokeDone())],
    [(3, Toggle()), (4, Toggle())],
])
def test_the_next_person_starts_in_english(end_of_first_visit):
    mode, _ = run([(0, Allowed()), (1, Heard("诊所几点开门？")), (2, SpokeDone()), *end_of_first_visit])
    assert mode.state == "idle"
    _, actions = run([(5, PersonSeen()), (8, Tick()), (9, SpokeDone()), (10, PersonLost())], mode)
    assert ENGLISH_FAREWELL in actions and CHINESE_FAREWELL not in actions


# forgetting

@pytest.mark.parametrize("event", [Toggle(), NotAllowed(), Stop()])
@pytest.mark.parametrize("state", [s for s in STATES if s != "off"])
def test_turning_off_forgets_the_conversation(state, event):
    _, actions = run([(1, event)], mode_in(state))
    assert actions.count(Forget()) == 1


# someone arrives at a bad moment

def test_someone_already_there_is_noticed_when_turned_on():
    mode, _ = run([(0, PersonSeen()), (5, Toggle())])
    assert mode.state == "noticing"
    _, actions = run([(7, Tick())], mode)
    assert Say("hello there") in actions


def test_someone_who_left_before_it_was_turned_on_is_not():
    mode, _ = run([(0, PersonSeen()), (1, PersonLost()), (5, Toggle())])
    assert mode.state == "idle"


def test_someone_arriving_during_the_goodbye_is_noticed_after_it():
    mode, actions = run([(1, PersonLost()), (2, PersonSeen()), (3, SpokeDone())], mode_in("talking"))
    assert mode.state == "noticing"
    assert actions[-2:] == [Forget(), Light("noticing")]


def test_turned_off_while_noticing_and_on_again_still_notices():
    mode, _ = run([(0, Toggle()), (1, PersonSeen()), (2, Toggle()), (3, Toggle())])
    assert mode.state == "noticing"


def test_someone_who_stays_after_the_goodbye_is_not_greeted_again():
    mode, _ = run([(0, Toggle()), (1, PersonSeen()), (3, Tick()), (4, SpokeDone()), (30, Tick()), (31, SpokeDone())])
    assert mode.state == "idle"
    mode, actions = run([(60, Tick())], mode)
    assert mode.state == "idle" and actions == []


# speech that continues while the answer is being thought about

def test_a_sentence_spoken_in_two_parts_becomes_one_question():
    """As on the robot, 2026-12-15: the second part used to be lost."""
    mode, actions = run([(1, Heard("Can you help me remember that I have an appointment.")), (3, Heard("At 4 o'clock."))],
                        mode_in("talking"))
    assert actions == [Answer("Can you help me remember that I have an appointment."), StopSpeaking(),
                       Answer("Can you help me remember that I have an appointment. At 4 o'clock.")]
    assert mode.state == "talking" and mode.replying


def test_it_also_works_on_the_opening_words():
    _, actions = run([(1, Heard("Hello.")), (2, Heard("When do you open?"))], mode_in("idle"))
    assert actions[-1] == Answer("Hello. When do you open?")


def test_once_the_answer_is_heard_the_question_is_closed():
    _, actions = run([(1, Heard("one")), (2, AnswerStarted("one")), (3, Heard("two"))], mode_in("talking"))
    assert actions == [Answer("one")]


def test_a_late_start_of_the_old_answer_does_not_close_the_new_question():
    _, actions = run([(1, Heard("one")), (2, Heard("two")), (2, AnswerStarted("one")), (3, Heard("three"))],
                     mode_in("talking"))
    assert actions[-1] == Answer("one two three")


def test_goodbye_added_to_a_question_ends_the_conversation():
    mode, actions = run([(1, Heard("thank you")), (2, Heard("goodbye"))], mode_in("talking"))
    assert mode.state == "parting"
    assert Answer("thank you goodbye") in actions


def test_the_fixed_greeting_cannot_be_added_to():
    _, actions = run([(1, Heard("hello"))], mode_in("greeting"))
    assert actions == []
