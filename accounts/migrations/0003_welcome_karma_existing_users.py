from django.db import migrations
from django.db.models import F

WELCOME_KARMA = 20


def give_welcome_karma(apps, schema_editor):
    # Karma is now spent when posting a request, so existing users get the same
    # starting balance new users receive; otherwise nobody could offer any karma.
    CustomUser = apps.get_model('accounts', 'CustomUser')
    CustomUser.objects.update(karma_points=F('karma_points') + WELCOME_KARMA)


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0002_zone_and_welcome_karma_field'),
    ]

    operations = [
        migrations.RunPython(give_welcome_karma, migrations.RunPython.noop),
    ]
