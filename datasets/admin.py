from django.contrib import admin

from .models import (
    Dataset,
    DatasetExportRecord,
    DatasetLibraryEntry,
    ManagedDataset,
    ManagedDatasetFile,
    ManagedDatasetPartition,
    StoragePlacement,
)


@admin.register(Dataset)
class DatasetAdmin(admin.ModelAdmin):
    list_display = ("name", "dataset_type", "record_count", "file_size", "validation_status", "processing_status", "google_drive_file_id")
    list_filter = ("dataset_type", "validation_status", "processing_status")
    search_fields = ("name", "dataset_id", "source")


@admin.register(DatasetLibraryEntry)
class DatasetLibraryEntryAdmin(admin.ModelAdmin):
    list_display = ("slug", "name", "category", "license_name", "package_available_display")
    list_filter = ("category", "distribution_mode")
    search_fields = ("slug", "name", "source_name")

    def package_available_display(self, obj):
        from .library import package_path

        return package_path({"package_filename": obj.package_filename}).is_file()


@admin.register(ManagedDataset)
class ManagedDatasetAdmin(admin.ModelAdmin):
    list_display = ("dataset_id", "name", "source_type", "status", "total_files", "stored_files")
    list_filter = ("source_type", "status")
    search_fields = ("dataset_id", "name", "original_zip_name")


@admin.register(ManagedDatasetPartition)
class ManagedDatasetPartitionAdmin(admin.ModelAdmin):
    list_display = ("partition_id", "dataset", "suggested_destination", "file_count", "total_bytes")
    search_fields = ("partition_id", "name")


@admin.register(ManagedDatasetFile)
class ManagedDatasetFileAdmin(admin.ModelAdmin):
    list_display = ("file_id", "dataset", "relative_path", "file_format", "size_bytes", "privacy_policy")
    search_fields = ("file_id", "relative_path")


@admin.register(StoragePlacement)
class StoragePlacementAdmin(admin.ModelAdmin):
    list_display = ("placement_id", "dataset", "file", "destination", "status", "validation_status")
    list_filter = ("destination", "status", "validation_status")
    search_fields = ("placement_id",)


@admin.register(DatasetExportRecord)
class DatasetExportRecordAdmin(admin.ModelAdmin):
    list_display = ("export_id", "dataset", "status", "size_bytes", "created_at")
    list_filter = ("status",)
    search_fields = ("export_id",)
