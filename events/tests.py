from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from users.models import User
from events.models import Event, Category, Venue, TicketTier, EventBookmark, EventReview

class EventTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username='event_fan',
            email='fan@auraevents.io',
            password='Password123!',
            is_verified=True
        )
        self.organizer = User.objects.create_user(
            username='host1',
            email='host@auraevents.io',
            password='Password123!',
            is_organizer=True,
            is_verified=True
        )
        self.cat_music = Category.objects.create(name='Concerts', slug='music')
        self.cat_tech = Category.objects.create(name='Tech Summits', slug='tech')
        self.venue = Venue.objects.create(name='Sphere Hall', city='Las Vegas', address='200 Strip Blvd')

        self.event1 = Event.objects.create(
            title='Synthwave Universe',
            slug='synthwave-universe',
            organizer=self.organizer,
            category=self.cat_music,
            venue=self.venue,
            short_description='Synthwave live experience',
            description='Full concert description',
            event_date=timezone.now() + timezone.timedelta(days=5),
            status='PUBLISHED'
        )

    def test_event_list_and_search_filters(self):
        url = reverse('events:list')
        response = self.client.get(url, {'q': 'Synthwave'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['events']), 1)

        # Filter by category
        resp_cat = self.client.get(url, {'category': 'tech'})
        self.assertEqual(resp_cat.status_code, 200)
        self.assertEqual(len(resp_cat.context['events']), 0)

    def test_toggle_bookmark_api(self):
        self.client.force_login(self.user)
        url = reverse('events:api_toggle_bookmark', kwargs={'event_id': self.event1.id})
        
        # 1. Add Bookmark
        r1 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r1.status_code, 200)
        self.assertTrue(r1.json()['bookmarked'])
        self.assertTrue(EventBookmark.objects.filter(user=self.user, event=self.event1).exists())

        # 2. Remove Bookmark
        r2 = self.client.post(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.json()['bookmarked'])
        self.assertFalse(EventBookmark.objects.filter(user=self.user, event=self.event1).exists())

    def test_submit_review_view(self):
        self.client.force_login(self.user)
        url = reverse('events:submit_review', kwargs={'slug': self.event1.slug})
        resp = self.client.post(url, {
            'rating': 5,
            'review_text': 'Mind-blowing spatial audio and visual effects!'
        })
        self.assertRedirects(resp, reverse('events:detail', kwargs={'slug': self.event1.slug}))
        review = EventReview.objects.filter(user=self.user, event=self.event1).first()
        self.assertIsNotNone(review)
        self.assertEqual(review.rating, 5)
