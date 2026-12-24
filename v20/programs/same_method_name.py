"""A method of a class has the name of a method from a module, with the parameters in another order."""
from datetime import datetime, timezone


class Stamp:
    def __init__(self, hour):
        self.hour = hour

    def isoformat(self, timespec="auto", sep="T"):
        return f"{sep}{self.hour:02d} {timespec}"


def main():
    t = datetime(2024, 1, 2, 3, 4, tzinfo=timezone.utc)
    print(t.isoformat(timespec="minutes"), t.isoformat(sep=" "), t.isoformat(" ", timespec="hours"))
    print(Stamp(5).isoformat(timespec="minutes"), Stamp(6).isoformat(sep="-"), Stamp(7).isoformat("x", sep="+"))


main()
