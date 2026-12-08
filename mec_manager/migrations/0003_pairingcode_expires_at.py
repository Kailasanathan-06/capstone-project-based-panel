from datetime import timedelta

from django.db import migrations, models
from django.utils import timezone


def expire_legacy_codes(apps, schema_editor):
    """Legacy unused codes get created_at + 15min (most will already be expired)."""
    PairingCode = apps.get_model("mec_manager", "PairingCode")
    for code in PairingCode.objects.filter(expires_at__isnull=True, is_used=False):
        base = code.created_at or timezone.now()
        code.expires_at = base + timedelta(minutes=15)
        code.save(update_fields=["expires_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("mec_manager", "0002_mecagent_approval"),
    ]

    operations = [
        migrations.AddField(
            model_name="pairingcode",
            name="expires_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="Expires At"),
        ),
        migrations.RunPython(expire_legacy_codes, migrations.RunPython.noop),
    ]
