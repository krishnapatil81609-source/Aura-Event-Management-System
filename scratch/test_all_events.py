import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'aura_events.settings')
import django
django.setup()

import json
from django.test import Client
from events.models import Event
from users.models import User

c = Client()
u = User.objects.first()
c.force_login(u)

for ev in Event.objects.all():
    res_map = c.get(f'/seating/api/event/{ev.slug}/map/')
    if res_map.status_code != 200:
        print(f'Event {ev.slug} map failed: {res_map.status_code}')
        continue
    seats = res_map.json().get('seats', [])
    print(f'Event {ev.slug} ({ev.status}): {len(seats)} seats')
    for ts in [seats[0], seats[len(seats)//2], seats[-1]]:
        res_hold = c.post(
            f'/seating/api/event/{ev.slug}/hold/',
            data=json.dumps({'seat_ids': [ts['id']]}),
            content_type='application/json'
        )
        if res_hold.status_code != 200 or res_hold.json().get('status') != 'success':
            print(f'  FAIL {ev.slug} seat {ts["code"]}: {res_hold.status_code} {res_hold.content}')
        else:
            print(f'  OK seat {ts["code"]}')
    c.post(f'/seating/api/event/{ev.slug}/hold/', data=json.dumps({'seat_ids': []}), content_type='application/json')
print('All events checked!')
