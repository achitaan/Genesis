#!/usr/bin/env python3
"""Hospital emergency triage queue with a simulated clock.

Commands, one per line ('#' starts a comment):

    doctor NAME [SPECIALTY]
    arrive ID AGE COMPLAINT [hr=N] [sbp=N] [spo2=N] [temp=N] [pain=N]
    vitals ID key=value...      update measurements and re-triage
    escalate ID LEVEL           manual override (1 is most urgent)
    call DOCTOR                 take the most urgent suitable patient
    done DOCTOR [admit|home]    finish the current patient
    leave ID                    patient leaves without being seen
    wait MINUTES                advance the clock
    queue | status | report
"""

from __future__ import annotations

import enum
import shlex
import sys
from collections import Counter
from dataclasses import dataclass, field
from statistics import mean, median


class TriageError(Exception):
    """Raised for any invalid command."""


class Level(enum.IntEnum):
    RESUSCITATION = 1
    EMERGENT = 2
    URGENT = 3
    LESS_URGENT = 4
    NON_URGENT = 5

    @property
    def target_minutes(self) -> int:
        return {1: 0, 2: 10, 3: 30, 4: 60, 5: 120}[self.value]

    @property
    def label(self) -> str:
        return self.name.lower().replace("_", "-")


@dataclass(frozen=True)
class Rule:
    """A vital sign outside [low, high] raises urgency to the given level."""

    vital: str
    level: Level
    low: float = float("-inf")
    high: float = float("inf")

    def matches(self, vitals: dict[str, float]) -> bool:
        value = vitals.get(self.vital)
        return value is not None and not self.low <= value <= self.high


RULES = (
    Rule("spo2", Level.RESUSCITATION, low=85),
    Rule("spo2", Level.EMERGENT, low=92),
    Rule("hr", Level.RESUSCITATION, low=35, high=160),
    Rule("hr", Level.EMERGENT, low=50, high=130),
    Rule("sbp", Level.RESUSCITATION, low=70),
    Rule("sbp", Level.EMERGENT, low=90, high=200),
    Rule("temp", Level.EMERGENT, low=34.0, high=40.0),
    Rule("temp", Level.URGENT, low=35.5, high=38.5),
    Rule("pain", Level.URGENT, high=7),
    Rule("pain", Level.LESS_URGENT, high=3),
)

VITAL_LIMITS = {
    "hr": (0, 300), "sbp": (0, 300), "spo2": (0, 100),
    "temp": (25, 45), "pain": (0, 10),
}

COMPLAINTS = {
    "cardiac-arrest": (Level.RESUSCITATION, "cardiac"),
    "chest-pain": (Level.EMERGENT, "cardiac"),
    "stroke": (Level.EMERGENT, "neuro"),
    "head-injury": (Level.URGENT, "neuro"),
    "fracture": (Level.URGENT, "ortho"),
    "sprain": (Level.LESS_URGENT, "ortho"),
    "fever": (Level.LESS_URGENT, None),
    "rash": (Level.NON_URGENT, None),
    "cough": (Level.NON_URGENT, None),
}


class State(enum.Enum):
    WAITING = "waiting"
    IN_CARE = "in care"
    ADMITTED = "admitted"
    DISCHARGED = "discharged"
    LEFT = "left"


@dataclass
class Patient:
    ident: str
    age: int
    complaint: str
    arrived: int
    vitals: dict[str, float] = field(default_factory=dict)
    override: Level | None = None
    state: State = State.WAITING
    seen_at: int | None = None

    @property
    def level(self) -> Level:
        if self.override is not None:
            return self.override
        base = COMPLAINTS[self.complaint][0]
        level = min([base, *(r.level for r in RULES if r.matches(self.vitals))])
        frail = self.age < 2 or self.age >= 75
        if frail and level > Level.EMERGENT:
            level = Level(level - 1)
        return level

    @property
    def specialty(self) -> str | None:
        return COMPLAINTS[self.complaint][1]

    def waited(self, now: int) -> int:
        end = now if self.seen_at is None else self.seen_at
        return end - self.arrived

    def overdue(self, now: int) -> bool:
        return self.waited(now) > self.level.target_minutes

    def priority(self, now: int) -> tuple[int, int, int]:
        """Sort key: overdue patients are promoted by one level."""
        effective = self.level - 1 if self.overdue(now) else self.level
        return (max(effective, 1), self.level, self.arrived)


@dataclass
class Doctor:
    name: str
    specialty: str | None = None
    patient: Patient | None = None
    treated: int = 0

    def can_treat(self, patient: Patient) -> bool:
        """Specialists take their own field, general cases and any emergency."""
        if self.specialty is None or patient.specialty is None:
            return True
        return patient.specialty == self.specialty or patient.level <= Level.EMERGENT


def parse_number(text: str, what: str, low: float, high: float) -> float:
    try:
        value = float(text)
    except ValueError:
        raise TriageError(f"{what} must be a number, got {text!r}") from None
    if not low <= value <= high:
        raise TriageError(f"{what} {text} is outside {low}..{high}")
    return value


def parse_vitals(pairs: list[str]) -> dict[str, float]:
    vitals = {}
    for pair in pairs:
        name, separator, text = pair.partition("=")
        if not separator or name not in VITAL_LIMITS:
            raise TriageError(f"bad vital {pair!r}")
        vitals[name] = parse_number(text, name, *VITAL_LIMITS[name])
    return vitals


class Department:
    def __init__(self) -> None:
        self.now = 0
        self.patients: dict[str, Patient] = {}
        self.doctors: dict[str, Doctor] = {}

    def clock(self) -> str:
        hours, minutes = divmod(self.now, 60)
        return f"{hours:02d}:{minutes:02d}"

    def log(self, message: str) -> None:
        print(f"[{self.clock()}] {message}")

    def waiting(self) -> list[Patient]:
        waiting = [p for p in self.patients.values() if p.state is State.WAITING]
        return sorted(waiting, key=lambda p: p.priority(self.now))

    def patient(self, ident: str, state: State | None = None) -> Patient:
        patient = self.patients.get(ident)
        if patient is None:
            raise TriageError(f"unknown patient {ident}")
        if state is not None and patient.state is not state:
            raise TriageError(f"{ident} is {patient.state.value}, not {state.value}")
        return patient

    def doctor(self, name: str) -> Doctor:
        if name not in self.doctors:
            raise TriageError(f"unknown doctor {name}")
        return self.doctors[name]

    def add_doctor(self, args: list[str]) -> None:
        match args:
            case [name]:
                specialty = None
            case [name, specialty]:
                if specialty not in {s for _, s in COMPLAINTS.values() if s}:
                    raise TriageError(f"unknown specialty {specialty}")
            case _:
                raise TriageError("usage: doctor NAME [SPECIALTY]")
        if name in self.doctors:
            raise TriageError(f"doctor {name} is already on duty")
        self.doctors[name] = Doctor(name, specialty)
        self.log(f"Dr {name} on duty ({specialty or 'general'})")

    def arrive(self, args: list[str]) -> None:
        if len(args) < 3:
            raise TriageError("usage: arrive ID AGE COMPLAINT [vital=value...]")
        ident, age_text, complaint, *pairs = args
        if ident in self.patients:
            raise TriageError(f"duplicate patient id {ident}")
        if complaint not in COMPLAINTS:
            raise TriageError(f"unknown complaint {complaint}")
        age = int(parse_number(age_text, "age", 0, 120))
        patient = Patient(ident, age, complaint, self.now, parse_vitals(pairs))
        self.patients[ident] = patient
        self.log(f"{ident} arrived: {complaint}, level {patient.level:d} "
                 f"({patient.level.label})")
        if patient.level is Level.RESUSCITATION:
            self.log(f"ALERT: resuscitation team for {ident}")

    def update_vitals(self, args: list[str]) -> None:
        if len(args) < 2:
            raise TriageError("usage: vitals ID key=value...")
        patient = self.patient(args[0])
        if patient.state not in (State.WAITING, State.IN_CARE):
            raise TriageError(f"{patient.ident} has already gone")
        before = patient.level
        patient.vitals.update(parse_vitals(args[1:]))
        change = "unchanged" if patient.level == before else f"was {before:d}"
        self.log(f"{patient.ident} re-triaged: level {patient.level:d} ({change})")

    def escalate(self, args: list[str]) -> None:
        if len(args) != 2:
            raise TriageError("usage: escalate ID LEVEL")
        patient = self.patient(args[0], State.WAITING)
        patient.override = Level(int(parse_number(args[1], "level", 1, 5)))
        self.log(f"{patient.ident} set to level {patient.level:d} by staff")

    def call(self, args: list[str]) -> None:
        if len(args) != 1:
            raise TriageError("usage: call DOCTOR")
        doctor = self.doctor(args[0])
        if doctor.patient:
            raise TriageError(f"Dr {doctor.name} is busy with {doctor.patient.ident}")
        patient = next((p for p in self.waiting() if doctor.can_treat(p)), None)
        if patient is None:
            self.log(f"no suitable patient for Dr {doctor.name}")
            return
        patient.seen_at = self.now
        patient.state = State.IN_CARE
        doctor.patient = patient
        late = " LATE" if patient.overdue(self.now) else ""
        self.log(f"Dr {doctor.name} takes {patient.ident} "
                 f"after {patient.waited(self.now)} min{late}")

    def done(self, args: list[str]) -> None:
        if not 1 <= len(args) <= 2:
            raise TriageError("usage: done DOCTOR [admit|home]")
        doctor = self.doctor(args[0])
        outcome = args[1] if len(args) == 2 else "home"
        outcomes = {"admit": State.ADMITTED, "home": State.DISCHARGED}
        if outcome not in outcomes:
            raise TriageError(f"unknown outcome {outcome}")
        if doctor.patient is None:
            raise TriageError(f"Dr {doctor.name} has no patient")
        patient, doctor.patient = doctor.patient, None
        patient.state = outcomes[outcome]
        doctor.treated += 1
        self.log(f"{patient.ident} {patient.state.value}")

    def leave(self, args: list[str]) -> None:
        if len(args) != 1:
            raise TriageError("usage: leave ID")
        patient = self.patient(args[0], State.WAITING)
        patient.state = State.LEFT
        patient.seen_at = self.now
        self.log(f"{patient.ident} left without being seen")

    def advance(self, args: list[str]) -> None:
        if len(args) != 1 or not args[0].isdecimal():
            raise TriageError("usage: wait MINUTES")
        self.now += int(args[0])

    def show_queue(self, args: list[str]) -> None:
        waiting = self.waiting()
        self.log(f"queue ({len(waiting)} waiting)")
        for position, p in enumerate(waiting, start=1):
            flag = " OVERDUE" if p.overdue(self.now) else ""
            print(f"  {position}. {p.ident:<6} L{p.level:d} {p.complaint:<14}"
                  f"{p.waited(self.now):>4} min{flag}")

    def show_status(self, args: list[str]) -> None:
        self.log("staff")
        for doctor in self.doctors.values():
            current = doctor.patient.ident if doctor.patient else "free"
            print(f"  Dr {doctor.name:<8} {current:<8} treated {doctor.treated}")

    def report(self, args: list[str]) -> None:
        self.log("report")
        states = Counter(p.state for p in self.patients.values())
        for state in State:
            print(f"  {state.value:<11}{states[state]:>3}")
        for level in Level:
            waits = [p.waited(self.now) for p in self.patients.values()
                     if p.level is level and p.state is not State.LEFT]
            if not waits:
                continue
            within = sum(w <= level.target_minutes for w in waits)
            print(f"  L{level:d}: n={len(waits)} mean={mean(waits):.1f} "
                  f"median={median(waits):g} within target {within}/{len(waits)}")


def main() -> None:
    department = Department()
    handlers = {
        "doctor": department.add_doctor,
        "arrive": department.arrive,
        "vitals": department.update_vitals,
        "escalate": department.escalate,
        "call": department.call,
        "done": department.done,
        "leave": department.leave,
        "wait": department.advance,
        "queue": department.show_queue,
        "status": department.show_status,
        "report": department.report,
    }
    for number, line in enumerate(sys.stdin, start=1):
        try:
            words = shlex.split(line, comments=True)
            if not words:
                continue
            command, *args = words
            if command not in handlers:
                raise TriageError(f"unknown command {command}")
            handlers[command](args)
        except (TriageError, ValueError) as error:
            print(f"error on line {number}: {error}")


if __name__ == "__main__":
    main()
