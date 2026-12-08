"""
Dataset metadata model.

Only METADATA is stored in MySQL - never the raw dataset rows.  Large
datasets live on local disk (datasets/) and optionally in Google Drive;
the Google Drive file id is stored here for retrieval.
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class Dataset(models.Model):
    """Metadata record for one dataset used by the project."""

    DATASET_TYPES = [("attacked", "ATTACKED"), ("benign", "BENIGN"), ("mixed", "MIXED")]

    dataset_id = models.CharField("Dataset ID", max_length=100, unique=True)
    name = models.CharField("Name", max_length=200)
    dataset_type = models.CharField("Type", max_length=20, choices=DATASET_TYPES)
    source = models.CharField("Source", max_length=500)
    file_name = models.CharField("File Name", max_length=300, blank=True)
    file_size = models.BigIntegerField("File Size (bytes)", default=0)
    record_count = models.BigIntegerField("Record Count", default=0)
    format = models.CharField("Format", max_length=50, blank=True)
    storage_location = models.CharField("Storage Location", max_length=500, blank=True)
    google_drive_file_id = models.CharField("Google Drive File ID", max_length=200, blank=True)
    processing_status = models.CharField("Processing Status", max_length=50, default="pending")
    validation_status = models.CharField("Validation Status", max_length=50, default="pending")
    created_at = models.DateTimeField("Created At", default=timezone.now)
    updated_at = models.DateTimeField("Updated At", auto_now=True)

    class Meta:
        verbose_name = "Dataset"
        verbose_name_plural = "Datasets"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} [{self.dataset_type}]"

    def to_dict(self):
        return {
            "dataset_id": self.dataset_id,
            "name": self.name,
            "dataset_type": self.dataset_type,
            "source": self.source,
            "file_name": self.file_name,
            "file_size": self.file_size,
            "record_count": self.record_count,
            "format": self.format,
            "storage_location": self.storage_location,
            "google_drive_file_id": self.google_drive_file_id,
            "processing_status": self.processing_status,
            "validation_status": self.validation_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


def sync_from_pipeline(overview, cards):
    """Optionally sync pipeline data into MySQL metadata rows."""
    rows = {}
    for card in cards:
        rows[card["name"]] = card
    existing = {d.name: d for d in Dataset.objects.all()}
    for name, card in rows.items():
        ds = existing.get(name)
        if ds is None:
            Dataset.objects.create(
                dataset_id=name.lower().replace(" ", "_"),
                name=name,
                dataset_type="attacked" if card["type"] == "ATTACKED" else card["type"].lower(),
                source=card["source"],
                file_name=card.get("name", ""),
                file_size=int(card.get("size_mb", 0) * 1024 * 1024),
                record_count=card.get("records_local", 0),
                format=card.get("format", ""),
                storage_location="/",
                validation_status="local" if card["status"] == "LOCAL" else "manual_download_required",
                processing_status=card.get("processing_status", "raw_only"),
            )
        else:
            ds.record_count = card.get("records_local", ds.record_count or 0)
            ds.file_size = int(card.get("size_mb", 0) * 1024 * 1024) or ds.file_size
            ds.validation_status = "local" if card["status"] == "LOCAL" else "manual_download_required"
            ds.processing_status = card.get("processing_status", ds.processing_status)
            ds.save(update_fields=["record_count", "file_size", "validation_status", "processing_status", "updated_at"])


class MedicalDatasetMetadata(models.Model):
    """Metadata and provenance for medical image datasets (e.g. MedMNIST PneumoniaMNIST)."""

    dataset_flag = models.CharField("Dataset Flag", max_length=50, unique=True, default="pneumoniamnist")
    name = models.CharField("Name", max_length=200, default="PneumoniaMNIST (MedMNIST v3)")
    description = models.TextField("Description", blank=True)
    source_url = models.CharField(
        "Official Source URL",
        max_length=500,
        default="https://zenodo.org/records/10519652/files/pneumoniamnist.npz?download=1",
    )
    license_terms = models.CharField("License", max_length=100, default="CC BY 4.0")
    citation = models.TextField(
        "Citation",
        default="Yang et al., MedMNIST v2 - A large-scale lightweight benchmark for 2D and 3D biomedical image classification, Scientific Data, 2023.",
    )
    version = models.CharField("Version", max_length=20, default="3.0.2")
    is_downloaded = models.BooleanField("Downloaded", default=False)
    download_date = models.DateTimeField("Retrieval Date", null=True, blank=True)
    storage_path = models.CharField("Storage Path (outside public webroot)", max_length=500, blank=True)
    sample_count = models.IntegerField("Sample Count", default=0)
    train_count = models.IntegerField("Train Count", default=0)
    val_count = models.IntegerField("Validation Count", default=0)
    test_count = models.IntegerField("Test Count", default=0)
    image_dimensions = models.CharField("Native Image Dimensions", max_length=50, default="1x28x28")
    channel_count = models.IntegerField("Channels", default=1)
    file_size_bytes = models.BigIntegerField("File Size (bytes)", default=0)
    created_at = models.DateTimeField("Created At", default=timezone.now)
    updated_at = models.DateTimeField("Updated At", auto_now=True)

    class Meta:
        verbose_name = "Medical Dataset Metadata"
        verbose_name_plural = "Medical Dataset Metadata"

    def __str__(self):
        return f"{self.name} [{'DOWNLOADED' if self.is_downloaded else 'NOT DOWNLOADED'}]"


class MedicalDatasetSample(models.Model):
    """Synthetic medical image sample for browsing and task generation."""

    sample_id = models.CharField("Sample ID", max_length=100, unique=True)
    dataset = models.ForeignKey(MedicalDatasetMetadata, on_delete=models.CASCADE, related_name="samples")
    split = models.CharField(
        "Split",
        max_length=20,
        choices=[("train", "Train"), ("val", "Validation"), ("test", "Test")],
    )
    label_index = models.IntegerField("Label Index", default=0)
    label_name = models.CharField("Class Label", max_length=50, default="normal")
    relative_image_path = models.CharField("Relative Image Path", max_length=500)
    file_size_bytes = models.IntegerField("File Size (bytes)", default=0)
    image_format = models.CharField("Image Format", max_length=20, default="PNG")
    dimensions = models.CharField("Dimensions", max_length=30, default="28x28")
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    processing_status = models.CharField("Processing Status", max_length=30, default="UNPROCESSED")
    created_at = models.DateTimeField("Created At", default=timezone.now)

    class Meta:
        verbose_name = "Medical Dataset Sample"
        verbose_name_plural = "Medical Dataset Samples"
        ordering = ["split", "sample_id"]

    def __str__(self):
        return f"{self.sample_id} ({self.split} - {self.label_name})"


class WorkloadScenario(models.Model):
    """Definition and test fixture metadata for the 14 hospital workload scenarios."""

    CATEGORY_CHOICES = [
        ("SUCCESS", "Success Datasets"),
        ("ERROR", "Error Datasets"),
        ("SECURITY", "Hacked / Security Event Datasets"),
        ("TIMEOUT", "Looping / Timeout Datasets"),
    ]

    scenario_id = models.CharField("Scenario ID", max_length=60, unique=True)
    name = models.CharField("Name", max_length=200)
    category = models.CharField("Category", max_length=30, choices=CATEGORY_CHOICES)
    workload_type = models.CharField("Workload Type", max_length=60)
    description = models.TextField("Description", blank=True)
    input_format = models.CharField("Input Format", max_length=30, default="JSON")
    input_size_bytes = models.BigIntegerField("Input Size (bytes)", default=0)
    input_file_path = models.CharField("Input File Path", max_length=500, blank=True)
    input_payload = models.TextField("Structured Input Payload", blank=True)
    processing_requirements = models.TextField("Processing Requirements", blank=True)
    expected_status = models.CharField("Expected Status", max_length=30, default="COMPLETED")
    expected_result_description = models.TextField("Expected Result", blank=True)
    validation_rules = models.TextField("Validation Rules", blank=True)
    privacy_policy = models.CharField("Privacy Policy", max_length=30, default="TRUSTED_EDGE")
    cpu_cycles_giga = models.FloatField("CPU Cycles (Giga)", default=0.5)
    memory_mb = models.IntegerField("Memory (MB)", default=512)
    deadline_ms = models.IntegerField("Deadline (ms)", default=500)
    privacy_sensitivity = models.FloatField("Privacy Sensitivity", default=0.5)
    security_sensitivity = models.FloatField("Security Sensitivity", default=0.1)
    timeout_seconds = models.IntegerField("Timeout Seconds", default=60)
    max_retries = models.IntegerField("Max Retries", default=3)
    is_active = models.BooleanField("Active", default=True)
    created_at = models.DateTimeField("Created At", default=timezone.now)

    class Meta:
        verbose_name = "Workload Scenario"
        verbose_name_plural = "Workload Scenarios"
        ordering = ["category", "scenario_id"]

    def __str__(self):
        return f"{self.scenario_id}: {self.name} [{self.category}]"

    def to_dict(self):
        return {
            "scenario_id": self.scenario_id,
            "name": self.name,
            "category": self.category,
            "workload_type": self.workload_type,
            "description": self.description,
            "input_format": self.input_format,
            "input_size_bytes": self.input_size_bytes,
            "input_file_path": self.input_file_path,
            "expected_status": self.expected_status,
            "privacy_policy": self.privacy_policy,
            "cpu_cycles_giga": self.cpu_cycles_giga,
            "memory_mb": self.memory_mb,
            "deadline_ms": self.deadline_ms,
            "timeout_seconds": self.timeout_seconds,
            "max_retries": self.max_retries,
        }


class DatasetVersion(models.Model):
    """Version metadata for registered public or synthetic datasets."""

    version_tag = models.CharField("Version Tag", max_length=50)
    dataset_name = models.CharField("Dataset Name", max_length=200)
    dataset_flag = models.CharField("Dataset Flag", max_length=50, blank=True)
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    total_samples = models.IntegerField("Total Samples", default=0)
    train_samples = models.IntegerField("Train Samples", default=0)
    val_samples = models.IntegerField("Validation Samples", default=0)
    test_samples = models.IntegerField("Test Samples", default=0)
    license = models.CharField("License", max_length=100, default="CC BY 4.0")
    source_url = models.CharField("Source URL", max_length=500, blank=True)
    storage_path = models.CharField("Storage Path", max_length=500, blank=True)
    is_verified = models.BooleanField("Verified", default=False)
    created_at = models.DateTimeField("Created At", default=timezone.now)

    class Meta:
        verbose_name = "Dataset Version"
        verbose_name_plural = "Dataset Versions"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.dataset_name} ({self.version_tag})"


class StorageDestination(models.Model):
    """Configured edge-cloud storage destination (Local, MEC, Cloud)."""

    DESTINATION_TYPES = [
        ("LOCAL", "Hospital / Local Storage"),
        ("MEC", "Authorized Edge Node Storage"),
        ("CLOUD", "Cloud Storage / Emulator"),
    ]

    destination_id = models.CharField("Destination ID", max_length=50, unique=True)
    name = models.CharField("Name", max_length=100)
    destination_type = models.CharField("Destination Type", max_length=30, choices=DESTINATION_TYPES)
    base_path = models.CharField("Base Filesystem Path", max_length=500)
    is_active = models.BooleanField("Active", default=True)
    is_emulator = models.BooleanField("Is Emulator / Local Cloud Stub", default=False)
    capacity_bytes = models.BigIntegerField("Capacity (Bytes)", default=107374182400)
    used_bytes = models.BigIntegerField("Used (Bytes)", default=0)
    privacy_tier_allowed = models.CharField("Max Allowed Privacy Policy", max_length=30, default="CLOUD_ALLOWED")
    created_at = models.DateTimeField("Created At", default=timezone.now)

    class Meta:
        verbose_name = "Storage Destination"
        verbose_name_plural = "Storage Destinations"
        ordering = ["destination_id"]

    def __str__(self):
        return f"{self.destination_id} ({self.destination_type})"


class DatasetStorageReplica(models.Model):
    """Tracks physical file/object replica in a storage destination with verification."""

    REPLICATION_STATUS_CHOICES = [
        ("PENDING", "Pending"),
        ("COPYING", "Copying"),
        ("VERIFIED", "Verified"),
        ("FAILED", "Failed"),
        ("BLOCKED_BY_POLICY", "Blocked by Policy"),
        ("UNAVAILABLE", "Unavailable"),
    ]

    replica_id = models.CharField("Replica ID", max_length=60, unique=True)
    dataset_id = models.CharField("Dataset ID", max_length=100)
    scenario = models.ForeignKey(WorkloadScenario, null=True, blank=True, on_delete=models.SET_NULL, related_name="replicas")
    storage_destination = models.ForeignKey(StorageDestination, on_delete=models.CASCADE, related_name="replicas")
    relative_key = models.CharField("Relative Object Key", max_length=500)
    absolute_path = models.CharField("Absolute Path", max_length=500)
    file_size_bytes = models.BigIntegerField("File Size (bytes)", default=0)
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    replication_status = models.CharField("Replication Status", max_length=30, default="PENDING", choices=REPLICATION_STATUS_CHOICES)
    replication_job_id = models.CharField("Replication Job ID", max_length=60, blank=True)
    last_error = models.TextField("Last Error", blank=True)
    is_available = models.BooleanField("Available", default=True)
    created_at = models.DateTimeField("Created At", default=timezone.now)
    last_verified_at = models.DateTimeField("Last Verified At", null=True, blank=True)

    class Meta:
        verbose_name = "Dataset Storage Replica"
        verbose_name_plural = "Dataset Storage Replicas"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.dataset_id} @ {self.storage_destination.destination_id} [{self.replication_status}]"


class SecurityAuditEvent(models.Model):
    """Persistent audit log of defensive security and policy enforcement events."""

    SEVERITY_CHOICES = [
        ("LOW", "Low"),
        ("MEDIUM", "Medium"),
        ("HIGH", "High"),
        ("CRITICAL", "Critical"),
    ]

    event_id = models.CharField("Event ID", max_length=50, unique=True)
    event_type = models.CharField("Event Type", max_length=60)
    severity = models.CharField("Severity", max_length=20, default="HIGH", choices=SEVERITY_CHOICES)
    task_id = models.CharField("Task ID", max_length=50, blank=True)
    device_id = models.CharField("Device ID", max_length=50, blank=True)
    source_ip = models.CharField("Source IP", max_length=50, blank=True)
    description = models.TextField("Description")
    details_json = models.TextField("Details JSON (No plaintext secrets)", blank=True)
    blocked = models.BooleanField("Blocked / Defended", default=True)
    timestamp = models.DateTimeField("Timestamp", default=timezone.now)

    class Meta:
        verbose_name = "Security Audit Event"
        verbose_name_plural = "Security Audit Events"
        ordering = ["-timestamp"]

    def __str__(self):
        return f"[{self.severity}] {self.event_type} - {self.timestamp.strftime('%Y-%m-%d %H:%M:%S')}"


class DatasetUpload(models.Model):
    """Tracks uploaded ZIP archives and processing lifecycle."""

    EXECUTION_MODES = [
        ("SIMULATION", "Simulation Mode"),
        ("EXECUTION", "Execution Mode"),
    ]

    STATUS_CHOICES = [
        ("RECEIVED", "Received"),
        ("VALIDATING", "Validating"),
        ("INVENTORIED", "Inventoried"),
        ("ANALYZING", "Analyzing"),
        ("COMPLETED", "Completed"),
        ("FAILED", "Failed"),
    ]

    upload_id = models.CharField("Upload ID", max_length=60, unique=True)
    file_name = models.CharField("Archive File Name", max_length=255)
    file_size = models.BigIntegerField("File Size (bytes)", default=0)
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    archive_type = models.CharField("Archive Type", max_length=20, default="ZIP")
    status = models.CharField("Status", max_length=30, default="RECEIVED", choices=STATUS_CHOICES)
    total_files_count = models.IntegerField("Discovered Files Count", default=0)
    total_uncompressed_bytes = models.BigIntegerField("Total Uncompressed Size", default=0)
    execution_mode = models.CharField("Execution Mode", max_length=20, default="SIMULATION", choices=EXECUTION_MODES)
    uploaded_at = models.DateTimeField("Uploaded At", default=timezone.now)
    error_message = models.TextField("Error Message", blank=True)

    class Meta:
        verbose_name = "Dataset Upload"
        verbose_name_plural = "Dataset Uploads"
        ordering = ["-uploaded_at"]

    def __str__(self):
        return f"{self.upload_id} - {self.file_name} [{self.status}]"


class DatasetInventoryItem(models.Model):
    """Individual dataset or file discovered inside an uploaded archive."""

    upload = models.ForeignKey(DatasetUpload, on_delete=models.CASCADE, related_name="inventory_items")
    file_name = models.CharField("File Name", max_length=255)
    relative_path = models.CharField("Relative Path in ZIP", max_length=500)
    file_size = models.BigIntegerField("Size (bytes)", default=0)
    format = models.CharField("Format", max_length=50, blank=True)
    detected_category = models.CharField("Detected Category", max_length=100, blank=True)
    declared_source = models.CharField("Declared Source Device", max_length=50, blank=True)
    privacy_policy = models.CharField("Privacy Policy", max_length=50, default="TRUSTED_EDGE")
    local_eligible = models.BooleanField("Local Eligible", default=True)
    mec_eligible = models.BooleanField("MEC/Edge Eligible", default=True)
    cloud_eligible = models.BooleanField("Cloud Eligible", default=True)
    selected_destination = models.CharField("Selected Destination", max_length=50, default="UNASSIGNED")
    decision_rationale = models.TextField("Decision Rationale", blank=True)
    rejected_destinations_json = models.TextField("Rejected Destinations JSON", blank=True)
    status = models.CharField("Status", max_length=40, default="RECOMMENDED")
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    error_message = models.TextField("Error Message", blank=True)

    class Meta:
        verbose_name = "Dataset Inventory Item"
        verbose_name_plural = "Dataset Inventory Items"
        ordering = ["upload", "relative_path"]

    def __str__(self):
        return f"{self.file_name} -> {self.selected_destination} [{self.status}]"


class DatasetAnalysisReport(models.Model):
    """Persistent dataset storage and task allocation report."""

    report_id = models.CharField("Report ID", max_length=60, unique=True)
    upload = models.OneToOneField(DatasetUpload, on_delete=models.CASCADE, related_name="report")
    title = models.CharField("Report Title", max_length=255)
    method_used = models.CharField("Analysis Method Used", max_length=100, default="Genetic Algorithm & Policy Constraints Engine")
    analysis_duration_ms = models.FloatField("Analysis Duration (ms)", default=0.0)
    scheduling_duration_ms = models.FloatField("Scheduling Duration (ms)", default=0.0)
    summary_json = models.TextField("Summary JSON", blank=True)
    inventory_json = models.TextField("Inventory JSON", blank=True)
    ai_analysis_json = models.TextField("AI Analysis JSON", blank=True)
    allocation_json = models.TextField("Allocation JSON", blank=True)
    security_audit_json = models.TextField("Security Audit JSON", blank=True)
    final_result_json = models.TextField("Final Result JSON", blank=True)
    created_at = models.DateTimeField("Created At", default=timezone.now)

    class Meta:
        verbose_name = "Dataset Analysis Report"
        verbose_name_plural = "Dataset Analysis Reports"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.report_id} - {self.title}"


class DatasetLibraryEntry(models.Model):
    """Verified public dataset entry shown on the Dataset Library page."""

    DISTRIBUTION_CHOICES = [
        ("PACKAGE", "Verified sample package"),
        ("SOURCE_LINK", "Official source link only"),
    ]

    slug = models.SlugField("Slug", max_length=80, unique=True)
    name = models.CharField("Name", max_length=200)
    category = models.CharField("Category", max_length=80)
    description = models.TextField("Description", blank=True)
    source_name = models.CharField("Source", max_length=200)
    source_url = models.URLField("Official Source URL", max_length=500)
    license_name = models.CharField("License / Usage Conditions", max_length=200)
    license_url = models.URLField("License URL", max_length=500, blank=True)
    usage_conditions = models.TextField("Usage Conditions", blank=True)
    file_formats = models.CharField("File Formats", max_length=200, blank=True)
    approximate_size_bytes = models.BigIntegerField("Approximate Size (bytes)", default=0)
    file_count = models.IntegerField("File Count", default=0)
    package_filename = models.CharField("Package File Name", max_length=200, blank=True)
    distribution_mode = models.CharField("Distribution Mode", max_length=20, choices=DISTRIBUTION_CHOICES, default="PACKAGE")
    download_url = models.URLField("Direct Download URL", max_length=500, blank=True)
    suggested_partitions_json = models.TextField("Suggested Partitions JSON", blank=True)
    verified_on = models.DateField("Verified On", null=True, blank=True)
    is_active = models.BooleanField("Active", default=True)

    class Meta:
        verbose_name = "Dataset Library Entry"
        verbose_name_plural = "Dataset Library Entries"
        ordering = ["slug"]

    def __str__(self):
        return f"{self.slug}: {self.name}"


class ManagedDataset(models.Model):
    """One uploaded or library-imported ZIP managed by the three-tier storage service."""

    SOURCE_CHOICES = [("LIBRARY", "Dataset Library"), ("CUSTOM", "Custom Upload")]
    STATUS_CHOICES = [
        ("PROCESSING", "Processing"),
        ("AVAILABLE", "Available"),
        ("PARTIAL", "Partially Stored"),
        ("FAILED", "Failed"),
    ]

    dataset_id = models.CharField("Dataset ID", max_length=100, unique=True)
    name = models.CharField("Name", max_length=200)
    source_type = models.CharField("Source Type", max_length=20, choices=SOURCE_CHOICES, default="CUSTOM")
    library_entry = models.ForeignKey(
        DatasetLibraryEntry, null=True, blank=True, on_delete=models.SET_NULL, related_name="managed_datasets"
    )
    upload = models.ForeignKey(
        DatasetUpload, null=True, blank=True, on_delete=models.SET_NULL, related_name="managed_datasets"
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="managed_datasets"
    )
    original_zip_name = models.CharField("Original ZIP Name", max_length=255)
    original_zip_path = models.CharField("Stored ZIP Path (absolute or storage-relative)", max_length=500, blank=True)
    original_zip_sha256 = models.CharField("Original ZIP SHA-256", max_length=64, blank=True)
    storage_folder = models.CharField("Timestamped Storage Folder", max_length=200, blank=True)
    storage_root_path = models.CharField("Storage Root Path", max_length=500, blank=True)
    mec_device_id = models.CharField("MEC Device Folder", max_length=100, blank=True)
    manifest_json = models.TextField("Validated Manifest JSON", blank=True)
    source_url = models.CharField("Source URL", max_length=500, blank=True)
    license_name = models.CharField("License / Usage", max_length=200, blank=True)
    privacy_policy = models.CharField("Privacy Policy", max_length=30, default="CLOUD_ALLOWED")
    total_files = models.IntegerField("Total Files", default=0)
    stored_files = models.IntegerField("Stored Files", default=0)
    total_bytes = models.BigIntegerField("Total Bytes", default=0)
    status = models.CharField("Status", max_length=20, choices=STATUS_CHOICES, default="PROCESSING")
    error_message = models.TextField("Error Message", blank=True)
    created_at = models.DateTimeField("Created At", default=timezone.now)
    updated_at = models.DateTimeField("Updated At", auto_now=True)

    class Meta:
        verbose_name = "Managed Dataset"
        verbose_name_plural = "Managed Datasets"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.dataset_id} - {self.name} [{self.status}]"


class ManagedDatasetPartition(models.Model):
    """Logical file group used for size-aware, folder-based allocation."""

    partition_id = models.CharField("Partition ID", max_length=100, unique=True)
    dataset = models.ForeignKey(ManagedDataset, on_delete=models.CASCADE, related_name="partitions")
    name = models.CharField("Name", max_length=200)
    suggested_destination = models.CharField("Suggested Destination", max_length=30, default="AUTO")
    privacy_policy = models.CharField("Privacy Policy", max_length=30, default="CLOUD_ALLOWED")
    file_count = models.IntegerField("File Count", default=0)
    total_bytes = models.BigIntegerField("Total Bytes", default=0)
    allocation_config_json = models.TextField("Allocation Config JSON", blank=True)
    created_at = models.DateTimeField("Created At", default=timezone.now)

    class Meta:
        verbose_name = "Managed Dataset Partition"
        verbose_name_plural = "Managed Dataset Partitions"
        ordering = ["partition_id"]

    def __str__(self):
        return f"{self.partition_id} ({self.dataset.dataset_id})"


class ManagedDatasetFile(models.Model):
    """Inventory record for one safe file extracted from an uploaded ZIP."""

    file_id = models.CharField("File ID", max_length=100, unique=True)
    dataset = models.ForeignKey(ManagedDataset, on_delete=models.CASCADE, related_name="files")
    partition = models.ForeignKey(
        ManagedDatasetPartition, null=True, blank=True, on_delete=models.SET_NULL, related_name="files"
    )
    relative_path = models.CharField("Relative Path", max_length=500)
    original_filename = models.CharField("Original Filename", max_length=255)
    file_format = models.CharField("Format", max_length=30, blank=True)
    detected_category = models.CharField("Detected Category", max_length=100, blank=True)
    size_bytes = models.BigIntegerField("Size (bytes)", default=0)
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    privacy_policy = models.CharField("Privacy Policy", max_length=30, default="CLOUD_ALLOWED")
    is_metadata = models.BooleanField("Metadata File", default=False)
    validation_status = models.CharField("Validation Status", max_length=30, default="VALIDATED")
    created_at = models.DateTimeField("Created At", default=timezone.now)

    class Meta:
        verbose_name = "Managed Dataset File"
        verbose_name_plural = "Managed Dataset Files"
        ordering = ["dataset", "relative_path"]
        constraints = [
            models.UniqueConstraint(fields=["dataset", "relative_path"], name="uniq_managed_dataset_relative_path"),
        ]

    def __str__(self):
        return f"{self.file_id}: {self.relative_path}"


class StoragePlacement(models.Model):
    """Actual physical placement of one dataset file in one configured storage tier."""

    STATUS_CHOICES = [
        ("PROPOSED", "Proposed"),
        ("STORED", "Successfully Stored"),
        ("FAILED", "Failed"),
        ("BLOCKED", "Blocked by Policy"),
        ("MISSING", "Missing from Storage"),
    ]

    placement_id = models.CharField("Placement ID", max_length=100, unique=True)
    dataset = models.ForeignKey(ManagedDataset, on_delete=models.CASCADE, related_name="placements")
    file = models.ForeignKey(ManagedDatasetFile, on_delete=models.CASCADE, related_name="placements")
    partition = models.ForeignKey(
        ManagedDatasetPartition, null=True, blank=True, on_delete=models.SET_NULL, related_name="placements"
    )
    destination = models.ForeignKey(
        StorageDestination, on_delete=models.CASCADE, related_name="managed_placements"
    )
    replica = models.ForeignKey(
        DatasetStorageReplica, null=True, blank=True, on_delete=models.SET_NULL, related_name="managed_placements"
    )
    proposed_destination = models.CharField("Proposed Destination", max_length=30)
    relative_key = models.CharField("Relative Storage Key", max_length=500)
    actual_path = models.CharField("Actual Path (relative to storage root)", max_length=500, blank=True)
    actual_size_bytes = models.BigIntegerField("Actual Size (bytes)", default=0)
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    status = models.CharField("Status", max_length=20, choices=STATUS_CHOICES, default="PROPOSED")
    validation_status = models.CharField("Validation Status", max_length=30, default="PENDING")
    validation_detail = models.TextField("Validation Detail", blank=True)
    placed_at = models.DateTimeField("Placed At", null=True, blank=True)
    updated_at = models.DateTimeField("Updated At", auto_now=True)

    class Meta:
        verbose_name = "Storage Placement"
        verbose_name_plural = "Storage Placements"
        ordering = ["dataset", "relative_key"]
        constraints = [
            models.UniqueConstraint(
                fields=["dataset", "file", "destination"], name="uniq_file_destination_placement"
            ),
        ]

    def __str__(self):
        return f"{self.placement_id}: {self.file.relative_path} -> {self.destination_id} [{self.status}]"


class FileTransferRecord(models.Model):
    """Audit trail for a physical file transfer between storage tiers."""

    transfer_id = models.CharField("Transfer ID", max_length=100, unique=True)
    dataset = models.ForeignKey(ManagedDataset, on_delete=models.CASCADE, related_name="transfers")
    placement = models.ForeignKey(
        StoragePlacement, null=True, blank=True, on_delete=models.SET_NULL, related_name="transfers"
    )
    file = models.ForeignKey(
        ManagedDatasetFile, null=True, blank=True, on_delete=models.SET_NULL, related_name="transfers"
    )
    source_tier = models.CharField("Source Tier", max_length=30, default="UPLOAD_STAGING")
    destination_tier = models.CharField("Destination Tier", max_length=30)
    bytes_transferred = models.BigIntegerField("Bytes Transferred", default=0)
    status = models.CharField("Status", max_length=30, default="PENDING")
    detail = models.TextField("Detail", blank=True)
    started_at = models.DateTimeField("Started At", default=timezone.now)
    completed_at = models.DateTimeField("Completed At", null=True, blank=True)

    class Meta:
        verbose_name = "File Transfer Record"
        verbose_name_plural = "File Transfer Records"
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.transfer_id}: {self.source_tier} -> {self.destination_tier} [{self.status}]"


class DatasetExportRecord(models.Model):
    """Result of a verified complete-dataset ZIP reconstruction."""

    export_id = models.CharField("Export ID", max_length=100, unique=True)
    dataset = models.ForeignKey(ManagedDataset, on_delete=models.CASCADE, related_name="exports")
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="dataset_exports"
    )
    status = models.CharField("Status", max_length=20, default="PENDING")
    relative_path = models.CharField("Export Path (relative)", max_length=500, blank=True)
    size_bytes = models.BigIntegerField("Size (bytes)", default=0)
    sha256_checksum = models.CharField("SHA-256 Checksum", max_length=64, blank=True)
    missing_files_json = models.TextField("Missing Files JSON", blank=True)
    error_message = models.TextField("Error Message", blank=True)
    created_at = models.DateTimeField("Created At", default=timezone.now)
    completed_at = models.DateTimeField("Completed At", null=True, blank=True)

    class Meta:
        verbose_name = "Dataset Export Record"
        verbose_name_plural = "Dataset Export Records"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.export_id} - {self.dataset_id} [{self.status}]"


class DatasetAccessLog(models.Model):
    """Authentication-aware audit log for preview, download, and export actions."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="dataset_access_logs"
    )
    dataset = models.ForeignKey(
        ManagedDataset, null=True, blank=True, on_delete=models.SET_NULL, related_name="access_logs"
    )
    action = models.CharField("Action", max_length=50)
    detail = models.TextField("Detail", blank=True)
    ip_address = models.CharField("IP Address", max_length=50, blank=True)
    success = models.BooleanField("Success", default=True)
    timestamp = models.DateTimeField("Timestamp", default=timezone.now)

    class Meta:
        verbose_name = "Dataset Access Log"
        verbose_name_plural = "Dataset Access Logs"
        ordering = ["-timestamp"]

    def __str__(self):
        return f"{self.action} - {self.dataset_id or '-'} - {self.timestamp:%Y-%m-%d %H:%M}"


class DashboardEpoch(models.Model):
    """Clean-session marker for dashboard counts and history displays.

    Resetting sets ``reset_at`` to now. Dashboard/history queries only count
    records created at or after this timestamp, so the demonstration session
    starts empty while users, resource registrations, audit records and the
    actual stored dataset files are retained untouched on disk and in the
    database. Deleting this row restores the full historical view.
    """

    key = models.CharField("Epoch Key", max_length=50, unique=True, default="clean_session")
    reset_at = models.DateTimeField("Reset At", default=timezone.now)
    updated_at = models.DateTimeField("Updated At", auto_now=True)

    class Meta:
        verbose_name = "Dashboard Clean-Session Epoch"
        verbose_name_plural = "Dashboard Clean-Session Epochs"

    def __str__(self):
        return f"{self.key} @ {self.reset_at:%Y-%m-%d %H:%M:%S}"


def get_dashboard_epoch():
    """Return the clean-session start timestamp, or None if never reset."""
    try:
        epoch = DashboardEpoch.objects.filter(key="clean_session").first()
    except Exception:
        return None
    return epoch.reset_at if epoch else None


def reset_dashboard_epoch():
    """Start a new clean demonstration session (records/files retained)."""
    epoch, _created = DashboardEpoch.objects.update_or_create(
        key="clean_session", defaults={"reset_at": timezone.now()}
    )
    return epoch


def since_clean_session(queryset, field="created_at"):
    """Scope a queryset to the current clean session when an epoch exists."""
    epoch = get_dashboard_epoch()
    if epoch is None:
        return queryset
    return queryset.filter(**{f"{field}__gte": epoch})


class UploadSession(models.Model):
    """One unique upload/processing session for a single dataset upload."""

    STATUS_CHOICES = [
        ("CREATED", "Created"),
        ("PROCESSING", "Processing"),
        ("COMPLETED", "Completed"),
        ("PARTIAL", "Partially Completed"),
        ("FAILED", "Failed"),
    ]

    session_id = models.CharField("Session ID", max_length=80, unique=True)
    dataset_name = models.CharField("Dataset Name", max_length=300, blank=True)
    original_zip_name = models.CharField("Original ZIP Name", max_length=255, blank=True)
    execution_mode = models.CharField("Execution Mode", max_length=20, default="SIMULATION")
    status = models.CharField("Status", max_length=20, choices=STATUS_CHOICES, default="PROCESSING")
    current_stage = models.CharField("Current Stage", max_length=100, blank=True)
    upload = models.ForeignKey(
        DatasetUpload, null=True, blank=True, on_delete=models.SET_NULL, related_name="sessions"
    )
    managed_dataset = models.ForeignKey(
        ManagedDataset, null=True, blank=True, on_delete=models.SET_NULL, related_name="sessions"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="upload_sessions"
    )
    created_at = models.DateTimeField("Created At", default=timezone.now)
    updated_at = models.DateTimeField("Updated At", auto_now=True)
    completed_at = models.DateTimeField("Completed At", null=True, blank=True)

    class Meta:
        verbose_name = "Upload Session"
        verbose_name_plural = "Upload Sessions"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.session_id} - {self.dataset_name} [{self.status}]"

    def to_dict(self):
        return {
            "session_id": self.session_id,
            "dataset_name": self.dataset_name or "Unknown",
            "original_zip_name": self.original_zip_name or "Unknown",
            "execution_mode": self.execution_mode,
            "status": self.status,
            "current_stage": self.current_stage or "Unknown",
            "upload_id": self.upload.upload_id if self.upload_id else None,
            "managed_dataset_id": self.managed_dataset.dataset_id if self.managed_dataset_id else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
        }
