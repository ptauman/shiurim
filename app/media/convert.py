"""Converts the source into the distribution files in one read of the source. The source is never changed.

Outputs are named by role (audio.mp3, whatsapp.mp4, ...), not by lesson title, so renaming a lesson
never requires a new conversion. An output that already exists in the folder is not produced again."""

import json
import math
import os
import shutil
import subprocess as sp
import sys
import threading
from pathlib import Path

from app import paths
from app.files import move_when_free
from app.settings import SETTINGS

LOW_PRIORITY = getattr(sp, 'BELOW_NORMAL_PRIORITY_CLASS', 0) | getattr(sp, 'CREATE_NO_WINDOW', 0)
MAX_VIDEO_RATE = 12_000_000
MIN_VIDEO_RATE = 100_000
CHIP_HD_RATE = 2_500_000


class MediaError(Exception):
    pass


def tool(name):
    executable = paths.FFMPEG_DIR / (name + ('.exe' if os.name == 'nt' else ''))
    if executable.is_file():
        return str(executable)
    found = shutil.which(name)
    if not found:
        raise MediaError(f'{name} לא נמצא. יש להעתיק אותו לתיקייה tools\\ffmpeg.')
    return found


def probe(path):
    data = json.loads(sp.check_output(
        [tool('ffprobe'), '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)],
        creationflags=LOW_PRIORITY))
    streams = [s for s in data['streams'] if not s.get('disposition', {}).get('attached_pic')]
    video = next((s for s in streams if s['codec_type'] == 'video'), None)
    audio = next((s for s in streams if s['codec_type'] == 'audio'), None)
    info = dict(size=Path(path).stat().st_size, seconds=float(data['format'].get('duration') or 0),
                video=bool(video), audio=bool(audio))
    if video:
        top, _, bottom = video.get('avg_frame_rate', '0/1').partition('/')
        info.update(codec=video['codec_name'], width=video['width'], height=video['height'],
                    fps=float(top) / float(bottom) if float(bottom or 0) else 0.0,
                    interlaced=video.get('field_order', 'progressive') not in ('progressive', 'unknown'),
                    rotated=False)
        # A phone stores an upright video lying on its side, with a note to turn it when playing.
        rotation = next((int(data['rotation']) for data in video.get('side_data_list', []) if 'rotation' in data), 0)
        if rotation % 360:
            info['rotated'] = True
            if rotation % 180:
                info['width'], info['height'] = info['height'], info['width']
    if audio:
        info.update(audio_codec=audio['codec_name'])
    return info


def fit(width, height, max_width, max_height):
    """The largest even size inside the limits, never enlarged."""
    ratio = min(1, max_width / width, max_height / height)
    return max(2, round(width * ratio / 2) * 2), max(2, round(height * ratio / 2) * 2)


def decoders(info, width, height):
    """Ways to read and shrink the source, fastest first: FFmpeg input options and a filter chain.
    "chip" leaves the pictures in the graphics chip; the others end with ordinary frames in memory."""
    if info['interlaced']:
        return {'cpu': ([], f'bwdif=mode=send_frame,scale={width}:{height}:flags=lanczos,format=yuv420p')}
    sharpen = ':detail=20' if (width, height) != (info['width'], info['height']) else ''
    known = {
        # Intel decodes, shrinks and encodes the large version. A 4K picture never passes through the memory, which is
        # the slow part. It works only through DirectX 9: with 11 the chip cannot create the smaller pictures.
        'chip': (['-init_hw_device', 'qsv=chip,child_device_type=dxva2', '-hwaccel_device', 'chip',
                  '-filter_hw_device', 'chip', '-hwaccel', 'qsv', '-hwaccel_output_format', 'qsv'],
                 f'vpp_qsv=w={width}:h={height}:format=nv12{sharpen}'),
        # Intel decodes, the processor shrinks: sharper than vpp_qsv.
        'qsv_sharp': (['-hwaccel', 'qsv', '-hwaccel_output_format', 'qsv'],
                      f'hwdownload,format=nv12,scale={width}:{height}:flags=bicubic,format=yuv420p'),
        'qsv': (['-hwaccel', 'qsv', '-hwaccel_output_format', 'qsv'],
                f'vpp_qsv=w={width}:h={height}:format=nv12,hwdownload,format=nv12'),
        'd3d11va': (['-hwaccel', 'd3d11va'], f'scale={width}:{height}:flags=bicubic,format=yuv420p'),
        'cpu': ([], f'scale={width}:{height}:flags=bicubic,format=yuv420p'),
    }
    chosen = {name: known[name] for name in SETTINGS['media']['decoders'] if name in known}
    if info['rotated']:                     # FFmpeg turns the picture by itself only with these two
        chosen = {name: route for name, route in chosen.items() if name in ('d3d11va', 'cpu')}
    chosen.setdefault('cpu', known['cpu'])
    return chosen


def decoder_works(source, name, hardware, chain, scratch):
    """Encode one real second through this decoder and check that a picture came out.
    (Decoding to "null" is not enough: some hardware decoders pass that and then drop the video.)"""
    sample = Path(scratch) / 'decoder-test.mp4'
    command = [tool('ffmpeg'), '-hide_banner', '-nostdin', '-v', 'error', '-y', *hardware, '-i', str(source),
               '-t', '1', '-filter_complex', f'[0:V:0]{chain},split=1[v]', '-map', '[v]',
               *(['-c:v', 'h264_qsv'] if name == 'chip' else ['-c:v', 'libx264', '-preset', 'ultrafast']), str(sample)]
    try:
        if sp.run(command, capture_output=True, timeout=90, creationflags=LOW_PRIORITY).returncode:
            return False
        return probe(sample)['video']
    except (sp.TimeoutExpired, sp.CalledProcessError, ValueError, KeyError):
        return False
    finally:
        sample.unlink(missing_ok=True)


def run_ffmpeg(arguments, seconds, report, label):
    command = [tool('ffmpeg'), '-hide_banner', '-nostdin', '-v', 'error', '-nostats', '-y',
               '-progress', 'pipe:1', *map(str, arguments)]
    with sp.Popen(command, stdout=sp.PIPE, stderr=sp.PIPE, text=True, encoding='utf-8', errors='replace',
                  creationflags=LOW_PRIORITY) as process:
        errors = []
        reader = threading.Thread(target=lambda: errors.extend(process.stderr), daemon=True)
        reader.start()
        shown = -1
        for line in process.stdout:
            field, _, value = line.strip().partition('=')
            if field == 'out_time_us' and value.isdecimal() and seconds:
                percent = min(99, int(int(value) / (seconds * 10_000)))
                if percent > shown:
                    shown = percent
                    report(percent, label)
        code = process.wait()
        reader.join(5)
    if code:
        raise MediaError(f'{label} נכשלה: ' + ' '.join(''.join(errors).split())[-600:])


def video_rate(target_bytes, seconds, audio_kbps):
    rate = int(target_bytes * 8 / seconds * .985 - audio_kbps * 1000)
    if rate < MIN_VIDEO_RATE:
        raise MediaError('השיעור ארוך מדי לגודל הקובץ הנדרש.')
    return min(rate, MAX_VIDEO_RATE)


def mp3_options(seconds):
    """Constant bitrate chosen from the length, so the file stays under the WhatsApp limit."""
    budget_kbps = SETTINGS['media']['mp3_max_bytes'] * 8 * .98 / seconds / 1000
    rate = next((rate for rate in (64, 56, 48, 40, 32, 24, 16, 8) if rate <= budget_kbps), None)
    if rate is None:
        raise MediaError('השיעור ארוך מדי לקובץ שמע בגודל המותר.')
    sample_rate = '44100' if rate >= 32 else '24000'
    return ['-map', '0:a:0', '-vn', '-ac', '1', '-ar', sample_rate, '-c:a', 'libmp3lame', '-b:a', f'{rate}k']


def average_bitrate(rate):
    return ['-c:v', 'libx264', '-preset', 'medium', '-profile:v', 'high', '-b:v', rate,
            '-maxrate', rate * 3, '-bufsize', rate * 6, '-g', '250']


def chip_bitrate(rate):
    # extbrc: without it the file came out 21% smaller than asked, and the whole lesson was encoded a second time.
    return ['-c:v', 'h264_qsv', '-preset', 'medium', '-profile:v', 'high', '-b:v', rate,
            '-maxrate', rate * 3, '-bufsize', rate * 6, '-g', '250', '-extbrc', '1']


def check_end_exists(source, seconds):
    """A file that was cut off while copying still states its full length. Find out now, not after the conversion."""
    if seconds < 60:
        return
    # "+#5" = stop after 5 packets. Without an explicit end FFprobe sometimes returns nothing for a good file.
    found = sp.run([tool('ffprobe'), '-v', 'error', '-read_intervals', f'{seconds - 10:.0f}%+#5', '-show_entries',
                    'packet=pts_time', '-of', 'csv=p=0', str(source)], capture_output=True, creationflags=LOW_PRIORITY)
    if found.returncode == 0 and not found.stdout.strip():
        raise MediaError('הסרטון קטוע: הסוף שלו חסר. צריך להעתיק אותו שוב מהמצלמה.')


def verify(path, has_video, seconds):
    info = probe(path)
    if (info['video'], info['audio']) != (has_video, True):
        raise MediaError(f'{path.name}: חסר ערוץ שמע או וידאו')
    if not math.isclose(info['seconds'], seconds, abs_tol=1.5):
        raise MediaError(f'{path.name}: אורך {info["seconds"]:.0f} שניות במקום {seconds:.0f}')
    # The end of the file must decode too, not only its header.
    tail = sp.run([tool('ffmpeg'), '-v', 'error', '-xerror', '-sseof', '-8', '-i', str(path), '-f', 'null', '-'],
                  capture_output=True, creationflags=LOW_PRIORITY)
    if tail.returncode:
        raise MediaError(f'{path.name}: סוף הקובץ פגום')


def convert(source, folder, outputs, report):
    """Create the missing outputs in the lesson folder. Returns details for the lesson record."""
    source, folder = Path(source), Path(folder)
    report(None, 'בודק את קובץ המקור')
    try:
        info = probe(source)
    except (sp.CalledProcessError, ValueError, KeyError) as error:
        raise MediaError('הקובץ פגום או שאינו סרטון. כדאי לנסות לפתוח אותו בנגן, ולהעתיק אותו שוב מהמצלמה.') from error
    if not (info['video'] and info['audio'] and info['seconds'] > 0):
        raise MediaError('קובץ המקור צריך להכיל וידאו וגם שמע.')
    seconds = info['seconds']
    check_end_exists(source, seconds)
    targets = {name: folder / paths.LESSON_FILES[name] for name in outputs}
    missing = [name for name in outputs if not targets[name].is_file()]

    warnings = []
    if missing:
        scratch = folder / paths.CONVERT_SCRATCH
        shutil.rmtree(scratch, ignore_errors=True)
        scratch.mkdir()
        try:
            fresh = {name: scratch / paths.LESSON_FILES[name] for name in missing}
            warnings = encode(source, info, fresh, report, scratch)
            report(None, 'בודק את הקבצים שנוצרו')
            for name, path in fresh.items():
                verify(path, name != 'audio', seconds)
            for name, path in fresh.items():
                move_when_free(path, targets[name])
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    report(100, 'הקבצים מוכנים')
    return dict(seconds=round(seconds, 2), warnings=warnings,
                files={name: targets[name].stat().st_size for name in outputs})


def encode(source, info, fresh, report, scratch):
    cfg = SETTINGS['media']
    seconds = info['seconds']
    width, height = fit(info['width'], info['height'], 1920, 1080)
    small = fit(info['width'], info['height'], 1280, 720)
    small_chain = (f'scale={small[0]}:{small[1]}:flags=bicubic' + (',fps=25' if info['fps'] > 31 else '')
                   + ',format=yuv420p')

    # A source already in H.264/AAC can be copied as-is when it fits.
    compatible = info['codec'] == 'h264' and info['audio_codec'] == 'aac'
    copied = set()
    if compatible and info['size'] <= cfg['whatsapp_max_bytes']:
        copied.add('whatsapp')
    if compatible and info['size'] < cfg['camera_threshold_bytes'] and info['width'] <= 1920 and info['height'] <= 1080:
        copied.add('hd')
    copied &= set(fresh)
    pictures = [name for name in fresh if name != 'audio' and name not in copied]
    whatsapp_rate = video_rate(cfg['whatsapp_target_bytes'], seconds, 64) if 'whatsapp' in pictures else 0
    drive_rate = video_rate(cfg['drive_target_bytes'], seconds, 128) if 'drive' in pictures else 0
    # Kol HaLashon refuses larger files, so a very long lesson gets a lower rate.
    hd_limit = video_rate(SETTINGS['kolhalashon']['upload_limit_bytes'] * .93, seconds, 128) if 'hd' in pictures else 0

    def command(name, hardware, chain):
        chip = name == 'chip'
        arguments = [*hardware, '-i', source]
        if pictures:
            graph = f'[0:V:0]{chain},split={len(pictures)}' + ''.join(f'[s_{n}]' for n in pictures)
            for name in pictures:
                if name == 'whatsapp':      # always encoded by the processor: at this low rate the chip looks bad
                    graph += f';[s_{name}]{"hwdownload,format=nv12," if chip else ""}{small_chain}[{name}]'
                else:
                    graph += f';[s_{name}]{"null" if chip else "format=yuv420p"}[{name}]'
            arguments += ['-filter_complex', graph]
        for name in fresh:
            if name in copied:
                arguments += ['-map', '0:V:0', '-map', '0:a:0', '-c', 'copy', '-movflags', '+faststart']
            elif name == 'audio':
                arguments += mp3_options(seconds)
            else:
                arguments += ['-map', f'[{name}]', '-map', '0:a:0']
                if name == 'whatsapp':
                    arguments += [*average_bitrate(whatsapp_rate), '-ac', '1', '-c:a', 'aac', '-b:a', '64k']
                elif name == 'drive':
                    arguments += [*(chip_bitrate if chip else average_bitrate)(drive_rate), '-c:a', 'aac', '-b:a', '128k']
                elif chip:
                    arguments += [*chip_bitrate(min(CHIP_HD_RATE, hd_limit)), '-c:a', 'aac', '-b:a', '128k']
                else:
                    arguments += ['-c:v', 'libx264', '-preset', 'medium', '-profile:v', 'high', '-crf', cfg['hd_crf'],
                                  '-maxrate', min(6_000_000, hd_limit), '-bufsize', '12M', '-g', '250',
                                  '-c:a', 'aac', '-b:a', '128k']
                arguments += ['-movflags', '+faststart']
            arguments += ['-map_metadata', '-1', fresh[name]]
        return arguments

    failure = None
    routes = decoders(info, width, height) if pictures else {'copy': ([], '')}
    for name, (hardware, chain) in routes.items():
        if name not in ('copy', 'cpu') and not decoder_works(source, name, hardware, chain, scratch):
            continue
        try:
            run_ffmpeg(command(name, hardware, chain), seconds, report, 'המרה')
            # A hardware decoder can pass the 10-frame test and still drop the picture without an error code.
            if any(not probe(fresh[picture])['video'] for picture in pictures):
                raise MediaError(f'המפענח {name} לא הפיק וידאו')
            break
        except MediaError as error:
            failure = error
            print(f'decoder {name} failed: {error}', flush=True, file=sys.stderr)
    else:
        raise failure or MediaError('לא ניתן לקרוא את קובץ המקור.')

    warnings = []
    if 'whatsapp' in pictures:
        proxy = fresh.get('hd') or fresh.get('drive') or fresh['whatsapp']
        warnings += correct_size(fresh['whatsapp'], proxy, [], small_chain, average_bitrate, whatsapp_rate,
                                 cfg['whatsapp_min_bytes'], cfg['whatsapp_target_bytes'], cfg['whatsapp_max_bytes'],
                                 ['-ac', '1', '-c:a', 'aac', '-b:a', '64k'], seconds, report, 'וואטסאפ')
    if 'drive' in pictures:
        bitrate = chip_bitrate if name == 'chip' else average_bitrate          # the route that worked above
        warnings += correct_size(fresh['drive'], source, hardware, chain, bitrate, drive_rate, cfg['drive_min_bytes'],
                                 cfg['drive_target_bytes'], cfg['drive_max_bytes'], ['-c:a', 'aac', '-b:a', '128k'],
                                 seconds, report, 'דרייב')
    return warnings


def correct_size(target, proxy, hardware, chain, bitrate, rate, low, goal, high, audio, seconds, report, label):
    """Encode again from a quicker input when the size missed its range. At most two tries."""
    for _ in range(2):
        size = target.stat().st_size
        if low <= size <= high or (size < low and rate >= MAX_VIDEO_RATE):
            break
        rate = min(MAX_VIDEO_RATE, max(MIN_VIDEO_RATE, int(rate * goal / size)))
        fixed = target.with_name('fixed-' + target.name)
        input_file = proxy if proxy != target else target.with_name('before-fix-' + target.name)
        if proxy == target:
            move_when_free(target, input_file)
        run_ffmpeg([*hardware, '-i', input_file, '-map', '0:V:0', '-map', '0:a:0', '-vf', chain, *bitrate(rate),
                    *audio, '-movflags', '+faststart', '-map_metadata', '-1', fixed], seconds, report, f'תיקון גודל ({label})')
        move_when_free(fixed, target)
        if input_file != proxy:
            input_file.unlink(missing_ok=True)
    size = target.stat().st_size
    if size > high:
        raise MediaError(f'קובץ ה{label} יצא {size / 1e6:.0f} מ״ב, מעל המותר ({high / 1e6:.0f}).')
    if size < low:
        return [f'קובץ ה{label} יצא {size / 1e6:.0f} מ״ב, קטן מהרגיל (שיעור קצר או סטטי מאוד).']
    return []
