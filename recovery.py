"""Local write-ahead record of unresolved reservations (no credentials or cookies)."""
import json
import os
import tempfile
from pathlib import Path
from models import StopJob


class LocalJournal:
    def __init__(self, path):
        self.path = Path(path)
        self.entries = {}
        try:
            raw = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(raw, dict) or any(
                not isinstance(key, str) or not isinstance(value, list) or
                len(value) != 2 or not all(isinstance(item, str) for item in value)
                for key, value in raw.items()
            ):
                raise ValueError('Invalid journal')
            self.entries = raw
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            raise StopJob('فایل وضعیت رزرو قابل خواندن نیست؛ برای جلوگیری از ارسال تکراری عملیات متوقف شد.') from exc

    @staticmethod
    def key(group, day):
        return f'{group}|{day.isoformat()}'

    def get(self, group, day):
        return self.entries.get(self.key(group, day))

    def _save(self, entries):
        temp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(prefix='.reservations-', dir=self.path.parent)
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(entries, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
            temp = None
            self.entries = entries
        except OSError as exc:
            raise StopJob('ذخیره وضعیت محلی ناموفق بود؛ عملیات برای جلوگیری از رزرو تکراری متوقف شد.') from exc
        finally:
            if temp is not None:
                try: os.unlink(temp)
                except OSError: pass

    def put(self, group, day, rest, label):
        key = self.key(group, day)
        if key in self.entries:
            raise StopJob('نتیجه رزرو قبلی نامشخص است؛ ارسال مجدد ممنوع است.')
        self._save({**self.entries, key: [rest, label]})

    def clear(self, group, day):
        key = self.key(group, day)
        if key in self.entries:
            entries = self.entries.copy()
            del entries[key]
            self._save(entries)
