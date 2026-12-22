from PySide6.QtGui import QWheelEvent

ANGLE_PER_NOTCH = 120


def wheel_notches(event: QWheelEvent) -> float:
    """Wheel movement in notches; fractional on smooth-scrolling devices."""
    delta = event.angleDelta()
    # Some platforms report a wheel turned with Shift held as horizontal scrolling.
    return (delta.y() or delta.x()) / ANGLE_PER_NOTCH
