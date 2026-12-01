from django.urls import path

from . import views_storage as views

urlpatterns = [
    path("library/", views.library_list_api, name="library_list_api"),
    path("library-collection-manifest/", views.library_collection_manifest_api, name="library_collection_manifest_api"),
    path("library/<str:slug>/", views.library_detail_api, name="library_detail_api"),
    path("library/<str:slug>/download/", views.library_download_api, name="library_download_api"),
    path("library/<str:slug>/preview/", views.library_preview_api, name="library_preview_api"),
    path("library/<str:slug>/manifest/", views.library_manifest_api, name="library_manifest_api"),
    path("library/<str:slug>/import/", views.library_import_api, name="library_import_api"),
    path("managed/upload/", views.managed_dataset_upload_api, name="managed_dataset_upload_api"),
    path("managed/", views.managed_dataset_list_api, name="managed_dataset_list_api"),
    path("managed/<str:dataset_id>/", views.managed_dataset_detail_api, name="managed_dataset_detail_api"),
    path("managed/<str:dataset_id>/inventory/", views.managed_dataset_inventory_api, name="managed_dataset_inventory_api"),
    path("managed/<str:dataset_id>/partitions/", views.managed_dataset_partitions_api, name="managed_dataset_partitions_api"),
    path("managed/<str:dataset_id>/placements/", views.managed_dataset_placements_api, name="managed_dataset_placements_api"),
    path("managed/<str:dataset_id>/transfers/", views.managed_dataset_transfers_api, name="managed_dataset_transfers_api"),
    path("managed/<str:dataset_id>/original/", views.dataset_original_download_api, name="dataset_original_download_api"),
    path("managed/<str:dataset_id>/manifest/", views.dataset_manifest_download_api, name="dataset_manifest_download_api"),
    path("managed/<str:dataset_id>/export/", views.dataset_export_api, name="dataset_export_api"),
    path("managed/<str:dataset_id>/exports/", views.dataset_export_list_api, name="dataset_export_list_api"),
    path(
        "managed/<str:dataset_id>/export/<str:export_id>/download/",
        views.dataset_export_download_api,
        name="dataset_export_download_api",
    ),
    path("partitions/<str:partition_id>/download/", views.dataset_partition_download_api, name="dataset_partition_download_api"),
]
