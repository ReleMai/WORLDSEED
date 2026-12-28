"""Player-written field records. Observation is owned by discovery, never the UI."""
from dataclasses import dataclass, field

MAX_SIGHTINGS = 256
MAX_NOTES = 96
MAX_BOOKMARKS = 96
MAX_TEXT = 4096
MAX_WRITTEN = 480


def _point(value):
    return (isinstance(value, list) and len(value) == 2
            and all(type(v) is int and abs(v) < 2**53 for v in value))


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit and '\x00' not in value


@dataclass
class FieldJournal:
    sightings: dict = field(default_factory=dict)
    bookmarks: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    serial: int = 0

    def sight(self, animal, minute):
        """A copied species and point, with no link to a live creature on read."""
        self.sightings[animal.uid] = [animal.species_id, animal.x, animal.y, minute]
        if len(self.sightings) > MAX_SIGHTINGS:
            oldest = min(self.sightings, key=lambda k: (self.sightings[k][3], k))
            del self.sightings[oldest]

    def toggle(self, key):
        if key in self.bookmarks:
            self.bookmarks.remove(key)
            return 'Bookmark removed'
        if len(self.bookmarks) >= MAX_BOOKMARKS:
            return 'Remove a bookmark to make room.'
        self.bookmarks.append(key)
        return 'Bookmark added'

    def write(self, title, text, minute, point=None):
        if (len(self.notes) >= MAX_NOTES or not _text(title[:120],120)
                or not _text(text,MAX_TEXT) or not text.strip()):
            return None
        self.serial += 1
        note = dict(uid=f'note:{self.serial}', title=title[:120], text=text,
                    minute=minute, point=list(point) if point is not None else None)
        self.notes.append(note)
        return note

    def remove(self, note):
        self.notes.remove(note)
        if note['uid'] in self.bookmarks:
            self.bookmarks.remove(note['uid'])

    def to_dict(self):
        return dict(serial=self.serial, bookmarks=self.bookmarks.copy(),
                    sightings={k:v.copy() for k,v in self.sightings.items()},
                    notes=[dict(n, point=n['point'] and n['point'].copy()) for n in self.notes])

    @classmethod
    def from_dict(cls, raw):
        if not isinstance(raw, dict):
            raise ValueError('invalid journal')
        serial, marks = raw.get('serial', 0), raw.get('bookmarks', [])
        notes, sightings = raw.get('notes', []), raw.get('sightings', {})
        if (type(serial) is not int or not 0 <= serial < 2**63
                or not isinstance(marks, list) or len(marks) > MAX_BOOKMARKS
                or not all(_text(key, 256) for key in marks) or len(set(marks)) != len(marks)
                or not isinstance(notes, list) or len(notes) > MAX_NOTES
                or not isinstance(sightings, dict) or len(sightings) > MAX_SIGHTINGS):
            raise ValueError('invalid journal limits')
        result = cls(serial=serial, bookmarks=marks.copy())
        ids = set()
        for n in notes:
            if (not isinstance(n, dict) or set(n) != {'uid','title','text','minute','point'}
                    or not _text(n['uid'], 25) or not n['uid'].startswith('note:')
                    or not n['uid'][5:].isdecimal() or not 0 < int(n['uid'][5:]) <= serial
                    or n['uid'] in ids or not _text(n['title'], 120) or not _text(n['text'], MAX_TEXT)
                    or type(n['minute']) is not int or n['minute'] < 0
                    or (n['point'] is not None and not _point(n['point']))):
                raise ValueError('invalid journal note')
            ids.add(n['uid'])
            result.notes.append(dict(n, point=n['point'] and n['point'].copy()))
        for uid, row in sightings.items():
            if (not _text(uid, 256) or not isinstance(row, list) or len(row) != 4
                    or not _text(row[0], 256) or not _point(row[1:3])
                    or type(row[3]) is not int or row[3] < 0):
                raise ValueError('invalid animal sighting')
            result.sightings[uid] = row.copy()
        return result
