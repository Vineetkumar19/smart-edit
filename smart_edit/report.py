"""Offline HTML report: the edit, and every decision (kept / retake / filler / off-script) so you can trust it."""
from html import escape

STYLE = '''body{font:16px/1.5 system-ui,sans-serif;background:#111315;color:#eceae4;max-width:1000px;margin:36px auto;padding:0 20px}
h1{font-size:30px;margin:.2em 0}.tag{color:#ff7a3d;letter-spacing:.18em;font-size:12px;font-weight:700}
.card{background:#1b1e21;border:1px solid #2a2e33;padding:22px;border-radius:14px;margin:18px 0}
video{width:100%;max-height:620px;background:#000;border-radius:8px}a{color:#ff9a66}
td,th{padding:8px;text-align:left;border-bottom:1px solid #2a2e33;vertical-align:top}table{width:100%;border-collapse:collapse}
.muted{color:#9aa0a6}.stats{font-size:22px;font-weight:650}summary{cursor:pointer;font-weight:600}
.warn{color:#ffb86b}footer{color:#6f757b;font-size:13px;margin:30px 0}'''


def _table(rows, columns):
    if not rows:
        return '<p class="muted">None.</p>'
    head = ''.join(f'<th>{escape(title)}</th>' for title, _ in columns)
    body = ''.join('<tr>' + ''.join(f'<td>{escape(str(r.get(k, "")))}</td>' for _, k in columns) + '</tr>' for r in rows)
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>'


def write_report(folder, r):
    player = ('<video controls preload="metadata" src="edited.mp4"></video>' if r['mp4_created']
              else '<p>MP4 was skipped. Import <b>timeline.xml</b> into Premiere Pro or DaVinci Resolve.</p>')
    missing = ''
    loud = r.get('loudness') or {}
    if loud.get('applied'):
        volume = (f'<p class="muted">Volume: voice measured {loud["measured_lufs"]} LUFS, adjusted {loud["gain_db"]:+.1f} dB '
                  f'towards {loud["target"]:.0f} LUFS (Reels/Shorts level). The timeline.xml keeps the original volume.</p>')
    elif loud.get('measured_lufs') is not None:
        volume = f'<p class="muted">Volume: voice already at {loud["measured_lufs"]} LUFS, no change needed.</p>'
    else:
        volume = ''
    if r['missing_script_lines']:
        items = ''.join(f'<li>{escape(s)}</li>' for s in r['missing_script_lines'])
        missing = f'<div class="card warn"><h2>Script lines not found in your clips</h2><ul>{items}</ul></div>'
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Edit</title><style>{STYLE}</style><body>
<p class="tag">SMART EDIT / SCRIPT ORDER - LAST TAKE - NO FILLERS</p><h1>Your edit</h1>
<div class="stats">{len(r["clips"])} clips &nbsp;/&nbsp; {r["original_seconds"]:.1f}s recorded &nbsp;/&nbsp; {r["edited_seconds"]:.1f}s edit</div>
<div class="card">{player}<p><a href="timeline.xml" download>Editable timeline (Premiere / Resolve XML)</a> &nbsp; <a href="report.json">All details</a></p>
{volume}<p class="muted">Watch it once before posting. Anything wrong? Fix it in the timeline, or change the script and run again (it re-uses the saved transcription, so it is fast).</p></div>
{missing}
<div class="card"><h2>Kept, in final order ({len(r["kept"])})</h2>{_table(r["kept"], [("Clip", "clip"), ("At", "start"), ("Line", "text"), ("Match %", "match"), ("Note", "note")])}</div>
<div class="card"><details><summary>Retakes removed ({len(r["retakes_removed"])}) - the last take was kept</summary>{_table(r["retakes_removed"], [("Clip", "clip"), ("At", "start"), ("Earlier take", "text"), ("Why", "reason")])}</details></div>
<div class="card"><details><summary>Filler / stutter words removed ({len(r["fillers_removed"])})</summary>{_table(r["fillers_removed"], [("Clip", "clip"), ("At", "time"), ("Word", "word"), ("Type", "kind")])}</details></div>
<div class="card"><details><summary>Not in the script, left out ({len(r["off_script"])})</summary>{_table(r["off_script"], [("Clip", "clip"), ("At", "start"), ("Heard", "text"), ("Why", "reason")])}</details></div>
<footer>Made with Smart Edit - free and open source.</footer></body></html>'''
    (folder / 'report.html').write_text(html, encoding='utf-8')
