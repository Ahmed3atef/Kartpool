import json
from pathlib import Path

from django.db import migrations

DATA_FILE = Path(__file__).parents[2] / 'data' / 'data.json'


def link_osm_ids(apps, schema_editor):
    """The Cairo stores were imported from an Overpass export (data/data.json)
    without their OSM ids. Match them by coordinates so live OSM syncing
    updates these rows instead of creating duplicates."""
    Store = apps.get_model('stores', 'Store')
    if not DATA_FILE.exists():
        return
    elements = json.loads(DATA_FILE.read_text(encoding='utf-8')).get('elements', [])
    by_coords = {}
    for el in elements:
        if el.get('type') == 'node' and 'lat' in el and 'lon' in el:
            by_coords[(round(el['lat'], 7), round(el['lon'], 7))] = el['id']

    seen = set()
    for store in Store.objects.filter(osm_id__isnull=True).only('id', 'latitude', 'longitude'):
        if store.latitude is None or store.longitude is None:
            continue
        osm_id = by_coords.get((round(store.latitude, 7), round(store.longitude, 7)))
        if osm_id and osm_id not in seen:
            seen.add(osm_id)
            Store.objects.filter(pk=store.pk).update(osm_type='node', osm_id=osm_id)


class Migration(migrations.Migration):

    dependencies = [
        ('stores', '0006_osm_fields_syncedarea'),
    ]

    operations = [
        migrations.RunPython(link_osm_ids, migrations.RunPython.noop),
    ]
