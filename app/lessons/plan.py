"""Routing rules: which steps a lesson needs, by kind, language and source size.

This is the only place that holds the business rules of "what goes where"."""

import re
from pathlib import PurePath

from app.lessons.naming import DAILY_KINDS, KINDS, archive_name, title_with_language
from app.settings import SETTINGS


def is_camera(lesson):
    """A heavy camera recording, by size only. Saved in the archive and gets extra versions."""
    return lesson['source_bytes'] >= SETTINGS['media']['camera_threshold_bytes']


def is_daily(lesson):
    return lesson['kind'] in DAILY_KINDS


def source_extension(lesson):
    return PurePath(lesson['original_name']).suffix.lower()


def media_needed(lesson):
    """Which files the conversion must produce."""
    needed = ['audio', 'whatsapp']
    if is_daily(lesson) and is_camera(lesson):
        needed.append('drive')            # a 400–500 MB version for the daily lessons folder
    if not is_daily(lesson) and (is_camera(lesson) or kolhalashon_needs_hd(lesson)):
        needed.append('hd')
    return needed


def kolhalashon_mode(lesson):
    if is_daily(lesson) or (lesson['kind'] == 'sfat' and lesson['language'] == 'yi'):
        return 'edit'      # the lesson is already on the site; only its name and categories change
    return 'upload'


KOLHALASHON_FOLDERS = {               # settings.toml [kolhalashon] keys
    ('edit', 'daf'): 'daf_path',
    ('edit', 'chumash'): 'chumash_path',
    ('edit', 'sfat'): 'sfat_yiddish_path',
    ('upload', 'sfat'): 'sfat_hebrew_upload_path',
}


def kolhalashon_folder(lesson):
    """The folder path in Kol HaLashon's explorer for this lesson, as a list of folder names.

    "other" lessons: the language folder, then the path chosen in the form (lesson['kolhalashon_folder']).
    """
    if lesson['kind'] == 'other':
        root = SETTINGS['kolhalashon']['language_folders'][lesson['language']]
        return [root, *(split_folder_path(lesson.get('kolhalashon_folder', '')) or default_other_folder(lesson['language']))]
    return SETTINGS['kolhalashon'][KOLHALASHON_FOLDERS[(kolhalashon_mode(lesson), lesson['kind'])]]


def default_other_folder(language):
    return SETTINGS['kolhalashon']['other_default_folders'][language]


def split_folder_path(text):
    """'דרשות › מעניינא דיומא' (also with > or /) -> ['דרשות', 'מעניינא דיומא']"""
    return [name.strip() for name in re.split(r'[›>/\\]', text or '') if name.strip()]


def kolhalashon_needs_hd(lesson):
    return (kolhalashon_mode(lesson) == 'upload'
            and lesson['source_bytes'] > SETTINGS['kolhalashon']['upload_limit_bytes'])


def whatsapp_groups(lesson):
    groups = SETTINGS['whatsapp']
    if lesson['kind'] == 'daf':
        result = [('daf', groups['daf_group'])]
    else:
        result = [('main', groups['main_group'])]
    if lesson['kind'] == 'sfat' and lesson['language'] == 'he':
        result.append(('sfat', groups['sfat_hebrew_group']))
    return result


def drive_lesson_folder(lesson):
    template = SETTINGS['drive'][lesson['kind'] + '_folder']
    return template.format(tract=lesson['tractate'], tractate=lesson['tractate'])


def build(lesson):
    """The ordered list of steps. Every step: key, label, action, params."""
    title, drive_title = lesson['title'], title_with_language(lesson)
    extension = source_extension(lesson)
    drive = SETTINGS['drive']
    # Order matters: the delivery lane takes a lesson's steps in this order, so the quick WhatsApp
    # messages go out first, the uploads (Drive, YouTube, Kol HaLashon) come after them, and the source
    # for the archive, which takes the longest and nobody waits for, comes last.
    steps = [dict(key='convert', label='הכנת קובצי שמע ווידאו', action='convert',
                  params=dict(outputs=media_needed(lesson)))]

    for role, group in whatsapp_groups(lesson):
        steps.append(dict(key=f'whatsapp_{role}_audio', label=f'וואטסאפ · שמע לקבוצת {group}',
                          action='whatsapp', params=dict(group=group, file='audio', caption='')))
        steps.append(dict(key=f'whatsapp_{role}_video', label=f'וואטסאפ · וידאו לקבוצת {group}',
                          action='whatsapp', params=dict(group=group, file='whatsapp', caption=title)))

    if is_daily(lesson):
        file = 'drive' if is_camera(lesson) else 'source'
        steps.append(dict(key='drive_lesson', label=f'Drive · שמירה בתיקיית {KINDS[lesson["kind"]]}',
                          action='drive',
                          params=dict(file=file, name=drive_title + ('.mp4' if file == 'drive' else extension),
                                      folder_id=drive['lessons_folder_id'], path=drive_lesson_folder(lesson))))
    elif is_camera(lesson):
        steps.append(dict(key='drive_lesson', label='Drive · שמירת גרסת HD', action='drive',
                          params=dict(file='hd', name=drive_title + '.mp4',
                                      folder_id=drive['lessons_folder_id'], path=drive_lesson_folder(lesson))))

    if lesson['kind'] in ('sfat', 'other'):
        steps.append(dict(key='youtube', label='YouTube · איתור עותק קיים או העלאה', action='youtube',
                          params=dict(file='source')))

    mode = kolhalashon_mode(lesson)
    steps.append(dict(key='kolhalashon', action='kolhalashon',
                      label=('קול הלשון · עדכון שם וקטגוריות' if mode == 'edit' else
                             'קול הלשון · העלאה ל' + ' › '.join(kolhalashon_folder(lesson)[1:])),
                      params=dict(mode=mode, file='hd' if kolhalashon_needs_hd(lesson) else 'source')))
    if mode == 'upload':        # an edited record has its public link already
        steps.append(dict(key='kolhalashon_link', label='קול הלשון · קישור לשיעור באתר', action='kolhalashon_link', params={}))
    if is_camera(lesson):
        steps.append(dict(key='drive_archive', label='Drive · שמירת המקור בארכיון', action='drive',
                          params=dict(file='source', name=archive_name(drive_title, extension),
                                      folder_id=drive['archive_folder_id'], path='')))
    steps.append(dict(key='email', label='מייל עם תוצאת ההפצה', action='email', params={}))
    return steps


# Steps that send nothing by themselves.
HELPERS = {'convert', 'email', 'kolhalashon_link'}


def same_delivery(key):
    """The same delivery in another kind of lesson: only the WhatsApp group in the key is different."""
    return re.sub(r'^whatsapp_[a-z]+_', 'whatsapp_', key)


def find(lesson, key):
    return next((step for step in build(lesson) if step['key'] == key), None)


# What happens to a step that was cut off in the middle (server closed, or the lesson was cancelled).
# Steps that check the destination before acting can simply start again. Browser steps cannot know
# whether the message (WhatsApp, email) or the edit went through, so a person has to look.
SAFE_TO_RESTART = {'convert', 'drive', 'youtube', 'kolhalashon_link'}
