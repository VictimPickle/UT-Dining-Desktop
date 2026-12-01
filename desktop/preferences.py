"""Display preferences and calendar logic; actual dates remain internal."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import re

TEHRAN = ZoneInfo('Asia/Tehran')
DAYS = ('دوشنبه','سه‌شنبه','چهارشنبه','پنجشنبه','جمعه','شنبه','یکشنبه')
TIMEOUTS = {'سریع': 40, 'معمولی': 60, 'صبور': 80, 'صبر زیاد': 100}
DELAYS = {'سریع': 5, 'متعادل': 10, 'با فاصله بیشتر': 20}

def today():
    return datetime.now(TEHRAN).date()

def day_name(day):
    return DAYS[day.weekday()]

def week_start(day):
    return day - timedelta(days=(day.weekday()-5)%7)

def week_days(mode, reference=None):
    reference = reference or today()
    start = week_start(reference) + timedelta(days=7 if mode == 'next' else 0)
    return tuple(start+timedelta(days=i) for i in range(7))

def short_name(label):
    label = label.strip()
    if 'باشگاه دانشگاه تهران' in label or 'باشگاه دانشجویان' in label:
        return 'باشگاه دانشجویان'
    if 'اورین' in label: return 'اورین'
    if 'درنا' in label: return 'درنا'
    label = re.sub(r'^رستوران مکمل.*?شماره\s*\([^)]*\)\s*-\s*', '', label)
    label = re.sub(r'\([^)]*\)', '', label)
    label = re.sub(r'\s*-\s*(ناهار|شام|صبحانه)\s*$', '', label)
    return label.strip(' -')
