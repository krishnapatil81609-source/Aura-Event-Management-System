from django.apps import AppConfig

class SeatingConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'seating'
    verbose_name = '3D Seating & Spatial Layouts'

    def ready(self):
        import seating.signals
