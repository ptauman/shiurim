"""Steps. Each module performs one kind of step and exposes run(context) -> receipt (a short text for the log).

convert.py                  produce the audio and video files (the work itself is in app/media)
simulate.py                 simulation mode: nothing is sent
common.py                   what every step uses: Context, and the ways a step can end

The other steps have two ways each, chosen by [delivery] in settings.toml (see WAYS below):

playwright/whatsapp.py      send to WhatsApp groups                    } fixed browser scripts,
playwright/kolhalashon.py   edit or upload on Kol HaLashon             } in the publishing Chrome
playwright/youtube.py       find an existing copy or upload (Studio)   }
playwright/drive.py         upload to Google Drive                     }
playwright/email.py         result email, in Gmail                     }
playwright/kolhalashon_link.py   the public link of an uploaded lesson, once the site shows it
codex/agent.py              Codex performs a WhatsApp or Kol HaLashon step
youtube.py, drive.py, email.py    the same through the Google APIs (email.py also writes the email's text)
"""

import importlib

from app.settings import SETTINGS, simulation

# action -> {the value of delivery.<action> in settings.toml: the module that performs it}
WAYS = {
    'whatsapp': {'playwright': 'playwright.whatsapp', 'codex': 'codex.agent'},
    'kolhalashon': {'playwright': 'playwright.kolhalashon', 'codex': 'codex.agent'},
    'youtube': {'playwright': 'playwright.youtube', 'api': 'youtube'},
    'drive': {'playwright': 'playwright.drive', 'api': 'drive'},
    'email': {'playwright': 'playwright.email', 'api': 'email'},
}


def handler_for(action, ignore_simulation=False):
    """The run(context) function that performs a step of this action."""
    if action == 'convert':
        module = 'convert'
    elif simulation() and not ignore_simulation:
        module = 'simulate'
    elif action == 'kolhalashon_link':
        module = 'playwright.kolhalashon_link'
    else:
        way = SETTINGS['delivery'][action]
        if way not in WAYS[action]:
            raise ValueError(f'settings.toml: delivery.{action} צריך להיות ' + ' או '.join(WAYS[action]))
        module = WAYS[action][way]
    return importlib.import_module(f'app.steps.{module}').run
