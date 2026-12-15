import os
import uuid
from decimal import Decimal
from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from django.contrib.auth import get_user_model
from events.models import Category, Venue, Event, TicketTier, EventReview, EventBookmark
from seating.models import SeatLayout, Seat, SeatHold
from seating.utils import generate_default_seat_layout
from bookings.models import Booking, Ticket
from bookings.utils import generate_ticket_qr_code
from users.models import Notification

User = get_user_model()

class Command(BaseCommand):
    help = 'Seeds rich demo dataset: Admin, Organizers, Attendees, Categories, Venues, 3D Events, Tiers, Seats, and Bookings.'

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Seeding AURA Events database with premium demo data..."))

        # 1. Superuser
        admin_user, _ = User.objects.get_or_create(
            username='admin',
            defaults={
                'email': 'admin@auraevents.io',
                'first_name': 'AURA',
                'last_name': 'Superadmin',
                'is_staff': True,
                'is_superuser': True,
                'is_organizer': True,
                'is_verified': True,
            }
        )
        admin_user.set_password('admin123')
        admin_user.save()

        # 2. Organizers
        org1, _ = User.objects.get_or_create(
            username='lumina_studios',
            defaults={
                'email': 'contact@luminastudios.com',
                'first_name': 'Marcus',
                'last_name': 'Vance',
                'company_name': 'Lumina Immersive Productions',
                'is_organizer': True,
                'is_verified': True,
                'bio': 'Global pioneers in high-concept holographic concerts, spatial sound experiences, and symphonic electronic productions.'
            }
        )
        org1.set_password('pass123')
        org1.save()

        org2, _ = User.objects.get_or_create(
            username='nexus_live',
            defaults={
                'email': 'hello@nexusglobal.io',
                'first_name': 'Elena',
                'last_name': 'Rostova',
                'company_name': 'Nexus Global Summits',
                'is_organizer': True,
                'is_verified': True,
                'bio': 'Organizers of flagship international technology summits, esports championship arenas, and creative design conferences.'
            }
        )
        org2.set_password('pass123')
        org2.save()

        # 3. Attendees
        att1, _ = User.objects.get_or_create(
            username='alex_vibe',
            defaults={
                'email': 'alex@example.com',
                'first_name': 'Alex',
                'last_name': 'Rivera',
                'phone': '+1 (555) 349-8821',
                'is_organizer': False,
                'is_attendee': True,
                'is_verified': True,
                'bio': 'Electronic music fanatic & tech conference enthusiast.'
            }
        )
        att1.set_password('pass123')
        att1.save()

        att2, _ = User.objects.get_or_create(
            username='sophia_chen',
            defaults={
                'email': 'sophia@example.com',
                'first_name': 'Sophia',
                'last_name': 'Chen',
                'phone': '+1 (555) 772-9901',
                'is_organizer': False,
                'is_attendee': True,
                'is_verified': True,
            }
        )
        att2.set_password('pass123')
        att2.save()

        att3, _ = User.objects.get_or_create(
            username='marcus_k',
            defaults={
                'email': 'marcus@example.com',
                'first_name': 'Marcus',
                'last_name': 'Klein',
                'phone': '+1 (555) 441-2099',
                'is_organizer': False,
                'is_attendee': True,
                'is_verified': True,
            }
        )
        att3.set_password('pass123')
        att3.save()

        att4, _ = User.objects.get_or_create(
            username='elena_d',
            defaults={
                'email': 'elena@example.com',
                'first_name': 'Elena',
                'last_name': 'Davies',
                'phone': '+1 (555) 883-4120',
                'is_organizer': False,
                'is_attendee': True,
                'is_verified': True,
            }
        )
        att4.set_password('pass123')
        att4.save()

        self.stdout.write(self.style.SUCCESS("[OK] Attendees & Organizers created."))

        # 4. Categories
        cats_data = [
            ('Music & Concerts', 'music', 'music', '#8B5CF6', 'Live electronic, synthwave, acoustic concerts, and world tours.'),
            ('Tech & AI Summits', 'tech', 'cpu', '#3B82F6', 'Developer conventions, generative AI showcases, and quantum computing summits.'),
            ('Theatre & Performing Arts', 'theatre', 'film', '#EC4899', 'Modern Broadway musicals, immersive dramas, and orchestral ballets.'),
            ('Standup Comedy', 'comedy', 'mic', '#F59E0B', 'Unfiltered laughter with international headliners and arena standup comedy tours.'),
            ('eSports & Gaming', 'gaming', 'zap', '#10B981', 'Championship finals, LAN tournaments, and gaming product expos.'),
            ('Cinema & Premieres', 'cinema', 'camera', '#6366F1', 'Exclusive film festival premieres, director screenings, and red carpet galas.'),
        ]

        categories_map = {}
        for order, (c_name, c_slug, c_icon, c_color, c_desc) in enumerate(cats_data):
            cat, _ = Category.objects.update_or_create(
                slug=c_slug,
                defaults={
                    'name': c_name,
                    'icon': c_icon,
                    'color': c_color,
                    'description': c_desc,
                    'order': order
                }
            )
            categories_map[c_slug] = cat

        self.stdout.write(self.style.SUCCESS(f"[OK] {len(categories_map)} Categories created."))

        # 5. Venues
        venues_data = [
            ('The Sphere Horizon Arena', 'sphere-horizon', 'ARENA', '3000 Sands Ave', 'Las Vegas', 'NV', 'USA', '89109', 850),
            ('Metropolis Grand Symphony Hall', 'metropolis-hall', 'THEATRE', '150 W 65th St', 'New York', 'NY', 'USA', '10023', 450),
            ('CyberDome Innovation Arena', 'cyberdome-sf', 'CONVENTION', '747 Howard St', 'San Francisco', 'CA', 'USA', '94103', 600),
            ('Oasis Open-Air Amphitheatre', 'oasis-austin', 'OUTDOOR', '9201 Circuit of the Americas Blvd', 'Austin', 'TX', 'USA', '78617', 500),
        ]

        venues_map = {}
        for v_name, v_slug, v_type, v_addr, v_city, v_state, v_country, v_zip, v_cap in venues_data:
            ven, _ = Venue.objects.update_or_create(
                slug=v_slug,
                defaults={
                    'name': v_name,
                    'venue_type': v_type,
                    'address': v_addr,
                    'city': v_city,
                    'state': v_state,
                    'country': v_country,
                    'postal_code': v_zip,
                    'total_capacity': v_cap,
                    'has_seat_map': True
                }
            )
            venues_map[v_slug] = ven

        self.stdout.write(self.style.SUCCESS(f"[OK] {len(venues_map)} Venues created."))

        # 6. Events & Tiers
        now = timezone.now()
        events_data = [
            {
                'title': 'Cybernetic Symphony 2026: Live Orchestral Synthwave',
                'slug': 'cybernetic-symphony-2026',
                'organizer': org1,
                'category': categories_map['music'],
                'venue': venues_map['sphere-horizon'],
                'short_description': 'A breathtaking fusion of an 80-piece live philharmonic orchestra with modular synthesizers and 360-degree laser mapping.',
                'description': """Prepare for an unprecedented sonic and visual spectacle. Cybernetic Symphony blends classical orchestral grandeur with the pulsating rhythm of retro-futuristic synthesizers. 
                
Featuring world-renowned guest conductors, custom modular analog rigs, and the world's highest resolution 3D spatial dome projection system.

**Event Highlights:**
- 80-Piece Philharmonic Orchestra + Live Electronic Ensemble
- 360° Holographic Stage Mapping & Volumetric Laser Displays
- VIP Ticket Holders receive Exclusive Vinyl Pressing + Backstage Lounge Access
- Spatial Dolby Atmos 64-Channel Audio Reinforcement""",
                'event_date': now + timedelta(days=14, hours=19),
                'door_time': (now + timedelta(days=14, hours=18)).time(),
                'is_featured': True,
                'is_trending': True,
                'status': 'PUBLISHED',
                'age_restriction': '16+',
                'dress_code': 'Cyberpunk Chic / Smart Casual',
                'tiers': [
                    ('VIP Front Orchestra & Backstage', 'VIP', Decimal('185.00'), 32, '#8B5CF6', 'Rows A-B center. Includes signed vinyl, VIP fast-track entry, complimentary champagne.'),
                    ('Premium Center Stalls', 'PREMIUM', Decimal('115.00'), 48, '#3B82F6', 'Rows C-E center. Optimal acoustic focal point with unobstructed stage sightlines.'),
                    ('Standard Stalls & Balcony', 'STANDARD', Decimal('65.00'), 48, '#10B981', 'Rows F-H. Crystal clear amphitheatre acoustics with comfortable seating.'),
                ]
            },
            {
                'title': 'Global AI & Quantum Computing Summit 2026',
                'slug': 'global-ai-quantum-summit-2026',
                'organizer': org2,
                'category': categories_map['tech'],
                'venue': venues_map['cyberdome-sf'],
                'short_description': 'The premier global stage for artificial intelligence researchers, frontier model developers, and quantum pioneers.',
                'description': """Join 5,000+ engineers, researchers, and venture founders at the forefront of the cognitive revolution. Over 3 action-packed days, discover breakthrough research in autonomous agents, neural architectures, and quantum supremacy.

**Key Tracks:**
- Autonomous Reasoning & Cognitive Architecture
- Next-Gen Frontier Models & Alignment
- Hardware Accelerators, Photonics & Quantum Co-Processors
- Interactive 3D Spatial Computing & Developer Hackathon""",
                'event_date': now + timedelta(days=28, hours=9),
                'door_time': (now + timedelta(days=28, hours=8)).time(),
                'is_featured': True,
                'is_trending': True,
                'status': 'PUBLISHED',
                'age_restriction': 'All Ages',
                'dress_code': 'Business Casual',
                'tiers': [
                    ('All-Access VIP Delegate Pass', 'VIP', Decimal('499.00'), 32, '#8B5CF6', 'Keynotes, executive roundtables, VIP dinner & private investor networking.'),
                    ('Full Conference Standard Pass', 'PREMIUM', Decimal('249.00'), 48, '#3B82F6', 'Access to all keynotes, technical tracks, exhibition hall & hackathon.'),
                    ('Academic & Early Stage Pass', 'STANDARD', Decimal('129.00'), 48, '#10B981', 'General admission to main hall and developer showcase area.'),
                ]
            },
            {
                'title': 'Midnight Starlight: Immersive Electronic Odyssey',
                'slug': 'midnight-starlight-electronic',
                'organizer': org1,
                'category': categories_map['music'],
                'venue': venues_map['oasis-austin'],
                'short_description': 'An ethereal nighttime journey of melodic house and ambient electronica under the Texas night sky.',
                'description': """Midnight Starlight transforms the Oasis Open-Air Amphitheatre into a celestial sanctuary. Experience transcendent melodic house sets from world-class electronic producers, accompanied by interactive kinetic light installations.""",
                'event_date': now + timedelta(days=7, hours=20),
                'door_time': (now + timedelta(days=7, hours=19)).time(),
                'is_featured': False,
                'is_trending': True,
                'status': 'PUBLISHED',
                'age_restriction': '18+',
                'dress_code': 'Festival / Casual',
                'tiers': [
                    ('VIP Deck & Private Bar', 'VIP', Decimal('145.00'), 32, '#8B5CF6', 'Elevated viewing platform, dedicated mixology bar, lounge seating.'),
                    ('Front Stage Gold Tier', 'PREMIUM', Decimal('85.00'), 48, '#3B82F6', 'Prime center amphitheatre zone with direct sightline to the DJ booth.'),
                    ('General Lawn & Tiered Seating', 'STANDARD', Decimal('45.00'), 48, '#10B981', 'Amphitheatre tiered seating with panoramic views of the open sky.'),
                ]
            },
            {
                'title': 'The Phantom Illusion: Modern Broadway Spectacle',
                'slug': 'phantom-illusion-broadway',
                'organizer': org2,
                'category': categories_map['theatre'],
                'venue': venues_map['metropolis-hall'],
                'short_description': 'A Tony-award winning theatrical masterpiece reimagined with ground-breaking spatial illusion technology.',
                'description': """Witness theatre reinvented. The Phantom Illusion combines classical Broadway orchestration with cutting-edge holographic stagecraft and breathtaking physical set transformations.""",
                'event_date': now + timedelta(days=21, hours=19, minutes=30),
                'door_time': (now + timedelta(days=21, hours=18, minutes=30)).time(),
                'is_featured': True,
                'is_trending': False,
                'status': 'PUBLISHED',
                'age_restriction': '10+',
                'dress_code': 'Formal / Semi-Formal',
                'tiers': [
                    ('VIP Royal Box & Orchestra Center', 'VIP', Decimal('195.00'), 32, '#8B5CF6', 'Best acoustics in the house, complimentary programme, private cloakroom.'),
                    ('Grand Tier Mezzanine', 'PREMIUM', Decimal('120.00'), 48, '#3B82F6', 'Elevated center view capturing the full breadth of stage illusions.'),
                    ('Balcony Classic', 'STANDARD', Decimal('70.00'), 48, '#10B981', 'Comfortable tiered balcony seating with pristine acoustic projection.'),
                ]
            },
            {
                'title': 'Apex Pro League: Global Championship Finals 2026',
                'slug': 'apex-pro-league-finals-2026',
                'organizer': org2,
                'category': categories_map['gaming'],
                'venue': venues_map['sphere-horizon'],
                'short_description': 'The world top 20 esports rosters compete live in a 360-degree arena for a $3,000,000 prize pool.',
                'description': """The ultimate competitive gaming showdown. Watch the world's most elite esports athletes clash in high-octane battle royale gameplay on massive panoramic arena displays.""",
                'event_date': now + timedelta(days=42, hours=16),
                'door_time': (now + timedelta(days=42, hours=15)).time(),
                'is_featured': False,
                'is_trending': True,
                'status': 'PUBLISHED',
                'age_restriction': '12+',
                'dress_code': 'Casual / Team Jerseys',
                'tiers': [
                    ('VIP Player Pit & Meet-and-Greet', 'VIP', Decimal('220.00'), 32, '#8B5CF6', 'Front row stage seating, official tournament jersey, player signing session.'),
                    ('Center Arena Stalls', 'PREMIUM', Decimal('95.00'), 48, '#3B82F6', 'Direct view of player pods and main center arena display.'),
                    ('Upper Bowl Fan Section', 'STANDARD', Decimal('50.00'), 48, '#10B981', 'Upper arena tiered seating with full sightlines of the grand arena.'),
                ]
            },
            {
                'title': 'Neon Laughs: International Comedy Gala',
                'slug': 'neon-laughs-comedy-gala',
                'organizer': org1,
                'category': categories_map['comedy'],
                'venue': venues_map['metropolis-hall'],
                'short_description': 'An electrifying lineup of 6 international stand-up comedy titans for one unforgettable night of uncensored humor.',
                'description': """Get ready for tears of laughter. Neon Laughs brings together the sharpest minds in modern comedy for an evening of rapid-fire observational comedy and razor-sharp wit.""",
                'event_date': now + timedelta(days=35, hours=20),
                'door_time': (now + timedelta(days=35, hours=19)).time(),
                'is_featured': False,
                'is_trending': False,
                'status': 'PUBLISHED',
                'age_restriction': '18+',
                'dress_code': 'Smart Casual',
                'tiers': [
                    ('VIP Splash Zone (Front Row Table)', 'VIP', Decimal('125.00'), 32, '#8B5CF6', 'Front 2 rows - danger zone for crowd work! Includes welcome cocktail.'),
                    ('Main Floor Center', 'PREMIUM', Decimal('75.00'), 48, '#3B82F6', 'Great sightlines and crisp sound throughout the historic hall.'),
                    ('Upper Gallery', 'STANDARD', Decimal('40.00'), 48, '#10B981', 'Elevated gallery seating with great atmosphere.'),
                ]
            },
        ]

        created_events = []
        for edata in events_data:
            tiers_list = edata.pop('tiers')
            event, _ = Event.objects.update_or_create(
                slug=edata['slug'],
                defaults=edata
            )

            # Create Tiers
            for t_name, t_type, t_price, t_cap, t_color, t_desc in tiers_list:
                TicketTier.objects.update_or_create(
                    event=event,
                    name=t_name,
                    defaults={
                        'tier_type': t_type,
                        'price': t_price,
                        'capacity': t_cap,
                        'color_code': t_color,
                        'description': t_desc,
                        'is_active': True
                    }
                )

            # Create 3D Seat Layout
            generate_default_seat_layout(event, total_rows=8, seats_per_row=16)
            created_events.append(event)

            # Sample Reviews
            EventReview.objects.get_or_create(
                user=att1,
                event=event,
                defaults={
                    'rating': 5,
                    'review_text': "Absolutely phenomenal production! The 3D seat booking accurately reflected the exact stage sightlines. Unbeatable atmosphere!"
                }
            )
            EventReview.objects.get_or_create(
                user=att2,
                event=event,
                defaults={
                    'rating': 5,
                    'review_text': "Flawless check-in experience and incredible sound system. Highly recommended!"
                }
            )

            # Sample Bookmark
            EventBookmark.objects.get_or_create(user=att1, event=event)

        self.stdout.write(self.style.SUCCESS(f"[OK] {len(created_events)} Events and 3D Seat Layouts generated."))

        # 7. Pending Events awaiting Admin Approval
        pending_events_data = [
            {
                'title': 'Neon Horizon: Underground Synth Rave 2026',
                'slug': 'neon-horizon-synth-rave-2026',
                'organizer': org1,
                'category': categories_map['music'],
                'venue': venues_map['sphere-horizon'],
                'description': 'An exclusive underground electronic & synthwave spectacle featuring spatial multi-laser projection and unreleased modular synths.',
                'event_date': now + timedelta(days=28, hours=21),
                'start_date': (now + timedelta(days=28, hours=21)).date(),
                'start_time': (now + timedelta(days=28, hours=21)).time(),
                'end_date': (now + timedelta(days=29, hours=3)).date(),
                'end_time': (now + timedelta(days=29, hours=3)).time(),
                'banner_image': 'events/banners/concert_synth.jpg',
                'is_featured': False,
                'is_trending': False,
                'status': 'PENDING',
                'age_restriction': '18+',
                'dress_code': 'Cyberpunk / Neon Casual',
                'tiers': [
                    ('VIP Deck Front', 'VIP', Decimal('110.00'), 32, '#8B5CF6', 'Front stage elevated VIP deck.'),
                    ('Floor Access', 'PREMIUM', Decimal('60.00'), 64, '#3B82F6', 'Main floor dance & viewing area.'),
                ]
            },
            {
                'title': 'Global FinTech & Quantum Web3 Forum',
                'slug': 'fintech-quantum-web3-forum',
                'organizer': org2,
                'category': categories_map['tech'],
                'venue': venues_map['cyberdome-sf'],
                'description': 'Premier gathering of institutional blockchain leaders, zero-knowledge cryptographers, and decentralized finance architects.',
                'event_date': now + timedelta(days=35, hours=9),
                'start_date': (now + timedelta(days=35, hours=9)).date(),
                'start_time': (now + timedelta(days=35, hours=9)).time(),
                'end_date': (now + timedelta(days=36, hours=18)).date(),
                'end_time': (now + timedelta(days=36, hours=18)).time(),
                'banner_image': 'events/banners/conference_tech.jpg',
                'is_featured': False,
                'is_trending': False,
                'status': 'PENDING',
                'age_restriction': 'All Ages',
                'dress_code': 'Business Formal',
                'tiers': [
                    ('Executive Pass', 'VIP', Decimal('299.00'), 32, '#8B5CF6', 'All-access including VIP networking dinner.'),
                    ('Delegate Pass', 'STANDARD', Decimal('120.00'), 64, '#10B981', 'General admission to keynote stages and exhibition.'),
                ]
            }
        ]

        for pedata in pending_events_data:
            ptiers = pedata.pop('tiers')
            pevent, _ = Event.objects.update_or_create(slug=pedata['slug'], defaults=pedata)
            for t_name, t_type, t_price, t_cap, t_color, t_desc in ptiers:
                TicketTier.objects.update_or_create(
                    event=pevent,
                    name=t_name,
                    defaults={
                        'tier_type': t_type,
                        'price': t_price,
                        'capacity': t_cap,
                        'color_code': t_color,
                        'description': t_desc,
                        'is_active': True
                    }
                )
            generate_default_seat_layout(pevent, total_rows=6, seats_per_row=16)
        self.stdout.write(self.style.SUCCESS("[OK] 2 Pending Approval Events generated for the Admin Command Center queue."))

        # 8. Sample Confirmed Bookings across Published Events
        Seat.objects.all().update(status='AVAILABLE')
        SeatHold.objects.all().delete()
        
        attendee_pool = [att1, att2, att3, att4]
        total_seeded_bookings = 0
        
        for ev_idx, ev in enumerate(created_events):
            ev_seats = list(Seat.objects.filter(event=ev, status='AVAILABLE').order_by('grid_row', 'grid_col')[:12])
            if not ev_seats:
                continue
            
            # Create 2 bookings per event
            seat_idx = 0
            for i in range(2):
                if seat_idx >= len(ev_seats):
                    break
                user = attendee_pool[(ev_idx + i) % len(attendee_pool)]
                selected_seats = ev_seats[seat_idx:seat_idx + 2]
                seat_idx += len(selected_seats)
                if not selected_seats:
                    continue
                
                total_amt = sum(s.tier.price for s in selected_seats)
                booking, _ = Booking.objects.get_or_create(
                    booking_reference=f"AUR-{104800 + ev_idx * 10 + i}",
                    defaults={
                        'event': ev,
                        'user': user,
                        'total_amount': total_amt,
                        'payment_status': 'PAID',
                        'payment_method': 'CREDIT_CARD' if i == 0 else 'APPLE_PAY',
                        'contact_email': user.email,
                        'billing_name': f"{user.first_name} {user.last_name}" if user.first_name else user.username,
                    }
                )
                
                for seat in selected_seats:
                    seat.status = 'BOOKED'
                    seat.save(update_fields=['status'])
                    ticket, _ = Ticket.objects.get_or_create(
                        booking=booking,
                        seat=seat,
                        defaults={
                            'tier': seat.tier,
                            'attendee_name': booking.billing_name,
                            'price_paid': seat.tier.price,
                        }
                    )
                    try:
                        generate_ticket_qr_code(ticket)
                    except Exception:
                        pass
                
                total_seeded_bookings += 1

        self.stdout.write(self.style.SUCCESS(f"[OK] {total_seeded_bookings} Confirmed sample orders and QR passes generated."))
        self.stdout.write(self.style.SUCCESS("[OK] Database seeding completed successfully! All systems ready."))
