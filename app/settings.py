"""Loads settings.toml and settings.private.toml into one. Use SETTINGS[section][key] everywhere."""

import sys
import tomllib

from app.paths import PRIVATE_SETTINGS_FILE, SETTINGS_FILE


def load():
    if not PRIVATE_SETTINGS_FILE.is_file():
        sys.exit('חסר הקובץ settings.private.toml. יש להעתיק את settings.private.example.toml לשם הזה ולמלא את הפרטים.')
    settings = tomllib.loads(SETTINGS_FILE.read_text(encoding='utf-8'))
    for section, values in tomllib.loads(PRIVATE_SETTINGS_FILE.read_text(encoding='utf-8')).items():
        settings.setdefault(section, {}).update(values)
    return settings


SETTINGS = load()


def simulation():
    return bool(SETTINGS['simulation']['enabled'])
