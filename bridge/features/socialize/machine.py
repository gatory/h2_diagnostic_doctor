"""Socialize mode's state machine: (mode, event, now) -> (new mode, actions). Pure: no robot, no clock, no I/O.

States:  off -> idle -> noticing -> greeting -> talking -> parting -> idle
- off:      not running (not turned on yet, or the gate said no); ignores everything but Allowed, Toggle and Stop
- idle:     allowed, nobody around
- noticing: a person is seen; greets them after `notice_s` if they stay
- greeting: saying hello; listens once it's said
- talking:  a conversation; ends on a goodbye phrase, `silence_s` without speech, or the person leaving
- parting:  saying goodbye; back to idle (conversation forgotten) once it's said

NotAllowed and Stop cut off whatever is being said and forget the conversation, from any state.
Someone who arrives while off or parting is kept in mind (`waiting`) and noticed on reaching idle.
Speech that arrives while the answer is still being thought about is added to the question (people pause
mid-sentence, and the recogniser sends each part on its own).
Toggle is Allowed when off and NotAllowed in every other state.
Every change of state also emits Light(new state) so the driver can show it.
The driver carries out the actions and feeds events back (SpokeDone after Say / Answer).
"""

from dataclasses import dataclass, field, replace

from language import language_of
from settings import Settings
from words import mentions


# Events: what happened.
@dataclass(frozen=True)
class Allowed:
    pass


@dataclass(frozen=True)
class NotAllowed:
    pass


@dataclass(frozen=True)
class Toggle:
    pass


@dataclass(frozen=True)
class PersonSeen:
    pass


@dataclass(frozen=True)
class PersonLost:
    pass


@dataclass(frozen=True)
class Heard:
    text: str


@dataclass(frozen=True)
class AnswerStarted:
    """The reply to `heard` is about to be heard: too late to add to the question."""

    heard: str


@dataclass(frozen=True)
class SpokeDone:
    pass


@dataclass(frozen=True)
class Tick:
    pass


@dataclass(frozen=True)
class Stop:
    pass


Event = Allowed | NotAllowed | Toggle | PersonSeen | PersonLost | Heard | AnswerStarted | SpokeDone | Tick | Stop


# Actions: what the driver should do.
@dataclass(frozen=True)
class Say:
    text: str


@dataclass(frozen=True)
class Answer:
    """Ask the brain to reply to `heard`, then say the reply."""

    heard: str


@dataclass(frozen=True)
class StopSpeaking:
    pass


@dataclass(frozen=True)
class Light:
    state: str


@dataclass(frozen=True)
class Forget:
    """Drop the conversation so far (the next person starts fresh)."""


@dataclass(frozen=True)
class Quit:
    pass


Action = Say | Answer | StopSpeaking | Light | Forget | Quit

STATES = ("off", "idle", "noticing", "greeting", "talking", "parting")
SPEAKING_STATES = ("greeting", "parting")


@dataclass(frozen=True)
class Mode:
    state: str = "off"
    since: float = 0.0  # when this state was entered
    last_activity: float = 0.0  # talking: when the person last spoke or the robot last finished speaking
    replying: bool = False  # talking: an Answer is being said
    language: str = "en"  # what the person last spoke; picks the farewell
    waiting: bool = False  # someone arrived at a moment when they couldn't be greeted
    question: str = ""  # what is being thought about, until its answer starts
    stopped: bool = False


@dataclass(frozen=True)
class Step:
    mode: Mode
    actions: tuple[Action, ...] = field(default_factory=tuple)


def step(mode: Mode, event: Event, now: float, settings: Settings) -> Step:
    """The one transition function. A stopped mode ignores everything."""
    if mode.stopped:
        return Step(mode)
    result = _transition(mode, event, now, settings)
    if result.mode.state == mode.state:
        return result
    light = (Light(result.mode.state),)
    if result.actions and isinstance(result.actions[-1], Quit):
        return Step(result.mode, result.actions[:-1] + light + (Quit(),))
    return Step(result.mode, result.actions + light)


def _enter(mode: Mode, state: str, now: float, replying: bool = False, stopped: bool = False,
           question: str = "") -> Mode:
    if state == "idle" and mode.waiting:
        state = "noticing"
    waiting = state == "off" and (mode.waiting or mode.state == "noticing")
    language = "en" if state in ("off", "idle", "noticing") else mode.language  # the next person starts fresh
    return replace(mode, state=state, since=now, last_activity=now, replying=replying, language=language,
                   waiting=waiting, question=question, stopped=stopped)


def _farewell(mode: Mode, settings: Settings) -> Say:
    return Say(settings.farewell_text_zh if mode.language == "zh" else settings.farewell_text)


def _is_speaking(mode: Mode) -> bool:
    return mode.state in SPEAKING_STATES or mode.replying


def _transition(mode: Mode, event: Event, now: float, settings: Settings) -> Step:
    cut_off = (StopSpeaking(),) if _is_speaking(mode) else ()

    if isinstance(event, Stop):
        return Step(_enter(mode, "off", now, stopped=True), cut_off + (Forget(), Quit()))

    if isinstance(event, PersonSeen) and mode.state in ("off", "parting"):
        return Step(replace(mode, waiting=True))
    if isinstance(event, PersonLost):
        mode = replace(mode, waiting=False)

    if mode.state == "off":
        if isinstance(event, Allowed | Toggle):
            return Step(_enter(mode, "idle", now))
        return Step(mode)
    if isinstance(event, NotAllowed | Toggle):
        return Step(_enter(mode, "off", now), cut_off + (Forget(),))

    handler = _HANDLERS[mode.state]
    return handler(mode, event, now, settings)


def _start_from_words(mode: Mode, text: str, now: float, settings: Settings) -> Step:
    """Someone spoke before a conversation: a greeting gets a greeting, anything else gets an answer."""
    mode = replace(mode, language=language_of(text))
    if mentions(text, settings.greeting_words):
        return Step(_enter(mode, "greeting", now, question=text), (Answer(text),))
    return Step(_enter(mode, "talking", now, replying=True, question=text), (Answer(text),))


def _idle(mode: Mode, event: Event, now: float, settings: Settings) -> Step:
    if isinstance(event, PersonSeen):
        return Step(_enter(mode, "noticing", now))
    if isinstance(event, Heard):
        return _start_from_words(mode, event.text, now, settings)
    return Step(mode)


def _noticing(mode: Mode, event: Event, now: float, settings: Settings) -> Step:
    if isinstance(event, PersonLost):
        return Step(_enter(mode, "idle", now))
    if isinstance(event, Heard):
        return _start_from_words(mode, event.text, now, settings)
    if isinstance(event, Tick) and now - mode.since >= settings.notice_s:
        return Step(_enter(mode, "greeting", now), (Say(settings.greeting_text),))
    return Step(mode)


def _add_to_question(mode: Mode, text: str, now: float, settings: Settings) -> Step:
    question = f"{mode.question} {text}"
    mode = replace(mode, language=language_of(question))
    actions = (StopSpeaking(), Answer(question))
    if mode.state == "talking" and mentions(text, settings.goodbye_words):
        return Step(_enter(mode, "parting", now), actions)
    return Step(replace(mode, question=question, last_activity=now), actions)


def _answer_started(mode: Mode, event: AnswerStarted) -> Step:
    # A late event from a question that has been added to since must not close the new one.
    return Step(replace(mode, question="") if event.heard == mode.question else mode)


def _greeting(mode: Mode, event: Event, now: float, settings: Settings) -> Step:
    if isinstance(event, SpokeDone):
        return Step(_enter(mode, "talking", now))
    if isinstance(event, AnswerStarted):
        return _answer_started(mode, event)
    if isinstance(event, Heard) and mode.question:
        return _add_to_question(mode, event.text, now, settings)
    return Step(mode)


def _talking(mode: Mode, event: Event, now: float, settings: Settings) -> Step:
    if isinstance(event, SpokeDone):
        return Step(replace(mode, replying=False, question="", last_activity=now))
    if isinstance(event, AnswerStarted):
        return _answer_started(mode, event)
    if isinstance(event, Heard) and mode.question:
        return _add_to_question(mode, event.text, now, settings)
    if isinstance(event, PersonLost):
        cut_off = (StopSpeaking(),) if mode.replying else ()
        return Step(_enter(mode, "parting", now), cut_off + (_farewell(mode, settings),))
    if isinstance(event, Heard) and not mode.replying:
        if mentions(event.text, settings.goodbye_words):
            return Step(_enter(mode, "parting", now), (Answer(event.text),))
        return Step(replace(mode, replying=True, question=event.text, last_activity=now,
                            language=language_of(event.text)),
                    (Answer(event.text),))
    if isinstance(event, Tick) and not mode.replying and now - mode.last_activity >= settings.silence_s:
        return Step(_enter(mode, "parting", now), (_farewell(mode, settings),))
    return Step(mode)


def _parting(mode: Mode, event: Event, now: float, settings: Settings) -> Step:
    if isinstance(event, SpokeDone):
        return Step(_enter(mode, "idle", now), (Forget(),))
    return Step(mode)


_HANDLERS = {
    "idle": _idle,
    "noticing": _noticing,
    "greeting": _greeting,
    "talking": _talking,
    "parting": _parting,
}
