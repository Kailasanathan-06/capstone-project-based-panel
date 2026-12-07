from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("datasets", "0005_datasetlibraryentry_manageddataset_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="manageddataset",
            name="storage_folder",
            field=models.CharField(blank=True, max_length=200, verbose_name="Timestamped Storage Folder"),
        ),
        migrations.AddField(
            model_name="manageddataset",
            name="storage_root_path",
            field=models.CharField(blank=True, max_length=500, verbose_name="Storage Root Path"),
        ),
        migrations.AddField(
            model_name="manageddataset",
            name="mec_device_id",
            field=models.CharField(blank=True, max_length=100, verbose_name="MEC Device Folder"),
        ),
        migrations.AlterField(
            model_name="manageddataset",
            name="original_zip_path",
            field=models.CharField(
                blank=True,
                max_length=500,
                verbose_name="Stored ZIP Path (absolute or storage-relative)",
            ),
        ),
    ]
