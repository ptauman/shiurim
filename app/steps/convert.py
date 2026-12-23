"""Conversion step: runs app/media/convert.py under the CPU cap."""

from app.media.convert import MediaError, convert
from app.media.cpu_limit import limit_cpu
from app.settings import SETTINGS
from app.steps.common import StepFailed


def run(context):
    source = context.file('source')
    try:
        with limit_cpu(SETTINGS['media']['cpu_limit_percent']):
            result = convert(source, context.folder, context.params['outputs'], context.report)
    except MediaError as error:
        raise StepFailed(str(error)) from error
    minutes, seconds = divmod(round(result['seconds']), 60)
    sizes = ', '.join(f'{name} {size / 1e6:.0f} מ״ב' for name, size in result['files'].items())
    receipt = f'אורך {minutes}:{seconds:02d} · {sizes}'
    if result['warnings']:
        receipt += ' · ' + ' '.join(result['warnings'])
    return receipt, dict(seconds=result['seconds'], files=result['files'])
