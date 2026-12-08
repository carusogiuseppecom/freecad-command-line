import math

import FreeCAD as App

from .drawing import TOLERANCE, number


_SETTINGS = App.ParamGet("User parameter:BaseApp/Preferences/Mod/FreeCADCommandLine")
_KEY = "LastFilletRadius"


def last_radius():
    radius = _SETTINGS.GetFloat(_KEY, 1.0)
    return radius if math.isfinite(radius) and radius > TOLERANCE else 1.0


def prompt(command):
    return f"{command} · Raggio in mm · Invio per usare {last_radius():.12g} mm"


def read(text):
    return number(text.replace(",", ".")) if text else last_radius()


def remember(radius):
    _SETTINGS.SetFloat(_KEY, radius)
