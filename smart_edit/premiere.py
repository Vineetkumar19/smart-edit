"""Editable timeline: FCP7 XML (xmeml v5) for Premiere Pro / DaVinci Resolve, with clips from several files."""
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote
import math
import xml.etree.ElementTree as ET


def _add(parent, name, value=None, **attrs):
    element = ET.SubElement(parent, name, attrs)
    if value is not None:
        element.text = str(value)
    return element


def _rate(parent, fps):
    value = Fraction(fps)
    r = _add(parent, 'rate')
    _add(r, 'timebase', round(float(value)))
    _add(r, 'ntsc', 'TRUE' if value.denominator == 1001 else 'FALSE')


def _format(parent, width, height, fps):
    _rate(parent, fps)
    for tag, value in (('width', width), ('height', height), ('anamorphic', 'FALSE'),
                       ('pixelaspectratio', 'square'), ('fielddominance', 'none')):
        _add(parent, tag, value)


def _timecode(parent, fps):
    tc = _add(parent, 'timecode')
    _rate(tc, fps)
    for tag, value in (('string', '00:00:00:00'), ('frame', 0), ('displayformat', 'NDF')):
        _add(tc, tag, value)


def pathurl(path):
    return 'file://localhost/' + quote(Path(path).resolve().as_posix().lstrip('/'), safe='/:')


def export_xml(path, cuts, medias, canvas, labels=None):
    fps = medias[cuts[0].clip].fps
    width, height = canvas
    channels = max(medias[c.clip].channels for c in cuts)
    root = ET.Element('xmeml', version='5')
    seq = _add(root, 'sequence', id='sequence-1')
    _add(seq, 'name', Path(path).stem)
    _add(seq, 'duration', sum(c.duration for c in cuts))
    _rate(seq, fps)
    _timecode(seq, fps)
    med = _add(seq, 'media')
    video = _add(med, 'video')
    _format(_add(_add(video, 'format'), 'samplecharacteristics'), width, height, fps)
    video_track = _add(video, 'track')
    audio = _add(med, 'audio')
    _add(audio, 'numOutputChannels', channels)
    fmt = _add(_add(audio, 'format'), 'samplecharacteristics')
    _add(fmt, 'depth', 16)
    _add(fmt, 'samplerate', 48000)
    audio_tracks = [_add(audio, 'track') for _ in range(channels)]

    described, position = set(), 0
    for i, cut in enumerate(cuts, 1):
        m = medias[cut.clip]
        length = math.floor(m.duration * float(m.rate) + 1e-6)
        ids = [f'v-{i}'] + [f'a-{i}-{ch + 1}' for ch in range(m.channels)]
        targets = [('video', video_track)] + [('audio', t) for t in audio_tracks[:m.channels]]
        name = (labels[i - 1] if labels else Path(m.path).name)[:120]
        for slot, ((kind, track), clip_id) in enumerate(zip(targets, ids)):
            item = _add(track, 'clipitem', id=clip_id)
            _add(item, 'name', name)
            _add(item, 'enabled', 'TRUE')
            _add(item, 'duration', length)
            _rate(item, m.fps)
            for tag, value in (('start', position), ('end', position + cut.duration),
                               ('in', cut.start_frame), ('out', cut.end_frame)):
                _add(item, tag, value)
            if kind == 'video' and (m.width, m.height) != (width, height):
                effect = _add(_add(item, 'filter'), 'effect')
                for tag, value in (('name', 'Basic Motion'), ('effectid', 'basic'),
                                   ('effecttype', 'motion'), ('mediatype', 'video')):
                    _add(effect, tag, value)
                parameter = _add(effect, 'parameter')
                _add(parameter, 'parameterid', 'scale')
                _add(parameter, 'name', 'Scale')
                _add(parameter, 'value', f'{min(width / m.width, height / m.height) * 100:.4f}')
            file_node = _add(item, 'file', id=f'file-{cut.clip + 1}')
            if cut.clip not in described:
                described.add(cut.clip)
                _add(file_node, 'name', Path(m.path).name)
                _add(file_node, 'pathurl', pathurl(m.path))
                _rate(file_node, m.fps)
                _add(file_node, 'duration', length)
                _timecode(file_node, m.fps)
                file_media = _add(file_node, 'media')
                _format(_add(_add(file_media, 'video'), 'samplecharacteristics'), m.width, m.height, m.fps)
                file_audio = _add(file_media, 'audio')
                sc = _add(file_audio, 'samplecharacteristics')
                _add(sc, 'depth', 16)
                _add(sc, 'samplerate', m.sample_rate)
                _add(file_audio, 'channelcount', m.channels)
            if kind == 'audio':
                st = _add(item, 'sourcetrack')
                _add(st, 'mediatype', 'audio')
                _add(st, 'trackindex', slot)
            for link_slot, link_id in enumerate(ids):
                link = _add(item, 'link')
                _add(link, 'linkclipref', link_id)
                _add(link, 'mediatype', 'video' if link_slot == 0 else 'audio')
                _add(link, 'trackindex', 1 if link_slot == 0 else link_slot)
                _add(link, 'clipindex', i)
                if link_slot:
                    _add(link, 'groupindex', 1)
        position += cut.duration
    ET.indent(root, space='  ')
    data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    Path(path).write_bytes(data.replace(b'?>', b'?>\n<!DOCTYPE xmeml>', 1))
