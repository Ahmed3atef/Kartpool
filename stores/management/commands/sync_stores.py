from django.core.management.base import BaseCommand, CommandError

from stores.osm import MAX_SYNC_RADIUS_M, SYNC_MARGIN_M, ensure_area_synced


class Command(BaseCommand):
    help = 'Load shops from OpenStreetMap around a point, e.g. sync_stores --lat 30.0444 --lng 31.2357 --radius-km 10'

    def add_arguments(self, parser):
        parser.add_argument('--lat', type=float, required=True)
        parser.add_argument('--lng', type=float, required=True)
        parser.add_argument('--radius-km', type=float, default=5)
        parser.add_argument('--force', action='store_true', help='Query OSM even if the area was synced recently')

    def handle(self, *args, lat, lng, radius_km, force, **options):
        max_km = (MAX_SYNC_RADIUS_M - SYNC_MARGIN_M) / 1000
        if not 0 < radius_km <= max_km:
            raise CommandError(f'--radius-km must be between 0 and {max_km:g}')
        result = ensure_area_synced(lat, lng, radius_km * 1000, force=force)
        if result.get('synced'):
            self.stdout.write(self.style.SUCCESS(
                f"Synced: {result['created']} new stores, {result['updated']} updated"))
        elif result.get('reason') == 'cached':
            self.stdout.write('Area already synced recently (use --force to sync again)')
        else:
            raise CommandError(f"Sync failed: {result.get('reason')}")
